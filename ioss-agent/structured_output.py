import json
import logging
from typing import Any

from agent_factory import AgentFactory
from pydantic import ValidationError

try:
    from openai import BadRequestError
except ImportError:  # pragma: no cover - openai may be absent in some local envs
    BadRequestError = None


_agent_factory = AgentFactory()


def _truncate(value: Any, limit: int = 4000) -> str:
    text = str(value)
    if len(text) <= limit:
        return text
    return text[:limit] + "...<truncated>"


def _validation_error_input(exc: Exception) -> str | None:
    if not isinstance(exc, ValidationError):
        return None
    try:
        errors = exc.errors(include_url=False)
    except Exception:
        return None
    if not errors:
        return None
    value = errors[0].get("input")
    return None if value is None else str(value)


def unwrap_structured_response(
    result: Any,
    *,
    provider: str,
    schema_name: str,
    logger: logging.Logger,
) -> Any:
    if provider != "openai" or not isinstance(result, dict):
        return result

    if not {"raw", "parsed", "parsing_error"}.issubset(result.keys()):
        return result

    parsing_error = result.get("parsing_error")
    raw = result.get("raw")
    parsed = result.get("parsed")

    if parsing_error is not None:
        logger.error(
            "OpenAI structured output parsing failed schema=%s raw_content=%s raw_additional_kwargs=%s parsing_error=%r",
            schema_name,
            _truncate(getattr(raw, "content", None)),
            _truncate(getattr(raw, "additional_kwargs", None)),
            parsing_error,
        )
        validation_input = _validation_error_input(parsing_error)
        if validation_input is not None:
            logger.error(
                "OpenAI structured output validation input schema=%s full_input=%s",
                schema_name,
                validation_input,
            )
        logger.error(
            "OpenAI structured output raw message schema=%s full_content=%s full_additional_kwargs=%r full_response_metadata=%r",
            schema_name,
            getattr(raw, "content", None),
            getattr(raw, "additional_kwargs", None),
            getattr(raw, "response_metadata", None),
        )
        raise parsing_error

    if parsed is None:
        logger.error(
            "OpenAI structured output returned no parsed payload schema=%s raw_content=%s raw_additional_kwargs=%s",
            schema_name,
            _truncate(getattr(raw, "content", None)),
            _truncate(getattr(raw, "additional_kwargs", None)),
        )
        raise ValueError(f"Structured output returned no parsed payload for schema={schema_name}")

    return parsed


def log_openai_structured_error(
    logger: logging.Logger,
    exc: Exception,
    *,
    schema_name: str,
    schema: type | None = None,
) -> None:
    if BadRequestError is not None and isinstance(exc, BadRequestError):
        logger.error(
            "OpenAI structured output request rejected schema=%s status=%s param=%s code=%s body=%s",
            schema_name,
            exc.status_code,
            exc.param,
            exc.code,
            _truncate(getattr(exc, "body", None)),
        )
        if schema is not None:
            try:
                logger.error(
                    "OpenAI structured output schema=%s json_schema=%s",
                    schema_name,
                    _truncate(json.dumps(schema.model_json_schema(), sort_keys=True)),
                )
            except Exception:
                logger.exception(
                    "Failed to render JSON schema for structured output model=%s", schema_name
                )


async def invoke_structured(
    role: str,
    schema: type,
    payload: Any,
    *,
    logger: logging.Logger,
    config: dict[str, Any] | None = None,
):
    """Invoke a role-configured LLM with structured output and provider-aware handling."""
    role_config = _agent_factory.get_role_config(role)
    llm = _agent_factory.create_role_llm(role)
    schema_name = getattr(schema, "__name__", str(schema))
    method = "default"
    include_raw = False

    if role_config.provider == "openai":
        method = "function_calling"
        include_raw = True
        structured_llm = llm.with_structured_output(
            schema,
            method=method,
            include_raw=include_raw,
        )
    else:
        structured_llm = llm.with_structured_output(schema)

    try:
        if config is None:
            result = await structured_llm.ainvoke(payload)
        else:
            result = await structured_llm.ainvoke(payload, config=config)
        return unwrap_structured_response(
            result,
            provider=role_config.provider,
            schema_name=schema_name,
            logger=logger,
        )
    except Exception as exc:
        logger.error(
            "Structured invoke failed role=%s provider=%s schema=%s method=%s include_raw=%s exc_type=%s exc_repr=%r",
            role,
            role_config.provider,
            schema_name,
            method,
            include_raw,
            type(exc).__name__,
            exc,
        )
        if isinstance(exc, ValidationError):
            try:
                errors = exc.errors(include_url=False)
            except Exception:
                errors = []
            if errors:
                validation_input = errors[0].get("input")
                if validation_input is not None:
                    logger.error(
                        "Structured invoke validation input role=%s provider=%s schema=%s full_input=%s",
                        role,
                        role_config.provider,
                        schema_name,
                        validation_input,
                    )
        if role_config.provider == "openai":
            log_openai_structured_error(
                logger,
                exc,
                schema_name=schema_name,
                schema=schema,
            )
        raise
