from unittest.mock import Mock

from app import main as app_main


def test_start_incident_event_dispatcher_skips_without_redis(monkeypatch):
    monkeypatch.setattr(app_main.settings, "REDIS_URL", "")
    monkeypatch.delattr(app_main.app.state, "incident_event_dispatcher", raising=False)
    monkeypatch.delattr(app_main.app.state, "incident_event_logging_listener_id", raising=False)

    app_main.start_incident_event_dispatcher()

    assert not hasattr(app_main.app.state, "incident_event_dispatcher")
    assert not hasattr(app_main.app.state, "incident_event_logging_listener_id")


def test_start_and_stop_incident_event_dispatcher_manage_dispatcher(monkeypatch):
    dispatcher = Mock()
    dispatcher_factory = Mock(return_value=dispatcher)

    monkeypatch.setattr(app_main.settings, "REDIS_URL", "redis://redis-service.default.svc:6379/0")
    monkeypatch.setattr(app_main, "IncidentEventDispatcher", dispatcher_factory)

    app_main.start_incident_event_dispatcher()

    dispatcher_factory.assert_called_once_with(config=app_main.settings)
    dispatcher.add_listener.assert_called_once_with(app_main.log_stream_event)
    dispatcher.start.assert_called_once()
    assert app_main.app.state.incident_event_dispatcher is dispatcher
    assert (
        app_main.app.state.incident_event_logging_listener_id
        == dispatcher.add_listener.return_value
    )

    app_main.stop_incident_event_dispatcher()

    dispatcher.remove_listener.assert_called_once_with(dispatcher.add_listener.return_value)
    dispatcher.stop.assert_called_once()
