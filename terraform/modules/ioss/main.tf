# ----------------------------------------Backend -----------------------------------
data "cloudflare_zone" "ioss" {
  name = var.cloudflare_zone_name
}

locals {
  cognito_domain_prefix = substr("${var.cloudflare_ioss_subdomain}-auth", 0, 63)
  cognito_domain_host   = "${local.cognito_domain_prefix}.auth.${var.region}.amazoncognito.com"
  common_source_path    = "${dirname(var.backend_source_path)}/ioss-common"
  backend_hash_files = concat(
    sort(tolist(fileset(var.backend_source_path, "**/*.py"))),
    sort(tolist(fileset(var.backend_source_path, "requirements*.txt"))),
    sort(tolist(fileset(var.backend_source_path, "Dockerfile"))),
  )
  common_hash_files    = sort(tolist(fileset(local.common_source_path, "**/*.py")))
  backend_image        = "${aws_ecr_repository.backend.repository_url}@${docker_registry_image.backend_push.sha256_digest}"
  frontend_image       = "${aws_ecr_repository.frontend.repository_url}@${docker_registry_image.frontend_push.sha256_digest}"
  resource_name_prefix = replace(var.ioss_hostname, ".", "-")
  redis_url            = "redis://redis-service.${var.namespace}.svc.cluster.local:6379/0"
}

resource "aws_acm_certificate" "ioss" {
  domain_name       = var.ioss_hostname
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "cloudflare_record" "certificate_validation" {
  for_each = {
    for option in aws_acm_certificate.ioss.domain_validation_options :
    option.domain_name => {
      name  = trimsuffix(option.resource_record_name, ".")
      type  = option.resource_record_type
      value = trimsuffix(option.resource_record_value, ".")
    }
  }

  zone_id = data.cloudflare_zone.ioss.id
  name    = each.value.name
  type    = each.value.type
  content = each.value.value
  ttl     = 1
  proxied = false

  allow_overwrite = true
}

resource "aws_acm_certificate_validation" "ioss" {
  certificate_arn = aws_acm_certificate.ioss.arn

  validation_record_fqdns = [
    for record in cloudflare_record.certificate_validation : record.hostname
  ]
}

resource "aws_ses_domain_identity" "ioss" {
  domain = var.cloudflare_zone_name
}

resource "cloudflare_record" "ses_verification" {
  zone_id = data.cloudflare_zone.ioss.id
  name    = "_amazonses.${var.cloudflare_zone_name}"
  type    = "TXT"
  content = aws_ses_domain_identity.ioss.verification_token
  ttl     = 1
  proxied = false

  allow_overwrite = true
}

resource "aws_ses_domain_dkim" "ioss" {
  domain = aws_ses_domain_identity.ioss.domain
}

resource "cloudflare_record" "ses_dkim" {
  for_each = {
    token_0 = 0
    token_1 = 1
    token_2 = 2
  }

  zone_id = data.cloudflare_zone.ioss.id
  name    = "${aws_ses_domain_dkim.ioss.dkim_tokens[each.value]}._domainkey.${var.cloudflare_zone_name}"
  type    = "CNAME"
  content = "${aws_ses_domain_dkim.ioss.dkim_tokens[each.value]}.dkim.amazonses.com"
  ttl     = 1
  proxied = false

  allow_overwrite = true
}

resource "aws_cognito_user_pool" "ioss" {
  name           = "ioss-${replace(var.ioss_hostname, ".", "-")}"
  user_pool_tier = "LITE"

  auto_verified_attributes = ["email"]

  alias_attributes = ["email"]

  schema {
    attribute_data_type = "String"
    mutable             = true
    name                = "email"
    required            = true

    string_attribute_constraints {
      min_length = 0
      max_length = 2048
    }
  }

  schema {
    attribute_data_type = "String"
    mutable             = true
    name                = "name"
    required            = false

    string_attribute_constraints {
      min_length = 0
      max_length = 2048
    }
  }
}

resource "aws_cognito_identity_provider" "google" {
  user_pool_id  = aws_cognito_user_pool.ioss.id
  provider_name = "Google"
  provider_type = "Google"

  provider_details = {
    authorize_scopes = "email openid profile"
    client_id        = var.cognito_google_client_id
    client_secret    = var.cognito_google_client_secret
  }

  attribute_mapping = {
    email    = "email"
    name     = "name"
    username = "sub"
  }

  lifecycle {
    ignore_changes = [provider_details]
  }
}

resource "aws_cognito_user_pool_client" "frontend" {
  name         = "ioss-frontend"
  user_pool_id = aws_cognito_user_pool.ioss.id

  allowed_oauth_flows                  = ["code"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = ["email", "openid", "profile"]
  callback_urls                        = ["https://${var.ioss_hostname}/"]
  logout_urls                          = ["https://${var.ioss_hostname}/"]
  generate_secret                      = false
  supported_identity_providers         = ["Google"]

  prevent_user_existence_errors = "ENABLED"

  depends_on = [aws_cognito_identity_provider.google]
}

resource "aws_cognito_user_pool_domain" "ioss" {
  domain       = local.cognito_domain_prefix
  user_pool_id = aws_cognito_user_pool.ioss.id
}

# 1. Create the DynamoDB Table
resource "aws_dynamodb_table" "incidents" {
  name         = "Incidents"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "incident_id"

  # 1. Main Table Attributes
  attribute {
    name = "incident_id"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  attribute {
    name = "created_at"
    type = "S"
  }

  # 2. Global Secondary Index (StatusIndex)
  global_secondary_index {
    name            = "StatusIndex"
    projection_type = "ALL"

    key_schema {
      attribute_name = "status"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "created_at"
      key_type       = "RANGE"
    }
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_dynamodb_table" "users" {
  name         = "Users"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"

  attribute {
    name = "user_id"
    type = "S"
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_dynamodb_table" "teams" {
  name         = "Teams"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "team_id"

  attribute {
    name = "team_id"
    type = "S"
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_dynamodb_table" "team_memberships" {
  name         = "TeamMemberships"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "team_id"
  range_key    = "user_id"

  attribute {
    name = "team_id"
    type = "S"
  }

  attribute {
    name = "user_id"
    type = "S"
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_dynamodb_table" "grafana_alert_catalog" {
  name         = "GrafanaAlertCatalog"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "alert_key"

  attribute {
    name = "alert_key"
    type = "S"
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_dynamodb_table" "alert_ownerships" {
  name         = "AlertOwnerships"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "alert_key"
  range_key    = "team_id"

  attribute {
    name = "alert_key"
    type = "S"
  }

  attribute {
    name = "team_id"
    type = "S"
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_dynamodb_table" "incident_steps" {
  name         = "IncidentSteps"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "step_id"

  attribute {
    name = "step_id"
    type = "S"
  }

  attribute {
    name = "incident_id"
    type = "S"
  }

  global_secondary_index {
    name            = "IncidentIdIndex"
    projection_type = "ALL"

    key_schema {
      attribute_name = "incident_id"
      key_type       = "HASH"
    }
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_dynamodb_table" "incident_step_attempts" {
  name         = "IncidentStepAttempts"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "step_id"
  range_key    = "attempt"

  attribute {
    name = "step_id"
    type = "S"
  }

  attribute {
    name = "attempt"
    type = "N"
  }

  attribute {
    name = "incident_id"
    type = "S"
  }

  attribute {
    name = "created_at"
    type = "S"
  }

  global_secondary_index {
    name            = "IncidentIdIndex"
    projection_type = "ALL"

    key_schema {
      attribute_name = "incident_id"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "created_at"
      key_type       = "RANGE"
    }
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
}

resource "aws_sqs_queue" "incident_notifications_dlq" {
  name = "${local.resource_name_prefix}-incident-notifications-dlq"
}

resource "aws_sqs_queue" "incident_notifications" {
  name                       = "${local.resource_name_prefix}-incident-notifications"
  visibility_timeout_seconds = 120
  message_retention_seconds  = 1209600

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.incident_notifications_dlq.arn
    maxReceiveCount     = 5
  })
}

resource "aws_sqs_queue" "agent_results_dlq" {
  name = "${local.resource_name_prefix}-agent-results-dlq"
}

resource "aws_sqs_queue" "agent_work" {
  name                       = "${local.resource_name_prefix}-agent-work"
  visibility_timeout_seconds = 120
  message_retention_seconds  = 1209600
}

resource "aws_sqs_queue" "agent_results" {
  name                       = "${local.resource_name_prefix}-agent-results"
  visibility_timeout_seconds = 120
  message_retention_seconds  = 1209600

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.agent_results_dlq.arn
    maxReceiveCount     = 5
  })
}

# 2. Create an IAM Role for the Backend Pod
resource "aws_iam_role" "backend_dynamo_role" {
  name = "backend-dynamo-access-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRoleWithWebIdentity"
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${replace(var.oidc_provider_url, "https://", "")}:sub" : "system:serviceaccount:${var.namespace}:backend-service-account"
        }
      }
    }]
  })
}

# 3. Attach DynamoDB Permissions to that Role
resource "aws_iam_role_policy" "backend_dynamo_policy" {
  name = "backend-dynamo-access"
  role = aws_iam_role.backend_dynamo_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:BatchWriteItem",
          "dynamodb:DeleteItem",
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:UpdateItem",
          "dynamodb:TransactWriteItems",
          "dynamodb:Query",
          "dynamodb:Scan"
        ]
        # Reference the table created above
        Resource = [
          aws_dynamodb_table.incidents.arn,
          "${aws_dynamodb_table.incidents.arn}/index/*", # Required for GSI access
          aws_dynamodb_table.incident_steps.arn,
          "${aws_dynamodb_table.incident_steps.arn}/index/*",
          aws_dynamodb_table.incident_step_attempts.arn,
          "${aws_dynamodb_table.incident_step_attempts.arn}/index/*",
          aws_dynamodb_table.users.arn,
          aws_dynamodb_table.teams.arn,
          aws_dynamodb_table.team_memberships.arn,
          aws_dynamodb_table.grafana_alert_catalog.arn,
          aws_dynamodb_table.alert_ownerships.arn,
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage",
        ]
        Resource = [
          aws_sqs_queue.incident_notifications.arn,
          aws_sqs_queue.agent_work.arn,
        ]
      }
    ]
  })
}

resource "aws_iam_role" "worker_notifications_role" {
  name = "backend-notification-worker-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRoleWithWebIdentity"
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${replace(var.oidc_provider_url, "https://", "")}:sub" : "system:serviceaccount:${var.namespace}:backend-notification-worker-service-account"
        }
      }
    }]
  })
}

resource "aws_iam_role" "worker_agent_results_role" {
  name = "backend-agent-results-worker-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRoleWithWebIdentity"
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${replace(var.oidc_provider_url, "https://", "")}:sub" : "system:serviceaccount:${var.namespace}:backend-agent-results-worker-service-account"
        }
      }
    }]
  })
}

resource "aws_iam_role" "worker_agent_scheduler_role" {
  name = "backend-agent-scheduler-worker-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRoleWithWebIdentity"
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "${replace(var.oidc_provider_url, "https://", "")}:sub" : "system:serviceaccount:${var.namespace}:backend-agent-scheduler-worker-service-account"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "worker_notifications_policy" {
  name = "backend-notification-worker-access"
  role = aws_iam_role.worker_notifications_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:Query",
          "dynamodb:UpdateItem",
          "dynamodb:Scan"
        ]
        Resource = [
          aws_dynamodb_table.incidents.arn,
          aws_dynamodb_table.incident_steps.arn,
          "${aws_dynamodb_table.incident_steps.arn}/index/*",
          aws_dynamodb_table.incident_step_attempts.arn,
          "${aws_dynamodb_table.incident_step_attempts.arn}/index/*",
          aws_dynamodb_table.alert_ownerships.arn,
          aws_dynamodb_table.teams.arn,
          aws_dynamodb_table.users.arn,
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:ChangeMessageVisibility",
          "sqs:GetQueueAttributes"
        ]
        Resource = [
          aws_sqs_queue.incident_notifications.arn,
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "ses:SendEmail",
          "ses:SendRawEmail"
        ]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role_policy" "worker_agent_results_policy" {
  name = "backend-agent-results-worker-access"
  role = aws_iam_role.worker_agent_results_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:UpdateItem",
          "dynamodb:TransactWriteItems",
          "dynamodb:Query",
          "dynamodb:Scan"
        ]
        Resource = [
          aws_dynamodb_table.incidents.arn,
          aws_dynamodb_table.incident_steps.arn,
          "${aws_dynamodb_table.incident_steps.arn}/index/*",
          aws_dynamodb_table.incident_step_attempts.arn,
          "${aws_dynamodb_table.incident_step_attempts.arn}/index/*",
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:ChangeMessageVisibility",
          "sqs:GetQueueAttributes"
        ]
        Resource = [
          aws_sqs_queue.agent_results.arn,
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage",
        ]
        Resource = [
          aws_sqs_queue.agent_work.arn,
        ]
      }
    ]
  })
}

resource "aws_iam_role_policy" "worker_agent_scheduler_policy" {
  name = "backend-agent-scheduler-worker-access"
  role = aws_iam_role.worker_agent_scheduler_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:Query",
          "dynamodb:UpdateItem",
          "dynamodb:TransactWriteItems",
          "dynamodb:Scan"
        ]
        Resource = [
          aws_dynamodb_table.incidents.arn,
          aws_dynamodb_table.incident_steps.arn,
          "${aws_dynamodb_table.incident_steps.arn}/index/*",
          aws_dynamodb_table.incident_step_attempts.arn,
          "${aws_dynamodb_table.incident_step_attempts.arn}/index/*",
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage",
        ]
        Resource = [
          aws_sqs_queue.agent_work.arn,
        ]
      }
    ]
  })
}

# Creating ALB

module "lb_role" {
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts"
  version = "~> 6.0"

  name = "eks-alb-controller-role"

  attach_load_balancer_controller_policy = true

  oidc_providers = {
    main = {
      provider_arn               = var.oidc_provider_arn
      namespace_service_accounts = ["kube-system:aws-load-balancer-controller"]
    }
  }
}

resource "helm_release" "alb_controller" {
  name       = "aws-load-balancer-controller"
  repository = "https://aws.github.io/eks-charts"
  chart      = "aws-load-balancer-controller"
  namespace  = "kube-system"

  set {
    name  = "clusterName"
    value = var.cluster_name
  }

  set {
    name  = "serviceAccount.create"
    value = "true"
  }

  set {
    name  = "serviceAccount.name"
    value = "aws-load-balancer-controller"
  }

  set {
    name  = "serviceAccount.annotations.eks\\.amazonaws\\.com/role-arn"
    value = module.lb_role.arn
  }

  set {
    name  = "vpcId"
    value = var.vpc_id
  }

  set {
    name  = "region"
    value = var.region
  }

  depends_on = [
    module.lb_role
  ]
}

# ---------------------------------------------------------
# Container Registry & Image Build
# ---------------------------------------------------------
resource "aws_ecr_repository" "backend" {
  name                 = "ioss-backend"
  image_tag_mutability = "MUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "docker_image" "backend" {
  name = "${aws_ecr_repository.backend.repository_url}:latest"

  build {
    context    = dirname(var.backend_source_path)
    dockerfile = "ioss-backend/Dockerfile"
    platform   = "linux/amd64"
  }

  triggers = {
    dir_sha1 = sha1(
      join(
        "",
        concat(
          [for f in local.backend_hash_files : filesha1("${var.backend_source_path}/${f}")],
          [for f in local.common_hash_files : filesha1("${local.common_source_path}/${f}")]
        )
      )
    )
  }
}

resource "docker_registry_image" "backend_push" {
  name          = docker_image.backend.name
  keep_remotely = false

  triggers = {
    image_sha1 = docker_image.backend.repo_digest
  }
}

# ---------------------------------------------------------
# Kubernetes Deployment & Service
# ---------------------------------------------------------
resource "kubernetes_service_account" "backend" {
  metadata {
    name      = "backend-service-account"
    namespace = var.namespace
    annotations = {
      "eks.amazonaws.com/role-arn" = aws_iam_role.backend_dynamo_role.arn
    }
  }
}

resource "kubernetes_service_account" "backend_notification_worker" {
  metadata {
    name      = "backend-notification-worker-service-account"
    namespace = var.namespace
    annotations = {
      "eks.amazonaws.com/role-arn" = aws_iam_role.worker_notifications_role.arn
    }
  }
}

resource "kubernetes_service_account" "backend_agent_results_worker" {
  metadata {
    name      = "backend-agent-results-worker-service-account"
    namespace = var.namespace
    annotations = {
      "eks.amazonaws.com/role-arn" = aws_iam_role.worker_agent_results_role.arn
    }
  }
}

resource "kubernetes_service_account" "backend_agent_scheduler_worker" {
  metadata {
    name      = "backend-agent-scheduler-worker-service-account"
    namespace = var.namespace
    annotations = {
      "eks.amazonaws.com/role-arn" = aws_iam_role.worker_agent_scheduler_role.arn
    }
  }
}



# ---------------------------------------------------------
# Container Registry & Image Build (Frontend)
# ---------------------------------------------------------
resource "aws_ecr_repository" "frontend" {
  name                 = "ioss-frontend"
  image_tag_mutability = "MUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "docker_image" "frontend" {
  name = "${aws_ecr_repository.frontend.repository_url}:latest"

  build {
    context    = var.frontend_source_path
    dockerfile = "Dockerfile"
    platform   = "linux/amd64"
  }

  triggers = {
    dir_sha1 = sha1(join("", [for f in fileset(var.frontend_source_path, "**") : filesha1("${var.frontend_source_path}/${f}")]))
  }
}

resource "docker_registry_image" "frontend_push" {
  name          = docker_image.frontend.name
  keep_remotely = false

  triggers = {
    image_sha1 = docker_image.frontend.repo_digest
  }
}

resource "kubernetes_service" "redis" {
  metadata {
    name      = "redis-service"
    namespace = var.namespace
  }

  spec {
    selector = {
      app = "redis"
    }

    port {
      protocol    = "TCP"
      port        = 6379
      target_port = 6379
    }

    type = "ClusterIP"
  }
}

resource "kubernetes_deployment" "redis" {
  metadata {
    name      = "redis"
    namespace = var.namespace
  }

  spec {
    replicas = 1

    selector {
      match_labels = {
        app = "redis"
      }
    }

    template {
      metadata {
        labels = {
          app = "redis"
        }
      }

      spec {
        container {
          name  = "redis"
          image = "redis:7.2-alpine"

          args = [
            "redis-server",
            "--save",
            "",
            "--appendonly",
            "no",
          ]

          port {
            container_port = 6379
          }

          resources {
            requests = {
              cpu    = "100m"
              memory = "128Mi"
            }

            limits = {
              cpu    = "250m"
              memory = "256Mi"
            }
          }
        }
      }
    }
  }
}

# Backend Service
resource "kubernetes_service" "backend" {
  metadata {
    name      = "backend-service"
    namespace = var.namespace
  }
  spec {
    selector = {
      app = "backend"
    }
    port {
      protocol    = "TCP"
      port        = 80
      target_port = 9005
    }
    type = "NodePort"
  }
}

# Backend Deployment
resource "kubernetes_deployment" "backend" {
  metadata {
    name      = "backend-app"
    namespace = var.namespace
  }
  spec {
    replicas = var.backend_replicas
    selector {
      match_labels = {
        app = "backend"
      }
    }
    template {
      metadata {
        labels = {
          app = "backend"
        }
      }
      spec {
        service_account_name = kubernetes_service_account.backend.metadata[0].name
        container {
          name  = "backend"
          image = local.backend_image
          port {
            container_port = 9005
          }
          env {
            name  = "DYNAMODB_TABLE_NAME"
            value = aws_dynamodb_table.incidents.name
          }
          env {
            name  = "USERS_TABLE_NAME"
            value = aws_dynamodb_table.users.name
          }
          env {
            name  = "TEAMS_TABLE_NAME"
            value = aws_dynamodb_table.teams.name
          }
          env {
            name  = "TEAM_MEMBERSHIPS_TABLE_NAME"
            value = aws_dynamodb_table.team_memberships.name
          }
          env {
            name  = "GRAFANA_ALERT_CATALOG_TABLE_NAME"
            value = aws_dynamodb_table.grafana_alert_catalog.name
          }
          env {
            name  = "ALERT_OWNERSHIPS_TABLE_NAME"
            value = aws_dynamodb_table.alert_ownerships.name
          }
          env {
            name  = "INCIDENT_STEPS_TABLE_NAME"
            value = aws_dynamodb_table.incident_steps.name
          }
          env {
            name  = "INCIDENT_STEP_ATTEMPTS_TABLE_NAME"
            value = aws_dynamodb_table.incident_step_attempts.name
          }
          env {
            name  = "AWS_REGION"
            value = var.region
          }
          env {
            name  = "OTEL_EXPORTER_OTLP_ENDPOINT"
            value = var.otlp_endpoint
          }
          env {
            name  = "PYROSCOPE_SERVER_ADDRESS"
            value = var.pyroscope_endpoint
          }
          env {
            name  = "PYROSCOPE_APPLICATION_NAME"
            value = "ioss-backend"
          }
          env {
            name  = "PYROSCOPE_NAMESPACE"
            value = var.namespace
          }
          env {
            name  = "PYROSCOPE_CONTAINER_NAME"
            value = "backend"
          }
          env {
            name = "PYROSCOPE_POD_NAME"
            value_from {
              field_ref {
                field_path = "metadata.name"
              }
            }
          }
          env {
            name  = "HOST"
            value = "0.0.0.0"
          }
          env {
            name  = "PORT"
            value = "9005"
          }
          env {
            name  = "UVICORN_WORKERS"
            value = "2"
          }
          env {
            name  = "UVICORN_RELOAD"
            value = "false"
          }
          env {
            name  = "LOG_HEALTH_CHECKS"
            value = "true"
          }
          env {
            name  = "SLOW_REQUEST_LOG_THRESHOLD_MS"
            value = "250"
          }
          env {
            name  = "ROOT_PATH"
            value = "/api"
          }
          env {
            name  = "CORS_ORIGINS"
            value = "https://${var.ioss_hostname}"
          }
          env {
            name  = "COGNITO_REGION"
            value = var.region
          }
          env {
            name  = "COGNITO_USER_POOL_ID"
            value = aws_cognito_user_pool.ioss.id
          }
          env {
            name  = "COGNITO_USER_POOL_CLIENT_ID"
            value = aws_cognito_user_pool_client.frontend.id
          }
          env {
            name  = "GRAFANA_MCP_URL"
            value = var.grafana_url
          }
          env {
            name  = "GRAFANA_MCP_API_KEY"
            value = var.grafana_api_key
          }
          env {
            name  = "EMAIL_NOTIFICATIONS_ENABLED"
            value = tostring(var.email_notifications_enabled)
          }
          env {
            name  = "SLACK_NOTIFICATIONS_ENABLED"
            value = tostring(var.slack_notifications_enabled)
          }
          env {
            name  = "SLACK_BOT_TOKEN"
            value = var.slack_bot_token
          }
          env {
            name  = "NOTIFICATION_DELAY_SECONDS"
            value = tostring(var.notification_delay_seconds)
          }
          env {
            name  = "SQS_NOTIFICATION_QUEUE_URL"
            value = aws_sqs_queue.incident_notifications.id
          }
          env {
            name  = "SQS_AGENT_WORK_QUEUE_URL"
            value = aws_sqs_queue.agent_work.id
          }
          env {
            name  = "SQS_AGENT_RESULTS_QUEUE_URL"
            value = aws_sqs_queue.agent_results.id
          }
          env {
            name  = "AGENT_STEP_MAX_ATTEMPTS"
            value = "3"
          }
          env {
            name  = "REDIS_URL"
            value = local.redis_url
          }
          env {
            name  = "REDIS_STREAM_INCIDENT_EVENTS"
            value = "incident-events"
          }
          env {
            name  = "REDIS_STREAM_MAXLEN"
            value = "10000"
          }
          env {
            name  = "REDIS_PUBLISH_EVENTS_ENABLED"
            value = "true"
          }
          resources {
            requests = {
              cpu = "250m"
            }
          }
        }
      }
    }
  }
  depends_on = [
    docker_registry_image.backend_push,
    kubernetes_deployment.redis,
    kubernetes_service.redis,
  ]
}

resource "kubernetes_horizontal_pod_autoscaler_v2" "backend_hpa" {
  metadata {
    name      = "backend-app"
    namespace = var.namespace
  }

  spec {
    min_replicas = var.backend_replicas
    max_replicas = 5

    scale_target_ref {
      api_version = "apps/v1"
      kind        = "Deployment"
      name        = kubernetes_deployment.backend.metadata[0].name
    }

    metric {
      type = "Resource"
      resource {
        name = "cpu"
        target {
          type                = "Utilization"
          average_utilization = 80
        }
      }
    }
  }

  depends_on = [
    kubernetes_deployment.backend,
  ]
}

resource "kubernetes_deployment" "backend_notification_worker" {
  metadata {
    name      = "backend-notification-worker"
    namespace = var.namespace
  }
  spec {
    replicas = 1
    selector {
      match_labels = {
        app = "backend-notification-worker"
      }
    }
    template {
      metadata {
        labels = {
          app = "backend-notification-worker"
        }
      }
      spec {
        service_account_name = kubernetes_service_account.backend_notification_worker.metadata[0].name
        container {
          name    = "backend-notification-worker"
          image   = local.backend_image
          command = ["python", "-m", "app.workers.incident_notifications"]
          env {
            name  = "DYNAMODB_TABLE_NAME"
            value = aws_dynamodb_table.incidents.name
          }
          env {
            name  = "USERS_TABLE_NAME"
            value = aws_dynamodb_table.users.name
          }
          env {
            name  = "AWS_REGION"
            value = var.region
          }
          env {
            name  = "OTEL_EXPORTER_OTLP_ENDPOINT"
            value = var.otlp_endpoint
          }
          env {
            name  = "EMAIL_NOTIFICATIONS_ENABLED"
            value = tostring(var.email_notifications_enabled)
          }
          env {
            name  = "SLACK_NOTIFICATIONS_ENABLED"
            value = tostring(var.slack_notifications_enabled)
          }
          env {
            name  = "SLACK_BOT_TOKEN"
            value = var.slack_bot_token
          }
          env {
            name  = "EMAIL_PROVIDER"
            value = var.email_provider
          }
          env {
            name  = "FRONTEND_BASE_URL"
            value = "https://${var.ioss_hostname}"
          }
          env {
            name  = "AWS_SES_FROM_EMAIL"
            value = var.ses_from_email
          }
          env {
            name  = "AWS_SES_FROM_NAME"
            value = var.ses_from_name
          }
          env {
            name  = "SQS_NOTIFICATION_QUEUE_URL"
            value = aws_sqs_queue.incident_notifications.id
          }
          env {
            name  = "SQS_WAIT_TIME_SECONDS"
            value = "20"
          }
          env {
            name  = "SQS_VISIBILITY_TIMEOUT_SECONDS"
            value = "120"
          }
          env {
            name  = "NOTIFICATION_LEASE_SECONDS"
            value = tostring(var.notification_lease_seconds)
          }
        }
      }
    }
  }
  depends_on = [docker_registry_image.backend_push]
}

resource "kubernetes_deployment" "backend_agent_results_worker" {
  metadata {
    name      = "backend-agent-results-worker"
    namespace = var.namespace
  }
  spec {
    replicas = 1
    selector {
      match_labels = {
        app = "backend-agent-results-worker"
      }
    }
    template {
      metadata {
        labels = {
          app = "backend-agent-results-worker"
        }
      }
      spec {
        service_account_name = kubernetes_service_account.backend_agent_results_worker.metadata[0].name
        container {
          name    = "backend-agent-results-worker"
          image   = local.backend_image
          command = ["python", "-m", "app.workers.agent_results"]
          env {
            name  = "DYNAMODB_TABLE_NAME"
            value = aws_dynamodb_table.incidents.name
          }
          env {
            name  = "INCIDENT_STEPS_TABLE_NAME"
            value = aws_dynamodb_table.incident_steps.name
          }
          env {
            name  = "INCIDENT_STEP_ATTEMPTS_TABLE_NAME"
            value = aws_dynamodb_table.incident_step_attempts.name
          }
          env {
            name  = "AWS_REGION"
            value = var.region
          }
          env {
            name  = "OTEL_EXPORTER_OTLP_ENDPOINT"
            value = var.otlp_endpoint
          }
          env {
            name  = "SQS_AGENT_WORK_QUEUE_URL"
            value = aws_sqs_queue.agent_work.id
          }
          env {
            name  = "SQS_AGENT_RESULTS_QUEUE_URL"
            value = aws_sqs_queue.agent_results.id
          }
          env {
            name  = "SQS_WAIT_TIME_SECONDS"
            value = "20"
          }
          env {
            name  = "SQS_VISIBILITY_TIMEOUT_SECONDS"
            value = "120"
          }
          env {
            name  = "REDIS_URL"
            value = local.redis_url
          }
          env {
            name  = "REDIS_STREAM_INCIDENT_EVENTS"
            value = "incident-events"
          }
          env {
            name  = "REDIS_STREAM_MAXLEN"
            value = "10000"
          }
          env {
            name  = "REDIS_PUBLISH_EVENTS_ENABLED"
            value = "true"
          }
        }
      }
    }
  }
  depends_on = [
    docker_registry_image.backend_push,
    kubernetes_deployment.redis,
    kubernetes_service.redis,
  ]
}

resource "kubernetes_deployment" "backend_agent_scheduler_worker" {
  metadata {
    name      = "backend-agent-scheduler-worker"
    namespace = var.namespace
  }
  spec {
    replicas = 1
    selector {
      match_labels = {
        app = "backend-agent-scheduler-worker"
      }
    }
    template {
      metadata {
        labels = {
          app = "backend-agent-scheduler-worker"
        }
      }
      spec {
        service_account_name = kubernetes_service_account.backend_agent_scheduler_worker.metadata[0].name
        container {
          name    = "backend-agent-scheduler-worker"
          image   = local.backend_image
          command = ["python", "-m", "app.workers.agent_scheduler"]
          env {
            name  = "DYNAMODB_TABLE_NAME"
            value = aws_dynamodb_table.incidents.name
          }
          env {
            name  = "INCIDENT_STEPS_TABLE_NAME"
            value = aws_dynamodb_table.incident_steps.name
          }
          env {
            name  = "INCIDENT_STEP_ATTEMPTS_TABLE_NAME"
            value = aws_dynamodb_table.incident_step_attempts.name
          }
          env {
            name  = "AWS_REGION"
            value = var.region
          }
          env {
            name  = "OTEL_EXPORTER_OTLP_ENDPOINT"
            value = var.otlp_endpoint
          }
          env {
            name  = "SQS_AGENT_WORK_QUEUE_URL"
            value = aws_sqs_queue.agent_work.id
          }
          env {
            name  = "AGENT_SCHEDULER_POLL_SECONDS"
            value = "30"
          }
          env {
            name  = "AGENT_STEP_MAX_ATTEMPTS"
            value = "3"
          }
          env {
            name  = "AGENT_STEP_LEASE_SECONDS"
            value = "180"
          }
          env {
            name  = "REDIS_URL"
            value = local.redis_url
          }
          env {
            name  = "REDIS_STREAM_INCIDENT_EVENTS"
            value = "incident-events"
          }
          env {
            name  = "REDIS_STREAM_MAXLEN"
            value = "10000"
          }
          env {
            name  = "REDIS_PUBLISH_EVENTS_ENABLED"
            value = "true"
          }
        }
      }
    }
  }
  depends_on = [
    docker_registry_image.backend_push,
    kubernetes_deployment.redis,
    kubernetes_service.redis,
  ]
}

# Frontend Service
resource "kubernetes_service" "frontend" {
  metadata {
    name      = "frontend-service"
    namespace = var.namespace
  }
  spec {
    selector = {
      app = "frontend"
    }
    port {
      protocol    = "TCP"
      port        = 80
      target_port = 80
    }
    type = "NodePort"
  }
}

# Frontend Deployment
resource "kubernetes_deployment" "frontend" {
  metadata {
    name      = "frontend-app"
    namespace = var.namespace
    labels = {
      app = "frontend"
    }
  }
  spec {
    replicas = 2
    selector {
      match_labels = {
        app = "frontend"
      }
    }
    template {
      metadata {
        labels = {
          app = "frontend"
        }
      }
      spec {
        container {
          name  = "frontend"
          image = local.frontend_image
          port {
            container_port = 80
          }
          env {
            name  = "VITE_API_BASE_URL"
            value = "/api"
          }
          env {
            name  = "VITE_GRAFANA_BASE_URL"
            value = var.grafana_url
          }
          env {
            name  = "VITE_COGNITO_REGION"
            value = var.region
          }
          env {
            name  = "VITE_COGNITO_USER_POOL_ID"
            value = aws_cognito_user_pool.ioss.id
          }
          env {
            name  = "VITE_COGNITO_USER_POOL_CLIENT_ID"
            value = aws_cognito_user_pool_client.frontend.id
          }
          env {
            name  = "VITE_COGNITO_DOMAIN"
            value = local.cognito_domain_host
          }
        }
      }
    }
  }
  depends_on = [docker_registry_image.frontend_push]
}

resource "kubernetes_ingress_v1" "main" {
  metadata {
    name      = "main-ingress"
    namespace = var.namespace
    annotations = {
      "alb.ingress.kubernetes.io/certificate-arn" = aws_acm_certificate_validation.ioss.certificate_arn
      "alb.ingress.kubernetes.io/listen-ports"    = jsonencode([{ HTTP = 80 }, { HTTPS = 443 }])
      "alb.ingress.kubernetes.io/scheme"          = "internet-facing"
      "alb.ingress.kubernetes.io/ssl-redirect"    = "443"
      "alb.ingress.kubernetes.io/target-type"     = "ip"
    }
  }

  spec {
    ingress_class_name = "alb"
    rule {
      host = var.ioss_hostname
      http {
        path {
          path      = "/api"
          path_type = "Prefix"
          backend {
            service {
              name = "backend-service"
              port {
                number = 80
              }
            }
          }
        }
        path {
          path      = "/"
          path_type = "Prefix"
          backend {
            service {
              name = "frontend-service"
              port {
                number = 80
              }
            }
          }
        }
      }
    }
  }

  wait_for_load_balancer = true

  depends_on = [
    kubernetes_service.backend,
    kubernetes_service.frontend,
    kubernetes_deployment.backend,
    kubernetes_deployment.frontend,
    helm_release.alb_controller,
    aws_acm_certificate_validation.ioss,
  ]
}

resource "cloudflare_record" "ioss_hostname" {
  zone_id = data.cloudflare_zone.ioss.id
  name    = var.ioss_hostname
  type    = "CNAME"
  content = kubernetes_ingress_v1.main.status[0].load_balancer[0].ingress[0].hostname
  ttl     = 1
  proxied = false

  allow_overwrite = true
}
