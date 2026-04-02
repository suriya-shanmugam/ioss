resource "aws_ecr_repository" "agent" {
  name                 = "ioss-agent"
  image_tag_mutability = "MUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "docker_image" "agent" {
  name = "${aws_ecr_repository.agent.repository_url}:latest"

  build {
    context    = var.agent_source_path
    dockerfile = "Dockerfile"
    platform   = "linux/amd64"
  }

  triggers = {
    dir_sha1 = sha1(join("", [
      for f in fileset(var.agent_source_path, "**") :
      filesha1("${var.agent_source_path}/${f}")
      if !endswith(f, ".tfstate") && !startswith(f, ".terraform/") && !strcontains(f, "__pycache__")
    ]))
  }
}

resource "docker_registry_image" "agent_push" {
  name          = docker_image.agent.name
  keep_remotely = false

  triggers = {
    image_sha1 = docker_image.agent.repo_digest
  }
}

locals {
  # Pin by digest so the Deployment pod template changes when a new image is pushed to :latest
  ioss_agent_image = "${aws_ecr_repository.agent.repository_url}@${docker_registry_image.agent_push.sha256_digest}"
}

resource "kubernetes_config_map" "ioss_agent" {
  metadata {
    name      = "ioss-agent-config"
    namespace = var.namespace
    labels = {
      app = "ioss-agent"
    }
  }

  data = {
    SUPERVISOR_MODEL       = var.supervisor_model
    WORKER_MODEL           = var.worker_model
    MODEL_TEMPERATURE      = var.model_temperature
    LOG_SERVICE_NAME       = var.log_service_name
    LOG_QUERY_LIMIT        = var.log_query_limit
    LOG_LEVEL              = var.log_level
    REMEDIATION_NAMESPACE  = var.remediation_namespace
  }
}

locals {
  secret_string_data = {
    GOOGLE_API_KEY            = var.google_api_key
    GRAFANA_MCP_URL           = var.grafana_mcp_url
    KUBERNETES_MCP_URL        = var.kubernetes_mcp_url
    LOKI_DATASOURCE_UID       = var.loki_datasource_uid
    PROMETHEUS_DATASOURCE_UID = var.prometheus_datasource_uid
  }
}

resource "kubernetes_secret" "ioss_agent" {
  metadata {
    name      = "ioss-agent-secrets"
    namespace = var.namespace
    labels = {
      app = "ioss-agent"
    }
  }

  type = "Opaque"

  data = local.secret_string_data
}

resource "kubernetes_service" "ioss_agent" {
  metadata {
    name      = "ioss-agent"
    namespace = var.namespace
    labels = {
      app = "ioss-agent"
    }
  }

  spec {
    type = "ClusterIP"
    selector = {
      app = "ioss-agent"
    }
    port {
      name        = "http"
      port        = 8000
      target_port = "http"
      protocol    = "TCP"
    }
  }
}

resource "kubernetes_deployment" "ioss_agent" {
  metadata {
    name      = "ioss-agent"
    namespace = var.namespace
    labels = {
      app     = "ioss-agent"
      version = "v1"
    }
  }

  spec {
    replicas = var.replicas

    selector {
      match_labels = {
        app = "ioss-agent"
      }
    }

    template {
      metadata {
        labels = {
          app     = "ioss-agent"
          version = "v1"
        }
      }

      spec {
        container {
          name  = "ioss-agent"
          image = local.ioss_agent_image

          image_pull_policy = "Always"

          port {
            name           = "http"
            container_port = 8000
            protocol       = "TCP"
          }

          env_from {
            config_map_ref {
              name = kubernetes_config_map.ioss_agent.metadata[0].name
            }
          }

          env {
            name = "GOOGLE_API_KEY"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "GOOGLE_API_KEY"
              }
            }
          }

          env {
            name = "GRAFANA_MCP_URL"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "GRAFANA_MCP_URL"
              }
            }
          }

          env {
            name = "LOKI_DATASOURCE_UID"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "LOKI_DATASOURCE_UID"
              }
            }
          }

          env {
            name = "PROMETHEUS_DATASOURCE_UID"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "PROMETHEUS_DATASOURCE_UID"
              }
            }
          }

          env {
            name = "KUBERNETES_MCP_URL"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "KUBERNETES_MCP_URL"
              }
            }
          }

          resources {
            requests = {
              memory = "256Mi"
              cpu    = "100m"
            }
            limits = {
              memory = "512Mi"
              cpu    = "500m"
            }
          }

          liveness_probe {
            http_get {
              path = "/"
              port = "http"
            }
            initial_delay_seconds = 30
            period_seconds        = 10
            timeout_seconds       = 5
            failure_threshold     = 3
          }

          readiness_probe {
            http_get {
              path = "/health"
              port = "http"
            }
            initial_delay_seconds = 10
            period_seconds        = 5
            timeout_seconds       = 3
            failure_threshold     = 3
          }
        }
      }
    }
  }

  depends_on = [docker_registry_image.agent_push]
}

resource "kubernetes_ingress_v1" "ioss_agent" {
  count = var.create_public_ingress ? 1 : 0

  metadata {
    name      = "ioss-agent-ingress"
    namespace = var.namespace
    annotations = {
      "alb.ingress.kubernetes.io/scheme"      = "internet-facing"
      "alb.ingress.kubernetes.io/target-type" = "ip"
    }
  }

  spec {
    ingress_class_name = "alb"

    rule {
      http {
        path {
          path      = "/"
          path_type = "Prefix"

          backend {
            service {
              name = kubernetes_service.ioss_agent.metadata[0].name
              port {
                number = 8000
              }
            }
          }
        }
      }
    }
  }

  wait_for_load_balancer = true

  depends_on = [
    kubernetes_service.ioss_agent,
    kubernetes_deployment.ioss_agent
  ]
}
