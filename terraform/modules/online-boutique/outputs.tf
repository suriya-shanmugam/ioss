output "online_boutique_namespace" {
  description = "The namespace online boutique is deployed into"
  value       = helm_release.online_boutique.namespace
}
