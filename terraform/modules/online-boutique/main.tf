# -----------------------------------------------------------------------------
# ONLINE BOUTIQUE HELM RELEASE
# -----------------------------------------------------------------------------

resource "helm_release" "online_boutique" {
  name  = "online-boutique"
  chart = var.chart_path

  namespace        = "online-boutique"
  create_namespace = true

  values = [
    yamlencode({
      # --- 1. Frontend Configuration (Load Balancer replaced with ClusterIP) ---
      # Keeps it internal only to EKS (free) but requires a port forward to access
      # e.g. kubectl -n online-boutique port-forward svc/frontend-external 8080:80
      frontend = {
        # 1. Disable the LoadBalancer entirely (Saves money)
        externalService = false
        resources = {
          requests = { cpu = "50m", memory = "64Mi" }
        }
      }

      loadGenerator = {
        resources = {
          requests = { cpu = "30m", memory = "128Mi" }
        }
      }

      adService = {
        resources = {
          requests = { cpu = "50m", memory = "180Mi" }
        }
      }
      cartService = {
        resources = {
          requests = { cpu = "50m", memory = "64Mi" }
        }
      }
      checkoutService = {
        resources = {
          requests = { cpu = "30m", memory = "64Mi" }
        }
      }
      currencyService = {
        resources = {
          requests = { cpu = "30m", memory = "64Mi" }
        }
      }
      emailService = {
        resources = {
          requests = { cpu = "30m", memory = "64Mi" }
        }
      }
      # Note: Key is paymentService (singular), name is paymentservice (plural)
      paymentService = {
        resources = {
          requests = { cpu = "30m", memory = "64Mi" }
        }
      }
      productCatalogService = {
        resources = {
          requests = { cpu = "30m", memory = "64Mi" }
        }
      }
      recommendationService = {
        resources = {
          requests = { cpu = "30m", memory = "64Mi" }
        }
      }
      shippingService = {
        resources = {
          requests = { cpu = "30m", memory = "64Mi" }
        }
      }
    })
  ]
}

# -----------------------------------------------------------------------------
# PVC FULL SCENARIO RESOURCES
# -----------------------------------------------------------------------------

resource "kubernetes_storage_class" "ebs_sc" {
  metadata {
    name = "ebs-sc"
    annotations = {
      "storageclass.kubernetes.io/is-default-class" = "true"
    }
  }
  storage_provisioner    = "ebs.csi.aws.com"
  volume_binding_mode    = "WaitForFirstConsumer"
  allow_volume_expansion = true
}

resource "kubernetes_persistent_volume_claim_v1" "frontend_data" {
  metadata {
    name      = "frontend-data"
    namespace = "online-boutique"
  }
  spec {
    access_modes       = ["ReadWriteOnce"]
    storage_class_name = kubernetes_storage_class.ebs_sc.metadata[0].name
    resources {
      requests = {
        storage = "100Mi"
      }
    }
  }

  wait_until_bound = false

  depends_on = [
    helm_release.online_boutique
  ]

  # Make sure we use the configured cluster
  provider = kubernetes
}

# We use a null_resource to patch the deployment because kubernetes_manifest
# can conflict with Helm's management of the same resource. Since Helm deployed it natively,
# running a targeted kubectl patch is safer for this integration test setup.
resource "null_resource" "patch_frontend_deployment" {
  triggers = {
    pvc_id       = kubernetes_persistent_volume_claim_v1.frontend_data.id
    cluster_name = var.cluster_name
    region       = var.region
  }

  provisioner "local-exec" {
    command = <<EOT
aws eks update-kubeconfig --region ${var.region} --name ${var.cluster_name} || true
kubectl patch deployment frontend -n online-boutique --type='strategic' -p='{
  "spec": {
    "template": {
      "spec": {
        "volumes": [
          {
            "name": "frontend-data",
            "persistentVolumeClaim": {
              "claimName": "frontend-data"
            }
          },
          {
            "name": "outage-tools",
            "emptyDir": {}
          }
        ],
        "initContainers": [
          {
            "name": "install-tools",
            "image": "busybox:1.36.1-musl",
            "command": ["/bin/sh", "-c", "cp /bin/busybox /tools/busybox && chmod +x /tools/busybox"],
            "volumeMounts": [
              {
                "name": "outage-tools",
                "mountPath": "/tools"
              }
            ]
          }
        ],
        "containers": [
          {
            "name": "server",
            "volumeMounts": [
              {
                "name": "frontend-data",
                "mountPath": "/mnt/data"
              },
              {
                "name": "outage-tools",
                "mountPath": "/tools"
              }
            ]
          }
        ]
      }
    }
  }
}' || true
EOT
  }

  provisioner "local-exec" {
    when    = destroy
    command = <<EOT
aws eks update-kubeconfig --region ${lookup(self.triggers, "region", "us-west-2")} --name ${lookup(self.triggers, "cluster_name", "eks-dev")} || true
kubectl delete deployment frontend -n online-boutique --ignore-not-found || true
EOT
  }

  depends_on = [
    kubernetes_persistent_volume_claim_v1.frontend_data,
    helm_release.online_boutique
  ]
}

# -----------------------------------------------------------------------------
# HPA MAX REPLICAS REACHED SCENARIO RESOURCES
# -----------------------------------------------------------------------------

resource "helm_release" "metrics_server" {
  name       = "metrics-server"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  namespace  = "kube-system"

  set {
    name  = "args[0]"
    value = "--kubelet-insecure-tls"
  }
}

resource "kubernetes_horizontal_pod_autoscaler_v2" "frontend_hpa" {
  metadata {
    name      = "frontend"
    namespace = "online-boutique"
  }

  spec {
    min_replicas = 1
    max_replicas = 1

    scale_target_ref {
      api_version = "apps/v1"
      kind        = "Deployment"
      name        = "frontend"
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
    helm_release.online_boutique,
    helm_release.metrics_server
  ]
}
