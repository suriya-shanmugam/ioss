from pathlib import Path
from typing import Any, MutableMapping

from execution_policy import build_execution_policy
from state import AgentState
from runbook_resolver import resolve_runbook
from tools import build_effective_tool_registry


def _load_config_bundle(config_dir: Path) -> str:
    """Concatenate config YAMLs in a stable order for the LLM."""
    ordered = [
        "Environment.yaml",
        "tools.yaml",
        "mcp.yaml",
        "criticality.yaml",
    ]
    chunks: list[str] = []
    for fname in ordered:
        p = config_dir / fname
        if p.exists():
            chunks.append(f"--- config/{fname}\n{p.read_text()}")
    return "\n\n".join(chunks)


def populate_platform_context_fields(repo_root: Path, alert: dict, target: MutableMapping[str, Any]) -> None:
    """
    Fill config_context, runbook_context, platform_context, tool_registry on state.
    """
    mission_path = repo_root / "agent_mission.md"
    mission_text = mission_path.read_text()

    config_dir = repo_root / "config"
    target["config_context"] = _load_config_bundle(config_dir)

    target["tool_registry"] = build_effective_tool_registry(repo_root)
    target["execution_policy"] = build_execution_policy(
        target.get("diagnosis_context") or {}
    ).to_prompt_dict()

    run_src, runbook_text = resolve_runbook(
        repo_root, alert, diagnosis_context=target.get("diagnosis_context")
    )
    target["runbook_context"] = runbook_text

    target["platform_context"] = (
        "## Agent mission\n"
        + mission_text.strip()
        + "\n\n---\n## Configuration (always — environment, remediation tools, criticality)\n"
        + target["config_context"].strip()
        + "\n\n---\n## Execution policy (hard guardrails)\n"
        + str(target["execution_policy"])
        + "\n\n---\n## Runbook (this incident — "
        + run_src
        + ")\n"
        + target["runbook_context"].strip()
    )

    print(
        f"\n[context] mission + config + runbook ({len(target['platform_context'])} chars); "
        f"runbook: {run_src}"
    )


def load_context(state: AgentState) -> AgentState:
    """
    Load agent mission + config/ (environment, remediation tools, criticality)
    and run_book/ for this alert.
    """
    populate_platform_context_fields(Path(__file__).parent, state["alert"], state)
    return state
