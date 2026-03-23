output "webhook_url" {
  description = "The public URL for the webhook receiver"
  value       = "http://${kubernetes_service_v1.webhook.status[0].load_balancer[0].ingress[0].hostname}/alerts"
}
