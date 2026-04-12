import logging
from contextlib import contextmanager
from typing import Any

try:
    from langfuse import get_client
except ImportError:  # pragma: no cover - dependency may be absent in local test env
    get_client = None

logger = logging.getLogger(__name__)


def get_langfuse_client():
    if get_client is None:
        return None
    try:
        return get_client()
    except Exception:
        logger.exception("Failed to get Langfuse client in remediation workflow.")
        return None


def build_langchain_callbacks() -> list[Any]:
    try:
        from langfuse.langchain import CallbackHandler
    except ImportError:  # pragma: no cover - dependency may be absent in local test env
        return []

    if get_langfuse_client() is None:
        return []

    try:
        return [CallbackHandler()]
    except Exception:
        logger.exception("Failed to create remediation Langfuse callback handler.")
        return []


@contextmanager
def start_observation(
    name: str,
    *,
    as_type: str = "span",
    input_payload: Any | None = None,
    metadata: dict[str, Any] | None = None,
):
    client = get_langfuse_client()
    if client is None:
        yield None
        return

    kwargs: dict[str, Any] = {"name": name, "as_type": as_type}
    if input_payload is not None:
        kwargs["input"] = input_payload
    if metadata:
        kwargs["metadata"] = metadata

    try:
        with client.start_as_current_observation(**kwargs) as observation:
            yield observation
    except Exception:
        logger.exception("Langfuse remediation observation failed for %s", name)
        yield None
