from typing import cast

from app.config import settings
from app.events.models import IncidentEvent, StreamEvent
from app.events.redis_client import get_redis_client


def read_events(
    from_id: str,
    *,
    block_ms: int | None = None,
    count: int = 100,
    config=settings,
) -> list[StreamEvent]:
    client = get_redis_client()
    xread_kwargs = {"count": count}
    if block_ms is not None:
        xread_kwargs["block"] = block_ms

    entries = cast(
        list[tuple[str, list[tuple[str, dict[str, str]]]]],
        client.xread(
            {config.REDIS_STREAM_INCIDENT_EVENTS: from_id},
            **xread_kwargs,
        ),
    )
    return [
        StreamEvent(stream_id=stream_id, event=IncidentEvent.model_validate(fields))
        for _stream_name, stream_entries in entries
        for stream_id, fields in stream_entries
    ]


def get_earliest_stream_id(config=settings) -> str | None:
    client = get_redis_client()
    entries = cast(
        list[tuple[str, dict[str, str]]],
        client.xrange(config.REDIS_STREAM_INCIDENT_EVENTS, min="-", max="+", count=1),
    )
    if not entries:
        return None
    return entries[0][0]
