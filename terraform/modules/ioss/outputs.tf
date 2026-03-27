output "frontend_public_url" {
  description = "Public URL to access the IOSS Application"
  value       = "http://${kubernetes_ingress_v1.main.status[0].load_balancer[0].ingress[0].hostname}"
}

output "webhook_url" {
  description = "Webhook URL for Grafana alerts"
  value       = "http://${kubernetes_ingress_v1.main.status[0].load_balancer[0].ingress[0].hostname}/api/alerts"
}