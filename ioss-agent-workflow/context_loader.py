from pathlib import Path
from typing import Any, MutableMapping

from models import AgentState, BoardAgentState
from mcp_bridge import mcp_tool_summary_lines
from runbook_resolver import resolve_runbook
from tools import build_effective_tool_registry


def _load_config_bundle(config_dir: Path) -> str:
    """Concatenate config YAMLs in a stable order for the LLM."""
    ordered = [
        "Environment.yaml",
        "Observability.yaml",
        "tools.yaml",
        "criticality.yaml",
        "mcp.yaml",
    ]
    chunks: list[str] = []
    for fname in ordered:
        p = config_dir / fname
        if p.exists():
            chunks.append(f"--- config/{fname}\n{p.read_text()}")
    return "\n\n".join(chunks)


def populate_platform_context_fields(repo_root: Path, alert: dict, target: MutableMapping[str, Any]) -> None:
    """
    Fill config_context, runbook_context, platform_context, tool_registry on any state-like dict.
    Used by load_context and the IncidentBoard graph entrypoint.
    """
    mission_path = repo_root / "agent_mission.md"
    mission_text = mission_path.read_text()

    config_dir = repo_root / "config"
    target["config_context"] = _load_config_bundle(config_dir)

    target["tool_registry"] = build_effective_tool_registry(repo_root)
    mcp_only = {k: v for k, v in target["tool_registry"].items() if k.startswith("mcp:")}
    mcp_block = mcp_tool_summary_lines(mcp_only)

    run_src, runbook_text = resolve_runbook(repo_root, alert)
    target["runbook_context"] = runbook_text

    target["platform_context"] = (
        "## Agent mission\n"
        + mission_text.strip()
        + "\n\n---\n## Configuration (always — environment, observability, tools, criticality)\n"
        + target["config_context"].strip()
        + (("\n\n" + mcp_block.strip()) if mcp_block.strip() else "")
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
    Always load: agent mission + config/ (environment, observability, tools, criticality).
    Per incident: run_book/ entry selected by alert type (alertname).
    """
    populate_platform_context_fields(Path(__file__).parent, state["alert"], state)
    return state


def load_board_context(state: BoardAgentState) -> BoardAgentState:
    """Same platform bundle as load_context, for BoardAgentState."""
    populate_platform_context_fields(Path(__file__).parent, state["alert"], state)
    return state
