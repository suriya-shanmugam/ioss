variable "chart_path" {
  description = "Path to the onlineboutique helm chart tarball"
  type        = string
}

variable "cluster_name" {
  description = "The name of the EKS cluster"
  type        = string
}

variable "region" {
  description = "The AWS region"
  type        = string
}
