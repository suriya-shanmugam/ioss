variable "cluster_name" {
  description = "The name of the EKS cluster (Control Plane)."
  type        = string
}

variable "kubernetes_version" {
  description = "The desired Kubernetes version for the EKS control plane."
  type        = string
}

variable "vpc_id" {
  description = "The ID of the main VPC."
  type        = string
}

variable "public_subnet_ids" {
  description = "List of public subnet IDs where the EKS cluster's public endpoint ENIs will be created."
  type        = list(string)
}

variable "private_subnet_ids" {
  description = "List of private subnet IDs where node groups should be deployed."
  type        = list(string)
  default     = [] # Can be empty if only using public subnets for nodes
}

variable "node_instance_type" {
  description = "EC2 instance type for the EKS worker nodes."
  type        = string
  default     = "t3.medium"
}

variable "node_desired_size" {
  description = "Desired number of worker nodes."
  type        = number
  default     = 2
}
