terraform {
  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.23"
    }
  }
}

resource "helm_release" "kubernetes_mcp" {
  name                = "kubernetes-mcp-server"
  repository          = "oci://ghcr.io/containers/charts"
  chart               = "kubernetes-mcp-server"
  namespace           = var.namespace
  atomic              = true
  timeout             = 300
  repository_username = var.ghcr_username != "" ? var.ghcr_username : null
  repository_password = var.ghcr_token != "" ? var.ghcr_token : null

  # Example values; adjust names to match the chart’s values.yaml
  # 1) HTTP mode / port
  set {
    name  = "server.port"
    value = "8001"
  }

  # 2) Read-only and safety flags
  set {
    name  = "server.readOnly"
    value = var.read_only ? "true" : "false"
  }

  set {
    name  = "server.disableDestructive"
    value = var.disable_destructive ? "true" : "false"
  }

  # The chart templates require an ingress hostname when ingress is enabled.
  # Disable ingress by default to avoid this hard requirement.
  set {
    name  = "ingress.enabled"
    value = "false"
  }

  # 3) Toolsets (if the chart exposes them as a list)
  dynamic "set" {
    for_each = var.toolsets
    content {
      name  = "server.toolsets[${set.key}]"
      value = set.value
    }
  }
}

resource "kubernetes_cluster_role_v1" "kubernetes_mcp_read" {
  metadata {
    name = "kubernetes-mcp-server-read"
  }

  rule {
    api_groups = [""]
    resources  = ["pods", "pods/log", "events", "namespaces", "nodes", "configmaps", "services"]
    verbs      = ["get", "list", "watch"]
  }

  rule {
    api_groups = ["apps"]
    resources  = ["deployments", "replicasets", "statefulsets", "daemonsets"]
    verbs      = ["get", "list", "watch"]
  }
}

resource "kubernetes_cluster_role_binding_v1" "kubernetes_mcp_read" {
  metadata {
    name = "kubernetes-mcp-server-read"
  }

  subject {
    kind      = "ServiceAccount"
    name      = "kubernetes-mcp-server"
    namespace = var.namespace
  }

  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "ClusterRole"
    name      = kubernetes_cluster_role_v1.kubernetes_mcp_read.metadata[0].name
  }

  depends_on = [
    helm_release.kubernetes_mcp
  ]
}