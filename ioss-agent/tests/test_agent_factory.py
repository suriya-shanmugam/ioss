import logging
from types import SimpleNamespace

import pytest
import yaml
from agent_factory import LOGS_AGENT_ROLE, AgentFactory, GeminiLLMStrategy, OpenAILLMStrategy
from config import AgentRuntimeConfig, load_agent_runtime_config


class FakeModel:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


def _runtime_config():
    return AgentRuntimeConfig.model_validate(
        {
            "supervisor": {
                "provider": "gemini",
                "model": "gemini-2.5-flash",
                "temperature": 0,
                "max_retries": 3,
                "recursion_limit": 25,
            },
            "remediation_planner": {
                "provider": "openai",
                "model": "gpt-5.4",
                "temperature": 0,
                "max_retries": 4,
                "recursion_limit": 20,
            },
            "remediation_reporter": {
                "provider": "openai",
                "model": "gpt-5.4-mini",
                "temperature": 0,
                "max_retries": 3,
                "recursion_limit": 10,
            },
            "kubernetes_agent": {
                "provider": "gemini",
                "model": "gemini-2.5-pro",
                "temperature": 0,
                "max_retries": 2,
                "recursion_limit": 30,
            },
            "logs_agent": {
                "provider": "openai",
                "model": "gpt-4o-mini",
                "temperature": 0.1,
                "max_retries": 4,
                "recursion_limit": 12,
            },
            "metrics_agent": {
                "provider": "openai",
                "model": "gpt-4.1-mini",
                "temperature": 0,
                "max_retries": 5,
                "recursion_limit": 16,
            },
        }
    )


def test_load_agent_runtime_config_parses_all_roles(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    config_path = tmp_path / "agent-runtime-config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "supervisor": {
                    "provider": "gemini",
                    "model": "gemini-2.5-flash",
                    "temperature": 0,
                    "max_retries": 3,
                    "recursion_limit": 25,
                },
                "remediation_planner": {
                    "provider": "openai",
                    "model": "gpt-5.4",
                    "temperature": 0,
                    "max_retries": 4,
                    "recursion_limit": 20,
                },
                "remediation_reporter": {
                    "provider": "openai",
                    "model": "gpt-5.4-mini",
                    "temperature": 0,
                    "max_retries": 3,
                    "recursion_limit": 10,
                },
                "kubernetes_agent": {
                    "provider": "gemini",
                    "model": "gemini-2.5-pro",
                    "temperature": 0,
                    "max_retries": 3,
                    "recursion_limit": 25,
                },
                "logs_agent": {
                    "provider": "openai",
                    "model": "gpt-4o-mini",
                    "temperature": 0,
                    "max_retries": 3,
                    "recursion_limit": 12,
                },
                "metrics_agent": {
                    "provider": "openai",
                    "model": "gpt-4.1-mini",
                    "temperature": 0,
                    "max_retries": 3,
                    "recursion_limit": 12,
                },
            }
        )
    )

    runtime_config = load_agent_runtime_config(str(config_path))

    assert runtime_config.supervisor.provider == "gemini"
    assert runtime_config.remediation_planner.model == "gpt-5.4"
    assert runtime_config.remediation_reporter.model == "gpt-5.4-mini"
    assert runtime_config.logs_agent.model == "gpt-4o-mini"
    assert runtime_config.metrics_agent.recursion_limit == 12
    assert "Loading agent runtime config from path=" in caplog.text
    assert "Loaded agent runtime config roles=" in caplog.text


def test_load_agent_runtime_config_requires_all_roles(tmp_path):
    config_path = tmp_path / "agent-runtime-config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "supervisor": {
                    "provider": "gemini",
                    "model": "gemini-2.5-flash",
                    "temperature": 0,
                    "max_retries": 3,
                    "recursion_limit": 25,
                }
            }
        )
    )

    with pytest.raises(EnvironmentError, match="remediation_planner"):
        load_agent_runtime_config(str(config_path))


def test_agent_factory_builds_gemini_model_for_supervisor(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-gemini-key")
    monkeypatch.setattr(GeminiLLMStrategy, "_client_class", lambda self: FakeModel)

    factory = AgentFactory(runtime_config_loader=_runtime_config)

    llm = factory.create_supervisor_llm()

    assert isinstance(llm, FakeModel)
    assert llm.kwargs["model"] == "gemini-2.5-flash"
    assert llm.kwargs["google_api_key"] == "test-gemini-key"
    assert (
        "Resolved role config role=supervisor provider=gemini model=gemini-2.5-flash" in caplog.text
    )
    assert "Resolved LLM strategy provider=gemini strategy_class=GeminiLLMStrategy" in caplog.text


def test_agent_factory_builds_openai_model_for_logs_role(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setattr(OpenAILLMStrategy, "_client_class", lambda self: FakeModel)

    factory = AgentFactory(runtime_config_loader=_runtime_config)

    llm = factory.create_role_llm(LOGS_AGENT_ROLE)

    assert isinstance(llm, FakeModel)
    assert llm.kwargs["model"] == "gpt-4o-mini"
    assert llm.kwargs["api_key"] == "test-openai-key"
    assert llm.kwargs["temperature"] == 0.1


def test_agent_factory_missing_openai_credentials_fails(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    factory = AgentFactory(runtime_config_loader=_runtime_config)

    with pytest.raises(EnvironmentError, match="role=logs_agent"):
        factory.create_role_llm(LOGS_AGENT_ROLE)


def test_create_log_agent_uses_logs_role_and_filters_tools(monkeypatch):
    captured = {}

    class Tool:
        def __init__(self, name):
            self.name = name

    def _fake_create_react_agent(*, model, tools, prompt):
        captured["model"] = model
        captured["tools"] = tools
        captured["prompt"] = prompt
        return {"ok": True}

    factory = AgentFactory(runtime_config_loader=_runtime_config)
    monkeypatch.setattr(factory, "create_role_llm", lambda role: f"model:{role}")
    monkeypatch.setattr("agent_factory.create_react_agent", _fake_create_react_agent)
    monkeypatch.setattr("agent_factory.get_log_agent_prompt", lambda context: "prompt")
    monkeypatch.setattr(
        "agent_factory.build_tools_for_agent",
        lambda *, agent_name, tools, context: [
            tool for tool in tools if tool.name == "query_loki_logs"
        ],
    )

    agent = factory.create_log_agent(
        [Tool("query_loki_logs"), Tool("query_prometheus"), Tool("pods_list")]
    )

    assert agent == {"ok": True}
    assert captured["model"] == "model:logs_agent"
    assert [tool.name for tool in captured["tools"]] == ["query_loki_logs"]
    assert captured["prompt"] == "prompt"


def test_create_metrics_agent_uses_guarded_metrics_tools(monkeypatch):
    captured = {}

    class Tool:
        def __init__(self, name):
            self.name = name

    def _fake_create_react_agent(*, model, tools, prompt):
        captured["model"] = model
        captured["tools"] = tools
        captured["prompt"] = prompt
        return {"ok": True}

    factory = AgentFactory(runtime_config_loader=_runtime_config)
    monkeypatch.setattr(factory, "create_role_llm", lambda role: f"model:{role}")
    monkeypatch.setattr("agent_factory.create_react_agent", _fake_create_react_agent)
    monkeypatch.setattr("agent_factory.get_metrics_agent_prompt", lambda context: "prompt")
    monkeypatch.setattr(
        "agent_factory.build_tools_for_agent",
        lambda *, agent_name, tools, context: [
            tool for tool in tools if tool.name == "query_prometheus"
        ],
    )

    agent = factory.create_metrics_agent(
        [Tool("query_loki_logs"), Tool("query_prometheus"), Tool("pods_list")]
    )

    assert agent == {"ok": True}
    assert captured["model"] == "model:metrics_agent"
    assert [tool.name for tool in captured["tools"]] == ["query_prometheus"]
    assert captured["prompt"] == "prompt"


def test_create_kubernetes_agent_uses_guarded_analysis_tools(monkeypatch):
    captured = {}

    class Tool:
        def __init__(self, name):
            self.name = name

    def _fake_create_react_agent(*, model, tools, prompt):
        captured["model"] = model
        captured["tools"] = tools
        captured["prompt"] = prompt
        return {"ok": True}

    factory = AgentFactory(runtime_config_loader=_runtime_config)
    monkeypatch.setattr(factory, "create_role_llm", lambda role: f"model:{role}")
    monkeypatch.setattr("agent_factory.create_react_agent", _fake_create_react_agent)
    monkeypatch.setattr("agent_factory.get_kubernetes_agent_prompt", lambda context: "prompt")
    monkeypatch.setattr(
        "agent_factory.build_tools_for_agent",
        lambda *, agent_name, tools, context: [tool for tool in tools if tool.name == "pods_list"],
    )

    agent = factory.create_kubernetes_agent(
        [Tool("query_prometheus"), Tool("pods_list"), Tool("resources_delete")],
        context=SimpleNamespace(remediate=False),
    )

    assert agent == {"ok": True}
    assert captured["model"] == "model:kubernetes_agent"
    assert [tool.name for tool in captured["tools"]] == ["pods_list"]
    assert captured["prompt"] == "prompt"


def test_create_kubernetes_agent_uses_guarded_remediation_tools(monkeypatch):
    captured = {}

    class Tool:
        def __init__(self, name):
            self.name = name

    def _fake_create_react_agent(*, model, tools, prompt):
        captured["model"] = model
        captured["tools"] = tools
        captured["prompt"] = prompt
        return {"ok": True}

    factory = AgentFactory(runtime_config_loader=_runtime_config)
    monkeypatch.setattr(factory, "create_role_llm", lambda role: f"model:{role}")
    monkeypatch.setattr("agent_factory.create_react_agent", _fake_create_react_agent)
    monkeypatch.setattr("agent_factory.get_kubernetes_agent_prompt", lambda context: "prompt")
    monkeypatch.setattr(
        "agent_factory.build_tools_for_agent",
        lambda *, agent_name, tools, context: [
            tool for tool in tools if tool.name == "resources_delete"
        ],
    )

    agent = factory.create_kubernetes_agent(
        [Tool("pods_list"), Tool("resources_delete")],
        context=SimpleNamespace(remediate=True),
    )

    assert agent == {"ok": True}
    assert captured["model"] == "model:kubernetes_agent"
    assert [tool.name for tool in captured["tools"]] == ["resources_delete"]
    assert captured["prompt"] == "prompt"


def test_agent_factory_exposes_role_config():
    factory = AgentFactory(runtime_config_loader=_runtime_config)

    role_config = factory.get_role_config(LOGS_AGENT_ROLE)

    assert role_config.model == "gpt-4o-mini"
    assert role_config.recursion_limit == 12
