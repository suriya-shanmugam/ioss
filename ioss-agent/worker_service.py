import asyncio
import json
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

import bootstrap  # noqa: F401
from analysis_runner import (
    build_analysis_task,
    build_context_from_input,
    build_verification_task,
    get_diagnosis_context,
    run_graph_task,
)
from ioss_common.workflow import (
    AgentResultErrorPayload,
    AgentResultStatus,
    AgentWorkMessage,
    AnalyzeAgentResultMessage,
    AnalyzeDecision,
    AnalyzeResultPayload,
    DiagnosisContextPayload,
    ExecuteAgentResultMessage,
    ExecuteResultPayload,
    IncidentStatus,
    VerifyAgentResultMessage,
    VerifyDecision,
    VerifyResultPayload,
)
from langfuse_tracing import build_langchain_callbacks, start_observation
from logger import api_logger
from pydantic import BaseModel, ConfigDict
from retryability import NonRetryableWorkflowError, is_retryable_error
from structured_output import invoke_structured


def _workflow_package_dir() -> Path:
    here = Path(__file__).resolve().parent
    nested = here / "ioss-agent-workflow"
    sibling = here.parent / "ioss-agent-workflow"
    if (nested / "runner.py").is_file():
        return nested
    if (sibling / "runner.py").is_file():
        return sibling
    return nested


_WORKFLOW_DIR = _workflow_package_dir()


class AnalyzeDecisionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=False)

    summary: str = ""
    decision: AnalyzeDecision
    diagnosis_context: Optional[DiagnosisContextPayload] = None


class VerifyDecisionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=False)

    summary: str = ""
    decision: VerifyDecision


def _run_remediation_workflow(*, diagnosis_context: dict[str, object]) -> dict[str, object]:
    if str(_WORKFLOW_DIR) not in sys.path:
        sys.path.insert(0, str(_WORKFLOW_DIR))
    from runner import run_remediation_workflow

    return run_remediation_workflow(diagnosis_context=diagnosis_context)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


async def process_work_message(message: AgentWorkMessage):
    started_at = _now_iso()
    worker_id = socket.gethostname()

    try:
        if message.status is IncidentStatus.ANALYZING:
            result = await _process_analyze(message, worker_id, started_at)
        elif message.status is IncidentStatus.EXECUTING:
            result = await _process_execute(message, worker_id, started_at)
        elif message.status is IncidentStatus.VERIFYING:
            result = await _process_verify(message, worker_id, started_at)
        else:
            raise NonRetryableWorkflowError(f"Unsupported work status: {message.status.value}")
    except Exception as exc:
        api_logger.error(f"Agent work failed for step {message.step_id}: {exc}")
        return build_failed_result(message, worker_id, started_at, exc)

    return result


async def _process_analyze(
    message: AgentWorkMessage, worker_id: str, started_at: str
) -> AnalyzeAgentResultMessage:
    with start_observation(
        "ioss.agent.analyze",
        metadata={"incident_id": message.incident_id, "step_id": message.step_id},
    ):
        context = build_context_from_input(message.input_payload, message.status.value)
        investigation = await run_graph_task(build_analysis_task(context), context)
        decision_payload = await _structured_decide(
            AnalyzeDecisionPayload,
            f"""You are deciding the next coarse workflow step for an incident investigation.

Current stage: analyzing

Investigation summary:
{investigation["resolution_summary"]}

Insights JSON:
```json
{json.dumps(investigation["insights"], indent=2, default=str)}
```

Rules:
- Choose `execute` when diagnosis identifies a concrete remediable root cause (e.g. bad container command,
  wrong image, resource exhaustion). An active CrashLoopBackOff with an identified fix MUST be `execute`.
- Choose `resolve` ONLY when all workloads are confirmed healthy with no active crash loops or failures.
  Do NOT choose `resolve` if a CrashLoopBackOff or other pod failure is still active.
- Choose `escalate` when no safe or concrete automated next action is available.
- If you choose `execute`, populate diagnosis_context with incident_summary, scope, hypothesis, evidence, and candidate_targets.
- scope.workload_kind must reflect the Kubernetes controller that needs to be patched, NOT the pod kind.
  Set it to "Deployment" when the remediation patches a Deployment (resource requests, image, command, probes, sidecar removal).
  Only set it to "Pod" if the target is a standalone Pod with no owning controller.
  Examples: Pending (resource exhaustion) → "Deployment". CrashLoopBackOff → "Deployment". OOMKilled → "Deployment". PVCFull → "Deployment".
- Keep `summary` concise and operator-facing.
""",
        )
        return AnalyzeAgentResultMessage(
            incident_id=message.incident_id,
            step_id=message.step_id,
            status=IncidentStatus.ANALYZING,
            attempt=message.attempt,
            dispatch_id=message.dispatch_id,
            result_status=AgentResultStatus.COMPLETED,
            worker_id=worker_id,
            started_at=started_at,
            finished_at=_now_iso(),
            result_payload=AnalyzeResultPayload(
                summary=decision_payload.summary,
                decision=decision_payload.decision,
                diagnosis_context=decision_payload.diagnosis_context,
                data={"insights": investigation["insights"]},
            ),
        )


async def _process_execute(
    message: AgentWorkMessage, worker_id: str, started_at: str
) -> ExecuteAgentResultMessage:
    with start_observation(
        "ioss.agent.execute",
        metadata={"incident_id": message.incident_id, "step_id": message.step_id},
    ):
        diagnosis_context = get_diagnosis_context(message.input_payload)
        if not diagnosis_context:
            raise NonRetryableWorkflowError("execution stage requires diagnosis_context")

        typed_diagnosis_context = DiagnosisContextPayload.model_validate(diagnosis_context)
        dc = typed_diagnosis_context.model_dump(mode="json", exclude_none=True)
        execution = await asyncio.to_thread(_run_remediation_workflow, diagnosis_context=dc)
        decision_payload = await _structured_decide(
            ExecuteResultPayload,
            f"""You are evaluating the result of a remediation execution stage driven by the remediation workflow.

Diagnosis context:
```json
{json.dumps(typed_diagnosis_context.model_dump(mode="json", exclude_none=True), indent=2, default=str)}
```

Workflow final report:
{execution["final_report"]}

Execution ledger JSON:
```json
{json.dumps(execution["execution_ledger"], indent=2, default=str)}
```

Workflow status:
```json
{json.dumps({"execution_complete": execution["execution_complete"], "session_stuck_reason": execution["session_stuck_reason"], "executed_actions": execution["executed_actions"]}, indent=2, default=str)}
```

Rules:
- Choose `verify` if the workflow attempted one or more remediation actions and automation should move to verification.
- Choose `escalate` if no safe remediation action was executed or the workflow ended in a blocked/unsafe state.
""",
        )
        return ExecuteAgentResultMessage(
            incident_id=message.incident_id,
            step_id=message.step_id,
            status=IncidentStatus.EXECUTING,
            attempt=message.attempt,
            dispatch_id=message.dispatch_id,
            result_status=AgentResultStatus.COMPLETED,
            worker_id=worker_id,
            started_at=started_at,
            finished_at=_now_iso(),
            result_payload=decision_payload.model_copy(
                update={
                    "data": {
                        "workflow_report": execution["final_report"],
                        "execution_ledger": execution["execution_ledger"],
                        "executed_actions": execution["executed_actions"],
                        "session_stuck_reason": execution["session_stuck_reason"],
                        "diagnosis_context": typed_diagnosis_context.model_dump(
                            mode="json", exclude_none=True
                        ),
                        **(decision_payload.data or {}),
                    }
                }
            ),
        )


async def _process_verify(
    message: AgentWorkMessage, worker_id: str, started_at: str
) -> VerifyAgentResultMessage:
    with start_observation(
        "ioss.agent.verify",
        metadata={"incident_id": message.incident_id, "step_id": message.step_id},
    ):
        context = build_context_from_input(message.input_payload, message.status.value)
        verification = await run_graph_task(build_verification_task(context), context)
        decision_payload = await _structured_decide(
            VerifyResultPayload,
            f"""You are deciding the next coarse workflow step after verification.

Verification summary:
{verification["resolution_summary"]}

Insights JSON:
```json
{json.dumps(verification["insights"], indent=2, default=str)}
```

Rules:
- Choose `resolve` if evidence shows the issue is mitigated.
- Choose `reanalyze` if the issue persists but another investigation loop could help.
- Choose `escalate` if automation should stop because the path is unclear or unsafe.
""",
        )
        return VerifyAgentResultMessage(
            incident_id=message.incident_id,
            step_id=message.step_id,
            status=IncidentStatus.VERIFYING,
            attempt=message.attempt,
            dispatch_id=message.dispatch_id,
            result_status=AgentResultStatus.COMPLETED,
            worker_id=worker_id,
            started_at=started_at,
            finished_at=_now_iso(),
            result_payload=decision_payload.model_copy(
                update={
                    "data": {
                        "insights": verification["insights"],
                        **(decision_payload.data or {}),
                    }
                }
            ),
        )


async def _structured_decide(model_cls, prompt: str):
    api_logger.info(
        "Creating supervisor LLM for structured decision payload=%s", model_cls.__name__
    )
    callbacks = build_langchain_callbacks()
    config = {"callbacks": callbacks, "run_name": "ioss.agent.decision"} if callbacks else None
    with start_observation("ioss.agent.decision", as_type="agent", input_payload=prompt):
        return await invoke_structured(
            "supervisor",
            model_cls,
            prompt,
            logger=api_logger,
            config=config,
        )


def build_failed_result(
    message: AgentWorkMessage,
    worker_id: str,
    started_at: str,
    exc: BaseException,
):
    error_payload = AgentResultErrorPayload(message=str(exc), retryable=is_retryable_error(exc))
    common_kwargs = {
        "incident_id": message.incident_id,
        "step_id": message.step_id,
        "status": message.status,
        "attempt": message.attempt,
        "dispatch_id": message.dispatch_id,
        "result_status": AgentResultStatus.FAILED,
        "worker_id": worker_id,
        "started_at": started_at,
        "finished_at": _now_iso(),
        "error_payload": error_payload,
    }
    if message.status is IncidentStatus.ANALYZING:
        return AnalyzeAgentResultMessage(**common_kwargs)
    if message.status is IncidentStatus.EXECUTING:
        return ExecuteAgentResultMessage(**common_kwargs)
    return VerifyAgentResultMessage(**common_kwargs)
