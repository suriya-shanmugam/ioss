terraform {
  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.23"
    }
  }
}

resource "kubernetes_config_map_v1" "webhook_script" {
  metadata {
    name      = "webhook-script"
    namespace = var.namespace
  }

  data = {
    "webhook.py" = <<-EOF
      from fastapi import FastAPI, Request
      import logging

      logging.basicConfig(level=logging.INFO)
      logger = logging.getLogger(__name__)

      app = FastAPI()

      @app.post("/alerts")
      async def receive_alerts(request: Request):
          payload = await request.json()
          logger.info(f"Received Alert: {payload}")
          return {"status": "success"}

      @app.get("/health")
      async def health_check():
          return {"status": "ok"}
    EOF
  }
}

resource "kubernetes_deployment_v1" "webhook" {
  metadata {
    name      = "grafana-webhook-receiver"
    namespace = var.namespace
    labels = {
      app = "grafana-webhook-receiver"
    }
  }

  spec {
    replicas = 1

    selector {
      match_labels = {
        app = "grafana-webhook-receiver"
      }
    }

    template {
      metadata {
        labels = {
          app = "grafana-webhook-receiver"
        }
      }

      spec {
        container {
          name  = "receiver"
          image = "python:3.11-slim"
          
          command = ["/bin/sh", "-c"]
          args = [
            "pip install fastapi uvicorn && uvicorn webhook:app --host 0.0.0.0 --port 8080"
          ]

          port {
            container_port = 8080
          }

          volume_mount {
            name       = "script"
            mount_path = "/app"
          }

          working_dir = "/app"
        }

        volume {
          name = "script"
          config_map {
            name = kubernetes_config_map_v1.webhook_script.metadata[0].name
          }
        }
      }
    }
  }
}

resource "kubernetes_service_v1" "webhook" {
  metadata {
    name      = "grafana-webhook-receiver"
    namespace = var.namespace
  }

  spec {
    selector = {
      app = "grafana-webhook-receiver"
    }

    port {
      port        = 80
      target_port = 8080
    }

    type = "LoadBalancer"
  }
}
