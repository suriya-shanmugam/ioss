terraform {
  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.23"
    }
  }
}

locals {
  profiles_receiver_name        = "grafana-k8s-monitoring-alloy-profiles"
  profiles_receiver_secret_name = "grafana-k8s-monitoring-alloy-profiles-write"
  profiles_port                 = 9999
}

resource "kubernetes_namespace_v1" "grafana_observability" {
  metadata {
    name = var.namespace
  }
}

resource "helm_release" "grafana_k8s_monitoring" {
  name             = "grafana-k8s-monitoring"
  repository       = "https://grafana.github.io/helm-charts"
  chart            = "k8s-monitoring"
  version          = "3.8.5"
  namespace        = var.namespace
  create_namespace = true

  atomic  = true
  timeout = 300

  values = [
    yamlencode({
      cluster = {
        name = var.cluster_name
      }
      destinations = [
        {
          name = "grafana-cloud-metrics"
          type = "prometheus"
          url  = "${var.grafana_prometheus_url}/push"
          auth = {
            type     = "basic"
            username = var.grafana_prometheus_username
            password = var.grafana_cloud_token
          }
        },
        {
          name = "grafana-cloud-logs"
          type = "loki"
          url  = var.grafana_loki_url
          auth = {
            type     = "basic"
            username = var.grafana_loki_username
            password = var.grafana_cloud_token
          }
        },
        {
          name     = "gc-otlp-endpoint"
          type     = "otlp"
          url      = var.grafana_otlp_url
          protocol = "http"
          auth = {
            type     = "basic"
            username = var.grafana_tempo_username
            password = var.grafana_cloud_token
          }
          metrics = { enabled = true }
          logs    = { enabled = true }
          traces  = { enabled = true }
        }
      ]
      clusterMetrics = {
        enabled = true
        opencost = {
          enabled       = false
          metricsSource = "grafana-cloud-metrics"
          opencost = {
            exporter = {
              defaultClusterId = var.cluster_name
            }
            prometheus = {
              existingSecretName = "grafana-cloud-metrics-grafana-k8s-monitoring"
              external = {
                url = var.grafana_prometheus_url
              }
            }
          }
        }
        kepler = { enabled = false }
        kubelet = {
          enabled = true
          metricsTuning = {
            useDefaultAllowlist     = true
            useIntegrationAllowlist = true
          }
        }
        "kube-state-metrics" = {
          metricLabelsAllowlist = [
            "nodes=[agentpool,alpha.eksctl.io/cluster-name,alpha.eksctl.io/nodegroup-name,beta.kubernetes.io/instance-type,cloud.google.com/gke-nodepool,cluster-name,ec2.amazonaws.com/Name,ec2.amazonaws.com/aws-autoscaling-groupName,ec2.amazonaws.com/aws-autoscaling-group-name,ec2.amazonaws.com/name,eks.amazonaws.com/nodegroup,k8s.io/cloud-provider-aws,karpenter.sh/nodepool,kubernetes.azure.com/cluster,kubernetes.io/arch,kubernetes.io/hostname,kubernetes.io/os,node.kubernetes.io/instance-type,topology.kubernetes.io/region,topology.kubernetes.io/zone]",
            "pods=[*]",
            "deployments=[*]"
          ]
          metricsTuning = {
            useDefaultAllowList = false
            includeMetrics      = ["(.+)"]
          }
        }
      }
      clusterEvents = { enabled = true }
      podLogs = {
        enabled      = true
        labelsToKeep = ["app", "app.kubernetes.io/name", "container", "instance", "job", "level", "namespace", "service.name", "service.namespace", "deployment.environment", "deployment.environment.name", "k8s.namespace.name", "k8s.deployment.name", "k8s.statefulset.name", "k8s.daemonset.name", "k8s.cronjob.name", "k8s.job.name", "k8s.node.name"]
        structuredMetadata = {
          k8s_pod_name = "pod"
        }
      }
      applicationObservability = {
        enabled = true
        receivers = {
          otlp = {
            grpc = { enabled = true, port = 4317 }
            http = { enabled = true, port = 4318 }
          }
          zipkin = { enabled = true, port = 9411 }
        }
      }
      alloy-metrics = {
        enabled = true
        alloy = {
          extraEnv = [
            { name = "GCLOUD_RW_API_KEY", valueFrom = { secretKeyRef = { name = "alloy-metrics-remote-cfg-grafana-k8s-monitoring", key = "password" } } },
            { name = "CLUSTER_NAME", value = var.cluster_name },
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-$(POD_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = var.grafana_fleet_management_url
          auth = {
            type     = "basic"
            username = var.grafana_fleet_management_username
            password = var.grafana_cloud_token
          }
        }
      }
      alloy-singleton = {
        enabled = true
        alloy = {
          extraEnv = [
            { name = "GCLOUD_RW_API_KEY", valueFrom = { secretKeyRef = { name = "alloy-singleton-remote-cfg-grafana-k8s-monitoring", key = "password" } } },
            { name = "CLUSTER_NAME", value = var.cluster_name },
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-$(POD_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = var.grafana_fleet_management_url
          auth = {
            type     = "basic"
            username = var.grafana_fleet_management_username
            password = var.grafana_cloud_token
          }
        }
      }
      alloy-logs = {
        enabled = true
        alloy = {
          extraEnv = [
            { name = "GCLOUD_RW_API_KEY", valueFrom = { secretKeyRef = { name = "alloy-logs-remote-cfg-grafana-k8s-monitoring", key = "password" } } },
            { name = "CLUSTER_NAME", value = var.cluster_name },
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "NODE_NAME", valueFrom = { fieldRef = { fieldPath = "spec.nodeName" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-alloy-logs-$(NODE_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = var.grafana_fleet_management_url
          auth = {
            type     = "basic"
            username = var.grafana_fleet_management_username
            password = var.grafana_cloud_token
          }
        }
      }
      alloy-receiver = {
        enabled = true
        alloy = {
          extraPorts = [
            { name = "otlp-grpc", port = 4317, targetPort = 4317, protocol = "TCP" },
            { name = "otlp-http", port = 4318, targetPort = 4318, protocol = "TCP" },
            { name = "zipkin", port = 9411, targetPort = 9411, protocol = "TCP" }
          ]
          extraEnv = [
            { name = "GCLOUD_RW_API_KEY", valueFrom = { secretKeyRef = { name = "alloy-receiver-remote-cfg-grafana-k8s-monitoring", key = "password" } } },
            { name = "CLUSTER_NAME", value = var.cluster_name },
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "NODE_NAME", valueFrom = { fieldRef = { fieldPath = "spec.nodeName" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-alloy-receiver-$(NODE_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = var.grafana_fleet_management_url
          auth = {
            type     = "basic"
            username = var.grafana_fleet_management_username
            password = var.grafana_cloud_token
          }
        }
      }
      # Separate Alloy receiver for application profiles (Pyroscope ingest).
      # Keeping this inside the Helm release avoids a separate kubernetes_manifest
      # custom resource apply path.
      "alloy-profiles" = {
        enabled = true
        controller = {
          type = "deployment"
        }
        service = {
          enabled = true
          type    = "ClusterIP"
        }
        alloy = {
          enableHttpServerPort = true
          stabilityLevel       = "public-preview"
          extraPorts = [
            {
              name       = "pyroscope-http"
              port       = local.profiles_port
              targetPort = local.profiles_port
              protocol   = "TCP"
            }
          ]
          extraEnv = [
            {
              name = "GC_PROFILES_URL"
              valueFrom = {
                secretKeyRef = {
                  name = local.profiles_receiver_secret_name
                  key  = "GC_PROFILES_URL"
                }
              }
            },
            {
              name = "GC_PROFILES_USERNAME"
              valueFrom = {
                secretKeyRef = {
                  name = local.profiles_receiver_secret_name
                  key  = "GC_PROFILES_USERNAME"
                }
              }
            },
            {
              name = "GC_PROFILES_PASSWORD"
              valueFrom = {
                secretKeyRef = {
                  name = local.profiles_receiver_secret_name
                  key  = "GC_PROFILES_PASSWORD"
                }
              }
            }
          ]
        }
        extraConfig = <<-EOT
          pyroscope.receive_http "default" {
            http {
              listen_address = "0.0.0.0"
              listen_port    = ${local.profiles_port}
            }

            forward_to = [pyroscope.write.grafana_cloud.receiver]
          }

          pyroscope.write "grafana_cloud" {
            endpoint {
              url = env("GC_PROFILES_URL")

              basic_auth {
                username = env("GC_PROFILES_USERNAME")
                password = env("GC_PROFILES_PASSWORD")
              }
            }

            external_labels = {
              "cluster" = "${var.cluster_name}",
            }
          }
        EOT
      }
    })
  ]

  depends_on = [kubernetes_namespace_v1.grafana_observability]
}

resource "kubernetes_secret" "alloy_profiles_write" {
  metadata {
    name      = local.profiles_receiver_secret_name
    namespace = var.namespace
  }

  data = {
    GC_PROFILES_URL      = var.grafana_profiles_url
    GC_PROFILES_USERNAME = var.grafana_profiles_username
    GC_PROFILES_PASSWORD = var.grafana_cloud_token
  }

  type = "Opaque"

  depends_on = [kubernetes_namespace_v1.grafana_observability]
}
