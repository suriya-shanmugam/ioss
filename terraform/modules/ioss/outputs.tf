data "kubernetes_ingress_v1" "main" {
  metadata {
    name      = "main-ingress"
    namespace = var.namespace
  }

  depends_on = [kubernetes_manifest.ingress]
}

output "frontend_public_url" {
  description = "Public URL to access the IOSS Application"
  value       = "http://${data.kubernetes_ingress_v1.main.status[0].load_balancer[0].ingress[0].hostname}"
}
