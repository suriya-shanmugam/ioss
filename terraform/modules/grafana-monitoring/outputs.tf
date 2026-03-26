output "release_name" {
  description = "The name of the deployed Grafana Helm release."
  value       = helm_release.grafana_k8s_monitoring.name
}
