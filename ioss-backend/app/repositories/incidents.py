import base64
import json
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError
from ioss_common.workflow import IncidentStatus
from opentelemetry import trace

from app.db.dynamo import get_incidents_table
from app.events.builders import build_incident_event
from app.events.models import IncidentEventType
from app.events.publisher import publish_event
from app.models import (
    ActionItem,
    GrafanaWebhook,
    IncidentDetail,
    IncidentListResponse,
    IncidentRemediation,
    IncidentSummary,
    InsightItem,
)
from app.repositories.incident_step_attempts import list_incident_step_attempts_for_incident
from app.repositories.incident_steps import list_incident_steps
from app.services.incident_lifecycle_state_machine import is_active_incident_status
from app.tracing_utils import traced

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)
DEDUP_CREATED_AT_WINDOW_SECONDS = 300


def encode_token(key: dict[str, Any] | None) -> str | None:
    if not key:
        return None
    return base64.urlsafe_b64encode(json.dumps(key).encode()).decode()


def decode_token(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(token.encode()).decode())
    except Exception:
        return None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _lease_expiry_iso(lease_seconds: int) -> str:
    return (
        (datetime.now(timezone.utc) + timedelta(seconds=lease_seconds))
        .isoformat()
        .replace("+00:00", "Z")
    )


def _parse_iso8601(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def extract_alert_key_from_generator_url(generator_url: str | None) -> str | None:
    if not generator_url:
        return None

    parsed = urlparse(generator_url)
    query_params = parse_qs(parsed.query)
    for key in ("ruleUid", "alertRuleUid", "uid"):
        values = query_params.get(key)
        if values and values[0]:
            return values[0]

    path_segments = [segment for segment in parsed.path.split("/") if segment]
    for index, segment in enumerate(path_segments):
        if segment == "grafana" and index + 1 < len(path_segments):
            candidate = path_segments[index + 1]
            if candidate not in {"view", "edit"}:
                return candidate

    return None


def create_incident_in_db(webhook: GrafanaWebhook) -> str:
    with tracer.start_as_current_span(
        "create_incident_in_db",
        attributes={
            "grafana.receiver": webhook.receiver,
            "grafana.alert_count": len(webhook.alerts),
        },
    ) as span:
        try:
            incidents_table = get_incidents_table()
            if not webhook.alerts:
                raise ValueError("Grafana webhook must include at least one alert")
            main_alert = webhook.alerts[0]
            incident_id = f"inc-{str(uuid.uuid4())[:8]}"
            alert_key = extract_alert_key_from_generator_url(main_alert.generatorURL)

            current_span = trace.get_current_span()
            trace_id = (
                format(current_span.get_span_context().trace_id, "032x")
                if current_span and current_span.get_span_context().is_valid
                else "00000000000000000000000000000000"
            )

            span.set_attribute("incident.id", incident_id)
            span.set_attribute("incident.alert_name", main_alert.labels.alertname)
            span.set_attribute("incident.severity", main_alert.labels.severity)

            item = {
                "incident_id": incident_id,
                "created_at": main_alert.startsAt,
                "status": IncidentStatus.NEW.value,
                "alert_name": main_alert.labels.alertname,
                "severity": main_alert.labels.severity,
                "trace_id": trace_id,
                "grafana_metadata": {
                    "alert_key": alert_key,
                    "fingerprint": main_alert.fingerprint,
                    "generatorURL": main_alert.generatorURL,
                    "labels": main_alert.labels.model_dump(),
                    "annotations": main_alert.annotations.model_dump(),
                },
                "workflow_cycle_count": 1,
                "last_step_summary": "",
                "last_error": "",
                "insights": [],
                "actions": [],
                "resolution_summary": "",
                "remediation": None,
            }

            incidents_table.put_item(Item=item)
            logger.info(
                "Created incident incident_id=%s status=%s", incident_id, IncidentStatus.NEW.value
            )
            try:
                publish_event(build_incident_event(IncidentEventType.INCIDENT_CREATED, incident_id))
            except Exception:
                logger.exception(
                    "Failed to publish incident created event incident_id=%s",
                    incident_id,
                )
            return incident_id
        except Exception as exc:
            logger.exception("Failed to create incident error=%s", exc)
            raise


def put_incident_item(item: dict[str, Any]) -> None:
    get_incidents_table().put_item(Item=item)


def _validate_incident_summary(item: dict[str, Any]) -> IncidentSummary:
    return IncidentSummary.model_validate(item)


def _serialize_insights(insights: Sequence[InsightItem | dict[str, Any]]) -> list[dict[str, Any]]:
    return [InsightItem.model_validate(item).model_dump(mode="json") for item in insights]


def _serialize_actions(actions: Sequence[ActionItem | dict[str, Any]]) -> list[dict[str, Any]]:
    return [ActionItem.model_validate(item).model_dump(mode="json") for item in actions]


def _extract_diagnosis_context(steps) -> dict[str, Any] | None:
    for step in reversed(list(steps)):
        result_payload = step.result_payload
        if result_payload is not None:
            diagnosis_context = getattr(result_payload, "diagnosis_context", None)
            if diagnosis_context is not None:
                if hasattr(diagnosis_context, "model_dump"):
                    return diagnosis_context.model_dump(mode="json", exclude_none=True)
                if isinstance(diagnosis_context, dict):
                    return diagnosis_context

        input_payload = step.input_payload
        if input_payload is not None:
            diagnosis_context = getattr(input_payload, "diagnosis_context", None)
            if diagnosis_context is not None:
                if hasattr(diagnosis_context, "model_dump"):
                    return diagnosis_context.model_dump(mode="json", exclude_none=True)
                if isinstance(diagnosis_context, dict):
                    return diagnosis_context
    return None


@traced(
    "find_active_incident_by_fingerprint",
    attrs={
        "fingerprint": ("incident.has_fingerprint", bool),
        "incoming_created_at": ("incident.has_created_at", bool),
    },
    result_attrs=lambda incident: {"incident.id": incident.incident_id} if incident else {},
)
def find_active_incident_by_fingerprint(
    fingerprint: str | None, incoming_created_at: str | None
) -> IncidentSummary | None:
    if not fingerprint or not incoming_created_at:
        return None

    current_span = trace.get_current_span()
    current_span.set_attribute("incident.fingerprint", fingerprint)
    incidents_table = get_incidents_table()
    response = incidents_table.scan(
        FilterExpression=Attr("grafana_metadata.fingerprint").eq(fingerprint)
        & Attr("status").is_in(
            [status.value for status in IncidentStatus if is_active_incident_status(status)]
        )
    )
    items = response.get("Items", [])
    current_span.set_attribute("incident.candidate_count", len(items))
    if not items:
        return None

    incoming_created_at_dt = _parse_iso8601(incoming_created_at)
    if incoming_created_at_dt is None:
        return None

    matching_items = []
    for item in items:
        existing_created_at_dt = _parse_iso8601(item.get("created_at"))
        if existing_created_at_dt is None:
            continue
        created_at_gap_seconds = abs(
            (incoming_created_at_dt - existing_created_at_dt).total_seconds()
        )
        if created_at_gap_seconds <= DEDUP_CREATED_AT_WINDOW_SECONDS:
            matching_items.append(item)

    current_span.set_attribute("incident.dedup_match_count", len(matching_items))
    if not matching_items:
        return None

    incident = _validate_incident_summary(
        max(
            matching_items,
            key=lambda item: item.get("updated_at") or item.get("created_at") or "",
        )
    )
    return incident


@traced(
    "update_incident_analysis",
    attrs={
        "incident_id": "incident.id",
        "new_insights": ("incident.insight_count", len),
        "new_actions": ("incident.action_count", len),
        "final_status": ("incident.status_target", lambda status: status.value),
    },
)
def update_incident_analysis(
    incident_id: str,
    new_insights: Sequence[InsightItem | dict[str, Any]],
    new_actions: Sequence[ActionItem | dict[str, Any]],
    summary: str,
    final_status: IncidentStatus,
) -> None:
    try:
        incidents_table = get_incidents_table()
        timestamp = _now_iso()
        response = incidents_table.update_item(
            Key={"incident_id": incident_id},
            UpdateExpression="""
                SET #status = :status,
                    resolution_summary = :summary,
                    insights = list_append(if_not_exists(insights, :empty_list), :new_insights),
                    actions = list_append(if_not_exists(actions, :empty_list), :new_actions),
                    updated_at = :timestamp
            """,
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":status": final_status.value,
                ":summary": summary,
                ":new_insights": _serialize_insights(new_insights),
                ":new_actions": _serialize_actions(new_actions),
                ":timestamp": timestamp,
                ":empty_list": [],
            },
            ReturnValues="UPDATED_NEW",
        )
        logger.info(
            "Updated incident analysis incident_id=%s final_status=%s",
            incident_id,
            final_status,
        )
        try:
            publish_event(build_incident_event(IncidentEventType.INCIDENT_UPDATED, incident_id))
        except Exception:
            logger.exception(
                "Failed to publish incident updated event after analysis incident_id=%s",
                incident_id,
            )
        return response
    except Exception as exc:
        logger.exception(
            "Failed to update incident analysis incident_id=%s error=%s", incident_id, exc
        )
        raise


@traced(
    "update_incident_status",
    attrs={
        "incident_id": "incident.id",
        "status": (
            "incident.status_target",
            lambda status: status.value if status is not None else "",
        ),
        "resolution_summary": ("incident.has_resolution_summary", lambda value: value is not None),
        "last_error": ("incident.has_last_error", lambda value: value is not None),
    },
)
def update_incident_status(
    incident_id: str,
    *,
    status: IncidentStatus | None = None,
    workflow_cycle_count: int | None = None,
    last_step_summary: str | None = None,
    resolution_summary: str | None = None,
    last_error: str | None = None,
    remediation: IncidentRemediation | dict[str, Any] | None = None,
) -> None:
    try:
        incidents_table = get_incidents_table()
        timestamp = _now_iso()

        updates: list[str] = ["updated_at = :timestamp"]
        values: dict[str, object] = {":timestamp": timestamp}
        names: dict[str, str] = {}

        if status is not None:
            names["#status"] = "status"
            updates.append("#status = :status")
            values[":status"] = status.value

        if workflow_cycle_count is not None:
            updates.append("workflow_cycle_count = :workflow_cycle_count")
            values[":workflow_cycle_count"] = workflow_cycle_count

        if last_step_summary is not None:
            updates.append("last_step_summary = :last_step_summary")
            values[":last_step_summary"] = last_step_summary

        if resolution_summary is not None:
            updates.append("resolution_summary = :resolution_summary")
            values[":resolution_summary"] = resolution_summary

        if last_error is not None:
            updates.append("last_error = :last_error")
            values[":last_error"] = last_error

        if remediation is not None:
            updates.append("remediation = :remediation")
            values[":remediation"] = IncidentRemediation.model_validate(remediation).model_dump(
                mode="json"
            )

        kwargs = {
            "Key": {"incident_id": incident_id},
            "UpdateExpression": "SET " + ", ".join(updates),
            "ExpressionAttributeValues": values,
            "ReturnValues": "UPDATED_NEW",
        }
        if names:
            kwargs["ExpressionAttributeNames"] = names

        response = incidents_table.update_item(**kwargs)
        try:
            publish_event(build_incident_event(IncidentEventType.INCIDENT_UPDATED, incident_id))
        except Exception:
            logger.exception(
                "Failed to publish incident updated event incident_id=%s",
                incident_id,
            )
        return response
    except Exception as exc:
        logger.exception(
            "Failed to update incident status incident_id=%s error=%s", incident_id, exc
        )
        raise


def acquire_incident_notification_lease(
    incident_id: str, lease_owner: str, lease_seconds: int
) -> bool:
    try:
        incidents_table = get_incidents_table()
        incidents_table.update_item(
            Key={"incident_id": incident_id},
            UpdateExpression="""
                SET notification_lease_owner = :lease_owner,
                    notification_lease_expires_at = :lease_expires_at,
                    updated_at = :timestamp
            """,
            ConditionExpression="""
                attribute_exists(incident_id)
                AND attribute_not_exists(notification_processed_at)
                AND (
                    attribute_not_exists(notification_lease_owner)
                    OR notification_lease_expires_at < :now
                )
            """,
            ExpressionAttributeValues={
                ":lease_owner": lease_owner,
                ":lease_expires_at": _lease_expiry_iso(lease_seconds),
                ":now": _now_iso(),
                ":timestamp": _now_iso(),
            },
        )
        return True
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        if error_code == "ConditionalCheckFailedException":
            return False
        raise


def complete_incident_notification(
    incident_id: str,
    lease_owner: str,
    email_recipients: Sequence[str] | None = None,
    slack_channels: Sequence[str] | None = None,
) -> None:
    incidents_table = get_incidents_table()
    processed_at = _now_iso()
    email_recipient_list = list(email_recipients or [])
    slack_channel_list = list(slack_channels or [])
    recipient_count = len(email_recipient_list) + len(slack_channel_list)
    update_expression = """
        SET notification_processed_at = :processed_at,
            notification_recipient_count = :recipient_count,
            notification_email_recipients = :email_recipients,
            notification_slack_channels = :slack_channels,
            updated_at = :timestamp
    """
    expression_attribute_values = {
        ":processed_at": processed_at,
        ":recipient_count": recipient_count,
        ":email_recipients": email_recipient_list,
        ":slack_channels": slack_channel_list,
        ":timestamp": processed_at,
        ":lease_owner": lease_owner,
    }

    if recipient_count > 0:
        update_expression += ", notification_sent_at = :sent_at"
        expression_attribute_values[":sent_at"] = processed_at

    incidents_table.update_item(
        Key={"incident_id": incident_id},
        UpdateExpression=update_expression
        + " REMOVE notification_lease_owner, notification_lease_expires_at",
        ConditionExpression="""
            notification_lease_owner = :lease_owner
            AND attribute_not_exists(notification_processed_at)
        """,
        ExpressionAttributeValues=expression_attribute_values,
    )


def release_incident_notification_lease(incident_id: str, lease_owner: str) -> None:
    try:
        incidents_table = get_incidents_table()
        incidents_table.update_item(
            Key={"incident_id": incident_id},
            UpdateExpression="REMOVE notification_lease_owner, notification_lease_expires_at",
            ConditionExpression="notification_lease_owner = :lease_owner",
            ExpressionAttributeValues={":lease_owner": lease_owner},
        )
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        if error_code != "ConditionalCheckFailedException":
            raise


@traced(
    "list_incidents",
    attrs={
        "status": ("incident.filter_status", lambda value: value or ""),
        "limit": "incident.limit",
        "next_token": ("incident.has_next_token", bool),
    },
    result_attrs=lambda result: {
        "incident.result_count": len(result.items),
        "incident.has_more_results": bool(result.next_token),
    },
)
def list_incidents(
    status: str | None = None, limit: int = 10, next_token: str | None = None
) -> IncidentListResponse:
    scan_params: dict[str, Any] = {
        "Limit": limit,
        "ProjectionExpression": (
            "incident_id, created_at, updated_at, #s, alert_name, severity, trace_id, workflow_cycle_count, "
            "grafana_metadata, last_step_summary, last_error"
        ),
        "ExpressionAttributeNames": {"#s": "status"},
    }

    if next_token:
        start_key = decode_token(next_token)
        if start_key is not None:
            scan_params["ExclusiveStartKey"] = start_key

    try:
        incidents_table = get_incidents_table()
        if status:
            response = incidents_table.query(
                IndexName="StatusIndex",
                KeyConditionExpression=Key("status").eq(status),
                ScanIndexForward=False,
                **scan_params,
            )
        else:
            response = incidents_table.scan(**scan_params)

        items = [_validate_incident_summary(item) for item in response.get("Items", [])]
        last_key = response.get("LastEvaluatedKey", None)
        return IncidentListResponse(items=items, next_token=encode_token(last_key))

    except Exception as exc:
        logger.exception("Failed to list incidents status=%s error=%s", status, exc)
        raise


@traced(
    "get_incident_detail",
    attrs={"incident_id": "incident.id"},
    result_attrs=lambda result: {
        "incident.found": result is not None,
        "incident.status": result.status.value if result is not None else "",
        "incident.step_count": len(result.steps) if result is not None else 0,
    },
)
def get_incident_detail(incident_id: str) -> IncidentDetail | None:
    try:
        incidents_table = get_incidents_table()
        response = incidents_table.get_item(Key={"incident_id": incident_id})
        item = response.get("Item")
        if item:
            steps = list_incident_steps(incident_id)
            attempts_by_step_id: dict[str, list] = {}
            attempts = list_incident_step_attempts_for_incident(incident_id)
            for attempt in attempts:
                attempts_by_step_id.setdefault(attempt.step_id, []).append(attempt)
            for step in steps:
                step.attempts = attempts_by_step_id.get(step.step_id, [])
            item["diagnosis_context"] = _extract_diagnosis_context(steps)
            item["steps"] = [step.model_dump(mode="json") for step in steps]
            incident = IncidentDetail.model_validate(item)
            trace.get_current_span().set_attribute("incident.attempt_count", len(attempts))
            return incident
        return None
    except Exception as exc:
        logger.exception("Failed to get incident detail incident_id=%s error=%s", incident_id, exc)
        raise


def scan_all_incidents() -> list[dict[str, Any]]:
    table = get_incidents_table()
    response = table.scan()
    items = response.get("Items", [])
    while response.get("LastEvaluatedKey"):
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items.extend(response.get("Items", []))
    return items


def delete_incidents(items: list[dict[str, Any]]) -> None:
    with get_incidents_table().batch_writer() as batch:
        for incident in items:
            batch.delete_item(Key={"incident_id": incident["incident_id"]})


def put_incident_items(items: list[dict[str, Any]]) -> None:
    with get_incidents_table().batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)
