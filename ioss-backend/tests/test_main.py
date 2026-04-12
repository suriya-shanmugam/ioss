from unittest.mock import Mock

from app import main as app_main


def test_start_incident_event_dispatcher_skips_without_redis(monkeypatch):
    monkeypatch.setattr(app_main.settings, "REDIS_URL", "")
    monkeypatch.delattr(app_main.app.state, "incident_event_dispatcher", raising=False)
    monkeypatch.delattr(app_main.app.state, "incident_event_logging_listener_id", raising=False)
    monkeypatch.delattr(app_main.app.state, "incident_event_sse_manager", raising=False)
    monkeypatch.delattr(app_main.app.state, "incident_event_sse_listener_id", raising=False)

    app_main.start_incident_event_dispatcher()

    assert not hasattr(app_main.app.state, "incident_event_dispatcher")
    assert not hasattr(app_main.app.state, "incident_event_logging_listener_id")
    assert not hasattr(app_main.app.state, "incident_event_sse_manager")
    assert not hasattr(app_main.app.state, "incident_event_sse_listener_id")


def test_start_and_stop_incident_event_dispatcher_manage_dispatcher(monkeypatch):
    dispatcher = Mock()
    dispatcher_factory = Mock(return_value=dispatcher)
    sse_manager = Mock()
    sse_manager_factory = Mock(return_value=sse_manager)
    dispatcher.add_listener.side_effect = [11, 22]

    monkeypatch.setattr(app_main.settings, "REDIS_URL", "redis://redis-service.default.svc:6379/0")
    monkeypatch.setattr(app_main, "IncidentEventDispatcher", dispatcher_factory)
    monkeypatch.setattr(app_main, "SSEConnectionManager", sse_manager_factory)

    app_main.start_incident_event_dispatcher()

    dispatcher_factory.assert_called_once_with(config=app_main.settings)
    sse_manager_factory.assert_called_once_with(config=app_main.settings)
    assert dispatcher.add_listener.call_count == 2
    dispatcher.add_listener.assert_any_call(app_main.log_stream_event)
    dispatcher.add_listener.assert_any_call(sse_manager.broadcast_stream_event)
    dispatcher.start.assert_called_once()
    assert app_main.app.state.incident_event_dispatcher is dispatcher
    assert app_main.app.state.incident_event_sse_manager is sse_manager
    assert app_main.app.state.incident_event_logging_listener_id == 11
    assert app_main.app.state.incident_event_sse_listener_id == 22

    app_main.stop_incident_event_dispatcher()

    dispatcher.remove_listener.assert_any_call(11)
    dispatcher.remove_listener.assert_any_call(22)
    dispatcher.stop.assert_called_once()
