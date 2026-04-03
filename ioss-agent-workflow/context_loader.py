from pathlib import Path

from models import AgentState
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


def load_context(state: AgentState) -> AgentState:
    """
    Always load: agent mission + config/ (environment, observability, tools, criticality).
    Per incident: run_book/ entry selected by alert type (alertname).
    """
    repo_root = Path(__file__).parent
    mission_path = repo_root / "agent_mission.md"
    mission_text = mission_path.read_text()

    config_dir = repo_root / "config"
    state["config_context"] = _load_config_bundle(config_dir)

    state["tool_registry"] = build_effective_tool_registry(repo_root)
    mcp_only = {k: v for k, v in state["tool_registry"].items() if k.startswith("mcp:")}
    mcp_block = mcp_tool_summary_lines(mcp_only)

    run_src, runbook_text = resolve_runbook(repo_root, state["alert"])
    state["runbook_context"] = runbook_text

    state["platform_context"] = (
        "## Agent mission\n"
        + mission_text.strip()
        + "\n\n---\n## Configuration (always — environment, observability, tools, criticality)\n"
        + state["config_context"].strip()
        + (("\n\n" + mcp_block.strip()) if mcp_block.strip() else "")
        + "\n\n---\n## Runbook (this incident — "
        + run_src
        + ")\n"
        + state["runbook_context"].strip()
    )

    print(
        f"\n[context] mission + config + runbook ({len(state['platform_context'])} chars); "
        f"runbook: {run_src}"
    )
    return state
