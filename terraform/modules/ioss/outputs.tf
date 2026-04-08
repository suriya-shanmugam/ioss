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

output "incident_steps_table_name" {
  description = "DynamoDB table name for incident workflow steps."
  value       = aws_dynamodb_table.incident_steps.name
}

output "teams_table_name" {
  description = "DynamoDB table name for teams."
  value       = aws_dynamodb_table.teams.name
}

output "team_memberships_table_name" {
  description = "DynamoDB table name for team memberships."
  value       = aws_dynamodb_table.team_memberships.name
}

output "grafana_alert_catalog_table_name" {
  description = "DynamoDB table name for Grafana alert catalog entries."
  value       = aws_dynamodb_table.grafana_alert_catalog.name
}

output "alert_ownerships_table_name" {
  description = "DynamoDB table name for team alert ownership mappings."
  value       = aws_dynamodb_table.alert_ownerships.name
}

output "agent_work_queue_url" {
  description = "SQS queue URL for agent work dispatch."
  value       = aws_sqs_queue.agent_work.id
}

output "agent_work_queue_arn" {
  description = "SQS queue ARN for agent work dispatch."
  value       = aws_sqs_queue.agent_work.arn
}

output "agent_results_queue_url" {
  description = "SQS queue URL for agent result ingestion."
  value       = aws_sqs_queue.agent_results.id
}

output "agent_results_queue_arn" {
  description = "SQS queue ARN for agent result ingestion."
  value       = aws_sqs_queue.agent_results.arn
}
