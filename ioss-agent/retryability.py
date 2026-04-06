from pydantic import ValidationError


class NonRetryableWorkflowError(Exception):
    """Permanent workflow or contract error that should not consume retries."""


class RetryableAgentDependencyError(Exception):
    """Transient dependency failure that is safe to retry."""


_RETRYABLE_MESSAGE_MARKERS = (
    "timeout",
    "timed out",
    "temporarily unavailable",
    "temporary failure",
    "connection reset",
    "connection refused",
    "rate limit",
    "too many requests",
    "service unavailable",
    "try again",
)

_NON_RETRYABLE_MESSAGE_MARKERS = (
    "requires analysis.remediation_plan.execution_payload",
    "unsupported work status",
    "unsupported step input status",
    "input_payload.status must match status",
)


def is_retryable_error(exc: BaseException) -> bool:
    if isinstance(exc, NonRetryableWorkflowError | ValidationError):
        return False

    if isinstance(exc, RetryableAgentDependencyError | TimeoutError | ConnectionError):
        return True

    message = str(exc).lower()

    if any(marker in message for marker in _NON_RETRYABLE_MESSAGE_MARKERS):
        return False

    if any(marker in message for marker in _RETRYABLE_MESSAGE_MARKERS):
        return True

    # Preserve previous behavior for unknown failures until more call sites
    # raise explicit retryability-aware exceptions.
    return True
