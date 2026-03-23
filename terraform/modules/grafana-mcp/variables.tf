variable "namespace" {
  description = "Namespace to deploy the Grafana MCP into."
  type        = string
  default     = "default"
}

variable "grafana_mcp_api_key" {
  description = "Grafana MCP API Key (the 'glsa_...' token)."
  type        = string
  sensitive   = true
}

variable "grafana_mcp_url" {
  description = "The root URL of your Grafana instance"
  type        = string
}

