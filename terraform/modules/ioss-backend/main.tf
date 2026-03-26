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
      kubectl delete svc -l type=LoadBalancer --all --all-namespaces --ignore-not-found
      # Wait for the AWS Load Balancer controller to process the deletions
      sleep 30
    EOT
    on_failure = continue
  }

  depends_on = [
    helm_release.alb_controller
  ]
}
