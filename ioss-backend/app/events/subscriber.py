from typing import cast

from app.config import settings
from app.events.models import IncidentEvent, StreamEvent
from app.events.redis_client import get_redis_client


def read_events(
    from_id: str,
    *,
    block_ms: int = 0,
    count: int = 100,
    config=settings,
) -> list[StreamEvent]:
    client = get_redis_client()
    entries = cast(
        list[tuple[str, list[tuple[str, dict[str, str]]]]],
        client.xread(
            {config.REDIS_STREAM_INCIDENT_EVENTS: from_id},
            block=block_ms,
            count=count,
        ),
    )
    return [
        StreamEvent(stream_id=stream_id, event=IncidentEvent.model_validate(fields))
        for _stream_name, stream_entries in entries
        for stream_id, fields in stream_entries
    ]
