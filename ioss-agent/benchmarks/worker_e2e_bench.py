"""
End-to-end worker benchmark: ANALYZING → EXECUTING → VERIFYING via process_work_message.

Requires MCP, LLM credentials, and network like the production worker.
Install deps first: pip install -r requirements.txt (from the ioss-agent directory).
Requires GRAFANA_MCP_URL, KUBERNETES_MCP_URL (see config.py), and GOOGLE_API_KEY or GEMINI_API_KEY for Gemini.
Run from repo ioss-agent directory:

  python3 -m benchmarks.worker_e2e_bench --repeat 1
  python3 -m benchmarks.worker_e2e_bench --alert-json benchmarks/fixtures/alert_imagepull.json -o /tmp/bench_imagepull.json

Progress logs go to stderr; JSON report to stdout (and to -o if set). Use -q to silence logs.

Exit codes: 0 = full chain success, 1 = failure / agent error, 2 = partial (analyze did not choose execute).
"""

from __future__ import annotations

import argparse
import asyncio
import contextvars
import json
import logging
import sys
import time
import uuid
from contextlib import ExitStack
from pathlib import Path
from types import ModuleType
from typing import Any

_AGENT_ROOT = Path(__file__).resolve().parents[1]
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))

import bootstrap  # noqa: F401, E402
from ioss_common.workflow import (  # noqa: E402
    AgentResultStatus,
    AgentWorkMessage,
    AnalyzeAgentResultMessage,
    AnalyzeDecision,
    AnalyzeStepInput,
    ExecuteAgentResultMessage,
    ExecuteStepInput,
    IncidentStatus,
    VerifyAgentResultMessage,
    VerifyStepInput,
)

_bench_stage: contextvars.ContextVar[str] = contextvars.ContextVar("ioss_bench_stage", default="")

logger = logging.getLogger(__name__)

_SUB_KEYS = (
    "analyze_graph_s",
    "analyze_decide_s",
    "execute_remediation_s",
    "execute_decide_s",
    "verify_graph_s",
    "verify_decide_s",
)


def _setup_logging(*, quiet: bool) -> None:
    lg = logging.getLogger(__name__)
    lg.handlers.clear()
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s [worker_e2e_bench] %(levelname)s %(message)s",
            datefmt="%H:%M:%S",
        )
    )
    lg.addHandler(h)
    lg.setLevel(logging.WARNING if quiet else logging.INFO)
    lg.propagate = False


def _fixtures_dir() -> Path:
    return Path(__file__).resolve().parent / "fixtures"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _empty_sub() -> dict[str, float]:
    return {k: 0.0 for k in _SUB_KEYS}


def _subphase_patchers(ws: ModuleType, sub: dict[str, float]):
    orig_graph = ws.run_graph_task
    orig_decide = ws._structured_decide
    orig_remediation = ws._run_remediation_workflow

    async def wrap_graph(*args: Any, **kwargs: Any):
        t0 = time.perf_counter()
        try:
            return await orig_graph(*args, **kwargs)
        finally:
            stage = _bench_stage.get()
            if stage == "analyze":
                sub["analyze_graph_s"] += time.perf_counter() - t0
            elif stage == "verify":
                sub["verify_graph_s"] += time.perf_counter() - t0

    async def wrap_decide(model_cls, prompt: str):
        t0 = time.perf_counter()
        try:
            return await orig_decide(model_cls, prompt)
        finally:
            stage = _bench_stage.get()
            if stage == "analyze":
                sub["analyze_decide_s"] += time.perf_counter() - t0
            elif stage == "execute":
                sub["execute_decide_s"] += time.perf_counter() - t0
            elif stage == "verify":
                sub["verify_decide_s"] += time.perf_counter() - t0

    def wrap_remediation(*, diagnosis_context):
        t0 = time.perf_counter()
        try:
            return orig_remediation(diagnosis_context=diagnosis_context)
        finally:
            sub["execute_remediation_s"] += time.perf_counter() - t0

    from unittest.mock import patch

    return (
        patch.object(ws, "run_graph_task", new=wrap_graph),
        patch.object(ws, "_structured_decide", new=wrap_decide),
        patch.object(ws, "_run_remediation_workflow", new=wrap_remediation),
    )


def _agg(values: list[float | None]) -> dict[str, float | int] | None:
    nums = [v for v in values if v is not None]
    if not nums:
        return None
    return {
        "n": len(nums),
        "min": min(nums),
        "max": max(nums),
        "mean": sum(nums) / len(nums),
    }


def _agg_subphase(iterations: list[dict], key: str) -> dict[str, float | int] | None:
    return _agg([it.get("sub_phases", {}).get(key) for it in iterations if it.get("success")])


async def _run_one_chain(
    ws: ModuleType,
    *,
    alert_data: dict[str, Any] | None,
    execute_fixture: ExecuteStepInput | None,
    skip_analyze: bool,
    track_subphase: bool,
) -> dict[str, Any]:
    sub = _empty_sub() if track_subphase else {}
    stack = ExitStack()
    if track_subphase:
        for p in _subphase_patchers(ws, sub):
            stack.enter_context(p)

    uid = uuid.uuid4().hex[:10]
    incident_id = f"bench-{uid}"
    step_analyze = f"step-{uid}-a"
    step_execute = f"step-{uid}-e"
    step_verify = f"step-{uid}-v"
    dispatch_a = f"dispatch-{uid}-a"
    dispatch_e = f"dispatch-{uid}-e"
    dispatch_v = f"dispatch-{uid}-v"

    out: dict[str, Any] = {
        "incident_id": incident_id,
        "mode": "execute_fixture" if skip_analyze else "full",
        "success": False,
        "partial_run": False,
        "error": None,
        "analyze_wall_s": None,
        "execute_wall_s": None,
        "verify_wall_s": None,
        "total_wall_s": None,
        "analyze_decision": None,
        "sub_phases": sub if track_subphase else None,
    }

    t_chain = time.perf_counter()

    with stack:
        if not skip_analyze:
            if alert_data is None:
                out["error"] = "alert_data required when not using execute fixture"
                out["total_wall_s"] = time.perf_counter() - t_chain
                logger.warning("chain %s: %s", incident_id, out["error"])
                return out

            logger.info(
                "chain %s: ANALYZING step_id=%s (investigation graph + supervisor)",
                incident_id,
                step_analyze,
            )
            analyze_msg = AgentWorkMessage(
                incident_id=incident_id,
                step_id=step_analyze,
                status=IncidentStatus.ANALYZING,
                attempt=1,
                dispatch_id=dispatch_a,
                input_payload=AnalyzeStepInput(
                    status="analyzing",
                    alert=alert_data,
                    workflow_cycle_count=0,
                ),
            )
            _bench_stage.set("analyze")
            t0 = time.perf_counter()
            analyze_result = await ws.process_work_message(analyze_msg)
            out["analyze_wall_s"] = time.perf_counter() - t0

            if not isinstance(analyze_result, AnalyzeAgentResultMessage):
                out["error"] = f"unexpected analyze result type: {type(analyze_result)}"
                out["total_wall_s"] = time.perf_counter() - t_chain
                logger.warning("chain %s: %s", incident_id, out["error"])
                return out
            if analyze_result.result_status is not AgentResultStatus.COMPLETED:
                out["error"] = "analyze stage failed"
                out["total_wall_s"] = time.perf_counter() - t_chain
                logger.warning(
                    "chain %s: analyze stage result_status=%s (see worker logs for detail)",
                    incident_id,
                    analyze_result.result_status,
                )
                return out

            payload = analyze_result.result_payload
            if payload is None:
                out["error"] = "analyze missing result_payload"
                out["total_wall_s"] = time.perf_counter() - t_chain
                logger.warning("chain %s: %s", incident_id, out["error"])
                return out

            out["analyze_decision"] = (
                payload.decision.value
                if hasattr(payload.decision, "value")
                else str(payload.decision)
            )
            logger.info(
                "chain %s: analyze finished in %.2fs decision=%s",
                incident_id,
                out["analyze_wall_s"] or 0.0,
                out["analyze_decision"],
            )
            if payload.decision is not AnalyzeDecision.EXECUTE:
                out["partial_run"] = True
                out["total_wall_s"] = time.perf_counter() - t_chain
                logger.info(
                    "chain %s: stopping after analyze (partial run; need execute for full E2E)",
                    incident_id,
                )
                return out
            if payload.diagnosis_context is None:
                out["error"] = "execute decision without diagnosis_context"
                out["partial_run"] = True
                out["total_wall_s"] = time.perf_counter() - t_chain
                logger.warning("chain %s: %s", incident_id, out["error"])
                return out
            execute_input = ExecuteStepInput(
                status="executing",
                diagnosis_context=payload.diagnosis_context,
                workflow_cycle_count=0,
            )
        else:
            if execute_fixture is None:
                out["error"] = "execute_fixture required when skip_analyze"
                out["total_wall_s"] = time.perf_counter() - t_chain
                logger.warning("chain %s: %s", incident_id, out["error"])
                return out
            execute_input = execute_fixture
            logger.info("chain %s: skipping ANALYZE (--from-execute-fixture)", incident_id)

        logger.info(
            "chain %s: EXECUTING step_id=%s (remediation workflow + supervisor)",
            incident_id,
            step_execute,
        )
        execute_msg = AgentWorkMessage(
            incident_id=incident_id,
            step_id=step_execute,
            status=IncidentStatus.EXECUTING,
            attempt=1,
            dispatch_id=dispatch_e,
            input_payload=execute_input,
        )
        _bench_stage.set("execute")
        t0 = time.perf_counter()
        execute_result = await ws.process_work_message(execute_msg)
        out["execute_wall_s"] = time.perf_counter() - t0

        if not isinstance(execute_result, ExecuteAgentResultMessage):
            out["error"] = f"unexpected execute result type: {type(execute_result)}"
            out["total_wall_s"] = time.perf_counter() - t_chain
            logger.warning("chain %s: %s", incident_id, out["error"])
            return out
        if execute_result.result_status is not AgentResultStatus.COMPLETED:
            out["error"] = "execute stage failed"
            out["total_wall_s"] = time.perf_counter() - t_chain
            logger.warning(
                "chain %s: execute result_status=%s",
                incident_id,
                execute_result.result_status,
            )
            return out

        exec_payload = execute_result.result_payload
        if exec_payload is None:
            out["error"] = "execute missing result_payload"
            out["total_wall_s"] = time.perf_counter() - t_chain
            logger.warning("chain %s: %s", incident_id, out["error"])
            return out

        ex_dec = getattr(exec_payload.decision, "value", exec_payload.decision)
        logger.info(
            "chain %s: execute finished in %.2fs supervisor_decision=%s",
            incident_id,
            out["execute_wall_s"] or 0.0,
            ex_dec,
        )

        logger.info(
            "chain %s: VERIFYING step_id=%s (verification graph + supervisor)",
            incident_id,
            step_verify,
        )
        verify_msg = AgentWorkMessage(
            incident_id=incident_id,
            step_id=step_verify,
            status=IncidentStatus.VERIFYING,
            attempt=1,
            dispatch_id=dispatch_v,
            input_payload=VerifyStepInput(
                status="verifying",
                execution=exec_payload,
                workflow_cycle_count=0,
            ),
        )
        _bench_stage.set("verify")
        t0 = time.perf_counter()
        verify_result = await ws.process_work_message(verify_msg)
        out["verify_wall_s"] = time.perf_counter() - t0

        if not isinstance(verify_result, VerifyAgentResultMessage):
            out["error"] = f"unexpected verify result type: {type(verify_result)}"
            out["total_wall_s"] = time.perf_counter() - t_chain
            logger.warning("chain %s: %s", incident_id, out["error"])
            return out
        if verify_result.result_status is not AgentResultStatus.COMPLETED:
            out["error"] = "verify stage failed"
            out["total_wall_s"] = time.perf_counter() - t_chain
            logger.warning(
                "chain %s: verify result_status=%s",
                incident_id,
                verify_result.result_status,
            )
            return out

        vp = verify_result.result_payload
        v_dec = getattr(vp.decision, "value", vp.decision) if vp else None
        logger.info(
            "chain %s: verify finished in %.2fs supervisor_decision=%s",
            incident_id,
            out["verify_wall_s"] or 0.0,
            v_dec,
        )

        out["success"] = True
        out["total_wall_s"] = time.perf_counter() - t_chain
        logger.info(
            "chain %s: SUCCESS total_wall=%.2fs (analyze=%.2fs execute=%.2fs verify=%.2fs)",
            incident_id,
            out["total_wall_s"],
            out["analyze_wall_s"] or 0.0,
            out["execute_wall_s"] or 0.0,
            out["verify_wall_s"] or 0.0,
        )
        return out


async def _warmup(
    ws: ModuleType,
    *,
    alert_data: dict[str, Any] | None,
    execute_fixture: ExecuteStepInput | None,
    skip_analyze: bool,
    count: int,
) -> None:
    logger.info("WARMUP starting (%d unrecorded chain(s), no sub-phase timing)", count)
    for i in range(count):
        logger.info("WARMUP chain %d/%d …", i + 1, count)
        it = await _run_one_chain(
            ws,
            alert_data=alert_data,
            execute_fixture=execute_fixture,
            skip_analyze=skip_analyze,
            track_subphase=False,
        )
        logger.info(
            "WARMUP chain %d/%d done incident_id=%s success=%s partial=%s error=%s",
            i + 1,
            count,
            it.get("incident_id"),
            it.get("success"),
            it.get("partial_run"),
            it.get("error"),
        )
    logger.info("WARMUP complete")


def _import_worker_service() -> ModuleType:
    try:
        import worker_service as ws
    except ModuleNotFoundError as e:
        req = _AGENT_ROOT / "requirements.txt"
        print(
            f"Missing Python package {e.name!r} (or its dependency). "
            "Install ioss-agent requirements:\n"
            f"  cd {_AGENT_ROOT} && pip install -r {req.name}",
            file=sys.stderr,
        )
        raise SystemExit(1) from e
    return ws


def _preflight_worker_env() -> None:
    import os

    from config import load_config

    g = (os.getenv("GRAFANA_MCP_URL") or "").strip()
    k = (os.getenv("KUBERNETES_MCP_URL") or "").strip()
    if not g or not k:
        print("MCP URL check failed:", file=sys.stderr)
        print(
            f"  GRAFANA_MCP_URL:    {'set' if g else 'MISSING (empty/unset — check quotes on export)'}",
            file=sys.stderr,
        )
        print(
            f"  KUBERNETES_MCP_URL: {'set' if k else 'MISSING (empty/unset — check quotes on export)'}",
            file=sys.stderr,
        )
        print(
            "\nShell: each export must be one line with matching quotes, e.g.\n"
            "  export GRAFANA_MCP_URL='https://your-grafana-mcp-host:8000/sse'\n"
            "  export KUBERNETES_MCP_URL='http://kubernetes-mcp-server.mcp.svc.cluster.local:8080/sse'\n"
            "\nGRAFANA_MCP_URL is the Grafana MCP server SSE endpoint (often …/sse), "
            "not the Grafana UI URL alone unless MCP is exposed there.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    if "sse" not in g.lower():
        print(
            "Warning: GRAFANA_MCP_URL does not contain 'sse'; expected an MCP SSE URL.",
            file=sys.stderr,
        )

    if (
        not (os.getenv("GOOGLE_API_KEY") or "").strip()
        and not (os.getenv("GEMINI_API_KEY") or "").strip()
    ):
        print(
            "GOOGLE_API_KEY or GEMINI_API_KEY must be set (ChatGoogleGenerativeAI / Gemini Developer API).\n"
            "Terraform google_api_key is for deployed agents only — export the same key locally, e.g.\n"
            "  export GOOGLE_API_KEY='your-key'",
            file=sys.stderr,
        )
        raise SystemExit(1)

    try:
        load_config()
    except EnvironmentError as e:
        print(str(e), file=sys.stderr)
        print(
            "\nBenchmark aborted before warmup/repeat (set the vars above, then retry).",
            file=sys.stderr,
        )
        raise SystemExit(1) from e

    logger.info("preflight OK (MCP URLs, Gemini key, load_config)")


async def _async_main(args: argparse.Namespace, ws: ModuleType) -> int:
    alert_path = Path(args.alert_json) if args.alert_json else _fixtures_dir() / "alert_sample.json"
    alert_data = None if args.from_execute_fixture else _load_json(alert_path)

    execute_fixture: ExecuteStepInput | None = None
    if args.from_execute_fixture:
        ex_path = Path(args.execute_fixture)
        raw_ex = _load_json(ex_path)
        execute_fixture = ExecuteStepInput.model_validate(raw_ex)

    skip_analyze = bool(args.from_execute_fixture)

    logger.info(
        "Benchmark config: warmup=%d repeat=%d subphase_timing=%s mode=%s",
        args.warmup,
        args.repeat,
        not args.no_subphase,
        "execute_fixture" if skip_analyze else "full_chain",
    )
    if skip_analyze:
        logger.info("Execute fixture: %s", args.execute_fixture)
    else:
        logger.info("Alert JSON: %s", alert_path)

    if args.warmup > 0:
        await _warmup(
            ws,
            alert_data=alert_data,
            execute_fixture=execute_fixture,
            skip_analyze=skip_analyze,
            count=args.warmup,
        )

    iterations: list[dict[str, Any]] = []
    logger.info("RECORDED iterations starting (%d)", args.repeat)
    for i in range(args.repeat):
        logger.info("Recorded iteration %d/%d …", i + 1, args.repeat)
        it = await _run_one_chain(
            ws,
            alert_data=alert_data,
            execute_fixture=execute_fixture,
            skip_analyze=skip_analyze,
            track_subphase=not args.no_subphase,
        )
        iterations.append(it)
        if it.get("sub_phases"):
            sp = it["sub_phases"]
            logger.info(
                "Recorded iteration %d/%d sub-phases (s): analyze graph=%.2f decide=%.2f | "
                "execute remediation=%.2f decide=%.2f | verify graph=%.2f decide=%.2f",
                i + 1,
                args.repeat,
                sp.get("analyze_graph_s", 0),
                sp.get("analyze_decide_s", 0),
                sp.get("execute_remediation_s", 0),
                sp.get("execute_decide_s", 0),
                sp.get("verify_graph_s", 0),
                sp.get("verify_decide_s", 0),
            )
        logger.info(
            "Recorded iteration %d/%d summary: success=%s partial=%s error=%s total_wall=%.2fs",
            i + 1,
            args.repeat,
            it.get("success"),
            it.get("partial_run"),
            it.get("error"),
            it.get("total_wall_s") or 0.0,
        )

    partial_count = sum(1 for it in iterations if it.get("partial_run"))
    fail_count = sum(1 for it in iterations if it.get("error"))
    success_count = sum(1 for it in iterations if it.get("success"))

    aggregate: dict[str, Any] = {
        "total_wall_s": _agg([it.get("total_wall_s") for it in iterations]),
        "analyze_wall_s": _agg([it.get("analyze_wall_s") for it in iterations]),
        "execute_wall_s": _agg([it.get("execute_wall_s") for it in iterations]),
        "verify_wall_s": _agg([it.get("verify_wall_s") for it in iterations]),
    }

    if not args.no_subphase:
        aggregate["sub_phases"] = {k: _agg_subphase(iterations, k) for k in _SUB_KEYS}

    report = {
        "warmup_runs": args.warmup,
        "repeat": args.repeat,
        "track_subphase": not args.no_subphase,
        "success_count": success_count,
        "partial_count": partial_count,
        "fail_count": fail_count,
        "iterations": iterations,
        "aggregate": aggregate,
    }

    text = json.dumps(report, indent=2, default=str)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        logger.info("Wrote JSON report to %s", args.output)
    logger.info(
        "Summary: success=%d partial=%d fail=%d (JSON on stdout%s)",
        success_count,
        partial_count,
        fail_count,
        f", also {args.output}" if args.output else "",
    )
    print(text)

    if fail_count:
        return 1
    if success_count == 0:
        return 2
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Worker E2E performance benchmark (all stages).")
    parser.add_argument(
        "--alert-json",
        default=None,
        help=(
            "Grafana-style alert JSON for analyze (default: benchmarks/fixtures/alert_sample.json). "
            "Example ImagePull: benchmarks/fixtures/alert_imagepull.json"
        ),
    )
    parser.add_argument(
        "--from-execute-fixture",
        action="store_true",
        help="Skip analyze; run execute+verify using --execute-fixture JSON (ExecuteStepInput).",
    )
    parser.add_argument(
        "--execute-fixture",
        default=str(_fixtures_dir() / "execute_step_input_sample.json"),
        help="Path to ExecuteStepInput JSON when --from-execute-fixture (default: bundled sample).",
    )
    parser.add_argument("--repeat", type=int, default=1, help="Recorded iterations (default: 1).")
    parser.add_argument(
        "--warmup",
        type=int,
        default=0,
        help="Unrecorded full chains before measurement (cold-start mitigation).",
    )
    parser.add_argument("--output", "-o", default=None, help="Write JSON report to this path.")
    parser.add_argument(
        "--no-subphase",
        action="store_true",
        help="Disable graph / decide / remediation sub-phase timing patches.",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress progress logs on stderr (JSON unchanged on stdout).",
    )
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be >= 1")
    if args.warmup < 0:
        parser.error("--warmup must be >= 0")

    _setup_logging(quiet=args.quiet)
    logger.info(
        "Starting worker E2E bench (logs on stderr; JSON on stdout%s)",
        f"; also -o {args.output}" if args.output else "",
    )

    ws = _import_worker_service()
    _preflight_worker_env()
    code = asyncio.run(_async_main(args, ws))
    logger.info("Done, exit code %d", code)
    raise SystemExit(code)


if __name__ == "__main__":
    main()
