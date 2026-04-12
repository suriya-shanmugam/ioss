import queue
import threading
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.config import settings
from app.events.models import IncidentEvent, IncidentEventType, StreamEvent
from app.main import app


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
    client = SimpleNamespace(queue=queue.Queue(), closed=threading.Event())
    client.queue.put(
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


def test_stream_incident_events_requires_auth():
    with TestClient(app) as client:
        response = client.get("/incidents/events")

    assert response.status_code in {401, 403}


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
    app.state.incident_event_dispatcher = dispatcher
    app.state.incident_event_sse_manager = sse_manager
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user-123"}

    try:
        with TestClient(app) as client:
            with client.stream(
                "GET",
                "/incidents/events",
                headers={"Last-Event-ID": "1744399999999-0"},
            ) as response:
                body = b"".join(response.iter_raw()).decode()
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert "id: 1744400000000-0" in body
    assert "event: incident.created" in body
    assert "id: 1744400000001-0" in body
    assert "event: incident.updated" in body
    assert dispatcher.last_replay_call == ("1744399999999-0", settings.SSE_REPLAY_MAX_EVENTS)
    assert sse_manager.add_client_called is True


def test_stream_incident_events_sends_reset_required_for_trimmed_cursor():
    dispatcher = StubDispatcher(earliest_stream_id="1744400000000-0")
    sse_manager = StubSSEManager(client=_make_client_with_one_event())
    app.state.incident_event_dispatcher = dispatcher
    app.state.incident_event_sse_manager = sse_manager
    app.dependency_overrides[get_current_user] = lambda: {"sub": "user-123"}

    try:
        with TestClient(app) as client:
            with client.stream(
                "GET",
                "/incidents/events",
                headers={"Last-Event-ID": "1744399999999-0"},
            ) as response:
                body = b"".join(response.iter_raw()).decode()
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert "event: stream.reset_required" in body
    assert "cursor_trimmed" in body
    assert sse_manager.add_client_called is False
