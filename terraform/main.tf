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
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }
}

locals {
  ioss_hostname     = "${var.cloudflare_ioss_subdomain}.${var.cloudflare_zone_name}"
  grafana_namespace = "grafana"
  mcp_namespace     = "mcp"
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
# CALL GRAFANA OBSERVABILITY MODULE
# -----------------------------------------------------------------------------
module "grafana_observability" {
  source = "./modules/grafana_observability"

  cluster_name = module.eks.cluster_name
  namespace    = local.grafana_namespace

  grafana_cloud_token               = var.grafana_cloud_token
  grafana_prometheus_username       = var.grafana_prometheus_username
  grafana_prometheus_url            = var.grafana_prometheus_url
  grafana_loki_username             = var.grafana_loki_username
  grafana_loki_url                  = var.grafana_loki_url
  grafana_tempo_username            = var.grafana_tempo_username
  grafana_otlp_url                  = var.grafana_otlp_url
  grafana_profiles_username         = var.grafana_profiles_username
  grafana_profiles_url              = var.grafana_profiles_url
  grafana_fleet_management_username = var.grafana_fleet_management_username
  grafana_fleet_management_url      = var.grafana_fleet_management_url

  depends_on = [
    module.eks
  ]

  providers = {
    helm       = helm
    kubernetes = kubernetes
  }
}

# -----------------------------------------------------------------------------
# CALL IOSS MODULE
# -----------------------------------------------------------------------------
module "ioss" {
  source = "./modules/ioss"

  cluster_name                 = module.eks.cluster_name
  oidc_provider_arn            = module.eks.oidc_provider_arn
  oidc_provider_url            = module.eks.oidc_provider_url
  vpc_id                       = module.networking.vpc_id
  region                       = var.region
  backend_source_path          = "../ioss-backend"
  k8s_manifests_path           = "../k8s"
  frontend_source_path         = "../ioss-frontend"
  cloudflare_zone_name         = var.cloudflare_zone_name
  cloudflare_ioss_subdomain    = var.cloudflare_ioss_subdomain
  ioss_hostname                = local.ioss_hostname
  cognito_google_client_id     = var.cognito_google_client_id
  cognito_google_client_secret = var.cognito_google_client_secret
  email_notifications_enabled  = var.email_notifications_enabled
  slack_notifications_enabled  = var.slack_notifications_enabled
  slack_bot_token              = var.slack_bot_token
  email_provider               = var.email_provider
  notification_delay_seconds   = var.notification_delay_seconds
  notification_lease_seconds   = var.notification_lease_seconds
  ses_from_email               = var.ses_from_email
  ses_from_name                = var.ses_from_name
  otlp_endpoint                = module.grafana_observability.otlp_http_endpoint
  pyroscope_endpoint           = module.grafana_observability.pyroscope_endpoint
  grafana_url                  = var.grafana_mcp_url
  grafana_api_key              = var.grafana_mcp_api_key

  depends_on = [
    module.grafana_observability
  ]
}

# -----------------------------------------------------------------------------
# CALL GRAFANA ALERTS MODULE
# -----------------------------------------------------------------------------
module "grafana_alerts" {
  source = "./modules/grafana-alerts"

  namespace   = local.grafana_namespace
  webhook_url = module.ioss.webhook_url

  depends_on = [
    module.grafana_observability,
    module.ioss,
  ]

  providers = {
    grafana = grafana
  }
}

# -----------------------------------------------------------------------------
# CALL GRAFANA MCP MODULE
# -----------------------------------------------------------------------------
module "grafana_mcp" {
  source = "./modules/grafana-mcp"

  # Pass inputs from root variables
  namespace           = local.mcp_namespace
  grafana_mcp_api_key = var.grafana_mcp_api_key
  grafana_mcp_url     = var.grafana_mcp_url

  depends_on = [
    module.grafana_observability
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
    module.grafana_mcp
  ]
}

# -----------------------------------------------------------------------------
# DEPLOY KUBERNETES MCP
# -----------------------------------------------------------------------------
module "kubernetes_mcp" {
  source = "./modules/kubernetes-mcp"

  namespace             = local.mcp_namespace
  read_only             = false
  disable_destructive   = false
  toolsets              = ["core", "config"]
  remediation_namespace = "online-boutique"
  ghcr_username         = var.ghcr_username
  ghcr_token            = var.ghcr_token

  depends_on = [
    module.eks,
    module.online_boutique,
  ]

  providers = {
    helm       = helm
    kubernetes = kubernetes
  }
}

# -----------------------------------------------------------------------------
# IOSS AGENT (ECR + Deployment)
# -----------------------------------------------------------------------------
locals {
  ioss_agent_grafana_mcp_url_effective    = var.ioss_agent_grafana_mcp_url != null ? var.ioss_agent_grafana_mcp_url : "http://${module.grafana_mcp.release_name}-grafana-mcp.${module.grafana_mcp.namespace}.svc.cluster.local:8000/sse"
  ioss_agent_kubernetes_mcp_url_effective = var.ioss_agent_kubernetes_mcp_url != null ? var.ioss_agent_kubernetes_mcp_url : "http://kubernetes-mcp-server.${module.kubernetes_mcp.namespace}.svc.cluster.local:8080/sse"
}

module "ioss_agent" {
  source = "./modules/ioss-agent"

  namespace         = "default"
  oidc_provider_arn = module.eks.oidc_provider_arn
  oidc_provider_url = module.eks.oidc_provider_url
  region            = var.region

  agent_source_path       = "${path.module}/../ioss-agent"
  agent_work_queue_url    = module.ioss.agent_work_queue_url
  agent_work_queue_arn    = module.ioss.agent_work_queue_arn
  agent_results_queue_url = module.ioss.agent_results_queue_url
  agent_results_queue_arn = module.ioss.agent_results_queue_arn
  agent_provider          = var.ioss_agent_provider
  agent_runtime_config    = var.ioss_agent_runtime_config

  grafana_mcp_url           = local.ioss_agent_grafana_mcp_url_effective
  kubernetes_mcp_url        = local.ioss_agent_kubernetes_mcp_url_effective
  google_api_key            = var.google_api_key
  openai_api_key            = var.openai_api_key
  loki_datasource_uid       = var.loki_datasource_uid
  prometheus_datasource_uid = var.prometheus_datasource_uid
  otlp_endpoint             = module.grafana_observability.otlp_http_endpoint
  langfuse_public_key       = var.langfuse_public_key
  langfuse_secret_key       = var.langfuse_secret_key
  langfuse_base_url         = var.langfuse_base_url
  langfuse_project_id       = var.langfuse_project_id

  depends_on = [
    module.eks,
    module.ioss,
    module.grafana_mcp,
    module.kubernetes_mcp,
  ]
}
