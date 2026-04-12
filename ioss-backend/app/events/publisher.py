import logging
from typing import cast

from app.config import settings
from app.events.models import IncidentEvent
from app.events.redis_client import get_redis_client

logger = logging.getLogger(__name__)


def publish_event(event: IncidentEvent, config=settings) -> str | None:
    if not config.REDIS_PUBLISH_EVENTS_ENABLED:
        return None

    client = get_redis_client()
    stream_id = cast(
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
    logger.info(
        "Published incident event stream=%s stream_id=%s event_type=%s incident_id=%s",
        config.REDIS_STREAM_INCIDENT_EVENTS,
        stream_id,
        event.event_type.value,
        event.incident_id,
    )
    return stream_id
