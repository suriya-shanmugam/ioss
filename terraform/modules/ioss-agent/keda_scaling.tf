resource "kubectl_manifest" "ioss_agent_trigger_auth" {
  yaml_body = yamlencode({
    apiVersion = "keda.sh/v1alpha1"
    kind       = "TriggerAuthentication"
    metadata = {
      name      = "ioss-agent-queue-worker-trigger-auth"
      namespace = var.namespace
    }
    spec = {
      podIdentity = {
        provider = "aws-eks"
      }
    }
  })

  depends_on = [
    kubernetes_deployment.ioss_agent_queue_worker,
  ]
}

resource "kubectl_manifest" "ioss_agent_queue_scaled_object" {
  yaml_body = yamlencode({
    apiVersion = "keda.sh/v1alpha1"
    kind       = "ScaledObject"
    metadata = {
      name      = "ioss-agent-queue-worker"
      namespace = var.namespace
    }
    spec = {
      minReplicaCount = 1
      maxReplicaCount = 5
      scaleTargetRef = {
        name = kubernetes_deployment.ioss_agent_queue_worker.metadata[0].name
      }
      triggers = [
        {
          type = "aws-sqs-queue"
          authenticationRef = {
            name = "ioss-agent-queue-worker-trigger-auth"
          }
          metadata = {
            queueURL        = var.agent_work_queue_url
            queueLength     = "1"
            awsRegion       = var.region
            scaleOnInFlight = "false"
          }
        }
      ]
    }
  })

  depends_on = [
    kubectl_manifest.ioss_agent_trigger_auth,
  ]
}
