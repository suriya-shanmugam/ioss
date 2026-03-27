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
    kubectl = {
      source  = "gavinbunney/kubectl"
      version = ">= 1.14"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
    grafana = {
      source  = "grafana/grafana"
      version = "~> 3.0"
    }
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 3.0"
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

# -----------------------------------------------------------------------------
# CALL GITHUB ACTIONS MODULE
# -----------------------------------------------------------------------------
module "github_actions" {
  source = "./modules/github-actions"

  cluster_name = module.eks.cluster_name
  cluster_arn  = module.eks.cluster_arn

  depends_on = [
    module.eks
  ]
}

# -----------------------------------------------------------------------------
# CALL IOSS MODULE
# -----------------------------------------------------------------------------
module "ioss" {
  source = "./modules/ioss"

  cluster_name         = module.eks.cluster_name
  oidc_provider_arn    = module.eks.oidc_provider_arn
  oidc_provider_url    = module.eks.oidc_provider_url
  vpc_id               = module.networking.vpc_id
  region               = var.region
  backend_source_path  = "../ioss-backend"
  k8s_manifests_path   = "../k8s"
  frontend_source_path = "../ioss-frontend"

  depends_on = [
    module.eks
  ]
}

# -----------------------------------------------------------------------------
# CALL WEBHOOK RECEIVER MODULE
# -----------------------------------------------------------------------------
module "webhook_receiver" {
  source = "./modules/webhook-receiver"

  namespace = "default"

  depends_on = [
    module.ioss
  ]
}

# -----------------------------------------------------------------------------
# CALL GRAFANA ALERTS MODULE
# -----------------------------------------------------------------------------
module "grafana_alerts" {
  source = "./modules/grafana-alerts"

  # Pass inputs from root variables and EKS outputs
  cluster_name = module.eks.cluster_name
  namespace    = "default"

  grafana_cloud_token = var.grafana_cloud_token
  webhook_url         = module.webhook_receiver.webhook_url

  # This module MUST depend on the EKS cluster being ready
  depends_on = [
    module.grafana_mcp
  ]

  # Pass the helm and grafana provider configuration into the module
  providers = {
    helm    = helm
    grafana = grafana
  }
}

# -----------------------------------------------------------------------------
# CALL GRAFANA MCP MODULE
# -----------------------------------------------------------------------------
module "grafana_mcp" {
  source = "./modules/grafana-mcp"

  # Pass inputs from root variables
  namespace           = "default"
  grafana_mcp_api_key = var.grafana_mcp_api_key
  grafana_mcp_url     = var.grafana_mcp_url

  depends_on = [
    module.webhook_receiver
  ]

  # Pass the helm provider configuration into the module
  providers = {
    helm = helm
  }
}

# -----------------------------------------------------------------------------
# CALL ONLINE BOUTIQUE MODULE
# -----------------------------------------------------------------------------
module "online_boutique" {
  source = "./modules/online-boutique"

  chart_path   = "${path.module}/onlineboutique-0.10.3.tgz"
  cluster_name = module.eks.cluster_name
  region       = var.region

  depends_on = [
    module.grafana_alerts
  ]
}