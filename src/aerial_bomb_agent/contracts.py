"""Version-one contracts shared by all experiment methods."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


NonEmptyStr = Annotated[str, Field(min_length=1)]


class ContractModel(BaseModel):
    """Strict, immutable base for reproducible experiment records."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class RunStatus(StrEnum):
    SUCCESS = "success"
    INVALID_OUTPUT = "invalid_output"
    UNKNOWN_MODULE = "unknown_module"
    MODEL_ERROR = "model_error"
    METHOD_ERROR = "method_error"
    TIMEOUT = "timeout"


class TraceLevel(StrEnum):
    NONE = "none"
    BASIC = "basic"
    FULL = "full"


class MethodOutputError(ValueError):
    """Raised when a method cannot turn model output into the public schema."""


class DesignRequest(ContractModel):
    task_id: NonEmptyStr
    requirement_text: NonEmptyStr
    required_slots: tuple[NonEmptyStr, ...] = Field(min_length=1)
    explicit_constraints: tuple[NonEmptyStr, ...] = ()
    language: str = Field(default="en", min_length=2)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def slots_are_unique(self) -> DesignRequest:
        if len(self.required_slots) != len(set(self.required_slots)):
            raise ValueError("design request contains duplicate required slots")
        return self


class RunConfig(ContractModel):
    run_id: NonEmptyStr
    method_id: NonEmptyStr
    dataset_version: NonEmptyStr
    dataset_hash: NonEmptyStr
    prompt_version: NonEmptyStr
    model_provider: NonEmptyStr
    model_name: NonEmptyStr
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=2048, ge=1)
    random_seed: int = 0
    timeout_seconds: float = Field(default=120.0, gt=0.0)
    max_retries: int = Field(default=1, ge=0)
    trace_level: TraceLevel = TraceLevel.FULL
    method_params: dict[str, JsonValue] = Field(default_factory=dict)


class EvidenceRef(ContractModel):
    source_type: NonEmptyStr
    source_id: NonEmptyStr
    rank: int | None = Field(default=None, ge=1)
    score: float | None = None
    excerpt: str | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class ModuleSelection(ContractModel):
    subsystem_slot: NonEmptyStr
    module_id: NonEmptyStr
    module_name: str | None = None
    rationale: str = ""


class CandidateSolution(ContractModel):
    modules: tuple[ModuleSelection, ...] = Field(min_length=1)
    overall_rationale: str = ""

    @model_validator(mode="after")
    def slots_are_unique(self) -> CandidateSolution:
        slots = [module.subsystem_slot for module in self.modules]
        if len(slots) != len(set(slots)):
            raise ValueError("candidate solution contains duplicate subsystem slots")
        return self


class UsageStats(ContractModel):
    latency_ms: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    llm_call_count: int = Field(default=0, ge=0)


class DesignResult(ContractModel):
    run_id: NonEmptyStr
    task_id: NonEmptyStr
    method_id: NonEmptyStr
    status: RunStatus
    solution: CandidateSolution | None = None
    evidence_refs: tuple[EvidenceRef, ...] = ()
    usage: UsageStats = Field(default_factory=UsageStats)
    error_message: str | None = None

    @model_validator(mode="after")
    def status_has_required_payload(self) -> DesignResult:
        if self.status is RunStatus.SUCCESS and self.solution is None:
            raise ValueError("successful result requires a candidate solution")
        if self.status is not RunStatus.SUCCESS and not self.error_message:
            raise ValueError("failed result requires an error message")
        return self


class PreparedArtifact(ContractModel):
    artifact_id: NonEmptyStr
    method_id: NonEmptyStr
    dataset_version: NonEmptyStr
    dataset_hash: NonEmptyStr
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class TraceEvent(ContractModel):
    run_id: NonEmptyStr
    sequence: int = Field(default=0, ge=0)
    event_type: NonEmptyStr
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict[str, JsonValue] = Field(default_factory=dict)


@runtime_checkable
class MethodDatasetView(Protocol):
    @property
    def version(self) -> str: ...

    @property
    def content_hash(self) -> str: ...

    def iter_modules(self) -> Iterable[Mapping[str, JsonValue]]: ...

    def iter_retrieval_documents(self) -> Iterable[Mapping[str, JsonValue]]: ...


@runtime_checkable
class TraceSink(Protocol):
    def emit(self, event: TraceEvent) -> None:
        """Persist an event and assign its final per-run sequence."""



@runtime_checkable
class DesignMethod(Protocol):
    method_id: str

    def prepare(
        self, dataset: MethodDatasetView, config: RunConfig
    ) -> PreparedArtifact: ...

    def solve(
        self,
        request: DesignRequest,
        artifact: PreparedArtifact,
        config: RunConfig,
        trace: TraceSink,
    ) -> CandidateSolution: ...
