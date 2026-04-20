import pytest
from budgets import DiagnosisBudgetExceededError, enforce_graph_step_limit


def test_enforce_graph_step_limit_raises_once_limit_exceeded():
    with pytest.raises(DiagnosisBudgetExceededError, match="graph step budget exceeded"):
        enforce_graph_step_limit(step_count=13, limit=12)
