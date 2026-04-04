"""LangGraph builder for IncidentBoard-based resolution."""

from langgraph.graph import END, START, StateGraph

from context_loader import load_board_context
from graph_board_nodes import (
    board_execute_step,
    board_replan,
    board_route_after_replan,
    board_route_after_seed,
    board_seed_plan,
    board_synthesize_report,
)
from models import BoardAgentState


def build_board_graph() -> "StateGraph[BoardAgentState]":
    g = StateGraph(BoardAgentState)

    g.add_node("load_board_context", load_board_context)
    g.add_node("board_seed_plan", board_seed_plan)
    g.add_node("board_execute_step", board_execute_step)
    g.add_node("board_replan", board_replan)
    g.add_node("board_synthesize_report", board_synthesize_report)

    g.add_edge(START, "load_board_context")
    g.add_edge("load_board_context", "board_seed_plan")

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
