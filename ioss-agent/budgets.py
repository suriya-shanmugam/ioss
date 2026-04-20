from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar


class DiagnosisBudgetExceededError(RuntimeError):
    """Raised when a diagnosis execution budget is exceeded."""

    def __init__(self, budget_name: str, limit: int, observed: int):
        self.budget_name = budget_name
        self.limit = limit
        self.observed = observed
        super().__init__(f"{budget_name} budget exceeded: limit={limit}, observed={observed}")


_tool_turn_limit_var: ContextVar[int | None] = ContextVar(
    "tool_turn_limit",
    default=None,
)
_tool_turn_count_var: ContextVar[int] = ContextVar(
    "tool_turn_count",
    default=0,
)


def enforce_graph_step_limit(step_count: int, limit: int) -> None:
    """Raise once the diagnosis graph exceeds its configured step budget."""
    if step_count > limit:
        raise DiagnosisBudgetExceededError("graph step", limit, step_count)


def enforce_specialist_invocation_limit(current_count: int, limit: int) -> None:
    """Raise before invoking another specialist agent past the configured cap."""
    observed = current_count + 1
    if observed > limit:
        raise DiagnosisBudgetExceededError(
            "specialist invocation",
            limit,
            observed,
        )


@contextmanager
def tool_turn_budget(limit: int | None):
    """Apply a per-specialist-turn tool-call budget within the current context."""
    normalized_limit = limit if limit and limit > 0 else None
    limit_token = _tool_turn_limit_var.set(normalized_limit)
    count_token = _tool_turn_count_var.set(0)
    try:
        yield
    finally:
        _tool_turn_count_var.reset(count_token)
        _tool_turn_limit_var.reset(limit_token)


def record_tool_turn_call() -> int:
    """Count a tool execution against the current specialist-turn budget."""
    limit = _tool_turn_limit_var.get()
    current_count = _tool_turn_count_var.get()
    observed = current_count + 1

    if limit is not None and observed > limit:
        raise DiagnosisBudgetExceededError(
            "tool-call per specialist turn",
            limit,
            observed,
        )

    _tool_turn_count_var.set(observed)
    return observed
