import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

try:
    from langfuse import Langfuse, get_client
    from langfuse.langchain import CallbackHandler
except ImportError:  # pragma: no cover - dependency may be absent in local test env
    Langfuse = None
    get_client = None
    CallbackHandler = None

logger = logging.getLogger(__name__)

_configured = False
_enabled = False
_trace_override: ContextVar[tuple[str | None, str | None]] = ContextVar(
    "langfuse_trace_override",
    default=(None, None),
)


def _env_enabled() -> bool:
    return os.getenv("LANGFUSE_ENABLED", "true").lower() not in {"0", "false", "no"}


def configure_langfuse() -> bool:
    global _configured, _enabled
    if _configured:
        return _enabled

    _configured = True
    if Langfuse is None:
        logger.info("langfuse package not installed; Langfuse tracing disabled.")
        return False
    if not _env_enabled():
        logger.info("LANGFUSE_ENABLED is false; Langfuse tracing disabled.")
        return False

    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    base_url = os.getenv("LANGFUSE_BASE_URL")
    if not public_key or not secret_key:
        logger.info("Langfuse keys not configured; Langfuse tracing disabled.")
        return False

    kwargs: dict[str, Any] = {
        "public_key": public_key,
        "secret_key": secret_key,
        "tracing_enabled": True,
    }
    if base_url:
        kwargs["base_url"] = base_url

    try:
        Langfuse(**kwargs)
        logger.info("Langfuse tracing enabled.")
        _enabled = True
    except Exception:
        logger.exception("Failed to initialize Langfuse client; tracing disabled.")
        _enabled = False
    return _enabled


def get_langfuse_client():
    if not configure_langfuse() or get_client is None:
        return None
    try:
        return get_client()
    except Exception:
        logger.exception("Failed to get Langfuse client.")
        return None


def current_trace_details() -> tuple[str | None, str | None]:
    override_trace_id, override_trace_url = _trace_override.get()
    if override_trace_id or override_trace_url:
        return override_trace_id, override_trace_url

    client = get_langfuse_client()
    if client is None:
        return None, None
    try:
        trace_id = client.get_current_trace_id()
        trace_url = client.get_trace_url(trace_id=trace_id) if trace_id else None
        return trace_id, trace_url
    except Exception:
        logger.exception("Failed to resolve current Langfuse trace details.")
        return None, None


def create_trace_details(*, seed: str | None = None) -> tuple[str | None, str | None]:
    client = get_langfuse_client()
    if client is None:
        return None, None
    try:
        trace_id = client.create_trace_id(seed=seed)
        trace_url = client.get_trace_url(trace_id=trace_id)
        return trace_id, trace_url
    except Exception:
        logger.exception("Failed to create Langfuse trace details.")
        return None, None


def build_langchain_callbacks() -> list[Any]:
    client = get_langfuse_client()
    if client is None or CallbackHandler is None:
        return []
    try:
        return [CallbackHandler()]
    except Exception:
        logger.exception("Failed to initialize Langfuse LangChain callback handler.")
        return []


@contextmanager
def start_observation(
    name: str,
    *,
    as_type: str = "span",
    input_payload: Any | None = None,
    metadata: dict[str, Any] | None = None,
    trace_id: str | None = None,
    trace_url: str | None = None,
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
    if trace_id:
        kwargs["trace_context"] = {"trace_id": trace_id}

    observation = None
    try:
        observation_cm = client.start_as_current_observation(**kwargs)
        observation = observation_cm.__enter__()
    except Exception:
        logger.exception("Langfuse observation failed for %s", name)
        yield None
        return

    override_token = None
    if trace_id:
        resolved_trace_url = trace_url
        if resolved_trace_url is None:
            try:
                resolved_trace_url = client.get_trace_url(trace_id=trace_id)
            except Exception:
                logger.exception("Failed to resolve Langfuse trace URL for %s", name)
        override_token = _trace_override.set((trace_id, resolved_trace_url))

    try:
        yield observation
    except Exception as exc:
        try:
            observation_cm.__exit__(type(exc), exc, exc.__traceback__)
        except Exception:
            logger.exception("Langfuse observation cleanup failed for %s", name)
        raise
    else:
        try:
            observation_cm.__exit__(None, None, None)
        except Exception:
            logger.exception("Langfuse observation cleanup failed for %s", name)
    finally:
        if override_token is not None:
            _trace_override.reset(override_token)
