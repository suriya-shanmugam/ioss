variable "cluster_name" {
  description = "The name of the EKS cluster"
  type        = string
}

variable "oidc_provider_arn" {
  description = "The ARN of the OIDC Provider for EKS"
  type        = string
}

variable "oidc_provider_url" {
  description = "The URL of the OIDC Provider for EKS"
  type        = string
}

variable "vpc_id" {
  description = "The ID of the VPC"
  type        = string
}

variable "region" {
  description = "The AWS region"
  type        = string
}

variable "backend_source_path" {
  description = "Path to the backend source code for Docker build"
  type        = string
}

variable "backend_replicas" {
  description = "Number of replicas for the backend deployment"
  type        = number
  default     = 1
}

variable "namespace" {
  description = "Kubernetes namespace for the backend deployment"
  type        = string
  default     = "default"
}

variable "k8s_manifests_path" {
  description = "Path to the Kubernetes YAML manifests"
  type        = string
}

variable "frontend_source_path" {
  description = "Path to the frontend source code for Docker build"
  type        = string
}

variable "frontend_replicas" {
  description = "Number of replicas for the frontend deployment"
  type        = number
  default     = 2
}

variable "cloudflare_zone_name" {
  description = "Cloudflare DNS zone name that owns the public hostname."
  type        = string
}

variable "cloudflare_ioss_subdomain" {
  description = "Subdomain prefix for this IOSS deployment."
  type        = string
}

variable "ioss_hostname" {
  description = "Public hostname for the IOSS application."
  type        = string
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
  default     = ""
}

variable "email_provider" {
  description = "Email delivery provider for backend notifications."
  type        = string
  default     = "log"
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

variable "otlp_endpoint" {
  description = "Optional OTLP endpoint for OpenTelemetry tracing."
  type        = string
  default     = ""
}

variable "pyroscope_endpoint" {
  description = "Optional in-cluster Pyroscope/Alloy endpoint for continuous profiling."
  type        = string
  default     = ""
}

variable "grafana_url" {
  description = "Grafana base URL used by the frontend and backend alert catalog sync."
  type        = string
  default     = ""
}

variable "grafana_api_key" {
  description = "Grafana API key used by the backend alert catalog sync."
  type        = string
  default     = ""
  sensitive   = true
}
