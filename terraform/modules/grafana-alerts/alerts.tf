resource "grafana_folder" "outage_orchestrator" {
  title = "Outage Orchestrator"
}

resource "grafana_contact_point" "ai_agent_webhook" {
  name = "AI-Outage-Agent"

  webhook {
    url                     = var.webhook_url
    disable_resolve_message = false
  }
}

resource "grafana_notification_policy" "ai_routing" {
  contact_point = grafana_contact_point.ai_agent_webhook.name
  group_by      = ["alertname", "cluster", "namespace", "pod"]

  policy {
    matcher {
      label = "folder"
      match = "="
      value = "Outage Orchestrator"
    }
  }
}

resource "grafana_rule_group" "k8s_events" {
  name             = "K8s-Events"
  folder_uid       = grafana_folder.outage_orchestrator.uid
  interval_seconds = 20

  rule {
    name           = "PodCrashLoopBackOff"
    condition      = "C"
    no_data_state  = "OK"
    exec_err_state = "Alerting"
    annotations    = { summary = "Pod is in CrashLoopBackOff state" }
    data {
      relative_time_range {
        from = 60
        to   = 0
      }
      ref_id         = "A"
      datasource_uid = "grafanacloud-prom"
      model = jsonencode({
        expr  = "max by (namespace, pod, container) (max_over_time(kube_pod_container_status_waiting_reason{namespace=\"online-boutique\", reason=\"CrashLoopBackOff\"}[60s])) unless on (namespace, pod, container) max by (namespace, pod, container) (max_over_time(kube_pod_container_status_last_terminated_reason{namespace=\"online-boutique\", reason=\"OOMKilled\"}[60s]))"
        refId = "A"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "B"
      datasource_uid = "__expr__"
      model = jsonencode({
        conditions    = [{ evaluator = { params = [0, 0], type = "gt" }, operator = { type = "and" }, query = { params = ["A"] }, reducer = { params = [], type = "last" }, type = "avg" }]
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "A"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        reducer       = "last"
        refId         = "B"
        type          = "reduce"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "C"
      datasource_uid = "__expr__"
      model = jsonencode({
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "$B > 0"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        refId         = "C"
        type          = "math"
      })
    }
  }

  rule {
    name           = "PodOOMKilled"
    condition      = "C"
    no_data_state  = "OK"
    exec_err_state = "Alerting"
    annotations    = { summary = "Pod was OOMKilled" }
    data {
      relative_time_range {
        from = 60
        to   = 0
      }
      ref_id         = "A"
      datasource_uid = "grafanacloud-prom"
      model = jsonencode({
        expr  = "max by (namespace, pod, container) (max_over_time(kube_pod_container_status_last_terminated_reason{namespace=\"online-boutique\", reason=\"OOMKilled\"}[60s]))"
        refId = "A"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "B"
      datasource_uid = "__expr__"
      model = jsonencode({
        conditions    = [{ evaluator = { params = [0, 0], type = "gt" }, operator = { type = "and" }, query = { params = ["A"] }, reducer = { params = [], type = "last" }, type = "avg" }]
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "A"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        reducer       = "last"
        refId         = "B"
        type          = "reduce"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "C"
      datasource_uid = "__expr__"
      model = jsonencode({
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "$B > 0"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        refId         = "C"
        type          = "math"
      })
    }
  }

  rule {
    name           = "PodImagePullBackOff"
    condition      = "C"
    no_data_state  = "OK"
    exec_err_state = "Alerting"
    annotations    = { summary = "Pod is failing to pull its image" }
    data {
      relative_time_range {
        from = 60
        to   = 0
      }
      ref_id         = "A"
      datasource_uid = "grafanacloud-prom"
      model = jsonencode({
        expr  = "max by (namespace, pod, container) (max_over_time(kube_pod_container_status_waiting_reason{namespace=\"online-boutique\", reason=~\"ErrImagePull|ImagePullBackOff\"}[60s]))"
        refId = "A"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "B"
      datasource_uid = "__expr__"
      model = jsonencode({
        conditions    = [{ evaluator = { params = [0, 0], type = "gt" }, operator = { type = "and" }, query = { params = ["A"] }, reducer = { params = [], type = "last" }, type = "avg" }]
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "A"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        reducer       = "last"
        refId         = "B"
        type          = "reduce"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "C"
      datasource_uid = "__expr__"
      model = jsonencode({
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "$B > 0"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        refId         = "C"
        type          = "math"
      })
    }
  }

  rule {
    name           = "PodFailedScheduling"
    condition      = "C"
    no_data_state  = "OK"
    exec_err_state = "Alerting"
    annotations    = { summary = "Pod is pending and cannot be scheduled" }
    data {
      relative_time_range {
        from = 60
        to   = 0
      }
      ref_id         = "A"
      datasource_uid = "grafanacloud-prom"
      model = jsonencode({
        expr  = "max by (namespace, pod) (max_over_time(kube_pod_status_unschedulable{namespace=\"online-boutique\"}[60s]))"
        refId = "A"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "B"
      datasource_uid = "__expr__"
      model = jsonencode({
        conditions    = [{ evaluator = { params = [0, 0], type = "gt" }, operator = { type = "and" }, query = { params = ["A"] }, reducer = { params = [], type = "last" }, type = "avg" }]
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "A"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        reducer       = "last"
        refId         = "B"
        type          = "reduce"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "C"
      datasource_uid = "__expr__"
      model = jsonencode({
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "$B > 0"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        refId         = "C"
        type          = "math"
      })
    }
  }

  rule {
    name           = "PodEndpointsNotReady"
    condition      = "C"
    no_data_state  = "OK"
    exec_err_state = "Alerting"
    annotations    = { summary = "Frontend service has a not-ready endpoint for an extended period" }
    data {
      relative_time_range {
        from = 20
        to   = 0
      }
      ref_id         = "A"
      datasource_uid = "grafanacloud-prom"
      model = jsonencode({
        expr  = "sum by (namespace, endpoint) (max_over_time(kube_endpoint_address{namespace=\"online-boutique\", endpoint=\"frontend\", ready=\"false\"}[60s]))"
        refId = "A"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "B"
      datasource_uid = "__expr__"
      model = jsonencode({
        conditions    = [{ evaluator = { params = [0, 0], type = "gt" }, operator = { type = "and" }, query = { params = ["A"] }, reducer = { params = [], type = "last" }, type = "avg" }]
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "A"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        reducer       = "last"
        refId         = "B"
        type          = "reduce"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "C"
      datasource_uid = "__expr__"
      model = jsonencode({
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "$B > 0"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        refId         = "C"
        type          = "math"
      })
    }
  }

}

resource "grafana_rule_group" "k8s_metrics" {
  name             = "K8s-Metrics"
  folder_uid       = grafana_folder.outage_orchestrator.uid
  interval_seconds = 20

  rule {
    name           = "PVCFull"
    condition      = "C"
    no_data_state  = "OK"
    exec_err_state = "Alerting"
    annotations    = { summary = "PVC is full (less than 5MB available)" }
    data {
      relative_time_range {
        from = 300
        to   = 0
      }
      ref_id         = "A"
      datasource_uid = "grafanacloud-prom"
      model = jsonencode({
        expr  = "kubelet_volume_stats_available_bytes{namespace=\"online-boutique\", persistentvolumeclaim=\"frontend-data\"}"
        refId = "A"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "B"
      datasource_uid = "__expr__"
      model = jsonencode({
        conditions    = [{ evaluator = { params = [0, 0], type = "gt" }, operator = { type = "and" }, query = { params = ["A"] }, reducer = { params = [], type = "last" }, type = "avg" }]
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "A"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        reducer       = "last"
        refId         = "B"
        type          = "reduce"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "C"
      datasource_uid = "__expr__"
      model = jsonencode({
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "$B < 5000000"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        refId         = "C"
        type          = "math"
      })
    }
  }

  rule {
    name           = "HPAMaxReplicasReached"
    condition      = "C"
    no_data_state  = "OK"
    exec_err_state = "Alerting"
    annotations    = { summary = "HPA has reached max replicas and is scaling limited" }
    data {
      relative_time_range {
        from = 300
        to   = 0
      }
      ref_id         = "A"
      datasource_uid = "grafanacloud-prom"
      model = jsonencode({
        expr  = "kube_horizontalpodautoscaler_status_condition{namespace=\"online-boutique\", horizontalpodautoscaler=\"frontend\", condition=\"ScalingLimited\", status=\"true\"}"
        refId = "A"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "B"
      datasource_uid = "__expr__"
      model = jsonencode({
        conditions    = [{ evaluator = { params = [0, 0], type = "gt" }, operator = { type = "and" }, query = { params = ["A"] }, reducer = { params = [], type = "last" }, type = "avg" }]
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "A"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        reducer       = "last"
        refId         = "B"
        type          = "reduce"
      })
    }
    data {
      relative_time_range {
        from = 0
        to   = 0
      }
      ref_id         = "C"
      datasource_uid = "__expr__"
      model = jsonencode({
        datasource    = { name = "Expression", type = "__expr__", uid = "__expr__" }
        expression    = "$B > 0"
        hide          = false
        intervalMs    = 1000
        maxDataPoints = 43200
        refId         = "C"
        type          = "math"
      })
    }
  }
}
