variable "namespace" {
  description = "Namespace associated with the Grafana resources."
  type        = string
  default     = "default"
}

variable "webhook_url" {
  description = "The public URL for the webhook receiver"
  type        = string
}
