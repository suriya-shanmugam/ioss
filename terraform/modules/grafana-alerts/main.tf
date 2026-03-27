terraform {
  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
    grafana = {
      source  = "grafana/grafana"
      version = "~> 3.0"
    }
  }
}

resource "helm_release" "grafana_k8s_monitoring" {
  name             = "grafana-k8s-monitoring"
  repository       = "https://grafana.github.io/helm-charts"
  chart            = "k8s-monitoring"
  version          = "3.8.5"
  namespace        = var.namespace
  create_namespace = true # Match --create-namespace

  atomic  = true # Match --atomic
  timeout = 300  # Match --timeout 300s

  values = [
    yamlencode({
      cluster = {
        name = var.cluster_name # Use variable
      }
      destinations = [
        {
          name = "grafana-cloud-metrics"
          type = "prometheus"
          url  = "https://prometheus-prod-36-prod-us-west-0.grafana.net/api/prom/push"
          auth = {
            type     = "basic"
            username = "2778881"
            password = var.grafana_cloud_token # Add secret
          }
        },
        {
          name = "grafana-cloud-logs"
          type = "loki"
          url  = "https://logs-prod-021.grafana.net/loki/api/v1/push"
          auth = {
            type     = "basic"
            username = "1385117"
            password = var.grafana_cloud_token # Add secret
          }
        },
        {
          name     = "gc-otlp-endpoint"
          type     = "otlp"
          url      = "https://otlp-gateway-prod-us-west-0.grafana.net/otlp"
          protocol = "http"
          auth = {
            type     = "basic"
            username = "1427323"
            password = var.grafana_cloud_token # Add secret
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
              defaultClusterId = var.cluster_name # Use variable
            }
            prometheus = {
              existingSecretName = "grafana-cloud-metrics-grafana-k8s-monitoring"
              external = {
                url = "https://prometheus-prod-36-prod-us-west-0.grafana.net/api/prom"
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
          # Tell KSM to create metrics for these specific labels
          # We use specific labels to keep it cleaner than [*]
          metricLabelsAllowlist = [
            "nodes=[agentpool,alpha.eksctl.io/cluster-name,alpha.eksctl.io/nodegroup-name,beta.kubernetes.io/instance-type,cloud.google.com/gke-nodepool,cluster-name,ec2.amazonaws.com/Name,ec2.amazonaws.com/aws-autoscaling-groupName,ec2.amazonaws.com/aws-autoscaling-group-name,ec2.amazonaws.com/name,eks.amazonaws.com/nodegroup,k8s.io/cloud-provider-aws,karpenter.sh/nodepool,kubernetes.azure.com/cluster,kubernetes.io/arch,kubernetes.io/hostname,kubernetes.io/os,node.kubernetes.io/instance-type,topology.kubernetes.io/region,topology.kubernetes.io/zone]",
            "pods=[*]",
            "deployments=[*]"
          ]

          # Tell Alloy to keep these metrics
          metricsTuning = {
            includeMetrics = ["kube_pod_labels", "kube_deployment_labels"]
          }
        }
      }
      clusterEvents = { enabled = true }
      podLogs = {
        enabled = true

        # Keep the essential labels and the app labels used by the Google app
        labelsToKeep = ["app", "app.kubernetes.io/name", "container", "instance", "job", "level", "namespace", "service.name", "service.namespace", "deployment.environment", "deployment.environment.name", "k8s.namespace.name", "k8s.deployment.name", "k8s.statefulset.name", "k8s.daemonset.name", "k8s.cronjob.name", "k8s.job.name", "k8s.node.name"]

        # This tells Alloy to put the high-cardinality values into structured metadata
        # instead of indexing them as labels (which saves money/cardinality).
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

      # --- Alloy Configurations ---
      # The 'auth' blocks below will auto-create the secrets
      # that the 'extraEnv.valueFrom.secretKeyRef' sections are referencing.

      alloy-metrics = {
        enabled = true
        alloy = {
          extraEnv = [
            { name = "GCLOUD_RW_API_KEY", valueFrom = { secretKeyRef = { name = "alloy-metrics-remote-cfg-grafana-k8s-monitoring", key = "password" } } },
            { name = "CLUSTER_NAME", value = var.cluster_name }, # Use variable
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-$(POD_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = "https://fleet-management-prod-014.grafana.net"
          auth = {
            type     = "basic"
            username = "1427323"
            password = var.grafana_cloud_token # Add secret
          }
        }
      }

      alloy-singleton = {
        enabled = true
        alloy = {
          extraEnv = [
            { name = "GCLOUD_RW_API_KEY", valueFrom = { secretKeyRef = { name = "alloy-singleton-remote-cfg-grafana-k8s-monitoring", key = "password" } } },
            { name = "CLUSTER_NAME", value = var.cluster_name }, # Use variable
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-$(POD_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = "https://fleet-management-prod-014.grafana.net"
          auth = {
            type     = "basic"
            username = "1427323"
            password = var.grafana_cloud_token # Add secret
          }
        }
      }

      alloy-logs = {
        enabled = true
        alloy = {
          extraEnv = [
            { name = "GCLOUD_RW_API_KEY", valueFrom = { secretKeyRef = { name = "alloy-logs-remote-cfg-grafana-k8s-monitoring", key = "password" } } },
            { name = "CLUSTER_NAME", value = var.cluster_name }, # Use variable
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "NODE_NAME", valueFrom = { fieldRef = { fieldPath = "spec.nodeName" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-alloy-logs-$(NODE_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = "https://fleet-management-prod-014.grafana.net"
          auth = {
            type     = "basic"
            username = "1427323"
            password = var.grafana_cloud_token # Add secret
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
            { name = "CLUSTER_NAME", value = var.cluster_name }, # Use variable
            { name = "NAMESPACE", valueFrom = { fieldRef = { fieldPath = "metadata.namespace" } } },
            { name = "POD_NAME", valueFrom = { fieldRef = { fieldPath = "metadata.name" } } },
            { name = "NODE_NAME", valueFrom = { fieldRef = { fieldPath = "spec.nodeName" } } },
            { name = "GCLOUD_FM_COLLECTOR_ID", value = "grafana-k8s-monitoring-$(CLUSTER_NAME)-$(NAMESPACE)-alloy-receiver-$(NODE_NAME)" }
          ]
        }
        remoteConfig = {
          enabled = true
          url     = "https://fleet-management-prod-014.grafana.net"
          auth = {
            type     = "basic"
            username = "1427323"
            password = var.grafana_cloud_token # Add secret
          }
        }
      }
    })
  ]
}
