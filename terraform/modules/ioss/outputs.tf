output "frontend_public_url" {
  description = "Public URL to access the IOSS Application"
  value       = "https://${var.ioss_hostname}"
}

output "webhook_url" {
  description = "Webhook URL for Grafana alerts"
  value       = "https://${var.ioss_hostname}/api/alerts"
}
