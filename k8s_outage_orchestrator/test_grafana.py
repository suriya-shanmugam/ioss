from grafana import GrafanaAlertMonitor
from orchestrator_types import AlertMatcher


def test_alert_matches_pod_state_alert_by_namespace_container_and_pod_prefix():
    monitor = GrafanaAlertMonitor()
    alert = {
        "labels": {
            "alertname": "PodCrashLoopBackOff",
            "namespace": "online-boutique",
            "container": "server",
            "pod": "adservice-7b9c8d5f4b-abcde",
        },
        "status": {"state": "active"},
    }

    assert monitor._alert_matches(
        alert,
        "PodCrashLoopBackOff",
        AlertMatcher(
            namespace="online-boutique",
            exact_labels={"container": "server"},
            pod_prefixes=["adservice-"],
        ),
    )


def test_alert_does_not_match_wrong_workload_prefix():
    monitor = GrafanaAlertMonitor()
    alert = {
        "labels": {
            "alertname": "PodCrashLoopBackOff",
            "namespace": "online-boutique",
            "container": "server",
            "pod": "frontend-6b7cd56d6f-abcde",
        },
        "status": {"state": "active"},
    }

    assert not monitor._alert_matches(
        alert,
        "PodCrashLoopBackOff",
        AlertMatcher(
            namespace="online-boutique",
            exact_labels={"container": "server"},
            pod_prefixes=["adservice-"],
        ),
    )


def test_alert_matches_exact_resource_label():
    monitor = GrafanaAlertMonitor()
    alert = {
        "labels": {
            "alertname": "HPAMaxReplicasReached",
            "namespace": "online-boutique",
            "horizontalpodautoscaler": "frontend",
        },
        "status": {"state": "active"},
    }

    assert monitor._alert_matches(
        alert,
        "HPAMaxReplicasReached",
        AlertMatcher(
            namespace="online-boutique",
            label_in={"horizontalpodautoscaler": ["frontend"]},
        ),
    )
