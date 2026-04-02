variable "namespace" {
  type        = string
  description = "Namespace where Kubernetes MCP server will be deployed"
  default     = "default"
}

variable "read_only" {
  type        = bool
  description = "Run Kubernetes MCP in read-only mode"
  default     = true
}

variable "disable_destructive" {
  type        = bool
  description = "Disable destructive operations (delete/update)"
  default     = true
}

variable "toolsets" {
  type        = list(string)
  description = "Enabled toolsets for Kubernetes MCP server"
  default     = ["core", "config"]
}

variable "remediation_namespace" {
  type        = string
  description = "If non-empty, create a Role + RoleBinding in this namespace so the MCP SA may mutate workloads there (delete pod, scale, patch). Cluster-wide read is unchanged."
  default     = ""
}

variable "ghcr_username" {
  type        = string
  description = "GitHub username for authenticating to GHCR (optional)"
  default     = ""
}

variable "ghcr_token" {
  type        = string
  description = "GitHub token with package read access for GHCR (optional)"
  sensitive   = true
  default     = ""
}