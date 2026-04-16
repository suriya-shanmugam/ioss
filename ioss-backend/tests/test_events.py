from types import SimpleNamespace
from unittest.mock import Mock

from app.events.builders import build_incident_event
from app.events.models import IncidentEventType
from app.events.publisher import publish_event
from app.events.subscriber import read_events


def test_publish_event_writes_expected_fields(monkeypatch):
    client = Mock()
    monkeypatch.setattr("app.events.publisher.get_redis_client", Mock(return_value=client))

    stream_id = publish_event(
        build_incident_event(IncidentEventType.INCIDENT_CREATED, "inc-123"),
        config=SimpleNamespace(
            REDIS_PUBLISH_EVENTS_ENABLED=True,
            REDIS_STREAM_INCIDENT_EVENTS="incident-events",
            REDIS_STREAM_MAXLEN=250,
        ),
    )

    assert stream_id == client.xadd.return_value
    client.xadd.assert_called_once()
    args = client.xadd.call_args.args
    assert args[0] == "incident-events"
    assert args[1]["event_type"] == "incident.created"
    assert args[1]["incident_id"] == "inc-123"
    assert client.xadd.call_args.kwargs["maxlen"] == 250
    assert client.xadd.call_args.kwargs["approximate"] is True


def test_publish_event_skips_when_disabled(monkeypatch):
    client = Mock()
    monkeypatch.setattr("app.events.publisher.get_redis_client", Mock(return_value=client))

    result = publish_event(
        build_incident_event(IncidentEventType.INCIDENT_UPDATED, "inc-123"),
        config=SimpleNamespace(
            REDIS_PUBLISH_EVENTS_ENABLED=False,
            REDIS_STREAM_INCIDENT_EVENTS="incident-events",
            REDIS_STREAM_MAXLEN=250,
        ),
    )

    assert result is None
    client.xadd.assert_not_called()


def test_read_events_parses_stream_entries(monkeypatch):
    client = Mock()
    client.xread.return_value = [
        (
            "incident-events",
            [
                (
                    "1744400000000-0",
                    {
                        "event_id": "evt-1",
                        "event_type": "incident.updated",
                        "occurred_at": "2026-04-11T12:00:00Z",
                        "incident_id": "inc-123",
                    },
                )
            ],
        )
    ]
    monkeypatch.setattr("app.events.subscriber.get_redis_client", Mock(return_value=client))

    events = read_events(
        "1744399999999-0",
        config=SimpleNamespace(
            REDIS_STREAM_INCIDENT_EVENTS="incident-events",
        ),
    )

    client.xread.assert_called_once_with(
        {"incident-events": "1744399999999-0"},
        count=100,
    )
    assert len(events) == 1
    assert events[0].stream_id == "1744400000000-0"
    assert events[0].event.event_type == IncidentEventType.INCIDENT_UPDATED
    assert events[0].event.incident_id == "inc-123"


def test_read_events_passes_block_when_requested(monkeypatch):
    client = Mock()
    client.xread.return_value = []
    monkeypatch.setattr("app.events.subscriber.get_redis_client", Mock(return_value=client))

    read_events(
        "1744399999999-0",
        block_ms=1000,
        count=25,
        config=SimpleNamespace(
            REDIS_STREAM_INCIDENT_EVENTS="incident-events",
        ),
    )

    client.xread.assert_called_once_with(
        {"incident-events": "1744399999999-0"},
        block=1000,
        count=25,
    )
