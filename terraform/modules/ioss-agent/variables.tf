variable "namespace" {
  description = "Kubernetes namespace for the agent"
  type        = string
  default     = "default"
}

variable "oidc_provider_arn" {
  description = "OIDC provider ARN for IRSA"
  type        = string
}

variable "oidc_provider_url" {
  description = "OIDC provider URL for IRSA"
  type        = string
}

variable "region" {
  description = "AWS region for runtime configuration"
  type        = string
}

variable "agent_source_path" {
  description = "Path to ioss-agent directory (contains Dockerfile)"
  type        = string
}

variable "agent_work_queue_url" {
  description = "SQS queue URL for backend -> agent work dispatch"
  type        = string
}

variable "agent_work_queue_arn" {
  description = "SQS queue ARN for backend -> agent work dispatch"
  type        = string
}

variable "agent_results_queue_url" {
  description = "SQS queue URL for agent -> backend result ingestion"
  type        = string
}

variable "agent_results_queue_arn" {
  description = "SQS queue ARN for agent -> backend result ingestion"
  type        = string
}

variable "grafana_mcp_url" {
  description = "Grafana MCP SSE URL (Loki/Prometheus tools)"
  type        = string
}

variable "kubernetes_mcp_url" {
  description = "Kubernetes MCP SSE URL (cluster inspection tools)"
  type        = string
}

variable "google_api_key" {
  type      = string
  sensitive = true
}

variable "openai_api_key" {
  type      = string
  sensitive = true
  default   = ""
}

variable "loki_datasource_uid" {
  type = string
}

variable "prometheus_datasource_uid" {
  type = string
}

variable "log_service_name" {
  type    = string
  default = "payment-service"
}

variable "log_query_limit" {
  type    = string
  default = "10"
}

variable "log_level" {
  type    = string
  default = "INFO"
}

variable "remediation_namespace" {
  description = "Default namespace for agent remediation when remediate=true and no namespace is specified (must match Kubernetes MCP RBAC)"
  type        = string
  default     = "online-boutique"
}

variable "agent_runtime_config" {
  description = "Role-based runtime LLM config for supervisor, kubernetes_agent, logs_agent, and metrics_agent."
  type = object({
    supervisor = object({
      provider        = string
      model           = string
      temperature     = number
      max_retries     = number
      recursion_limit = number
    })
    kubernetes_agent = object({
      provider        = string
      model           = string
      temperature     = number
      max_retries     = number
      recursion_limit = number
    })
    logs_agent = object({
      provider        = string
      model           = string
      temperature     = number
      max_retries     = number
      recursion_limit = number
    })
    metrics_agent = object({
      provider        = string
      model           = string
      temperature     = number
      max_retries     = number
      recursion_limit = number
    })
  })
  default = {
    supervisor = {
      provider        = "gemini"
      model           = "gemini-2.5-pro"
      temperature     = 0
      max_retries     = 3
      recursion_limit = 25
    }
    kubernetes_agent = {
      provider        = "gemini"
      model           = "gemini-2.5-flash"
      temperature     = 0
      max_retries     = 3
      recursion_limit = 25
    }
    logs_agent = {
      provider        = "gemini"
      model           = "gemini-2.5-flash"
      temperature     = 0
      max_retries     = 3
      recursion_limit = 25
    }
    metrics_agent = {
      provider        = "gemini"
      model           = "gemini-2.5-flash"
      temperature     = 0
      max_retries     = 3
      recursion_limit = 25
    }
  }
}

variable "otlp_endpoint" {
  description = "Optional OTLP endpoint for OpenTelemetry tracing."
  type        = string
  default     = ""
}

variable "langfuse_public_key" {
  description = "Langfuse public key for attempt tracing."
  type        = string
  sensitive   = true
  default     = ""
}

variable "langfuse_secret_key" {
  description = "Langfuse secret key for attempt tracing."
  type        = string
  sensitive   = true
  default     = ""
}

variable "langfuse_base_url" {
  description = "Langfuse base URL."
  type        = string
  default     = ""
}

variable "langfuse_project_id" {
  description = "Optional Langfuse project id used for diagnostics and UI links."
  type        = string
  default     = ""
}
