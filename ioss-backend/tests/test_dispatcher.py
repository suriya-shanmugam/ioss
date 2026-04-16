from types import SimpleNamespace
from unittest.mock import Mock

from app.events.dispatcher import IncidentEventDispatcher
from app.events.models import IncidentEvent, IncidentEventType, StreamEvent


def test_poll_once_notifies_listeners_and_updates_latest_stream_id():
    listener = Mock()
    dispatcher = IncidentEventDispatcher(
        config=SimpleNamespace(REDIS_STREAM_INCIDENT_EVENTS="incident-events"),
        read_events_fn=Mock(
            return_value=[
                StreamEvent(
                    stream_id="1744400000000-0",
                    event=IncidentEvent(
                        event_id="evt-1",
                        event_type=IncidentEventType.INCIDENT_CREATED,
                        occurred_at="2026-04-11T12:00:00Z",
                        incident_id="inc-123",
                    ),
                ),
                StreamEvent(
                    stream_id="1744400000001-0",
                    event=IncidentEvent(
                        event_id="evt-2",
                        event_type=IncidentEventType.INCIDENT_UPDATED,
                        occurred_at="2026-04-11T12:00:01Z",
                        incident_id="inc-123",
                    ),
                ),
            ]
        ),
    )
    dispatcher.add_listener(listener)

    newest_id = dispatcher.poll_once("1744399999999-0", block_ms=0)

    assert newest_id == "1744400000001-0"
    assert dispatcher.get_latest_stream_id() == "1744400000001-0"
    assert listener.call_count == 2


def test_remove_listener_stops_future_notifications():
    listener = Mock()
    dispatcher = IncidentEventDispatcher(
        config=SimpleNamespace(REDIS_STREAM_INCIDENT_EVENTS="incident-events"),
        read_events_fn=Mock(
            return_value=[
                StreamEvent(
                    stream_id="1744400000000-0",
                    event=IncidentEvent(
                        event_id="evt-1",
                        event_type=IncidentEventType.INCIDENT_CREATED,
                        occurred_at="2026-04-11T12:00:00Z",
                        incident_id="inc-123",
                    ),
                )
            ]
        ),
    )
    listener_id = dispatcher.add_listener(listener)
    dispatcher.remove_listener(listener_id)

    dispatcher.poll_once("$", block_ms=0)

    listener.assert_not_called()


def test_replay_from_delegates_to_reader():
    read_events = Mock(return_value=[])
    dispatcher = IncidentEventDispatcher(
        config=SimpleNamespace(REDIS_STREAM_INCIDENT_EVENTS="incident-events"),
        read_events_fn=read_events,
    )

    result = dispatcher.replay_from("1744399999999-0", count=25)

    read_events.assert_called_once_with(
        "1744399999999-0",
        block_ms=None,
        count=25,
        config=dispatcher._config,
    )
    assert result == []
