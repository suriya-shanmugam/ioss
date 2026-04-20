"""
Graph construction for the IOSS multi-agent system.
Supports flexible alert context that agents interpret.
Includes logging for graph building and execution.
"""

from operator import add
from typing import Annotated, List, Optional, TypedDict

from agents import (
    create_kubernetes_agent,
    create_log_agent,
    create_metrics_agent,
)
from config import load_agent_runtime_config
from langchain_core.messages import BaseMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from logger import graph_logger
from nodes import create_agent_node, create_context_aware_agent_node, supervisor_node

from models import AnalysisContext, WorkerMemory


def merge_tool_results(existing: dict, new: dict) -> dict:
    """Merge tool results from different agents."""
    if not existing:
        existing = {"log": [], "metric": [], "kubernetes": []}
    for _k in ("log", "metric", "kubernetes"):
        existing.setdefault(_k, [])
    if new:
        for key in ["log", "metric", "kubernetes"]:
            if key in new:
                existing[key].extend(new[key])
    return existing


def merge_worker_reports(existing: dict, new: dict) -> dict:
    """Merge structured worker reports keyed by worker domain."""
    if not existing:
        existing = {}
    if new:
        existing.update(new)
    return existing


MAX_WORKER_MEMORY_EVIDENCE = 12
MAX_WORKER_MEMORY_TOOLS = 12


def merge_worker_memory(existing: dict, new: dict) -> dict:
    """Merge compact per-worker memory across repeated worker visits."""
    merged = dict(existing or {})

    for key in ("log", "metric", "kubernetes"):
        if key not in (new or {}):
            continue

        incoming_payload = new[key]
        if not incoming_payload:
            continue

        current = WorkerMemory.model_validate(merged.get(key) or {})
        incoming = (
            incoming_payload
            if isinstance(incoming_payload, WorkerMemory)
            else WorkerMemory.model_validate(incoming_payload)
        )

        evidence = current.evidence + incoming.evidence
        deduped_evidence = []
        seen_evidence: set[tuple[str, str]] = set()
        for item in evidence:
            signature = (item.source, item.detail)
            if signature in seen_evidence:
                continue
            seen_evidence.add(signature)
            deduped_evidence.append(item)

        tools_used = current.tools_used + incoming.tools_used
        deduped_tools = []
        seen_tools: set[tuple[str, str]] = set()
        for item in tools_used:
            signature = (item.tool_name, repr(sorted(item.args.items())))
            if signature in seen_tools:
                continue
            seen_tools.add(signature)
            deduped_tools.append(item)

        merged[key] = WorkerMemory(
            summary=incoming.summary or current.summary,
            confidence=incoming.confidence or current.confidence,
            evidence=deduped_evidence[-MAX_WORKER_MEMORY_EVIDENCE:],
            tools_used=deduped_tools[-MAX_WORKER_MEMORY_TOOLS:],
        ).model_dump(mode="json")

    return merged


class AgentState(TypedDict):
    """State for the multi-agent workflow."""

    messages: Annotated[List[BaseMessage], add_messages]
    next: str
    context: Optional[AnalysisContext]
    specialist_invocation_count: Annotated[int, add]
    tool_results: Annotated[dict, merge_tool_results]  # Stores raw tool outputs
    worker_reports: Annotated[dict, merge_worker_reports]
    worker_memory: Annotated[dict, merge_worker_memory]


def build_graph(mcp_tools: List[BaseTool]) -> StateGraph:
    """
    Build dynamic workflow graph.
    Agents receive context and decide how to query.
    """
    graph_logger.info("=" * 50)
    graph_logger.info("BUILDING DYNAMIC WORKFLOW GRAPH")
    graph_logger.info("=" * 50)
    runtime_config = load_agent_runtime_config()
    graph_logger.info(
        "Runtime strategies loaded supervisor=%s/%s kubernetes_agent=%s/%s logs_agent=%s/%s metrics_agent=%s/%s",
        runtime_config.supervisor.provider,
        runtime_config.supervisor.model,
        runtime_config.kubernetes_agent.provider,
        runtime_config.kubernetes_agent.model,
        runtime_config.logs_agent.provider,
        runtime_config.logs_agent.model,
        runtime_config.metrics_agent.provider,
        runtime_config.metrics_agent.model,
    )

    graph_logger.info(f"Available tools: {[t.name for t in mcp_tools]}")

    from agents import KUBERNETES_TOOL_NAMES

    log_tools = [t for t in mcp_tools if t.name == "query_loki_logs"]
    metrics_tools = [t for t in mcp_tools if t.name == "query_prometheus"]
    k8s_tools = [t for t in mcp_tools if t.name in KUBERNETES_TOOL_NAMES]
    graph_logger.info(f"Log tools found: {len(log_tools)}")
    graph_logger.info(f"Metrics tools found: {len(metrics_tools)}")
    graph_logger.info(f"Kubernetes tools found: {len(k8s_tools)}")
    graph_logger.info("Creating context-aware agent nodes...")
    log_agent_node = create_context_aware_agent_node(create_log_agent, "LogAgent", mcp_tools)
    graph_logger.info("  ✓ LogAgent node created")
    metrics_agent_node = create_context_aware_agent_node(
        create_metrics_agent, "MetricsAgent", mcp_tools
    )
    graph_logger.info("  ✓ MetricsAgent node created")
    kubernetes_agent_node = create_context_aware_agent_node(
        create_kubernetes_agent, "KubernetesAgent", mcp_tools
    )
    graph_logger.info("  ✓ KubernetesAgent node created")

    graph_logger.info("Building StateGraph...")
    workflow = StateGraph(AgentState)

    # Add nodes
    workflow.add_node("Supervisor", supervisor_node)
    graph_logger.info("  ✓ Added Supervisor node")

    workflow.add_node("LogAgent", log_agent_node)
    graph_logger.info("  ✓ Added LogAgent node")

    workflow.add_node("MetricsAgent", metrics_agent_node)
    graph_logger.info("  ✓ Added MetricsAgent node")
    workflow.add_node("KubernetesAgent", kubernetes_agent_node)
    graph_logger.info("  ✓ Added KubernetesAgent node")
    workflow.add_edge(START, "Supervisor")
    graph_logger.info("  ✓ Edge: START → Supervisor")
    workflow.add_conditional_edges(
        "Supervisor",
        lambda state: state["next"],
        {
            "LogAgent": "LogAgent",
            "MetricsAgent": "MetricsAgent",
            "KubernetesAgent": "KubernetesAgent",
            "FINISH": END,
        },
    )
    graph_logger.info(
        "  ✓ Conditional edges from Supervisor → {LogAgent, MetricsAgent, KubernetesAgent, FINISH}"
    )
    workflow.add_edge("LogAgent", "Supervisor")
    graph_logger.info("  ✓ Edge: LogAgent → Supervisor")
    workflow.add_edge("MetricsAgent", "Supervisor")
    graph_logger.info("  ✓ Edge: MetricsAgent → Supervisor")
    workflow.add_edge("KubernetesAgent", "Supervisor")
    graph_logger.info("  ✓ Edge: KubernetesAgent → Supervisor")

    graph_logger.info("Compiling graph...")
    compiled = workflow.compile()

    graph_logger.info("Graph build complete!")
    graph_logger.info("-" * 50)

    return compiled


def build_static_graph(
    mcp_tools: List[BaseTool], context: Optional[AnalysisContext] = None
) -> StateGraph:
    """
    Build graph with pre-configured context.
    Better performance when context is known upfront.
    """
    graph_logger.info("=" * 50)
    graph_logger.info("BUILDING STATIC WORKFLOW GRAPH")
    graph_logger.info("=" * 50)
    runtime_config = load_agent_runtime_config()
    graph_logger.info(
        "Runtime strategies loaded supervisor=%s/%s kubernetes_agent=%s/%s logs_agent=%s/%s metrics_agent=%s/%s",
        runtime_config.supervisor.provider,
        runtime_config.supervisor.model,
        runtime_config.kubernetes_agent.provider,
        runtime_config.kubernetes_agent.model,
        runtime_config.logs_agent.provider,
        runtime_config.logs_agent.model,
        runtime_config.metrics_agent.provider,
        runtime_config.metrics_agent.model,
    )

    graph_logger.info(f"Available tools: {[t.name for t in mcp_tools]}")

    if context:
        graph_logger.info("Context provided:")
        graph_logger.info(f"  Labels: {context.extracted_labels}")
        graph_logger.info(f"  Suggested LogQL: {context.suggested_logql}")
        if context.suggested_promql:
            graph_logger.info(f"  Suggested PromQL: {context.suggested_promql}")
    else:
        graph_logger.info("No context - agents will use defaults")

    graph_logger.info("Creating agents with baked-in context...")

    log_agent = create_log_agent(mcp_tools, context)
    graph_logger.info("  ✓ LogAgent created")
    metrics_agent = create_metrics_agent(mcp_tools, context)
    graph_logger.info("  ✓ MetricsAgent created")
    kubernetes_agent = create_kubernetes_agent(mcp_tools, context)
    graph_logger.info("  ✓ KubernetesAgent created")
    log_agent_node = create_agent_node(log_agent, "LogAgent")
    metrics_agent_node = create_agent_node(metrics_agent, "MetricsAgent")
    kubernetes_agent_node = create_agent_node(kubernetes_agent, "KubernetesAgent")
    graph_logger.info("Building StateGraph...")
    workflow = StateGraph(AgentState)
    workflow.add_node("Supervisor", supervisor_node)
    workflow.add_node("LogAgent", log_agent_node)
    workflow.add_node("MetricsAgent", metrics_agent_node)
    workflow.add_node("KubernetesAgent", kubernetes_agent_node)
    workflow.add_edge(START, "Supervisor")
    workflow.add_conditional_edges(
        "Supervisor",
        lambda state: state["next"],
        {
            "LogAgent": "LogAgent",
            "MetricsAgent": "MetricsAgent",
            "KubernetesAgent": "KubernetesAgent",
            "FINISH": END,
        },
    )
    workflow.add_edge("LogAgent", "Supervisor")
    workflow.add_edge("MetricsAgent", "Supervisor")
    workflow.add_edge("KubernetesAgent", "Supervisor")

    graph_logger.info("Compiling graph...")
    compiled = workflow.compile()

    graph_logger.info("Static graph build complete!")
    graph_logger.info("-" * 50)

    return compiled


def get_graph_visualization(graph=None) -> str:
    """ASCII visualization of the workflow."""
    return """
    ┌───────────────────────────────────────────────┐
    │       IOSS Agent - Flexible Alert Handler     │
    └───────────────────────────────────────────────┘

                   Any Alert Format
                         │
                         ▼
               ┌─────────────────────┐
               │   Alert Handler     │
               │  - Extract labels   │
               │  - Suggest queries  │
               │  - Create context   │
               └──────────┬──────────┘
                          │
                          ▼
                       START
                          │
                          ▼
                   ┌──────────────┐
             ┌────►│  Supervisor  │◄───────────┐
             │     └──────┬───────┘            │
             │            │                    │
             │    ┌───────┼───────┬──────┐    │
             │    ▼       ▼       ▼      ▼    │
             │ ┌─────┐ ┌─────┐ ┌────┐ ┌──────┐│
             │ │ Log │ │Metr │ │K8s │ │FINISH││
             │ │Agent│ │Agent│ │Agnt│ └──────┘│
             │ └──┬──┘ └──┬──┘ └──┬─┘   │    │
             │    │       │       │      ▼    │
             │    │       │       │     END  │
             └────┴───────┴───────┴──────────┘

    Agents receive context and decide their own queries.
    No strict validation - flexible input accepted.
    """
