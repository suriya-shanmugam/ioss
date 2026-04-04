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

variable "replicas" {
  type    = number
  default = 1
}

variable "create_public_ingress" {
  description = "When true, create an ALB Ingress (separate ALB from main IOSS app unless you merge rules manually)"
  type        = bool
  default     = false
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

variable "loki_datasource_uid" {
  type = string
}

variable "prometheus_datasource_uid" {
  type = string
}

variable "supervisor_model" {
  type    = string
  default = "gemini-3.1-flash-lite-preview"
}

variable "worker_model" {
  type    = string
  default = "gemini-3.1-flash-lite-preview"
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

variable "model_temperature" {
  type    = string
  default = "0"
}

variable "remediation_namespace" {
  description = "Default namespace for agent remediation when remediate=true and no namespace is specified (must match Kubernetes MCP RBAC)"
  type        = string
  default     = "online-boutique"
}
