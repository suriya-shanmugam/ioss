import asyncio
import threading
from types import SimpleNamespace

from app.auth import get_current_user
from app.config import settings
from app.events.models import IncidentEvent, IncidentEventType, StreamEvent
from app.main import app
from app.routers.incidents import _stream_events, stream_incident_events


class StubDispatcher:
    def __init__(self, *, earliest_stream_id=None, replay_events=None):
        self._earliest_stream_id = earliest_stream_id
        self._replay_events = replay_events or []
        self.removed_listener_ids = []

    def get_earliest_stream_id(self):
        return self._earliest_stream_id

    def replay_from(self, stream_id, *, count):
        self.last_replay_call = (stream_id, count)
        return self._replay_events

    def remove_listener(self, listener_id):
        self.removed_listener_ids.append(listener_id)

    def stop(self):
        return None


class StubSSEManager:
    def __init__(self, client=None):
        self.client = client
        self.add_client_called = False

    def add_client(self):
        self.add_client_called = True
        return 1, self.client

    def remove_client(self, client_id):
        self.removed_client_id = client_id

    @staticmethod
    def format_stream_event(stream_event):
        return f"id: {stream_event.stream_id}\nevent: {stream_event.event.event_type.value}\n\n"

    @staticmethod
    def format_reset_required(reason):
        return f"event: stream.reset_required\ndata: {reason}\n\n"

    @staticmethod
    def format_heartbeat():
        return ": keep-alive\n\n"


def _make_client_with_one_event():
    client = SimpleNamespace(queue=asyncio.Queue(), closed=threading.Event())
    client.queue.put_nowait(
        StreamEvent(
            stream_id="1744400000001-0",
            event=IncidentEvent(
                event_id="evt-2",
                event_type=IncidentEventType.INCIDENT_UPDATED,
                occurred_at="2026-04-11T12:00:01Z",
                incident_id="inc-123",
            ),
        )
    )
    client.closed.set()
    return client


class StubRequest:
    def __init__(self, dispatcher, sse_manager):
        self.app = SimpleNamespace(
            state=SimpleNamespace(
                incident_event_dispatcher=dispatcher,
                incident_event_sse_manager=sse_manager,
            )
        )

    async def is_disconnected(self):
        return False


def test_stream_incident_events_requires_auth_dependency():
    route = next(
        route
        for route in app.routes
        if getattr(route, "path", None) == "/incidents/events"
        and getattr(route, "endpoint", None) is stream_incident_events
    )
    dependency_calls = [dependency.call for dependency in route.dependant.dependencies]

    assert get_current_user in dependency_calls


def test_stream_incident_events_replays_and_streams_live_events():
    replay_event = StreamEvent(
        stream_id="1744400000000-0",
        event=IncidentEvent(
            event_id="evt-1",
            event_type=IncidentEventType.INCIDENT_CREATED,
            occurred_at="2026-04-11T12:00:00Z",
            incident_id="inc-123",
        ),
    )
    dispatcher = StubDispatcher(
        earliest_stream_id="1744399999999-0",
        replay_events=[replay_event],
    )
    sse_manager = StubSSEManager(client=_make_client_with_one_event())
    request = StubRequest(dispatcher, sse_manager)

    async def collect_body():
        chunks = []
        async for chunk in _stream_events(request, last_event_id="1744399999999-0"):
            chunks.append(chunk)
        return "".join(chunks)

    body = asyncio.run(collect_body())

    assert "id: 1744400000000-0" in body
    assert "event: incident.created" in body
    assert "id: 1744400000001-0" in body
    assert "event: incident.updated" in body
    assert dispatcher.last_replay_call == ("1744399999999-0", settings.SSE_REPLAY_MAX_EVENTS)
    assert sse_manager.add_client_called is True


def test_stream_incident_events_sends_reset_required_for_trimmed_cursor():
    dispatcher = StubDispatcher(earliest_stream_id="1744400000000-0")
    sse_manager = StubSSEManager(client=_make_client_with_one_event())
    request = StubRequest(dispatcher, sse_manager)

    async def collect_body():
        chunks = []
        async for chunk in _stream_events(request, last_event_id="1744399999999-0"):
            chunks.append(chunk)
        return "".join(chunks)

    body = asyncio.run(collect_body())

    assert "event: stream.reset_required" in body
    assert "cursor_trimmed" in body
    assert sse_manager.add_client_called is False
