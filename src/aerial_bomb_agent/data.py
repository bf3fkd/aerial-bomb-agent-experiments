"""File-backed dataset views with an explicit Gold-data boundary."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import JsonValue

from .contracts import DesignRequest, MethodDatasetView


class DatasetLoadError(RuntimeError):
    """Raised when the dataset snapshot is missing or malformed."""


class TaskNotFoundError(KeyError):
    """Raised when a task ID is absent from the dataset snapshot."""


def _json_object(payload: str, source: str) -> dict[str, JsonValue]:
    try:
        value: Any = json.loads(payload)
    except json.JSONDecodeError as error:
        raise DatasetLoadError(f"invalid JSON in {source}: {error}") from error
    if not isinstance(value, dict):
        raise DatasetLoadError(f"expected JSON object in {source}")
    return cast(dict[str, JsonValue], value)


def _read_jsonl(path: Path) -> tuple[str, ...]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise DatasetLoadError(f"cannot read dataset file: {path}") from error
    records = tuple(line for line in lines if line.strip())
    for line_number, line in enumerate(records, start=1):
        _json_object(line, f"{path}:{line_number}")
    return records


@dataclass(frozen=True, slots=True)
class _MethodDatasetSnapshot:
    version: str
    content_hash: str
    _module_lines: tuple[str, ...]
    _retrieval_document_lines: tuple[str, ...]

    def iter_modules(self) -> Iterator[Mapping[str, JsonValue]]:
        for line_number, line in enumerate(self._module_lines, start=1):
            yield _json_object(line, f"modules:{line_number}")

    def iter_retrieval_documents(self) -> Iterator[Mapping[str, JsonValue]]:
        for line_number, line in enumerate(
            self._retrieval_document_lines, start=1
        ):
            yield _json_object(line, f"retrieval_documents:{line_number}")


@dataclass(frozen=True, slots=True)
class EvaluationDatasetView:
    version: str
    content_hash: str
    _module_lines: tuple[str, ...]
    _gold_lines: tuple[str, ...]
    _validation_rules_json: str

    def iter_modules(self) -> Iterator[Mapping[str, JsonValue]]:
        for line_number, line in enumerate(self._module_lines, start=1):
            yield _json_object(line, f"evaluation_modules:{line_number}")

    def iter_gold_annotations(self) -> Iterator[Mapping[str, JsonValue]]:
        for line_number, line in enumerate(self._gold_lines, start=1):
            yield _json_object(line, f"gold_annotations:{line_number}")

    def get_gold(self, task_id: str) -> Mapping[str, JsonValue]:
        for annotation in self.iter_gold_annotations():
            if annotation.get("task_id") == task_id:
                return annotation
        raise TaskNotFoundError(task_id)

    def validation_rules(self) -> Mapping[str, JsonValue]:
        return _json_object(self._validation_rules_json, "validation_rules")


class FileDatasetRepository:
    """Loads one immutable dataset snapshot from the repository data folder."""

    def __init__(self, data_root: str | Path) -> None:
        root = Path(data_root).resolve()
        version_path = root / "VERSION"
        manifest_path = root / "SHA256SUMS"

        try:
            version = version_path.read_text(encoding="utf-8").strip()
            manifest = manifest_path.read_bytes()
        except OSError as error:
            raise DatasetLoadError(f"invalid dataset root: {root}") from error
        if not version:
            raise DatasetLoadError(f"empty dataset version: {version_path}")

        self._version = version
        self._content_hash = hashlib.sha256(manifest).hexdigest()
        module_lines = _read_jsonl(root / "reconstructed" / "modules.jsonl")
        self._method_view = _MethodDatasetSnapshot(
            version=version,
            content_hash=self._content_hash,
            _module_lines=module_lines,
            _retrieval_document_lines=_read_jsonl(
                root / "reconstructed" / "retrieval_documents.jsonl"
            ),
        )
        self._evaluation_view = EvaluationDatasetView(
            version=version,
            content_hash=self._content_hash,
            _module_lines=module_lines,
            _gold_lines=_read_jsonl(root / "benchmarks" / "gold_annotations.jsonl"),
            _validation_rules_json=(
                root / "reconstructed" / "validation_rules.json"
            ).read_text(encoding="utf-8"),
        )
        self._task_lines = (
            _read_jsonl(root / "benchmarks" / "dev_scenarios.jsonl")
            + _read_jsonl(root / "benchmarks" / "core_test_10.jsonl")
        )
        task_ids = [record.get("task_id") for record in self._task_records()]
        if len(task_ids) != len(set(task_ids)):
            raise DatasetLoadError("duplicate task IDs in public benchmark files")

    @property
    def version(self) -> str:
        return self._version

    @property
    def content_hash(self) -> str:
        return self._content_hash

    def method_view(self) -> MethodDatasetView:
        return self._method_view

    def evaluation_view(self) -> EvaluationDatasetView:
        return self._evaluation_view

    def iter_requests(
        self, split: Literal["dev", "test"] | None = None
    ) -> Iterator[DesignRequest]:
        for record in self._task_records():
            if split is None or record.get("split") == split:
                yield self._to_request(record)

    def get_request(self, task_id: str) -> DesignRequest:
        for record in self._task_records():
            if record.get("task_id") == task_id:
                return self._to_request(record)
        raise TaskNotFoundError(task_id)

    def _task_records(self) -> Iterator[dict[str, JsonValue]]:
        for line_number, line in enumerate(self._task_lines, start=1):
            yield _json_object(line, f"public_tasks:{line_number}")

    @staticmethod
    def _to_request(record: Mapping[str, JsonValue]) -> DesignRequest:
        metadata = {
            key: record[key]
            for key in ("title", "split", "provenance")
            if key in record
        }
        return DesignRequest(
            task_id=record.get("task_id"),
            requirement_text=record.get("requirement_text"),
            required_slots=record.get("required_slots"),
            language=record.get("language", "en"),
            metadata=metadata,
        )
