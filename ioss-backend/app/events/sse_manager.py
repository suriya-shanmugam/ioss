from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, field

from app.config import settings
from app.events.models import StreamEvent


@dataclass
class SSEClient:
    queue: asyncio.Queue[StreamEvent | None]
    loop: asyncio.AbstractEventLoop
    closed: threading.Event = field(default_factory=threading.Event)


class SSEConnectionManager:
    def __init__(self, *, config=settings) -> None:
        self._config = config
        self._lock = threading.Lock()
        self._clients: dict[int, SSEClient] = {}
        self._next_client_id = 1

    def add_client(self) -> tuple[int, SSEClient]:
        loop = asyncio.get_running_loop()
        with self._lock:
            client_id = self._next_client_id
            self._next_client_id += 1
            client = SSEClient(
                queue=asyncio.Queue(maxsize=self._config.SSE_CLIENT_QUEUE_SIZE),
                loop=loop,
            )
            self._clients[client_id] = client
            return client_id, client

    def remove_client(self, client_id: int) -> None:
        with self._lock:
            client = self._clients.pop(client_id, None)
        if client is None or client.closed.is_set():
            return

        client.closed.set()
        try:
            client.loop.call_soon_threadsafe(self._enqueue_disconnect_marker, client)
        except RuntimeError:
            return

    def broadcast_stream_event(self, stream_event: StreamEvent) -> None:
        for client_id, client in self._snapshot_clients():
            try:
                client.loop.call_soon_threadsafe(
                    self._enqueue_stream_event,
                    client_id,
                    client,
                    stream_event,
                )
            except RuntimeError:
                self.remove_client(client_id)

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    @staticmethod
    def format_stream_event(stream_event: StreamEvent) -> str:
        return _format_sse_message(
            event=stream_event.event.event_type.value,
            data=stream_event.event.model_dump(mode="json"),
            event_id=stream_event.stream_id,
        )

    @staticmethod
    def format_reset_required(reason: str) -> str:
        return _format_sse_message(
            event="stream.reset_required",
            data={"reason": reason},
        )

    @staticmethod
    def format_heartbeat() -> str:
        return ": keep-alive\n\n"

    def _snapshot_clients(self) -> list[tuple[int, SSEClient]]:
        with self._lock:
            return list(self._clients.items())

    def _enqueue_stream_event(
        self,
        client_id: int,
        client: SSEClient,
        stream_event: StreamEvent,
    ) -> None:
        if client.closed.is_set():
            return

        try:
            client.queue.put_nowait(stream_event)
        except asyncio.QueueFull:
            self.remove_client(client_id)

    @staticmethod
    def _enqueue_disconnect_marker(client: SSEClient) -> None:
        try:
            client.queue.put_nowait(None)
        except asyncio.QueueFull:
            try:
                client.queue.get_nowait()
            except asyncio.QueueEmpty:
                pass

            try:
                client.queue.put_nowait(None)
            except asyncio.QueueFull:
                pass


def _format_sse_message(*, event: str, data: dict[str, object], event_id: str | None = None) -> str:
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    payload = json.dumps(data, separators=(",", ":"))
    for line in payload.splitlines():
        lines.append(f"data: {line}")
    return "\n".join(lines) + "\n\n"
