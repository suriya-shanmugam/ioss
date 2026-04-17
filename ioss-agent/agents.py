"""
Agent entrypoints backed by the runtime agent factory.
"""

from typing import List, Optional

from agent_factory import AgentFactory
from agent_prompts import KUBERNETES_TOOL_NAMES
from langchain_core.tools import BaseTool

from models import AnalysisContext

_agent_factory = AgentFactory()


def get_supervisor_llm():
    """Get the LLM instance for the supervisor role."""
    return _agent_factory.create_supervisor_llm()


def get_role_config(role: str):
    """Get validated runtime config for a specific role."""
    return _agent_factory.get_role_config(role)


def create_log_agent(tools: List[BaseTool], context: Optional[AnalysisContext] = None):
    """Create the Log Analysis Agent using runtime-configured role strategy."""
    return _agent_factory.create_log_agent(tools, context)


def create_metrics_agent(tools: List[BaseTool], context: Optional[AnalysisContext] = None):
    """Create the Metrics Analysis Agent using runtime-configured role strategy."""
    return _agent_factory.create_metrics_agent(tools, context)


def create_kubernetes_agent(tools: List[BaseTool], context: Optional[AnalysisContext] = None):
    """Create the Kubernetes Agent using runtime-configured role strategy."""
    return _agent_factory.create_kubernetes_agent(tools, context)
