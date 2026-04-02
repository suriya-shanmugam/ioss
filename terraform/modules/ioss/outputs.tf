output "frontend_public_url" {
  description = "Public URL to access the IOSS Application"
  value       = "https://${var.ioss_hostname}"
}

output "webhook_url" {
  description = "Webhook URL for Grafana alerts"
  value       = "https://${var.ioss_hostname}/api/alerts"
}

output "cognito_user_pool_id" {
  description = "Cognito user pool ID for the IOSS frontend."
  value       = aws_cognito_user_pool.ioss.id
}

output "cognito_user_pool_client_id" {
  description = "Cognito user pool client ID for the IOSS frontend."
  value       = aws_cognito_user_pool_client.frontend.id
}

output "cognito_domain" {
  description = "Cognito managed login domain URL."
  value       = "https://${aws_cognito_user_pool_domain.ioss.domain}.auth.${var.region}.amazoncognito.com"
}

output "ses_sender_domain" {
  description = "SES verified sender domain for incident notifications."
  value       = aws_ses_domain_identity.ioss.domain
}

output "ses_sender_address" {
  description = "Suggested SES sender address for incident notifications."
  value       = "alerts@${aws_ses_domain_identity.ioss.domain}"
}
