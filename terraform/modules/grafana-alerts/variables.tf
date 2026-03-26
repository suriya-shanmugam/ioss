variable "cluster_name" {
  description = "Name of the EKS cluster for tagging and identification."
  type        = string
}

variable "grafana_cloud_token" {
  description = "Grafana Cloud Access Policy Token (API Key) used for all auth."
  type        = string
  sensitive   = true
}

variable "namespace" {
  description = "Namespace to deploy the Grafana monitoring stack into."
  type        = string
  default     = "default"
}

variable "webhook_url" {
  description = "The public URL for the webhook receiver"
  type        = string
}