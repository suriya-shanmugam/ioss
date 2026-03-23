# -----------------------------------------------------------------------------
# CORE TERRAFORM & PROVIDER REQUIREMENTS
# -----------------------------------------------------------------------------
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.23"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
  }
}

# -----------------------------------------------------------------------------
# CALL NETWORKING MODULE
# Note: This module handles VPC, Subnets, and Security Groups
# -----------------------------------------------------------------------------
module "networking" {
  source = "./modules/networking"

  # Inputs from root variables.tf
  cluster_name = var.cluster_name
}

# -----------------------------------------------------------------------------
# CALL EKS MODULE
# Note: This module initializes kubernetes control/data planes
# -----------------------------------------------------------------------------
module "eks" {
  source = "./modules/eks"

  # Inputs from root variables.tf
  cluster_name       = var.cluster_name
  kubernetes_version = var.kubernetes_version

  # Variables passed from the networking module's outputs
  vpc_id             = module.networking.vpc_id
  public_subnet_ids  = module.networking.public_subnet_ids
  private_subnet_ids = module.networking.private_subnet_ids

  # Worker Node Config (passed from root variables or defaults)
  node_instance_type = "t3.medium"
  node_desired_size  = 3

  depends_on = [
    module.networking
  ]
}

# --- OIDC & IAM Role for GitHub ---

# 1. CREATE the OIDC Provider (instead of just looking for it)
resource "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"

  client_id_list = [
    "sts.amazonaws.com",
  ]

  # This is the standard thumbprint for GitHub's OIDC server
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

# 2. Update your IAM Role to reference this NEW resource
resource "aws_iam_role" "github_actions_role" {
  name = "github-actions-eks-deployer"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRoleWithWebIdentity"
      Effect = "Allow"
      # Reference the resource ARN here
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Condition = {
        StringLike = {
          "token.actions.githubusercontent.com:sub" = "repo:BitManipulators/ioss:*"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "github_eks_describe" {
  name = "github-eks-describe-policy"
  role = aws_iam_role.github_actions_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "eks:DescribeCluster"
        # FIX: Use the output from the module, not a direct resource reference
        Resource = module.eks.cluster_arn 
      }
    ]
  })
}

# 3. Add permissions to the role to interact with ECR and EKS
resource "aws_iam_role_policy_attachment" "ecr_power_user" {
  role       = aws_iam_role.github_actions_role.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryPowerUser"
}

# --- EKS Access Entries (The RBAC Bridge) ---

resource "aws_eks_access_entry" "github_entry" {
  # FIX: Always reference the module output for name to ensure dependency ordering
  cluster_name      = module.eks.cluster_name
  principal_arn     = aws_iam_role.github_actions_role.arn
  type              = "STANDARD"
  
  depends_on = [module.eks]
}

resource "aws_eks_access_policy_association" "github_admin_policy" {
  # FIX: Reference module output
  cluster_name  = module.eks.cluster_name
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
  principal_arn = aws_iam_role.github_actions_role.arn

  access_scope {
    type = "cluster"
  }
  depends_on = [aws_eks_access_entry.github_entry]
}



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
    name               = "StatusIndex"
    hash_key           = "status"
    range_key          = "created_at"
    write_capacity     = 5
    read_capacity      = 5
    projection_type    = "ALL"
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
      Action = "sts:AssumeRoleWithWebIdentity"
      Effect = "Allow"
      # FIX: Reference the OIDC provider ARN from your EKS module output
      Principal = { Federated = module.eks.oidc_provider_arn } 
      Condition = {
        StringEquals = {
          # FIX: Reference the OIDC URL from your EKS module output
          "${replace(module.eks.oidc_provider_url, "https://", "")}:sub": "system:serviceaccount:default:backend-service-account"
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
        Effect   = "Allow"
        Action   = [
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

  # CHANGE THIS:
  # role_name = "eks-alb-controller-role"
  
  # TO THIS:
  name = "eks-alb-controller-role"

  attach_load_balancer_controller_policy = true

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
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
    value = module.eks.cluster_name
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

  # Replace with your VPC ID from networking module
  set {
    name  = "vpcId"
    value = module.networking.vpc_id
  }

  set {
    name  = "region"
    value = var.region
  }
}

resource "null_resource" "cleanup_alb" {
  triggers = {
    cluster_name = module.eks.cluster_name
    region       = var.region
  }

  provisioner "local-exec" {
    when    = destroy
    command = <<-EOT
      aws eks update-kubeconfig --region $${self.triggers.region} --name $${self.triggers.cluster_name}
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


