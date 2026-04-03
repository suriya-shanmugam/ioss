from pathlib import Path

from models import AgentState
from runbook_resolver import resolve_runbook


def _load_config_bundle(config_dir: Path) -> str:
    """Concatenate config YAMLs in a stable order for the LLM."""
    ordered = [
        "Environment.yaml",
        "Observability.yaml",
        "tools.yaml",
        "criticality.yaml",
    ]
    chunks: list[str] = []
    for fname in ordered:
        p = config_dir / fname
        if p.exists():
            chunks.append(f"--- config/{fname}\n{p.read_text()}")
    return "\n\n".join(chunks)


def load_context(state: AgentState) -> AgentState:
    """
    Always load: agent steering + config/ (environment, observability, tools, criticality).
    Per incident: run_book/ entry selected by alert type (alertname).
    """
    repo_root = Path(__file__).parent
    steering_path = repo_root / "platform_context.md"
    steering_text = steering_path.read_text()

    config_dir = repo_root / "config"
    state["config_context"] = _load_config_bundle(config_dir)

    run_src, runbook_text = resolve_runbook(repo_root, state["alert"])
    state["runbook_context"] = runbook_text

    state["platform_context"] = (
        "## Agent steering\n"
        + steering_text.strip()
        + "\n\n---\n## Configuration (always — environment, observability, tools, criticality)\n"
        + state["config_context"].strip()
        + "\n\n---\n## Runbook (this incident — "
        + run_src
        + ")\n"
        + state["runbook_context"].strip()
    )

    print(
        f"\n[context] steering + config + runbook ({len(state['platform_context'])} chars); "
        f"runbook: {run_src}"
    )
    return state
