terraform {
  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
  }
}

resource "helm_release" "grafana_mcp" {
  name             = "my-release"
  repository       = "https://grafana.github.io/helm-charts"
  chart            = "grafana-mcp"
  namespace        = var.namespace
  create_namespace = true
  atomic           = true
  timeout          = 300

  set {
    name  = "grafana.apiKey"
    value = var.grafana_mcp_api_key
  }
  set {
    name  = "grafana.url"
    value = var.grafana_mcp_url
  }
}
