# -----------------------------------------------------------------------------
# EKS Node Group (Data Plane)
# -----------------------------------------------------------------------------
resource "aws_launch_template" "eks_medium_standard" {
  name_prefix = "${var.cluster_name}-t3medium-"

  credit_specification {
    cpu_credits = "standard"   # avoid extra burst credit charges
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_protocol_ipv6          = "disabled"
    http_put_response_hop_limit = 2
    http_tokens                 = "required"
  }

  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size           = 20
      volume_type           = "gp3"
      delete_on_termination = true
      encrypted             = true
    }
  }

  # This tells the node: "I know I am small, but let me run 110 pods."
  user_data = base64encode(<<-EOT
    MIME-Version: 1.0
    Content-Type: multipart/mixed; boundary="==MYBOUNDARY=="

    --==MYBOUNDARY==
    Content-Type: application/node.eks.aws
    Content-Transfer-Encoding: 7bit

    apiVersion: node.eks.aws/v1alpha1
    kind: NodeConfig
    spec:
      kubelet:
        config:
          maxPods: 110

    --==MYBOUNDARY==--
  EOT
  )

  tag_specifications {
    resource_type = "instance"
    tags = {
      Name = "${var.cluster_name}-t3medium"
    }
  }
}

resource "aws_eks_node_group" "spot_medium_x86" {
  cluster_name    = aws_eks_cluster.main.name
  node_group_name = "ng-spot-x86-medium"
  node_role_arn   = aws_iam_role.node_role.arn
  subnet_ids      = [var.public_subnet_ids[0]]  # single-AZ workers for cost savings

  scaling_config {
    desired_size = 1
    max_size     = 3
    min_size     = 1
  }

  capacity_type  = "SPOT"
  instance_types = ["t3.medium"]
  ami_type       = "AL2023_x86_64_STANDARD"

  launch_template {
    id      = aws_launch_template.eks_medium_standard.id
    version = aws_launch_template.eks_medium_standard.latest_version
  }

  update_config {
    max_unavailable = 1
  }

  tags = {
    Name = "ng-spot-x86-medium"
  }

  depends_on = [
    aws_iam_role_policy_attachment.node_AmazonEKSWorkerNodePolicy,
    aws_iam_role_policy_attachment.node_AmazonEC2ContainerRegistryReadOnly,
    aws_iam_role_policy_attachment.node_AmazonEKS_CNI_Policy,
    aws_eks_cluster.main,
    aws_eks_addon.vpc_cni
  ]
}
