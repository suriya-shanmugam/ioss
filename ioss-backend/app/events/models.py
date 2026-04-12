from enum import StrEnum

from pydantic import BaseModel


class IncidentEventType(StrEnum):
    INCIDENT_CREATED = "incident.created"
    INCIDENT_UPDATED = "incident.updated"
    INCIDENTS_SEEDED = "incidents.seeded"
    INCIDENTS_CLEARED = "incidents.cleared"


class IncidentEvent(BaseModel):
    event_id: str
    event_type: IncidentEventType
    occurred_at: str
    incident_id: str


class StreamEvent(BaseModel):
    stream_id: str
    event: IncidentEvent
