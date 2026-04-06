import sys
from pathlib import Path

from pydantic import BaseModel, ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from retryability import (  # noqa: E402
    NonRetryableWorkflowError,
    RetryableAgentDependencyError,
    is_retryable_error,
)


class _Payload(BaseModel):
    value: int


def test_non_retryable_workflow_error_is_not_retryable():
    assert not is_retryable_error(
        NonRetryableWorkflowError(
            "execution stage requires analysis.remediation_plan.execution_payload"
        )
    )


def test_validation_error_is_not_retryable():
    try:
        _Payload.model_validate({"value": "bad"})
    except ValidationError as exc:
        assert not is_retryable_error(exc)
    else:
        raise AssertionError("Expected ValidationError")


def test_retryable_dependency_error_is_retryable():
    assert is_retryable_error(RetryableAgentDependencyError("temporary failure talking to MCP"))


def test_timeout_like_message_is_retryable():
    assert is_retryable_error(RuntimeError("Tool timeout while querying upstream service"))


def test_unknown_error_defaults_retryable():
    assert is_retryable_error(RuntimeError("unexpected exception during execution"))
