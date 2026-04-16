from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from app.config import settings
from app.events.models import StreamEvent
from app.events.subscriber import get_earliest_stream_id, read_events

logger = logging.getLogger(__name__)
DEFAULT_BLOCK_MS = 1000
DEFAULT_BATCH_SIZE = 100
EventListener = Callable[[StreamEvent], None]


def compare_stream_ids(left: str, right: str) -> int:
    left_ms, left_seq = _parse_stream_id(left)
    right_ms, right_seq = _parse_stream_id(right)
    if left_ms != right_ms:
        return -1 if left_ms < right_ms else 1
    if left_seq != right_seq:
        return -1 if left_seq < right_seq else 1
    return 0


def _parse_stream_id(stream_id: str) -> tuple[int, int]:
    milliseconds, sequence = stream_id.split("-", maxsplit=1)
    return int(milliseconds), int(sequence)


class IncidentEventDispatcher:
    def __init__(
        self,
        *,
        config=settings,
        read_events_fn: Callable[..., list[StreamEvent]] = read_events,
        get_earliest_stream_id_fn: Callable[..., str | None] = get_earliest_stream_id,
    ) -> None:
        self._config = config
        self._read_events = read_events_fn
        self._get_earliest_stream_id = get_earliest_stream_id_fn
        self._listeners: dict[int, EventListener] = {}
        self._lock = threading.Lock()
        self._next_listener_id = 1
        self._latest_stream_id = "$"
        self._thread: threading.Thread | None = None
        self._stop_event: threading.Event | None = None

    def add_listener(self, listener: EventListener) -> int:
        with self._lock:
            listener_id = self._next_listener_id
            self._next_listener_id += 1
            self._listeners[listener_id] = listener
            return listener_id

    def remove_listener(self, listener_id: int) -> None:
        with self._lock:
            self._listeners.pop(listener_id, None)

    def get_latest_stream_id(self) -> str:
        with self._lock:
            return self._latest_stream_id

    def get_earliest_stream_id(self) -> str | None:
        return self._get_earliest_stream_id(config=self._config)

    def replay_from(self, stream_id: str, *, count: int = DEFAULT_BATCH_SIZE) -> list[StreamEvent]:
        return self._read_events(stream_id, block_ms=None, count=count, config=self._config)

    def poll_once(
        self,
        last_seen_id: str,
        *,
        block_ms: int = DEFAULT_BLOCK_MS,
        count: int = DEFAULT_BATCH_SIZE,
    ) -> str:
        events = self._read_events(
            last_seen_id,
            block_ms=block_ms,
            count=count,
            config=self._config,
        )
        newest_id = last_seen_id
        listeners = self._snapshot_listeners()

        for stream_event in events:
            newest_id = stream_event.stream_id
            for listener in listeners:
                try:
                    listener(stream_event)
                except Exception:
                    logger.exception(
                        "Incident event listener failed stream_id=%s event_type=%s incident_id=%s",
                        stream_event.stream_id,
                        stream_event.event.event_type.value,
                        stream_event.event.incident_id,
                    )

        with self._lock:
            self._latest_stream_id = newest_id

        return newest_id

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        stop_event = threading.Event()
        worker_thread = threading.Thread(
            target=self.run_until_stopped,
            kwargs={"stop_event": stop_event},
            name="incident-event-dispatcher",
            daemon=True,
        )
        self._stop_event = stop_event
        self._thread = worker_thread
        worker_thread.start()

    def stop(self) -> None:
        if self._stop_event is None or self._thread is None:
            return

        self._stop_event.set()
        self._thread.join(timeout=2)

    def run_until_stopped(self, *, stop_event: threading.Event) -> None:
        logger.info(
            "Starting incident event dispatcher stream=%s",
            self._config.REDIS_STREAM_INCIDENT_EVENTS,
        )
        last_seen_id = "$"
        with self._lock:
            self._latest_stream_id = last_seen_id

        while not stop_event.is_set():
            try:
                last_seen_id = self.poll_once(last_seen_id, block_ms=DEFAULT_BLOCK_MS)
            except Exception as exc:
                logger.exception("Incident event dispatcher poll loop error: %s", exc)
                stop_event.wait(5)

    def _snapshot_listeners(self) -> list[EventListener]:
        with self._lock:
            return list(self._listeners.values())
