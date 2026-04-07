output "release_name" {
  description = "The name of the deployed Grafana Helm release."
  value       = helm_release.grafana_k8s_monitoring.name
}

output "otlp_http_endpoint" {
  description = "In-cluster OTLP HTTP endpoint for application trace export."
  value       = "http://${helm_release.grafana_k8s_monitoring.name}-alloy-receiver.${var.namespace}.svc.cluster.local:4318/v1/traces"
}
