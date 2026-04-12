import logging

from app.events.models import StreamEvent

logger = logging.getLogger(__name__)


def log_stream_event(stream_event: StreamEvent) -> None:
    logger.info(
        "Consumed incident event stream_id=%s event_type=%s incident_id=%s occurred_at=%s",
        stream_event.stream_id,
        stream_event.event.event_type.value,
        stream_event.event.incident_id,
        stream_event.event.occurred_at,
    )
