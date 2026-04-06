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
    context    = dirname(var.agent_source_path)
    dockerfile = "ioss-agent/Dockerfile"
    platform   = "linux/amd64"
  }

  triggers = {
    dir_sha1 = sha1(
      join(
        "",
        concat(
          [for f in local.agent_hash_files : filesha1("${var.agent_source_path}/${f}")],
          [for f in local.common_hash_files : filesha1("${local.common_source_path}/${f}")],
          [for f in local.workflow_hash_files : filesha1("${local.workflow_source_path}/${f}")]
        )
      )
    )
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
  common_source_path   = "${dirname(var.agent_source_path)}/ioss-common"
  workflow_source_path = "${dirname(var.agent_source_path)}/ioss-agent-workflow"
  agent_hash_files = concat(
    sort(tolist(fileset(var.agent_source_path, "**/*.py"))),
    sort(tolist(fileset(var.agent_source_path, "requirements*.txt"))),
    sort(tolist(fileset(var.agent_source_path, "Dockerfile"))),
  )
  common_hash_files = sort(tolist(fileset(local.common_source_path, "**/*.py")))
  workflow_hash_files = concat(
    sort(tolist(fileset(local.workflow_source_path, "**/*.py"))),
    sort(tolist(fileset(local.workflow_source_path, "**/*.yaml"))),
    sort(tolist(fileset(local.workflow_source_path, "**/*.md"))),
    sort(tolist(fileset(local.workflow_source_path, "requirements*.txt"))),
  )
  # Pin by digest so the Deployment pod template changes when a new image is pushed to :latest
  ioss_agent_image = "${aws_ecr_repository.agent.repository_url}@${docker_registry_image.agent_push.sha256_digest}"
}

resource "aws_iam_role" "ioss_agent_queue_worker_role" {
  name = "ioss-agent-queue-worker-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRoleWithWebIdentity"
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${replace(var.oidc_provider_url, "https://", "")}:sub" : "system:serviceaccount:${var.namespace}:ioss-agent-queue-worker-service-account"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "ioss_agent_queue_worker_policy" {
  name = "ioss-agent-queue-worker-access"
  role = aws_iam_role.ioss_agent_queue_worker_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:ChangeMessageVisibility",
          "sqs:GetQueueAttributes"
        ]
        Resource = [
          var.agent_work_queue_arn
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage"
        ]
        Resource = [
          var.agent_results_queue_arn
        ]
      }
    ]
  })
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
    SUPERVISOR_MODEL      = var.supervisor_model
    WORKER_MODEL          = var.worker_model
    MODEL_TEMPERATURE     = var.model_temperature
    LOG_SERVICE_NAME      = var.log_service_name
    LOG_QUERY_LIMIT       = var.log_query_limit
    LOG_LEVEL             = var.log_level
    REMEDIATION_NAMESPACE = var.remediation_namespace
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

resource "kubernetes_service_account" "ioss_agent_queue_worker" {
  metadata {
    name      = "ioss-agent-queue-worker-service-account"
    namespace = var.namespace
    annotations = {
      "eks.amazonaws.com/role-arn" = aws_iam_role.ioss_agent_queue_worker_role.arn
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

resource "kubernetes_deployment" "ioss_agent_queue_worker" {
  metadata {
    name      = "ioss-agent-queue-worker"
    namespace = var.namespace
    labels = {
      app     = "ioss-agent-queue-worker"
      version = "v1"
    }
  }

  spec {
    replicas = 1

    selector {
      match_labels = {
        app = "ioss-agent-queue-worker"
      }
    }

    template {
      metadata {
        labels = {
          app     = "ioss-agent-queue-worker"
          version = "v1"
        }
      }

      spec {
        service_account_name = kubernetes_service_account.ioss_agent_queue_worker.metadata[0].name
        container {
          name    = "ioss-agent-queue-worker"
          image   = local.ioss_agent_image
          command = ["python", "queue_worker.py"]

          image_pull_policy = "Always"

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

          env {
            name  = "AWS_REGION"
            value = var.region
          }

          env {
            name  = "SQS_AGENT_WORK_QUEUE_URL"
            value = var.agent_work_queue_url
          }

          env {
            name  = "SQS_AGENT_RESULTS_QUEUE_URL"
            value = var.agent_results_queue_url
          }

          env {
            name  = "SQS_WAIT_TIME_SECONDS"
            value = "20"
          }

          env {
            name  = "SQS_VISIBILITY_TIMEOUT_SECONDS"
            value = "120"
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
