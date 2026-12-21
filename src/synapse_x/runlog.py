"""Bounded, thread-safe in-memory event log for pipeline runs.

This is process-local and resets on restart; it exists so the dashboard can show
what each stage did. It is capped so a long-running server cannot grow it without
limit.
"""

from __future__ import annotations

import threading
import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel

Level = Literal["debug", "info", "warning", "error"]


class LogEntry(BaseModel):
    id: str
    timestamp: str
    agent: str
    level: Level
    event: str
    data: dict[str, Any] | None = None


class RunLog:
    def __init__(self, max_entries: int = 1_000) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._entries: deque[LogEntry] = deque(maxlen=max_entries)
        self._lock = threading.Lock()

    def record(self, agent: str, event: str, data: dict[str, Any] | None = None, level: Level = "info") -> LogEntry:
        entry = LogEntry(
            id=uuid.uuid4().hex,
            timestamp=datetime.now(UTC).isoformat(),
            agent=agent,
            level=level,
            event=event,
            data=data,
        )
        with self._lock:
            self._entries.append(entry)
        return entry

    def query(self, agent: str | None = None, level: Level | None = None, limit: int = 100) -> list[LogEntry]:
        """Newest-first entries, optionally filtered."""
        if limit < 1:
            raise ValueError("limit must be positive")
        with self._lock:
            entries = list(self._entries)
        entries.reverse()
        if agent:
            entries = [e for e in entries if e.agent == agent]
        if level:
            entries = [e for e in entries if e.level == level]
        return entries[:limit]

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
