from boto3.dynamodb.conditions import Attr, Key

from app.db.dynamo import get_alert_ownerships_table, get_grafana_alert_catalog_table
from app.models import AlertOwnership, GrafanaAlertCatalogEntry


def put_grafana_alert_catalog_item(entry: GrafanaAlertCatalogEntry) -> None:
    get_grafana_alert_catalog_table().put_item(Item=entry.model_dump(mode="json"))


def get_grafana_alert_catalog_item(alert_key: str) -> GrafanaAlertCatalogEntry | None:
    response = get_grafana_alert_catalog_table().get_item(Key={"alert_key": alert_key})
    item = response.get("Item")
    if not item:
        return None
    return GrafanaAlertCatalogEntry.model_validate(item)


def list_grafana_alert_catalog_items() -> list[GrafanaAlertCatalogEntry]:
    response = get_grafana_alert_catalog_table().scan()
    items = response.get("Items", [])
    return [GrafanaAlertCatalogEntry.model_validate(item) for item in items]


def put_alert_ownership_item(ownership: AlertOwnership) -> None:
    get_alert_ownerships_table().put_item(Item=ownership.model_dump(mode="json"))


def list_alert_ownerships() -> list[AlertOwnership]:
    response = get_alert_ownerships_table().scan()
    items = response.get("Items", [])
    return [AlertOwnership.model_validate(item) for item in items]


def list_alert_ownerships_for_team(team_id: str) -> list[AlertOwnership]:
    response = get_alert_ownerships_table().scan(FilterExpression=Attr("team_id").eq(team_id))
    items = response.get("Items", [])
    return [AlertOwnership.model_validate(item) for item in items]


def list_alert_ownerships_for_alert(alert_key: str) -> list[AlertOwnership]:
    response = get_alert_ownerships_table().query(
        KeyConditionExpression=Key("alert_key").eq(alert_key)
    )
    items = response.get("Items", [])
    return [AlertOwnership.model_validate(item) for item in items]


def delete_alert_ownership_item(alert_key: str, team_id: str) -> None:
    get_alert_ownerships_table().delete_item(Key={"alert_key": alert_key, "team_id": team_id})
