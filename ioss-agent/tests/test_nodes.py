import asyncio
from types import SimpleNamespace

import nodes
from langchain_core.messages import HumanMessage


class _FakeStructuredLLM:
    async def ainvoke(self, messages):
        raise RuntimeError("boom")


class _FakeSupervisorLLM:
    def with_structured_output(self, model_cls):
        return _FakeStructuredLLM()


class _FakeAgent:
    def __init__(self):
        self.calls = []

    async def ainvoke(self, payload, config=None):
        self.calls.append((payload, config))
        return {"messages": []}


def test_supervisor_node_finishes_on_structured_routing_failure(monkeypatch):
    monkeypatch.setattr(nodes, "get_supervisor_llm", lambda: _FakeSupervisorLLM())
    monkeypatch.setattr(nodes, "get_supervisor_prompt", lambda context: "prompt")

    result = asyncio.run(nodes.supervisor_node({"messages": [HumanMessage(content="investigate")]}))

    assert result["next"] == "FINISH"
    assert "routing failed" in result["messages"][0].content.lower()
    assert (
        result["messages"][0]
        .additional_kwargs["reasoning"]
        .startswith("Supervisor structured routing failed")
    )


def test_create_agent_node_passes_role_recursion_limit(monkeypatch):
    agent = _FakeAgent()
    monkeypatch.setattr(
        nodes,
        "get_role_config",
        lambda role: SimpleNamespace(recursion_limit=17),
    )

    agent_node = nodes.create_agent_node(agent, "LogAgent")

    asyncio.run(agent_node({"messages": [HumanMessage(content="check logs")]}))

    assert agent.calls == [
        (
            {"messages": [HumanMessage(content="check logs")]},
            {"recursion_limit": 17},
        )
    ]


def test_context_aware_agent_node_passes_role_recursion_limit(monkeypatch):
    created_agent = _FakeAgent()
    monkeypatch.setattr(
        nodes,
        "get_role_config",
        lambda role: SimpleNamespace(recursion_limit=9),
    )

    def _agent_factory(tools, context):
        return created_agent

    agent_node = nodes.create_context_aware_agent_node(_agent_factory, "MetricsAgent", [])

    asyncio.run(agent_node({"messages": [HumanMessage(content="check metrics")]}))

    assert created_agent.calls == [
        ({"messages": [HumanMessage(content="check metrics")]}, {"recursion_limit": 9})
    ]
