from langgraph.graph import END, START, StateGraph

from context_loader import load_context
from graph_investigation.nodes import (
    execute_invocation,
    route_after_planner,
    run_planner,
    synthesize_report,
)
from models import AgentState


def build_graph() -> "StateGraph[AgentState]":
    g = StateGraph(AgentState)

    g.add_node("load_context", load_context)
    g.add_node("run_planner", run_planner)
    g.add_node("execute_invocation", execute_invocation)
    g.add_node("synthesize_report", synthesize_report)

    g.add_edge(START, "load_context")
    g.add_edge("load_context", "run_planner")

    g.add_conditional_edges(
        "run_planner",
        route_after_planner,
        {
            "execute": "execute_invocation",
            "synthesize": "synthesize_report",
        },
    )

    g.add_edge("execute_invocation", "run_planner")
    g.add_edge("synthesize_report", END)

    return g.compile()
