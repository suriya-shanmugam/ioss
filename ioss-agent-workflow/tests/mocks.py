"""Shared mocks for graph integration tests."""

from __future__ import annotations

from types import SimpleNamespace


class FakeLLM:
    """Returns canned `content` strings from a queue (FIFO)."""

    def __init__(self, responses: list[str]) -> None:
        self._queue = list(responses)
        self.invoke_count = 0

    def invoke(self, _prompt: str, config=None) -> SimpleNamespace:
        self.invoke_count += 1
        _ = config
        if not self._queue:
            raise RuntimeError(f"FakeLLM: no more responses (call {self.invoke_count})")
        return SimpleNamespace(content=self._queue.pop(0))
