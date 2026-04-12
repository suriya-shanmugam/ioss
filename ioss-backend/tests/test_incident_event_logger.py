from unittest.mock import Mock

from app.events.models import IncidentEvent, IncidentEventType, StreamEvent
from app.workers import incident_event_logger


def test_log_stream_event_logs_expected_fields(monkeypatch):
    logger = Mock()
    monkeypatch.setattr(incident_event_logger, "logger", logger)

    incident_event_logger.log_stream_event(
        StreamEvent(
            stream_id="1744400000000-0",
            event=IncidentEvent(
                event_id="evt-1",
                event_type=IncidentEventType.INCIDENT_UPDATED,
                occurred_at="2026-04-11T12:00:00Z",
                incident_id="inc-123",
            ),
        )
    )

    logger.info.assert_called_once_with(
        "Consumed incident event stream_id=%s event_type=%s incident_id=%s occurred_at=%s",
        "1744400000000-0",
        "incident.updated",
        "inc-123",
        "2026-04-11T12:00:00Z",
    )
