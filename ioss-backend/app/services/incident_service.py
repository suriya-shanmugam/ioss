import base64
import json
import uuid
from datetime import datetime

from boto3.dynamodb.conditions import Key

from app.db.dynamo import incidents_table
from app.models.schemas import GrafanaWebhook


# --- HELPER: Pagination Token Handling ---
def encode_token(key: dict) -> str:
    """Encodes DynamoDB LastEvaluatedKey to a base64 string"""
    if not key:
        return None
    return base64.urlsafe_b64encode(json.dumps(key).encode()).decode()


def decode_token(token: str) -> dict:
    """Decodes base64 string back to DynamoDB Key"""
    if not token:
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(token.encode()).decode())
    except Exception:
        return None


# --- WRITE FUNCTIONS ---
def create_incident_in_db(webhook: GrafanaWebhook) -> str:
    try:
        main_alert = webhook.alerts[0]
        incident_id = f"inc-{str(uuid.uuid4())[:8]}"

        item = {
            "incident_id": incident_id,
            "created_at": main_alert.startsAt,
            "status": "inprogress",
            "alert_name": main_alert.labels.alertname,
            "severity": main_alert.labels.severity,
            "grafana_metadata": {
                "fingerprint": main_alert.fingerprint,
                "labels": main_alert.labels.dict(),
                "annotations": main_alert.annotations.dict(),
            },
            "insights": [],
            "actions": [],
            "resolution_summary": "",
        }

        incidents_table.put_item(Item=item)
        print(f"[DB] Created incident {incident_id} (inprogress)")
        return incident_id
    except Exception as e:
        print(f"[DB Error] Create failed: {e}")
        raise e


def update_incident_analysis(
    incident_id: str, new_insights: list, new_actions: list, summary: str, final_status: str
):
    try:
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
                ":status": final_status,
                ":summary": summary,
                ":new_insights": new_insights,
                ":new_actions": new_actions,
                ":timestamp": datetime.utcnow().isoformat() + "Z",
                ":empty_list": [],
            },
            ReturnValues="UPDATED_NEW",
        )
        print(f"[DB] Updated incident {incident_id} to {final_status}")
        return response
    except Exception as e:
        print(f"[DB Error] Update failed: {e}")
        raise e


# --- READ FUNCTIONS ---


def list_incidents(status: str = None, limit: int = 10, next_token: str = None) -> dict:
    """
    Lists incidents.
    Uses ProjectionExpression to exclude insights/actions/summary but includes metadata.
    """

    # 1. Prepare Query Params
    scan_params = {
        "Limit": limit,
        # UPDATED PROJECTION: Added grafana_metadata and updated_at
        "ProjectionExpression": "incident_id, created_at, updated_at, #s, alert_name, severity, grafana_metadata",
        "ExpressionAttributeNames": {"#s": "status"},
    }

    if next_token:
        scan_params["ExclusiveStartKey"] = decode_token(next_token)

    try:
        # 2. Execute Query or Scan
        if status:
            response = incidents_table.query(
                IndexName="StatusIndex",
                KeyConditionExpression=Key("status").eq(status),
                ScanIndexForward=False,
                **scan_params,
            )
        else:
            response = incidents_table.scan(**scan_params)

        # 3. Format Response
        items = response.get("Items", [])
        last_key = response.get("LastEvaluatedKey", None)

        return {"items": items, "next_token": encode_token(last_key)}

    except Exception as e:
        print(f"[DB Error] List failed: {e}")
        raise e


def get_incident_detail(incident_id: str) -> dict:
    try:
        response = incidents_table.get_item(Key={"incident_id": incident_id})
        item = response.get("Item")
        return item
    except Exception as e:
        print(f"[DB Error] Get Detail failed: {e}")
        raise e
