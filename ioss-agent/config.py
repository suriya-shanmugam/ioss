"""
Configuration module for the IOSS Backend Agent.
General application settings come from environment variables.
Role-based LLM runtime settings come from a mounted YAML config file.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

import yaml
from logger import config_logger
from pydantic import BaseModel, ValidationError

RUNTIME_CONFIG_ENV_VAR = "AGENT_RUNTIME_CONFIG_PATH"


@dataclass
class GrafanaConfig:
    """Grafana MCP Server configuration (logs/metrics tools)."""

    mcp_url: Optional[str] = None
    loki_datasource_uid: Optional[str] = None
    prometheus_datasource_uid: Optional[str] = None


@dataclass
class KubernetesConfig:
    """Kubernetes MCP Server configuration."""

    mcp_url: Optional[str] = None


class AgentLLMConfig(BaseModel):
    """LLM configuration for a single agent role."""

    provider: Literal["gemini", "openai"]
    model: str
    temperature: float
    max_retries: int
    recursion_limit: int


class AgentRuntimeConfig(BaseModel):
    """Role-to-config mapping for all runtime-configurable agents."""

    supervisor: AgentLLMConfig
    remediation_planner: AgentLLMConfig
    remediation_reporter: AgentLLMConfig
    kubernetes_agent: AgentLLMConfig
    logs_agent: AgentLLMConfig
    metrics_agent: AgentLLMConfig

    def role_config(self, role: str) -> AgentLLMConfig:
        if role == "supervisor":
            return self.supervisor
        if role == "remediation_planner":
            return self.remediation_planner
        if role == "remediation_reporter":
            return self.remediation_reporter
        if role == "kubernetes_agent":
            return self.kubernetes_agent
        if role == "logs_agent":
            return self.logs_agent
        if role == "metrics_agent":
            return self.metrics_agent
        raise ValueError(f"Unsupported agent role: {role}")


@dataclass
class AppConfig:
    """Main application configuration."""

    aws_region: str
    aws_access_key_id: Optional[str]
    aws_secret_access_key: Optional[str]
    grafana: GrafanaConfig
    kubernetes: KubernetesConfig
    agent_runtime_config_path: str
    log_service_name: str
    log_query_limit: int
    log_level: str
    remediation_namespace: str
    sqs_agent_work_queue_url: Optional[str]
    sqs_agent_results_queue_url: Optional[str]
    sqs_wait_time_seconds: int
    sqs_visibility_timeout_seconds: int
    diagnosis_graph_step_limit: int
    diagnosis_specialist_invocation_limit: int
    diagnosis_turn_tool_call_limit: int
    langfuse_public_key: Optional[str]
    langfuse_secret_key: Optional[str]
    langfuse_base_url: Optional[str]
    langfuse_project_id: Optional[str]


def _load_yaml_file(config_path: str) -> dict:
    path = Path(config_path)
    if not path.is_file():
        raise EnvironmentError(f"{RUNTIME_CONFIG_ENV_VAR} points to a missing file: {config_path}")

    try:
        raw = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise EnvironmentError(f"Invalid YAML in runtime config file {config_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise EnvironmentError(
            f"Runtime config file {config_path} must contain a top-level mapping/object."
        )

    return raw


def _runtime_config_summary(runtime_config: AgentRuntimeConfig) -> dict[str, dict[str, object]]:
    return {
        role: {
            "provider": role_config.provider,
            "model": role_config.model,
            "temperature": role_config.temperature,
            "max_retries": role_config.max_retries,
            "recursion_limit": role_config.recursion_limit,
        }
        for role, role_config in (
            ("supervisor", runtime_config.supervisor),
            ("remediation_planner", runtime_config.remediation_planner),
            ("remediation_reporter", runtime_config.remediation_reporter),
            ("kubernetes_agent", runtime_config.kubernetes_agent),
            ("logs_agent", runtime_config.logs_agent),
            ("metrics_agent", runtime_config.metrics_agent),
        )
    }


def load_agent_runtime_config(config_path: Optional[str] = None) -> AgentRuntimeConfig:
    """Load strict role-based LLM runtime config from the mounted YAML file."""
    resolved_path = config_path or get_config().agent_runtime_config_path
    config_logger.info("Loading agent runtime config from path=%s", resolved_path)
    raw = _load_yaml_file(resolved_path)
    try:
        runtime_config = AgentRuntimeConfig.model_validate(raw)
    except ValidationError as exc:
        raise EnvironmentError(f"Invalid runtime agent config in {resolved_path}: {exc}") from exc

    config_logger.info(
        "Loaded agent runtime config roles=%s summary=%s",
        sorted(raw.keys()),
        _runtime_config_summary(runtime_config),
    )
    return runtime_config


def load_config() -> AppConfig:
    """
    Load configuration from environment variables.

    Required environment variables:
        - GRAFANA_MCP_URL: URL for the Grafana MCP server SSE endpoint
        - KUBERNETES_MCP_URL: URL for the Kubernetes MCP server SSE endpoint
        - AGENT_RUNTIME_CONFIG_PATH: Mounted YAML file defining role-based LLM runtime config
        - LOKI_DATASOURCE_UID: Datasource UID for Loki in Grafana
        - PROMETHEUS_DATASOURCE_UID: Datasource UID for Prometheus in Grafana
    """
    grafana_url = os.getenv("GRAFANA_MCP_URL") or None
    k8s_url = os.getenv("KUBERNETES_MCP_URL") or None
    runtime_config_path = os.getenv(RUNTIME_CONFIG_ENV_VAR) or None
    if not grafana_url or not k8s_url:
        raise EnvironmentError(
            "Both GRAFANA_MCP_URL and KUBERNETES_MCP_URL are required (Grafana MCP for Loki/Prometheus tools; "
            "Kubernetes MCP for cluster tools). Example:\n"
            "  export GRAFANA_MCP_URL='http://my-release-grafana-mcp.mcp.svc.cluster.local:8000/sse'\n"
            "  export KUBERNETES_MCP_URL='http://kubernetes-mcp-server.mcp.svc.cluster.local:8080/sse'"
        )
    if not runtime_config_path:
        raise EnvironmentError(
            f"{RUNTIME_CONFIG_ENV_VAR} is required and must point to a mounted YAML file "
            "with supervisor, remediation_planner, remediation_reporter, kubernetes_agent, "
            "logs_agent, and metrics_agent configs."
        )

    grafana_config = GrafanaConfig(
        mcp_url=grafana_url,
        loki_datasource_uid=os.getenv("LOKI_DATASOURCE_UID") or None,
        prometheus_datasource_uid=os.getenv("PROMETHEUS_DATASOURCE_UID") or None,
    )

    kubernetes_config = KubernetesConfig(
        mcp_url=os.getenv("KUBERNETES_MCP_URL"),
    )

    return AppConfig(
        aws_region=os.getenv("AWS_REGION", "us-east-1"),
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID") or None,
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY") or None,
        grafana=grafana_config,
        kubernetes=kubernetes_config,
        agent_runtime_config_path=runtime_config_path,
        log_service_name=os.getenv("LOG_SERVICE_NAME", "python-log-service"),
        log_query_limit=int(os.getenv("LOG_QUERY_LIMIT", "5")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        remediation_namespace=os.getenv("REMEDIATION_NAMESPACE", "online-boutique"),
        sqs_agent_work_queue_url=os.getenv("SQS_AGENT_WORK_QUEUE_URL") or None,
        sqs_agent_results_queue_url=os.getenv("SQS_AGENT_RESULTS_QUEUE_URL") or None,
        sqs_wait_time_seconds=int(os.getenv("SQS_WAIT_TIME_SECONDS", "20")),
        sqs_visibility_timeout_seconds=int(os.getenv("SQS_VISIBILITY_TIMEOUT_SECONDS", "120")),
        diagnosis_graph_step_limit=int(os.getenv("DIAGNOSIS_GRAPH_STEP_LIMIT", "20")),
        diagnosis_specialist_invocation_limit=int(
            os.getenv("DIAGNOSIS_SPECIALIST_INVOCATION_LIMIT", "8")
        ),
        diagnosis_turn_tool_call_limit=int(os.getenv("DIAGNOSIS_TURN_TOOL_CALL_LIMIT", "6")),
        langfuse_public_key=os.getenv("LANGFUSE_PUBLIC_KEY") or None,
        langfuse_secret_key=os.getenv("LANGFUSE_SECRET_KEY") or None,
        langfuse_base_url=os.getenv("LANGFUSE_BASE_URL") or None,
        langfuse_project_id=os.getenv("LANGFUSE_PROJECT_ID") or None,
    )


# Singleton config instance - loaded on import
_config: Optional[AppConfig] = None


def get_config() -> AppConfig:
    """Get the application configuration (lazy-loaded singleton)."""
    global _config
    if _config is None:
        _config = load_config()
    return _config
