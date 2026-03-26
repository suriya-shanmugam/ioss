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
        Effect = "Allow"
        Action = "eks:DescribeCluster"
        # FIX: Use the output from the module, not a direct resource reference
        Resource = var.cluster_arn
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
  cluster_name  = var.cluster_name
  principal_arn = aws_iam_role.github_actions_role.arn
  type          = "STANDARD"



}

resource "aws_eks_access_policy_association" "github_admin_policy" {
  # FIX: Reference module output
  cluster_name  = var.cluster_name
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
  principal_arn = aws_iam_role.github_actions_role.arn

  access_scope {
    type = "cluster"
  }
  depends_on = [aws_eks_access_entry.github_entry]
}