"""
Configuration module for the IOSS Backend Agent.
All configuration values are loaded from environment variables.
"""

import os
from dataclasses import dataclass
from typing import Optional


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


@dataclass
class ModelConfig:
    """LLM Model configuration."""

    supervisor_model: str
    worker_model: str
    temperature: float
    max_retries: int


@dataclass
class AppConfig:
    """Main application configuration."""

    aws_region: str
    aws_access_key_id: Optional[str]
    aws_secret_access_key: Optional[str]
    grafana: GrafanaConfig
    kubernetes: KubernetesConfig
    model: ModelConfig
    log_service_name: str
    log_query_limit: int
    log_level: str
    remediation_namespace: str
    sqs_agent_work_queue_url: Optional[str]
    sqs_agent_results_queue_url: Optional[str]
    sqs_wait_time_seconds: int
    sqs_visibility_timeout_seconds: int
    langfuse_public_key: Optional[str]
    langfuse_secret_key: Optional[str]
    langfuse_base_url: Optional[str]
    langfuse_project_id: Optional[str]


def load_config() -> AppConfig:
    """
    Load configuration from environment variables.

    Required environment variables:
        - GRAFANA_MCP_URL: URL for the Grafana MCP server SSE endpoint
        - KUBERNETES_MCP_URL: URL for the Kubernetes MCP server SSE endpoint
        - LOKI_DATASOURCE_UID: Datasource UID for Loki in Grafana
        - PROMETHEUS_DATASOURCE_UID: Datasource UID for Prometheus in Grafana

    Optional environment variables:
        - SUPERVISOR_MODEL: Model name for supervisor (default: gemini-3.1-flash-lite-preview)
        - WORKER_MODEL: Model name for workers (default: gemini-3.1-flash-lite-preview)
        - MODEL_TEMPERATURE: Temperature for LLM (default: 0)
        - MODEL_MAX_RETRIES: Max Gemini client retries per request (default: 3)
        - LOG_SERVICE_NAME: Service name to query logs for (default: sample-logger)
        - LOG_QUERY_LIMIT: Default limit for log queries (default: 5)
        - REMEDIATION_NAMESPACE: Default namespace allowed for mutating Kubernetes tools when remediate=true (default: online-boutique)
    """
    grafana_url = os.getenv("GRAFANA_MCP_URL") or None
    k8s_url = os.getenv("KUBERNETES_MCP_URL") or None
    if not grafana_url or not k8s_url:
        raise EnvironmentError(
            "Both GRAFANA_MCP_URL and KUBERNETES_MCP_URL are required (Grafana MCP for Loki/Prometheus tools; "
            "Kubernetes MCP for cluster tools). Example:\n"
            "  export GRAFANA_MCP_URL='http://my-release-grafana-mcp.default.svc.cluster.local:8000/sse'\n"
            "  export KUBERNETES_MCP_URL='http://kubernetes-mcp-server.default.svc.cluster.local:8080/sse'"
        )

    grafana_config = GrafanaConfig(
        mcp_url=grafana_url,
        loki_datasource_uid=os.getenv("LOKI_DATASOURCE_UID") or None,
        prometheus_datasource_uid=os.getenv("PROMETHEUS_DATASOURCE_UID") or None,
    )

    kubernetes_config = KubernetesConfig(
        mcp_url=os.getenv("KUBERNETES_MCP_URL"),
    )

    model_config = ModelConfig(
        supervisor_model=os.getenv("SUPERVISOR_MODEL", "gemini-3.1-flash-lite-preview"),
        worker_model=os.getenv("WORKER_MODEL", "gemini-3.1-flash-lite-preview"),
        temperature=float(os.getenv("MODEL_TEMPERATURE", "0")),
        max_retries=int(os.getenv("MODEL_MAX_RETRIES", "3")),
    )

    return AppConfig(
        aws_region=os.getenv("AWS_REGION", "us-east-1"),
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID") or None,
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY") or None,
        grafana=grafana_config,
        kubernetes=kubernetes_config,
        model=model_config,
        log_service_name=os.getenv("LOG_SERVICE_NAME", "python-log-service"),
        log_query_limit=int(os.getenv("LOG_QUERY_LIMIT", "5")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        remediation_namespace=os.getenv("REMEDIATION_NAMESPACE", "online-boutique"),
        sqs_agent_work_queue_url=os.getenv("SQS_AGENT_WORK_QUEUE_URL") or None,
        sqs_agent_results_queue_url=os.getenv("SQS_AGENT_RESULTS_QUEUE_URL") or None,
        sqs_wait_time_seconds=int(os.getenv("SQS_WAIT_TIME_SECONDS", "20")),
        sqs_visibility_timeout_seconds=int(os.getenv("SQS_VISIBILITY_TIMEOUT_SECONDS", "120")),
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
