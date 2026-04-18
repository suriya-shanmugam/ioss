import asyncio
import logging
from types import SimpleNamespace

import pytest
from pydantic import BaseModel
from structured_output import invoke_structured, unwrap_structured_response


class _Schema(BaseModel):
    value: int


class _FakeStructuredRunnable:
    def __init__(self, result):
        self._result = result
        self.calls = []

    async def ainvoke(self, payload, config=None):
        self.calls.append((payload, config))
        return self._result


class _FakeStructuredModel:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def with_structured_output(self, schema, **kwargs):
        self.calls.append((schema, kwargs))
        return _FakeStructuredRunnable(self.result)


def test_unwrap_structured_response_logs_full_validation_input(caplog):
    caplog.set_level(logging.ERROR)

    result = {
        "raw": SimpleNamespace(
            content='{"value":1}\ntrailing',
            additional_kwargs={"debug": True},
            response_metadata={"finish_reason": "stop"},
        ),
        "parsed": None,
        "parsing_error": None,
    }

    try:
        _Schema.model_validate_json('{"value":1}\ntrailing')
    except Exception as exc:  # pragma: no cover - exercised immediately below
        result["parsing_error"] = exc

    try:
        unwrap_structured_response(
            result,
            provider="openai",
            schema_name="Schema",
            logger=logging.getLogger("test"),
        )
    except Exception:
        pass

    assert (
        'OpenAI structured output validation input schema=Schema full_input={"value":1}\ntrailing'
        in caplog.text
    )
    assert (
        'OpenAI structured output raw message schema=Schema full_content={"value":1}\ntrailing'
        in caplog.text
    )


def test_invoke_structured_uses_openai_function_calling_and_unwraps_include_raw(monkeypatch):
    fake_model = _FakeStructuredModel(
        {
            "raw": SimpleNamespace(content="{}", additional_kwargs={}),
            "parsed": {"ok": True},
            "parsing_error": None,
        }
    )
    monkeypatch.setattr(
        "structured_output._agent_factory.get_role_config",
        lambda role: SimpleNamespace(provider="openai"),
    )
    monkeypatch.setattr(
        "structured_output._agent_factory.create_role_llm",
        lambda role: fake_model,
    )

    result = asyncio.run(
        invoke_structured(
            "supervisor",
            _Schema,
            [{"role": "user", "content": "hi"}],
            logger=logging.getLogger("test"),
        )
    )

    assert result == {"ok": True}
    assert fake_model.calls == [(_Schema, {"method": "function_calling", "include_raw": True})]


def test_invoke_structured_uses_default_path_for_gemini(monkeypatch):
    fake_model = _FakeStructuredModel({"ok": True})
    monkeypatch.setattr(
        "structured_output._agent_factory.get_role_config",
        lambda role: SimpleNamespace(provider="gemini"),
    )
    monkeypatch.setattr(
        "structured_output._agent_factory.create_role_llm",
        lambda role: fake_model,
    )

    result = asyncio.run(
        invoke_structured(
            "supervisor",
            _Schema,
            "prompt",
            logger=logging.getLogger("test"),
            config={"run_name": "test"},
        )
    )

    assert result == {"ok": True}
    assert fake_model.calls == [(_Schema, {})]


def test_invoke_structured_logs_generic_failure_details(monkeypatch, caplog):
    caplog.set_level(logging.ERROR)

    class _Boom:
        def with_structured_output(self, schema, **kwargs):
            class _Runnable:
                async def ainvoke(self, payload, config=None):
                    raise RuntimeError("explode")

            return _Runnable()

    monkeypatch.setattr(
        "structured_output._agent_factory.get_role_config",
        lambda role: SimpleNamespace(provider="gemini"),
    )
    monkeypatch.setattr(
        "structured_output._agent_factory.create_role_llm",
        lambda role: _Boom(),
    )

    with pytest.raises(RuntimeError, match="explode"):
        asyncio.run(
            invoke_structured(
                "supervisor",
                _Schema,
                "prompt",
                logger=logging.getLogger("test"),
            )
        )

    assert "Structured invoke failed role=supervisor provider=gemini schema=_Schema" in caplog.text
    assert "exc_type=RuntimeError" in caplog.text


def test_invoke_structured_logs_full_validation_input(monkeypatch, caplog):
    caplog.set_level(logging.ERROR)

    class _Boom:
        def with_structured_output(self, schema, **kwargs):
            class _Runnable:
                async def ainvoke(self, payload, config=None):
                    _Schema.model_validate_json('{"value":1}\ntrailing')

            return _Runnable()

    monkeypatch.setattr(
        "structured_output._agent_factory.get_role_config",
        lambda role: SimpleNamespace(provider="openai"),
    )
    monkeypatch.setattr(
        "structured_output._agent_factory.create_role_llm",
        lambda role: _Boom(),
    )

    with pytest.raises(Exception):
        asyncio.run(
            invoke_structured(
                "supervisor",
                _Schema,
                "prompt",
                logger=logging.getLogger("test"),
            )
        )

    assert (
        'Structured invoke validation input role=supervisor provider=openai schema=_Schema full_input={"value":1}\ntrailing'
        in caplog.text
    )
