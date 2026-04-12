from typing import cast

from app.config import settings
from app.events.models import IncidentEvent
from app.events.redis_client import get_redis_client


def publish_event(event: IncidentEvent, config=settings) -> str | None:
    if not config.REDIS_PUBLISH_EVENTS_ENABLED:
        return None

    client = get_redis_client()
    return cast(
        str,
        client.xadd(
            config.REDIS_STREAM_INCIDENT_EVENTS,
            {
                "event_id": event.event_id,
                "event_type": event.event_type.value,
                "occurred_at": event.occurred_at,
                "incident_id": event.incident_id,
            },
            maxlen=config.REDIS_STREAM_MAXLEN,
            approximate=True,
        ),
    )
