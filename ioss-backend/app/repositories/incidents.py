import base64
import json
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError
from ioss_common.workflow import IncidentStatus

from app.db.dynamo import get_incidents_table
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

logger = logging.getLogger(__name__)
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


def create_incident_in_db(webhook: GrafanaWebhook) -> str:
    try:
        incidents_table = get_incidents_table()
        if not webhook.alerts:
            raise ValueError("Grafana webhook must include at least one alert")
        main_alert = webhook.alerts[0]
        incident_id = f"inc-{str(uuid.uuid4())[:8]}"

        item = {
            "incident_id": incident_id,
            "created_at": main_alert.startsAt,
            "status": IncidentStatus.NEW.value,
            "alert_name": main_alert.labels.alertname,
            "severity": main_alert.labels.severity,
            "grafana_metadata": {
                "fingerprint": main_alert.fingerprint,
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


def find_active_incident_by_fingerprint(
    fingerprint: str | None, incoming_created_at: str | None
) -> IncidentSummary | None:
    if not fingerprint or not incoming_created_at:
        return None

    incidents_table = get_incidents_table()
    response = incidents_table.scan(
        FilterExpression=Attr("grafana_metadata.fingerprint").eq(fingerprint)
        & Attr("status").is_in(
            [status.value for status in IncidentStatus if is_active_incident_status(status)]
        )
    )
    items = response.get("Items", [])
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

    if not matching_items:
        return None

    return _validate_incident_summary(
        max(
            matching_items,
            key=lambda item: item.get("updated_at") or item.get("created_at") or "",
        )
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
                ":timestamp": _now_iso(),
                ":empty_list": [],
            },
            ReturnValues="UPDATED_NEW",
        )
        logger.info(
            "Updated incident analysis incident_id=%s final_status=%s", incident_id, final_status
        )
        return response
    except Exception as exc:
        logger.exception(
            "Failed to update incident analysis incident_id=%s error=%s", incident_id, exc
        )
        raise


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

        updates: list[str] = ["updated_at = :timestamp"]
        values: dict[str, object] = {":timestamp": _now_iso()}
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

        return incidents_table.update_item(**kwargs)
    except Exception as exc:
        logger.exception(
            "Failed to update incident status incident_id=%s error=%s", incident_id, exc
        )
        raise


def acquire_incident_email_notification_lease(
    incident_id: str, lease_owner: str, lease_seconds: int
) -> bool:
    try:
        incidents_table = get_incidents_table()
        incidents_table.update_item(
            Key={"incident_id": incident_id},
            UpdateExpression="""
                SET email_notification_lease_owner = :lease_owner,
                    email_notification_lease_expires_at = :lease_expires_at,
                    updated_at = :timestamp
            """,
            ConditionExpression="""
                attribute_exists(incident_id)
                AND attribute_not_exists(email_notification_processed_at)
                AND (
                    attribute_not_exists(email_notification_lease_owner)
                    OR email_notification_lease_expires_at < :now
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


def complete_incident_email_notification(
    incident_id: str, lease_owner: str, recipient_count: int
) -> None:
    incidents_table = get_incidents_table()
    processed_at = _now_iso()
    update_expression = """
        SET email_notification_processed_at = :processed_at,
            email_notification_recipient_count = :recipient_count,
            updated_at = :timestamp
    """
    expression_attribute_values = {
        ":processed_at": processed_at,
        ":recipient_count": recipient_count,
        ":timestamp": processed_at,
        ":lease_owner": lease_owner,
    }

    if recipient_count > 0:
        update_expression += ", email_notification_sent_at = :sent_at"
        expression_attribute_values[":sent_at"] = processed_at

    incidents_table.update_item(
        Key={"incident_id": incident_id},
        UpdateExpression=update_expression
        + " REMOVE email_notification_lease_owner, email_notification_lease_expires_at",
        ConditionExpression="""
            email_notification_lease_owner = :lease_owner
            AND attribute_not_exists(email_notification_processed_at)
        """,
        ExpressionAttributeValues=expression_attribute_values,
    )


def release_incident_email_notification_lease(incident_id: str, lease_owner: str) -> None:
    try:
        incidents_table = get_incidents_table()
        incidents_table.update_item(
            Key={"incident_id": incident_id},
            UpdateExpression="REMOVE email_notification_lease_owner, email_notification_lease_expires_at",
            ConditionExpression="email_notification_lease_owner = :lease_owner",
            ExpressionAttributeValues={":lease_owner": lease_owner},
        )
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        if error_code != "ConditionalCheckFailedException":
            raise


def list_incidents(
    status: str | None = None, limit: int = 10, next_token: str | None = None
) -> IncidentListResponse:
    scan_params: dict[str, Any] = {
        "Limit": limit,
        "ProjectionExpression": (
            "incident_id, created_at, updated_at, #s, alert_name, severity, workflow_cycle_count, "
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


def get_incident_detail(incident_id: str) -> IncidentDetail | None:
    try:
        incidents_table = get_incidents_table()
        response = incidents_table.get_item(Key={"incident_id": incident_id})
        item = response.get("Item")
        if item:
            steps = list_incident_steps(incident_id)
            attempts_by_step_id: dict[str, list] = {}
            for attempt in list_incident_step_attempts_for_incident(incident_id):
                attempts_by_step_id.setdefault(attempt.step_id, []).append(attempt)
            for step in steps:
                step.attempts = attempts_by_step_id.get(step.step_id, [])
            item["diagnosis_context"] = _extract_diagnosis_context(steps)
            item["steps"] = [step.model_dump(mode="json") for step in steps]
            return IncidentDetail.model_validate(item)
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
