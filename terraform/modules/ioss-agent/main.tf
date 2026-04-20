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
  agent_default_models = {
    gemini = {
      supervisor = "gemini-2.5-flash"
      specialist = "gemini-2.5-flash"
    }
    openai = {
      supervisor = "gpt-5.4"
      specialist = "gpt-5.4-mini"
    }
  }
  agent_models = local.agent_default_models[var.agent_provider]
  agent_runtime_config_default = {
    supervisor = {
      provider        = var.agent_provider
      model           = local.agent_models.supervisor
      temperature     = 0
      max_retries     = 3
      recursion_limit = 10
    }
    remediation_planner = {
      provider        = var.agent_provider
      model           = local.agent_models.supervisor
      temperature     = 0
      max_retries     = 3
      recursion_limit = 10
    }
    remediation_reporter = {
      provider        = var.agent_provider
      model           = local.agent_models.specialist
      temperature     = 0
      max_retries     = 3
      recursion_limit = 10
    }
    kubernetes_agent = {
      provider        = var.agent_provider
      model           = local.agent_models.specialist
      temperature     = 0
      max_retries     = 3
      recursion_limit = 10
    }
    logs_agent = {
      provider        = var.agent_provider
      model           = local.agent_models.specialist
      temperature     = 0
      max_retries     = 3
      recursion_limit = 10
    }
    metrics_agent = {
      provider        = var.agent_provider
      model           = local.agent_models.specialist
      temperature     = 0
      max_retries     = 3
      recursion_limit = 10
    }
  }
  agent_runtime_config_effective = coalesce(
    var.agent_runtime_config,
    local.agent_runtime_config_default,
  )
  agent_config_data = {
    AGENT_RUNTIME_CONFIG_PATH = "/etc/ioss-agent/agent-runtime-config.yaml"
    LOG_SERVICE_NAME          = var.log_service_name
    LOG_QUERY_LIMIT           = var.log_query_limit
    LOG_LEVEL                 = var.log_level
    REMEDIATION_NAMESPACE     = var.remediation_namespace
  }
  agent_runtime_config_yaml = yamlencode(local.agent_runtime_config_effective)
  pod_rollout_annotations = {
    "checksum/ioss-agent-config"         = sha256(jsonencode(local.agent_config_data))
    "checksum/ioss-agent-runtime-config" = sha256(local.agent_runtime_config_yaml)
    "checksum/ioss-agent-secrets"        = sha256(jsonencode(local.secret_string_data))
  }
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

  data = local.agent_config_data
}

resource "kubernetes_config_map" "ioss_agent_runtime" {
  metadata {
    name      = "ioss-agent-runtime-config"
    namespace = var.namespace
    labels = {
      app = "ioss-agent"
    }
  }

  data = {
    "agent-runtime-config.yaml" = local.agent_runtime_config_yaml
  }
}

locals {
  secret_string_data = {
    GOOGLE_API_KEY            = var.google_api_key
    OPENAI_API_KEY            = var.openai_api_key
    GRAFANA_MCP_URL           = var.grafana_mcp_url
    KUBERNETES_MCP_URL        = var.kubernetes_mcp_url
    LOKI_DATASOURCE_UID       = var.loki_datasource_uid
    PROMETHEUS_DATASOURCE_UID = var.prometheus_datasource_uid
    LANGFUSE_PUBLIC_KEY       = var.langfuse_public_key
    LANGFUSE_SECRET_KEY       = var.langfuse_secret_key
    LANGFUSE_BASE_URL         = var.langfuse_base_url
    LANGFUSE_PROJECT_ID       = var.langfuse_project_id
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

resource "kubernetes_service_account" "ioss_agent_queue_worker" {
  metadata {
    name      = "ioss-agent-queue-worker-service-account"
    namespace = var.namespace
    annotations = {
      "eks.amazonaws.com/role-arn" = aws_iam_role.ioss_agent_queue_worker_role.arn
    }
  }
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
        annotations = local.pod_rollout_annotations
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
            name = "OPENAI_API_KEY"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "OPENAI_API_KEY"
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
            name = "LANGFUSE_PUBLIC_KEY"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "LANGFUSE_PUBLIC_KEY"
              }
            }
          }

          env {
            name = "LANGFUSE_SECRET_KEY"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "LANGFUSE_SECRET_KEY"
              }
            }
          }

          env {
            name = "LANGFUSE_BASE_URL"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "LANGFUSE_BASE_URL"
              }
            }
          }

          env {
            name = "LANGFUSE_PROJECT_ID"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.ioss_agent.metadata[0].name
                key  = "LANGFUSE_PROJECT_ID"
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
            name  = "OTEL_EXPORTER_OTLP_ENDPOINT"
            value = var.otlp_endpoint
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
            value = "600"
          }

          volume_mount {
            name       = "agent-runtime-config"
            mount_path = "/etc/ioss-agent"
            read_only  = true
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

        volume {
          name = "agent-runtime-config"

          config_map {
            name = kubernetes_config_map.ioss_agent_runtime.metadata[0].name
          }
        }
      }
    }
  }

  depends_on = [docker_registry_image.agent_push]
}
