from langgraph.graph import END, START, StateGraph

from context_loader import load_context
from graph_board_nodes import (
    board_execute_step,
    board_replan,
    board_route_after_replan,
    board_route_after_seed,
    board_seed_plan,
    board_synthesize_report,
)
from models import AgentState


def build_graph() -> "StateGraph[AgentState]":
    g = StateGraph(AgentState)

    g.add_node("load_context", load_context)
    g.add_node("board_seed_plan", board_seed_plan)
    g.add_node("board_execute_step", board_execute_step)
    g.add_node("board_replan", board_replan)
    g.add_node("board_synthesize_report", board_synthesize_report)

    g.add_edge(START, "load_context")
    g.add_edge("load_context", "board_seed_plan")

    g.add_conditional_edges(
        "board_seed_plan",
        board_route_after_seed,
        {
            "execute": "board_execute_step",
            "synthesize": "board_synthesize_report",
        },
    )

    g.add_edge("board_execute_step", "board_replan")

    g.add_conditional_edges(
        "board_replan",
        board_route_after_replan,
        {
            "execute": "board_execute_step",
            "synthesize": "board_synthesize_report",
        },
    )

    g.add_edge("board_synthesize_report", END)

    return g.compile()
