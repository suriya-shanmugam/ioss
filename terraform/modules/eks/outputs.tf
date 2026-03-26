output "cluster_name" {
  description = "The name of the EKS cluster."
  value       = aws_eks_cluster.main.name
}

output "cluster_arn" {
  description = "The arn of cluster"
  value       = aws_eks_cluster.main.arn
}

output "cluster_endpoint" {
  description = "The endpoint URL for the EKS cluster API server."
  value       = aws_eks_cluster.main.endpoint
}

output "cluster_ca_certificate" {
  description = "The base64 encoded certificate authority data for the cluster."
  value       = aws_eks_cluster.main.certificate_authority[0].data
}

output "oidc_provider_arn" {
  description = "The ARN of the OIDC provider for IAM Roles for Service Accounts (IRSA)."
  value       = aws_iam_openid_connect_provider.oidc_provider.arn
}

output "oidc_provider_url" {
  description = "The URL of the OIDC Provider"
  value       = aws_iam_openid_connect_provider.oidc_provider.url
}

output "worker_security_group_id" {
  description = "The ID of the default security group applied to the worker nodes."
  value       = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
}

output "vpc_cni_addon_status" {
  description = "The status of the VPC CNI addon deployment."
  value       = aws_eks_addon.vpc_cni.addon_version
}
