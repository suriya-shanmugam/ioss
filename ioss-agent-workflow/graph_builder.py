from langgraph.graph import END, START, StateGraph

from context_loader import load_context
from graph_nodes import analyze_and_replan, execute_next_task, plan_tasks, synthesize_report
from models import AgentState


def should_continue(state: AgentState) -> str:
    idx = state["current_task_index"]
    return "done" if idx >= len(state["tasks"]) else "continue"


def build_graph() -> "StateGraph[AgentState]":
    g = StateGraph(AgentState)

    g.add_node("load_context", load_context)
    g.add_node("plan_tasks", plan_tasks)
    g.add_node("execute_task", execute_next_task)
    g.add_node("analyze_task", analyze_and_replan)
    g.add_node("synthesize", synthesize_report)

    g.add_edge(START, "load_context")
    g.add_edge("load_context", "plan_tasks")
    g.add_edge("plan_tasks", "execute_task")
    g.add_edge("execute_task", "analyze_task")

    g.add_conditional_edges(
        "analyze_task",
        should_continue,
        {
            "continue": "execute_task",
            "done": "synthesize",
        },
    )
    g.add_edge("synthesize", END)

    return g.compile()

