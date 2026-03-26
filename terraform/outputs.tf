# -----------------------------------------------------------------------------
# Outputs
# -----------------------------------------------------------------------------
output "cluster_name" {
  value = module.eks.cluster_name
}

output "region" {
  value = var.region
}

output "kubeconfig" {
  description = "Update your kubeconfig (requires awscli v2)"
  value       = "aws eks update-kubeconfig --name ${module.eks.cluster_name} --region ${var.region}"
}

output "ioss_public_url" {
  description = "Public URL for the IOSS Frontend"
  value       = module.ioss.frontend_public_url
}
