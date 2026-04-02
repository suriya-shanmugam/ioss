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

output "ioss_cognito_user_pool_id" {
  description = "Cognito user pool ID for the IOSS frontend."
  value       = module.ioss.cognito_user_pool_id
}

output "ioss_cognito_user_pool_client_id" {
  description = "Cognito user pool client ID for the IOSS frontend."
  value       = module.ioss.cognito_user_pool_client_id
}

output "ioss_cognito_domain" {
  description = "Cognito managed login domain URL."
  value       = module.ioss.cognito_domain
}

output "ioss_agent_internal_url" {
  description = "Cluster-internal URL for the IOSS agent API"
  value       = module.ioss_agent.internal_base_url
}

output "ioss_agent_public_url" {
  description = "Public URL when ioss_agent_create_public_ingress is true"
  value       = module.ioss_agent.public_url
}
