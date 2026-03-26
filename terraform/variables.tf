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
