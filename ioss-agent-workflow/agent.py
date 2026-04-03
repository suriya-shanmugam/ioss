"""
Optional facade for older imports: `from agent import build_graph, AgentState, Task`.

The implementation lives in `graph_builder`, `models`, `graph_nodes`, etc.
Prefer: `from graph_builder import build_graph` and `from models import AgentState, Task`.
"""

from graph_builder import build_graph
from models import AgentState, Task

__all__ = ["build_graph", "AgentState", "Task"]
