"""Durable JSON Lines storage for experiment trace events."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from threading import RLock

from pydantic import ValidationError

from .contracts import TraceEvent


class TraceStoreError(RuntimeError):
    """Raised when a JSONL trace store cannot be read or written safely."""


class JSONLTraceSink:
    """Appends one validated TraceEvent per line and preserves run sequences."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = RLock()
        self._next_sequence: dict[str, int] = defaultdict(int)
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise TraceStoreError(
                f"cannot create trace directory: {self._path.parent}"
            ) from error
        if self._path.exists() and not self._path.is_file():
            raise TraceStoreError(f"trace path is not a file: {self._path}")
        self._restore_sequences()

    @property
    def path(self) -> Path:
        return self._path

    def emit(self, event: TraceEvent) -> None:
        with self._lock:
            sequence = self._next_sequence[event.run_id]
            stored = event.model_copy(update={"sequence": sequence})
            try:
                with self._path.open("a", encoding="utf-8") as stream:
                    stream.write(stored.model_dump_json())
                    stream.write("\n")
            except OSError as error:
                raise TraceStoreError(
                    f"cannot append trace event: {self._path}"
                ) from error
            self._next_sequence[event.run_id] = sequence + 1

    def events(self, run_id: str) -> tuple[TraceEvent, ...]:
        with self._lock:
            return tuple(
                event
                for event in self._validated_events()
                if event.run_id == run_id
            )

    def _restore_sequences(self) -> None:
        for event in self._validated_events():
            self._next_sequence[event.run_id] = event.sequence + 1

    def _validated_events(self) -> tuple[TraceEvent, ...]:
        expected_sequences: dict[str, int] = defaultdict(int)
        events = self._read_all()
        for event in events:
            expected = expected_sequences[event.run_id]
            if event.sequence != expected:
                raise TraceStoreError(
                    "non-contiguous trace sequence for "
                    f"{event.run_id}: expected {expected}, found {event.sequence}"
                )
            expected_sequences[event.run_id] = expected + 1
        return events

    def _read_all(self) -> tuple[TraceEvent, ...]:
        if not self._path.exists():
            return ()
        try:
            lines = self._path.read_text(encoding="utf-8").splitlines()
        except OSError as error:
            raise TraceStoreError(f"cannot read trace file: {self._path}") from error

        events = []
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                events.append(TraceEvent.model_validate_json(line))
            except ValidationError as error:
                raise TraceStoreError(
                    f"invalid trace event at {self._path}:{line_number}"
                ) from error
        return tuple(events)
