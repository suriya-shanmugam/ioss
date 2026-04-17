"""
Runtime LLM strategy and agent factory for role-based agent construction.
"""

import os
from typing import Callable, List, Optional, Protocol

from agent_prompts import (
    KUBERNETES_TOOL_NAMES,
    get_kubernetes_agent_prompt,
    get_log_agent_prompt,
    get_metrics_agent_prompt,
)
from config import AgentLLMConfig, AgentRuntimeConfig, load_agent_runtime_config
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.prebuilt import create_react_agent
from logger import agent_factory_logger
from mcp_runtime.factory import build_tools_for_agent
from mcp_runtime.providers.kubernetes import KUBERNETES_ANALYSIS_TOOL_NAMES

from models import AnalysisContext

SUPERVISOR_ROLE = "supervisor"
KUBERNETES_AGENT_ROLE = "kubernetes_agent"
LOGS_AGENT_ROLE = "logs_agent"
METRICS_AGENT_ROLE = "metrics_agent"


class LLMStrategy(Protocol):
    """Provider-agnostic contract for building a chat model."""

    provider_name: str

    def build_chat_model(self, role: str, llm_config: AgentLLMConfig) -> BaseChatModel:
        """Build the role-specific LangChain chat model."""


class GeminiLLMStrategy:
    provider_name = "gemini"

    def _client_class(self):
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI

    def build_chat_model(self, role: str, llm_config: AgentLLMConfig) -> BaseChatModel:
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise EnvironmentError(
                f"Missing Gemini credentials for role={role}. Set GEMINI_API_KEY or GOOGLE_API_KEY."
            )

        agent_factory_logger.info(
            "Building chat model role=%s provider=%s model=%s temperature=%s max_retries=%s",
            role,
            self.provider_name,
            llm_config.model,
            llm_config.temperature,
            llm_config.max_retries,
        )
        client_class = self._client_class()
        return client_class(
            model=llm_config.model,
            temperature=llm_config.temperature,
            max_retries=llm_config.max_retries,
            google_api_key=api_key,
        )


class OpenAILLMStrategy:
    provider_name = "openai"

    def _client_class(self):
        from langchain_openai import ChatOpenAI

        return ChatOpenAI

    def build_chat_model(self, role: str, llm_config: AgentLLMConfig) -> BaseChatModel:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise EnvironmentError(
                f"Missing OpenAI credentials for role={role}. Set OPENAI_API_KEY."
            )

        agent_factory_logger.info(
            "Building chat model role=%s provider=%s model=%s temperature=%s max_retries=%s",
            role,
            self.provider_name,
            llm_config.model,
            llm_config.temperature,
            llm_config.max_retries,
        )
        client_class = self._client_class()
        return client_class(
            model=llm_config.model,
            temperature=llm_config.temperature,
            max_retries=llm_config.max_retries,
            api_key=api_key,
        )


class LLMStrategyFactory:
    """Resolves the concrete provider strategy for a role config."""

    def __init__(self):
        self._strategies: dict[str, LLMStrategy] = {
            "gemini": GeminiLLMStrategy(),
            "openai": OpenAILLMStrategy(),
        }

    def get_strategy(self, llm_config: AgentLLMConfig) -> LLMStrategy:
        strategy = self._strategies.get(llm_config.provider)
        if strategy is None:
            raise ValueError(f"Unsupported LLM provider: {llm_config.provider}")

        agent_factory_logger.info(
            "Resolved LLM strategy provider=%s strategy_class=%s",
            llm_config.provider,
            strategy.__class__.__name__,
        )
        return strategy


class AgentFactory:
    """Constructs supervisor and role-specific agents from runtime role config."""

    def __init__(
        self,
        runtime_config_loader: Callable[[], AgentRuntimeConfig] = load_agent_runtime_config,
        strategy_factory: Optional[LLMStrategyFactory] = None,
    ):
        self._runtime_config_loader = runtime_config_loader
        self._strategy_factory = strategy_factory or LLMStrategyFactory()

    def _load_runtime_config(self) -> AgentRuntimeConfig:
        return self._runtime_config_loader()

    def _role_config(self, role: str) -> AgentLLMConfig:
        runtime_config = self._load_runtime_config()
        role_config = runtime_config.role_config(role)
        agent_factory_logger.info(
            "Resolved role config role=%s provider=%s model=%s",
            role,
            role_config.provider,
            role_config.model,
        )
        return role_config

    def create_role_llm(self, role: str) -> BaseChatModel:
        role_config = self._role_config(role)
        strategy = self._strategy_factory.get_strategy(role_config)
        return strategy.build_chat_model(role, role_config)

    def get_role_config(self, role: str) -> AgentLLMConfig:
        """Expose validated runtime config for a role."""
        return self._role_config(role)

    def create_supervisor_llm(self) -> BaseChatModel:
        agent_factory_logger.info("Creating supervisor LLM")
        return self.create_role_llm(SUPERVISOR_ROLE)

    def create_log_agent(self, tools: List[BaseTool], context: Optional[AnalysisContext] = None):
        log_tools = build_tools_for_agent(agent_name="LogAgent", tools=tools, context=context)
        if not log_tools:
            raise ValueError("No 'query_loki_logs' tool found in provided tools")

        agent_factory_logger.info(
            "Creating logs agent tool_names=%s",
            [tool.name for tool in log_tools],
        )
        return create_react_agent(
            model=self.create_role_llm(LOGS_AGENT_ROLE),
            tools=log_tools,
            prompt=get_log_agent_prompt(context),
        )

    def create_metrics_agent(
        self, tools: List[BaseTool], context: Optional[AnalysisContext] = None
    ):
        metrics_tools = build_tools_for_agent(
            agent_name="MetricsAgent",
            tools=tools,
            context=context,
        )
        if not metrics_tools:
            raise ValueError("No 'query_prometheus' tool found in provided tools")

        agent_factory_logger.info(
            "Creating metrics agent tool_names=%s",
            [tool.name for tool in metrics_tools],
        )
        return create_react_agent(
            model=self.create_role_llm(METRICS_AGENT_ROLE),
            tools=metrics_tools,
            prompt=get_metrics_agent_prompt(context),
        )

    def create_kubernetes_agent(
        self, tools: List[BaseTool], context: Optional[AnalysisContext] = None
    ):
        allowed_names = (
            KUBERNETES_TOOL_NAMES
            if context and context.remediate
            else KUBERNETES_ANALYSIS_TOOL_NAMES
        )
        k8s_tools = build_tools_for_agent(
            agent_name="KubernetesAgent",
            tools=tools,
            context=context,
        )
        if not k8s_tools:
            raise ValueError(
                "No Kubernetes tools found in provided tools. "
                "Expected at least one of: " + ", ".join(sorted(allowed_names))
            )

        agent_factory_logger.info(
            "Creating kubernetes agent tool_names=%s",
            [tool.name for tool in k8s_tools],
        )
        return create_react_agent(
            model=self.create_role_llm(KUBERNETES_AGENT_ROLE),
            tools=k8s_tools,
            prompt=get_kubernetes_agent_prompt(context),
        )
