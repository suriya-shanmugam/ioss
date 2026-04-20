variable "region" {
  default = "us-west-2" # Using Oregon region
}

variable "cluster_name" {
  type    = string
  default = "eks-dev"
}

variable "kubernetes_version" {
  type    = string
  default = "1.34"
}

# (Optional) Change this value to your computer's current public IP address followed by /32
# e.g., "1.2.3.4/32"
variable "my_allowed_ip" {
  default = "0.0.0.0/0" # Setting to 0.0.0.0/0 for access from anywhere
}

variable "grafana_cloud_token" {
  description = "Grafana token for connecting alloy collects to Grafana Cloud"
  type        = string
  sensitive   = true
  default     = "" # Set in terraform.tfvars
}

variable "grafana_mcp_api_key" {
  description = "Grafana MCP API Key (the 'glsa_...' token)."
  type        = string
  sensitive   = true
  default     = "" # Set in terraform.tfvars
}

variable "grafana_mcp_url" {
  description = "The root URL of your Grafana instance"
  type        = string
  default     = "" # Set in terraform.tfvars
}

variable "grafana_prometheus_username" {
  description = "Grafana Cloud Prometheus Username"
  type        = string
  default     = ""
}

variable "grafana_prometheus_url" {
  description = "Grafana Cloud Prometheus URL (e.g., https://prometheus-prod-36...grafana.net/api/prom)"
  type        = string
  default     = ""
}

variable "grafana_loki_username" {
  description = "Grafana Cloud Loki Username"
  type        = string
  default     = ""
}

variable "grafana_loki_url" {
  description = "Grafana Cloud Loki Push URL (e.g., https://logs-prod-021...grafana.net/loki/api/v1/push)"
  type        = string
  default     = ""
}

variable "grafana_tempo_username" {
  description = "Grafana Cloud Tempo/OTLP Username"
  type        = string
  default     = ""
}

variable "grafana_otlp_url" {
  description = "Grafana Cloud OTLP Push URL"
  type        = string
  default     = ""
}

variable "grafana_profiles_username" {
  description = "Grafana Cloud Profiles username"
  type        = string
  default     = ""
}

variable "grafana_profiles_url" {
  description = "Grafana Cloud Profiles URL"
  type        = string
  default     = ""
}

variable "grafana_fleet_management_username" {
  description = "Grafana Cloud Fleet Management Username"
  type        = string
  default     = ""
}

variable "grafana_fleet_management_url" {
  description = "Grafana Cloud Fleet Management URL"
  type        = string
  default     = ""
}

variable "ghcr_username" {
  description = "GitHub username for pulling OCI charts from GHCR"
  type        = string
  default     = "" # Set in terraform.tfvars if GHCR auth is required
}

variable "ghcr_token" {
  description = "GitHub token with read:packages scope for GHCR"
  type        = string
  sensitive   = true
  default     = "" # Set in terraform.tfvars if GHCR auth is required
}

variable "google_api_key" {
  description = "Google API key for Gemini (ioss-agent)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "openai_api_key" {
  description = "OpenAI API key for ioss-agent"
  type        = string
  sensitive   = true
  default     = ""
}

variable "loki_datasource_uid" {
  description = "Grafana Loki datasource UID for the agent"
  type        = string
  default     = ""
}

variable "prometheus_datasource_uid" {
  description = "Grafana Prometheus datasource UID for the agent"
  type        = string
  default     = ""
}

variable "langfuse_public_key" {
  description = "Langfuse public key for agent attempt tracing."
  type        = string
  sensitive   = true
  default     = ""
}

variable "langfuse_secret_key" {
  description = "Langfuse secret key for agent attempt tracing."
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
  description = "Optional Langfuse project id."
  type        = string
  default     = ""
}

variable "ioss_agent_grafana_mcp_url" {
  description = "Optional Grafana MCP SSE URL for the agent. Default (null): in-cluster Helm service URL."
  type        = string
  nullable    = true
  default     = null

  validation {
    condition     = var.ioss_agent_grafana_mcp_url == null || length(var.ioss_agent_grafana_mcp_url) > 0
    error_message = "Use null for the default URL; empty string is not allowed."
  }
}

variable "ioss_agent_kubernetes_mcp_url" {
  description = "Optional Kubernetes MCP SSE URL for the agent. Default (null): in-cluster kubernetes-mcp-server URL."
  type        = string
  nullable    = true
  default     = null

  validation {
    condition     = var.ioss_agent_kubernetes_mcp_url == null || length(var.ioss_agent_kubernetes_mcp_url) > 0
    error_message = "Use null for the default URL; empty string is not allowed."
  }
}

variable "ioss_agent_runtime_config" {
  description = "Optional explicit role-based runtime LLM config rendered by Terraform into the ioss-agent runtime ConfigMap. When null, defaults are chosen from ioss_agent_provider."
  type = object({
    supervisor = object({
      provider        = string
      model           = string
      temperature     = number
      max_retries     = number
      recursion_limit = number
    })
    remediation_planner = object({
      provider        = string
      model           = string
      temperature     = number
      max_retries     = number
      recursion_limit = number
    })
    remediation_reporter = object({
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
  nullable = true
  default  = null
}

variable "ioss_agent_provider" {
  description = "Default provider family for ioss-agent when ioss_agent_runtime_config is not explicitly set. Accepted values: gemini, openai."
  type        = string
  default     = "gemini"

  validation {
    condition = contains(
      ["gemini", "openai"],
      var.ioss_agent_provider,
    )
    error_message = "ioss_agent_provider must be one of: gemini, openai."
  }
}

variable "cloudflare_api_token" {
  description = "Cloudflare API token scoped to DNS edit and zone read for the ioss.dev zone."
  type        = string
  sensitive   = true
  default     = ""
}

variable "cloudflare_zone_name" {
  description = "Cloudflare DNS zone that owns the public hostname for IOSS."
  type        = string
  default     = "ioss.dev"
}

variable "cloudflare_ioss_subdomain" {
  description = "Required subdomain prefix for this IOSS deployment, e.g. 'foobar' for foobar.ioss.dev."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?$", var.cloudflare_ioss_subdomain))
    error_message = "cloudflare_ioss_subdomain must be a non-empty DNS label using lowercase letters, numbers, or hyphens."
  }
}

variable "cognito_google_client_id" {
  description = "Google OAuth client ID configured for Cognito federation."
  type        = string
}

variable "cognito_google_client_secret" {
  description = "Google OAuth client secret configured for Cognito federation."
  type        = string
  sensitive   = true
}

variable "email_notifications_enabled" {
  description = "Enable delayed email notifications for unresolved incidents."
  type        = bool
  default     = false
}

variable "slack_notifications_enabled" {
  description = "Enable Slack notifications for unresolved incidents."
  type        = bool
  default     = false
}

variable "slack_bot_token" {
  description = "Slack bot token used for incident notifications."
  type        = string
  sensitive   = true
}

variable "email_provider" {
  description = "Email delivery provider for backend notifications."
  type        = string
  default     = "log"

  validation {
    condition     = contains(["log", "ses"], var.email_provider)
    error_message = "email_provider must be either 'log' or 'ses'."
  }
}

variable "notification_delay_seconds" {
  description = "Delay before unresolved incident notifications are processed."
  type        = number
  default     = 60
}

variable "notification_lease_seconds" {
  description = "Lease duration for incident notification processing."
  type        = number
  default     = 180
}

variable "ses_from_email" {
  description = "Verified SES sender email address for incident notifications."
  type        = string
  default     = "alerts@ioss.dev"
}

variable "ses_from_name" {
  description = "Display name used for SES incident notifications."
  type        = string
  default     = "IOSS"
}
