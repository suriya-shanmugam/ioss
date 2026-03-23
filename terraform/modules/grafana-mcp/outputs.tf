output "release_name" {
  description = "The name of the deployed Grafana MCP Helm release."
  value       = helm_release.grafana_mcp.name
}

output "namespace" {
  description = "The namespace where Grafana MCP is deployed."
  value       = helm_release.grafana_mcp.namespace
}

