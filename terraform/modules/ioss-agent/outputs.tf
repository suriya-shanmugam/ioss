output "ecr_repository_url" {
  value = aws_ecr_repository.agent.repository_url
}

output "internal_base_url" {
  description = "Cluster-internal HTTP base URL for the agent Service"
  value       = "http://ioss-agent.${var.namespace}.svc.cluster.local:8000"
}

output "public_url" {
  description = "Public HTTP URL when create_public_ingress is true"
  value       = var.create_public_ingress ? "http://${kubernetes_ingress_v1.ioss_agent[0].status[0].load_balancer[0].ingress[0].hostname}" : null
}
