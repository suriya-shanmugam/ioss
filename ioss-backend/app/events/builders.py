import uuid
from datetime import datetime, timezone

from app.events.models import IncidentEvent, IncidentEventType


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_incident_event(event_type: IncidentEventType, incident_id: str) -> IncidentEvent:
    return IncidentEvent(
        event_id=str(uuid.uuid4()),
        event_type=event_type,
        occurred_at=_now_iso(),
        incident_id=incident_id,
    )
