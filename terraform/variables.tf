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
