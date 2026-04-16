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
  create_namespace    = true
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
    resources = [
      "pods",
      "pods/log",
      "events",
      "namespaces",
      "nodes",
      "configmaps",
      "services",
      "persistentvolumeclaims",
    ]
    verbs = ["get", "list", "watch"]
  }

  rule {
    api_groups = ["apps"]
    resources  = ["deployments", "replicasets", "statefulsets", "daemonsets"]
    verbs      = ["get", "list", "watch"]
  }

  rule {
    api_groups = ["metrics.k8s.io"]
    resources  = ["nodes", "pods"]
    verbs      = ["get", "list"]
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

# Namespace-scoped write access for remediation (e.g. online-boutique only).
# Requires the namespace to exist before apply (root module should depend_on online-boutique).
resource "kubernetes_role_v1" "kubernetes_mcp_remediate" {
  count = var.remediation_namespace != "" ? 1 : 0

  metadata {
    name      = "kubernetes-mcp-server-remediate"
    namespace = var.remediation_namespace
  }

  rule {
    api_groups = [""]
    resources  = ["pods"]
    verbs      = ["get", "list", "watch", "delete", "patch"]
  }

  rule {
    api_groups = [""]
    resources  = ["pods/exec"]
    verbs      = ["create"]
  }

  rule {
    api_groups = [""]
    resources  = ["configmaps", "services"]
    verbs      = ["get", "list", "watch", "patch", "update"]
  }

  rule {
    api_groups = ["apps"]
    resources  = ["deployments", "replicasets", "statefulsets", "daemonsets"]
    verbs      = ["get", "list", "watch", "patch", "update"]
  }

  rule {
    api_groups = ["apps"]
    resources  = ["deployments/scale", "statefulsets/scale", "replicasets/scale"]
    verbs      = ["get", "patch", "update"]
  }

  rule {
    api_groups = ["autoscaling"]
    resources  = ["horizontalpodautoscalers"]
    verbs      = ["get", "list", "watch", "patch", "update"]
  }

  depends_on = [
    helm_release.kubernetes_mcp
  ]
}

resource "kubernetes_role_binding_v1" "kubernetes_mcp_remediate" {
  count = var.remediation_namespace != "" ? 1 : 0

  metadata {
    name      = "kubernetes-mcp-server-remediate"
    namespace = var.remediation_namespace
  }

  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "Role"
    name      = kubernetes_role_v1.kubernetes_mcp_remediate[0].metadata[0].name
  }

  subject {
    kind      = "ServiceAccount"
    name      = "kubernetes-mcp-server"
    namespace = var.namespace
  }

  depends_on = [
    helm_release.kubernetes_mcp,
    kubernetes_role_v1.kubernetes_mcp_remediate
  ]
}
