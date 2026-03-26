# ----------------------------------------Backend -----------------------------------
# 1. Create the DynamoDB Table
resource "aws_dynamodb_table" "incidents" {
  name           = "Incidents"
  billing_mode   = "PROVISIONED" # Matching your units of 5
  read_capacity  = 5
  write_capacity = 5
  hash_key       = "incident_id"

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
    hash_key        = "status"
    range_key       = "created_at"
    write_capacity  = 5
    read_capacity   = 5
    projection_type = "ALL"
  }

  tags = {
    Environment = "dev"
    Application = "backend"
  }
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
          "${replace(var.oidc_provider_url, "https://", "")}:sub" : "system:serviceaccount:default:backend-service-account"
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
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:UpdateItem",
          "dynamodb:Query",
          "dynamodb:Scan"
        ]
        # Reference the table created above
        Resource = [
          aws_dynamodb_table.incidents.arn,
          "${aws_dynamodb_table.incidents.arn}/index/*" # Required for GSI access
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
}

resource "null_resource" "cleanup_alb" {
  triggers = {
    cluster_name = var.cluster_name
    region       = var.region
  }

  provisioner "local-exec" {
    when       = destroy
    command    = <<-EOT
      aws eks update-kubeconfig --region ${lookup(self.triggers, "region", "us-west-2")} --name ${lookup(self.triggers, "cluster_name", "eks-dev")}
      kubectl delete ingress --all --all-namespaces --ignore-not-found
      kubectl delete svc -l type=LoadBalancer --all-namespaces --ignore-not-found
      # Wait for the AWS Load Balancer controller to process the deletions
      sleep 30
    EOT
    on_failure = continue
  }

  depends_on = [
    helm_release.alb_controller
  ]
}

# ---------------------------------------------------------
# Container Registry & Image Build
# ---------------------------------------------------------
resource "aws_ecr_repository" "backend" {
  name                 = "ioss-backend"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "docker_image" "backend" {
  name = "${aws_ecr_repository.backend.repository_url}:latest"

  build {
    context    = var.backend_source_path
    dockerfile = "Dockerfile"
    platform   = "linux/amd64"
  }

  triggers = {
    dir_sha1 = sha1(join("", [for f in fileset(var.backend_source_path, "**") : filesha1("${var.backend_source_path}/${f}")]))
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

locals {
  # 1. Parse the original static YAML so Terraform knows the exact structure (including apiVersion and kind)
  backend_docs_original = [for doc in split("---", file("${var.k8s_manifests_path}/backend-deployment.yaml")) : yamldecode(doc) if trimspace(doc) != ""]
  
  # 2. Deep merge the computed repo_digest into the parsed object, and inject the namespace explicitly!
  backend_docs = [
    for doc in local.backend_docs_original :
    doc.kind == "Deployment" ? merge(doc, {
      metadata = merge(try(doc.metadata, {}), { namespace = var.namespace })
      spec = merge(doc.spec, {
        template = merge(doc.spec.template, {
          spec = merge(doc.spec.template.spec, {
            containers = [
              for c in doc.spec.template.spec.containers :
              merge(c, {
                image = c.name == "backend" ? docker_image.backend.repo_digest : c.image
              })
            ]
          })
        })
      })
    }) : merge(doc, {
      metadata = merge(try(doc.metadata, {}), { namespace = var.namespace })
    })
  ]

  # Frontend deployment deep merge
  frontend_docs_original = [for doc in split("---", file("${var.k8s_manifests_path}/deployment.yaml")) : yamldecode(doc) if trimspace(doc) != ""]
  
  frontend_docs = [
    for doc in local.frontend_docs_original :
    doc.kind == "Deployment" ? merge(doc, {
      metadata = merge(try(doc.metadata, {}), { namespace = var.namespace })
      spec = merge(doc.spec, {
        template = merge(doc.spec.template, {
          spec = merge(doc.spec.template.spec, {
            containers = [
              for c in doc.spec.template.spec.containers :
              merge(c, {
                image = c.name == "frontend" ? docker_image.frontend.repo_digest : c.image
              })
            ]
          })
        })
      })
    }) : merge(doc, {
      metadata = merge(try(doc.metadata, {}), { namespace = var.namespace })
    })
  ]

  # Ingress also needs to be explicitly seeded with the namespace
  ingress_docs_original = [for doc in split("---", file("${var.k8s_manifests_path}/ingress.yaml")) : yamldecode(doc) if trimspace(doc) != ""]
  ingress_docs = [
    for doc in local.ingress_docs_original : merge(doc, {
      metadata = merge(try(doc.metadata, {}), { namespace = var.namespace })
    })
  ]
}

# ---------------------------------------------------------
# Container Registry & Image Build (Frontend)
# ---------------------------------------------------------
resource "aws_ecr_repository" "frontend" {
  name                 = "ioss-frontend"
  image_tag_mutability = "MUTABLE"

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

resource "kubernetes_manifest" "backend" {
  count    = length(local.backend_docs)
  manifest = local.backend_docs[count.index]

  depends_on = [
    docker_registry_image.backend_push,
    kubernetes_service_account.backend
  ]
}

resource "kubernetes_manifest" "frontend" {
  count    = length(local.frontend_docs)
  manifest = local.frontend_docs[count.index]

  depends_on = [
    docker_registry_image.frontend_push
  ]
}

resource "kubernetes_manifest" "ingress" {
  count    = length(local.ingress_docs)
  manifest = local.ingress_docs[count.index]

  depends_on = [
    kubernetes_manifest.backend,
    kubernetes_manifest.frontend,
    helm_release.alb_controller
  ]
}
