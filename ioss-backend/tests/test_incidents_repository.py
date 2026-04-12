from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError
from ioss_common.workflow import IncidentStatus

from app.models import (
    IncidentDetail,
    IncidentListResponse,
    IncidentStep,
    IncidentStepAttempt,
    IncidentStepState,
)
from app.repositories import incidents as incident_repo


def test_encode_decode_token_round_trip():
    token = incident_repo.encode_token({"incident_id": "inc-123"})

    assert incident_repo.decode_token(token) == {"incident_id": "inc-123"}


def test_decode_token_returns_none_for_invalid_value():
    assert incident_repo.decode_token("not-a-token") is None


def test_create_incident_in_db_writes_expected_item(sample_webhook, monkeypatch):
    table = Mock()
    publish_event = Mock()
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(incident_repo.uuid, "uuid4", Mock(return_value="abcd1234efgh5678"))
    monkeypatch.setattr(incident_repo, "publish_event", publish_event)

    incident_id = incident_repo.create_incident_in_db(sample_webhook)

    assert incident_id == "inc-abcd1234"
    table.put_item.assert_called_once()
    item = table.put_item.call_args.kwargs["Item"]
    assert item["status"] == IncidentStatus.NEW.value
    assert item["alert_name"] == "HighCPUUsage"
    assert item["severity"] == "critical"
    assert item["workflow_cycle_count"] == 1
    assert item["last_step_summary"] == ""
    assert item["last_error"] == ""
    assert item["grafana_metadata"]["alert_key"] == "efij9qevoi8lcd"
    assert (
        item["grafana_metadata"]["generatorURL"]
        == "https://example.grafana.net/alerting/grafana/efij9qevoi8lcd/view?orgId=1"
    )
    assert item["grafana_metadata"]["labels"]["namespace"] == "payments"
    publish_event.assert_called_once()
    published_event = publish_event.call_args.args[0]
    assert published_event.event_type == "incident.created"
    assert published_event.incident_id == incident_id


def test_extract_alert_key_from_generator_url_supports_path_segment():
    assert (
        incident_repo.extract_alert_key_from_generator_url(
            "https://example.grafana.net/alerting/grafana/efij9qevoi8lcd/view?orgId=1"
        )
        == "efij9qevoi8lcd"
    )


def test_extract_alert_key_from_generator_url_supports_query_param():
    assert (
        incident_repo.extract_alert_key_from_generator_url(
            "https://example.grafana.net/alerting/list?ruleUid=efij9qevoi8lcd"
        )
        == "efij9qevoi8lcd"
    )


def test_extract_alert_key_from_generator_url_returns_none_when_missing():
    assert (
        incident_repo.extract_alert_key_from_generator_url(
            "https://example.grafana.net/alerting/list"
        )
        is None
    )


def test_create_incident_in_db_rejects_empty_alerts(monkeypatch):
    table = Mock()
    publish_event = Mock()
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(incident_repo, "publish_event", publish_event)
    webhook = incident_repo.GrafanaWebhook.model_construct(
        receiver="grafana",
        status="firing",
        alerts=[],
        groupKey="alert-group",
    )

    with pytest.raises(ValueError, match="at least one alert"):
        incident_repo.create_incident_in_db(webhook)

    table.put_item.assert_not_called()
    publish_event.assert_not_called()


def test_create_incident_in_db_does_not_publish_when_write_fails(sample_webhook, monkeypatch):
    table = Mock()
    table.put_item.side_effect = RuntimeError("boom")
    publish_event = Mock()
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(incident_repo, "publish_event", publish_event)

    with pytest.raises(RuntimeError, match="boom"):
        incident_repo.create_incident_in_db(sample_webhook)

    publish_event.assert_not_called()


def test_find_active_incident_by_fingerprint_returns_newest_active_match(monkeypatch):
    table = Mock()
    table.scan.return_value = {
        "Items": [
            {
                "incident_id": "inc-older",
                "status": IncidentStatus.ANALYZING.value,
                "created_at": "2026-04-03T10:01:00Z",
                "alert_name": "HighCPUUsage",
                "severity": "critical",
                "grafana_metadata": {"labels": {}, "annotations": {}},
                "workflow_cycle_count": 1,
            },
            {
                "incident_id": "inc-newer",
                "status": IncidentStatus.EXECUTING.value,
                "updated_at": "2026-04-03T11:00:00Z",
                "created_at": "2026-04-03T10:03:00Z",
                "alert_name": "HighCPUUsage",
                "severity": "critical",
                "grafana_metadata": {"labels": {}, "annotations": {}},
                "workflow_cycle_count": 1,
            },
        ]
    }
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))

    incident = incident_repo.find_active_incident_by_fingerprint(
        "abc123",
        "2026-04-03T10:05:00Z",
    )

    assert incident.incident_id == "inc-newer"
    table.scan.assert_called_once()


def test_find_active_incident_by_fingerprint_returns_none_without_fingerprint():
    assert incident_repo.find_active_incident_by_fingerprint(None, "2026-04-03T10:00:00Z") is None


def test_find_active_incident_by_fingerprint_returns_none_outside_freshness_boundary(monkeypatch):
    table = Mock()
    table.scan.return_value = {
        "Items": [
            {
                "incident_id": "inc-old",
                "status": IncidentStatus.ANALYZING.value,
                "created_at": "2026-04-03T10:00:00Z",
                "alert_name": "HighCPUUsage",
                "severity": "critical",
                "grafana_metadata": {"labels": {}, "annotations": {}},
                "workflow_cycle_count": 1,
            }
        ]
    }
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))

    incident = incident_repo.find_active_incident_by_fingerprint(
        "abc123",
        "2026-04-03T10:06:00Z",
    )

    assert incident is None


def test_update_incident_analysis_updates_expected_fields(monkeypatch):
    table = Mock()
    publish_event = Mock()
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(incident_repo, "publish_event", publish_event)

    incident_repo.update_incident_analysis(
        incident_id="inc-123",
        new_insights=[{"type": "metric"}],
        new_actions=[{"command": "kubectl get pods"}],
        summary="summary",
        final_status=IncidentStatus.RESOLVED,
    )

    table.update_item.assert_called_once()
    kwargs = table.update_item.call_args.kwargs
    assert kwargs["Key"] == {"incident_id": "inc-123"}
    assert kwargs["ExpressionAttributeValues"][":status"] == IncidentStatus.RESOLVED.value
    assert kwargs["ExpressionAttributeValues"][":summary"] == "summary"
    publish_event.assert_called_once()
    published_event = publish_event.call_args.args[0]
    assert published_event.event_type == "incident.updated"
    assert published_event.incident_id == "inc-123"


def test_update_incident_status_publishes_incident_updated_event(monkeypatch):
    table = Mock()
    publish_event = Mock()
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(incident_repo, "publish_event", publish_event)

    incident_repo.update_incident_status(
        "inc-123",
        status=IncidentStatus.ANALYZING,
    )

    table.update_item.assert_called_once()
    publish_event.assert_called_once()
    published_event = publish_event.call_args.args[0]
    assert published_event.event_type == "incident.updated"
    assert published_event.incident_id == "inc-123"


def test_list_incidents_uses_scan_without_status(monkeypatch):
    table = Mock()
    table.scan.return_value = {
        "Items": [
            {
                "incident_id": "inc-1",
                "created_at": "2026-04-03T18:00:00Z",
                "status": "analyzing",
                "alert_name": "HighCPUUsage",
                "severity": "critical",
                "grafana_metadata": {"labels": {}, "annotations": {}},
                "workflow_cycle_count": 1,
            }
        ]
    }
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))

    result = incident_repo.list_incidents(limit=5)

    assert isinstance(result, IncidentListResponse)
    assert result.next_token is None
    assert result.items[0].incident_id == "inc-1"
    table.scan.assert_called_once()
    table.query.assert_not_called()


def test_list_incidents_uses_query_with_status(monkeypatch):
    table = Mock()
    table.query.return_value = {
        "Items": [
            {
                "incident_id": "inc-2",
                "created_at": "2026-04-03T18:00:00Z",
                "status": "resolved",
                "alert_name": "HighCPUUsage",
                "severity": "critical",
                "grafana_metadata": {"labels": {}, "annotations": {}},
                "workflow_cycle_count": 1,
            }
        ]
    }
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))

    result = incident_repo.list_incidents(status="resolved", limit=3)

    assert isinstance(result, IncidentListResponse)
    assert result.next_token is None
    assert result.items[0].incident_id == "inc-2"
    table.query.assert_called_once()
    assert table.query.call_args.kwargs["IndexName"] == "StatusIndex"


def test_get_incident_detail_includes_steps(monkeypatch):
    table = Mock()
    table.get_item.return_value = {
        "Item": {
            "incident_id": "inc-123",
            "status": "analyzing",
            "created_at": "2026-04-03T18:00:00Z",
            "alert_name": "HighCPUUsage",
            "severity": "critical",
            "grafana_metadata": {"labels": {}, "annotations": {}},
            "workflow_cycle_count": 1,
            "insights": [],
            "actions": [],
            "resolution_summary": "",
        }
    }
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(
        incident_repo,
        "list_incident_steps",
        Mock(
            return_value=[
                IncidentStep(
                    step_id="step-1",
                    incident_id="inc-123",
                    state=IncidentStepState.QUEUED,
                    attempt=1,
                    max_attempts=3,
                    next_run_at=None,
                    input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
                    result_payload=None,
                    error_payload=None,
                    claimed_until=None,
                    dispatch_id=None,
                    created_at="2026-04-03T18:00:00Z",
                    updated_at="2026-04-03T18:00:00Z",
                )
            ]
        ),
    )
    monkeypatch.setattr(
        incident_repo,
        "list_incident_step_attempts_for_incident",
        Mock(
            return_value=[
                IncidentStepAttempt(
                    step_id="step-1",
                    attempt=1,
                    incident_id="inc-123",
                    dispatch_id="dispatch-123",
                    workflow_status=IncidentStatus.ANALYZING,
                    step_state=IncidentStepState.QUEUED,
                    input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
                    claimed_until="2026-04-03T18:03:00Z",
                    created_at="2026-04-03T18:00:00Z",
                    updated_at="2026-04-03T18:00:00Z",
                )
            ]
        ),
    )

    detail = incident_repo.get_incident_detail("inc-123")

    assert isinstance(detail, IncidentDetail)
    assert detail.steps[0].step_id == "step-1"
    assert detail.steps[0].attempts[0].attempt == 1
    assert detail.steps[0].attempts[0].dispatch_id == "dispatch-123"


def test_get_incident_detail_fetches_attempts_once_per_incident(monkeypatch):
    table = Mock()
    table.get_item.return_value = {
        "Item": {
            "incident_id": "inc-123",
            "status": "analyzing",
            "created_at": "2026-04-03T18:00:00Z",
            "alert_name": "HighCPUUsage",
            "severity": "critical",
            "grafana_metadata": {"labels": {}, "annotations": {}},
            "workflow_cycle_count": 1,
            "insights": [],
            "actions": [],
            "resolution_summary": "",
        }
    }
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(
        incident_repo,
        "list_incident_steps",
        Mock(
            return_value=[
                IncidentStep(
                    step_id="step-1",
                    incident_id="inc-123",
                    state=IncidentStepState.QUEUED,
                    attempt=1,
                    max_attempts=3,
                    input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
                    created_at="2026-04-03T18:00:00Z",
                ),
                IncidentStep(
                    step_id="step-2",
                    incident_id="inc-123",
                    state=IncidentStepState.QUEUED,
                    attempt=1,
                    max_attempts=3,
                    input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
                    created_at="2026-04-03T18:01:00Z",
                ),
            ]
        ),
    )
    list_attempts = Mock(
        return_value=[
            IncidentStepAttempt(
                step_id="step-1",
                attempt=1,
                incident_id="inc-123",
                dispatch_id="dispatch-1",
                workflow_status=IncidentStatus.ANALYZING,
                step_state=IncidentStepState.QUEUED,
                input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
                created_at="2026-04-03T18:00:00Z",
            ),
            IncidentStepAttempt(
                step_id="step-2",
                attempt=1,
                incident_id="inc-123",
                dispatch_id="dispatch-2",
                workflow_status=IncidentStatus.ANALYZING,
                step_state=IncidentStepState.QUEUED,
                input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
                created_at="2026-04-03T18:01:00Z",
            ),
        ]
    )
    monkeypatch.setattr(incident_repo, "list_incident_step_attempts_for_incident", list_attempts)

    detail = incident_repo.get_incident_detail("inc-123")

    assert detail is not None
    assert [step.step_id for step in detail.steps] == ["step-1", "step-2"]
    assert [step.attempts[0].dispatch_id for step in detail.steps] == ["dispatch-1", "dispatch-2"]
    list_attempts.assert_called_once_with("inc-123")


def test_get_incident_detail_surfaces_diagnosis_context_from_steps(monkeypatch):
    table = Mock()
    table.get_item.return_value = {
        "Item": {
            "incident_id": "inc-123",
            "status": "executing",
            "created_at": "2026-04-03T18:00:00Z",
            "alert_name": "HighCPUUsage",
            "severity": "critical",
            "grafana_metadata": {"labels": {}, "annotations": {}},
            "workflow_cycle_count": 1,
            "insights": [],
            "actions": [],
            "resolution_summary": "",
        }
    }
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))
    monkeypatch.setattr(
        incident_repo,
        "list_incident_steps",
        Mock(
            return_value=[
                IncidentStep(
                    step_id="step-analysis",
                    incident_id="inc-123",
                    state=IncidentStepState.COMPLETED,
                    attempt=1,
                    max_attempts=3,
                    input_payload={"status": "analyzing", "alert": {"receiver": "grafana"}},
                    result_payload={
                        "summary": "api degraded",
                        "decision": "execute",
                        "diagnosis_context": {
                            "incident_summary": "api degraded",
                            "scope": {
                                "namespace": "default",
                                "workload_kind": "Deployment",
                                "workload_name": "api",
                            },
                            "hypothesis": {
                                "category": "crash_loop",
                                "statement": "api pods are crashing",
                                "confidence": "high",
                            },
                            "evidence": [
                                {
                                    "source": "kubernetes",
                                    "summary": "deployment has unavailable replicas",
                                }
                            ],
                            "candidate_targets": {
                                "deployment_name": "api",
                                "pod_names": ["api-123"],
                                "node_names": [],
                            },
                        },
                    },
                    created_at="2026-04-03T18:00:00Z",
                )
            ]
        ),
    )
    monkeypatch.setattr(
        incident_repo,
        "list_incident_step_attempts_for_incident",
        Mock(return_value=[]),
    )

    detail = incident_repo.get_incident_detail("inc-123")

    assert detail is not None
    assert detail.diagnosis_context is not None
    assert detail.diagnosis_context.incident_summary == "api degraded"
    assert detail.diagnosis_context.scope.workload_name == "api"


def test_acquire_incident_notification_lease_returns_false_on_conditional_failure(monkeypatch):
    table = Mock()
    table.update_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "condition failed"}},
        "UpdateItem",
    )
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))

    result = incident_repo.acquire_incident_notification_lease("inc-123", "owner", 30)

    assert result is False


def test_complete_incident_notification_adds_sent_at_for_recipients(monkeypatch):
    table = Mock()
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))

    incident_repo.complete_incident_notification("inc-123", "owner", ["a@example.com"], ["C123"])

    kwargs = table.update_item.call_args.kwargs
    assert "notification_sent_at" in kwargs["UpdateExpression"]
    assert kwargs["ExpressionAttributeValues"][":recipient_count"] == 2
    assert kwargs["ExpressionAttributeValues"][":email_recipients"] == ["a@example.com"]
    assert kwargs["ExpressionAttributeValues"][":slack_channels"] == ["C123"]


def test_release_incident_notification_lease_ignores_conditional_failure(monkeypatch):
    table = Mock()
    table.update_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "condition failed"}},
        "UpdateItem",
    )
    monkeypatch.setattr(incident_repo, "get_incidents_table", Mock(return_value=table))

    incident_repo.release_incident_notification_lease("inc-123", "owner")
