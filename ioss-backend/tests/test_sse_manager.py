import asyncio

from app.config import settings
from app.events.models import IncidentEvent, IncidentEventType, StreamEvent
from app.events.sse_manager import SSEConnectionManager


def test_broadcast_stream_event_enqueues_to_connected_clients():
    stream_event = StreamEvent(
        stream_id="1744400000000-0",
        event=IncidentEvent(
            event_id="evt-1",
            event_type=IncidentEventType.INCIDENT_CREATED,
            occurred_at="2026-04-11T12:00:00Z",
            incident_id="inc-123",
        ),
    )

    async def run_test():
        manager = SSEConnectionManager(config=settings)
        client_id, client = manager.add_client()

        manager.broadcast_stream_event(stream_event)
        await asyncio.sleep(0)

        assert client.queue.get_nowait() == stream_event
        manager.remove_client(client_id)

    asyncio.run(run_test())


def test_format_stream_event_includes_id_event_and_data():
    stream_event = StreamEvent(
        stream_id="1744400000000-0",
        event=IncidentEvent(
            event_id="evt-1",
            event_type=IncidentEventType.INCIDENT_UPDATED,
            occurred_at="2026-04-11T12:00:00Z",
            incident_id="inc-123",
        ),
    )

    payload = SSEConnectionManager.format_stream_event(stream_event)

    assert "id: 1744400000000-0" in payload
    assert "event: incident.updated" in payload
    assert '"incident_id":"inc-123"' in payload
