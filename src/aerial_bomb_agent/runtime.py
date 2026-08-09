"""Single-task experiment execution and in-memory tracing."""

from __future__ import annotations

from collections import defaultdict
from math import isfinite
from time import perf_counter

from pydantic import JsonValue, ValidationError

from .contracts import (
    CandidateSolution,
    DesignMethod,
    DesignResult,
    EvidenceRef,
    MethodOutputError,
    PreparedArtifact,
    RunConfig,
    RunStatus,
    TraceEvent,
    TraceLevel,
    TraceSink,
    UsageStats,
)
from .data import FileDatasetRepository
from .providers import LLMProviderError


class InMemoryTraceSink:
    """Stores events in run order and owns their final sequence numbers."""

    def __init__(self) -> None:
        self._events: dict[str, list[TraceEvent]] = defaultdict(list)

    def emit(self, event: TraceEvent) -> None:
        run_events = self._events[event.run_id]
        run_events.append(event.model_copy(update={"sequence": len(run_events)}))

    def events(self, run_id: str) -> tuple[TraceEvent, ...]:
        return tuple(self._events.get(run_id, ()))


class _NoOpTraceSink:
    def emit(self, event: TraceEvent) -> None:
        return None


class _RunTraceSink:
    """Forwards events while collecting standardized LLM usage fields."""

    def __init__(self, target: TraceSink, run_id: str) -> None:
        self._target = target
        self._run_id = run_id
        self._input_tokens = 0
        self._output_tokens = 0
        self._llm_call_count = 0
        self._evidence_refs: list[EvidenceRef] = []

    def emit(self, event: TraceEvent) -> None:
        evidence_refs: tuple[EvidenceRef, ...] = ()
        if (
            event.run_id == self._run_id
            and event.event_type == "retrieval.completed"
        ):
            evidence_refs = self._retrieval_evidence(event)
        self._target.emit(event)
        self._evidence_refs.extend(evidence_refs)
        # 用量从标准事件汇总，保持 DesignMethod 的返回契约只包含候选方案。
        if event.run_id != self._run_id:
            return
        if event.event_type == "llm.request":
            self._llm_call_count += 1
        elif event.event_type == "llm.response":
            self._input_tokens += self._token_count(event.payload.get("input_tokens"))
            self._output_tokens += self._token_count(
                event.payload.get("output_tokens")
            )

    def usage(self, latency_ms: int) -> UsageStats:
        return UsageStats(
            latency_ms=latency_ms,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            llm_call_count=self._llm_call_count,
        )

    def evidence_refs(self) -> tuple[EvidenceRef, ...]:
        return tuple(self._evidence_refs)

    @staticmethod
    def _token_count(value: JsonValue | None) -> int:
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    @staticmethod
    def _retrieval_evidence(event: TraceEvent) -> tuple[EvidenceRef, ...]:
        hits = event.payload.get("hits")
        if not isinstance(hits, list) or not hits:
            raise ValueError("retrieval.completed requires a non-empty hits list")
        evidence_refs = []
        source_ids = set()
        for expected_rank, hit in enumerate(hits, start=1):
            if not isinstance(hit, dict):
                raise ValueError("retrieval.completed hit must be an object")
            document_id = hit.get("document_id")
            module_id = hit.get("module_id")
            subsystem = hit.get("subsystem")
            rank = hit.get("rank")
            score = hit.get("score")
            if not isinstance(document_id, str) or not document_id.strip():
                raise ValueError("retrieval hit requires document_id")
            document_id = document_id.strip()
            if document_id in source_ids:
                raise ValueError("retrieval hits contain duplicate document IDs")
            if not isinstance(module_id, str) or not module_id.strip():
                raise ValueError("retrieval hit requires module_id")
            module_id = module_id.strip()
            if not isinstance(subsystem, str) or not subsystem.strip():
                raise ValueError("retrieval hit requires subsystem")
            subsystem = subsystem.strip()
            if (
                isinstance(rank, bool)
                or not isinstance(rank, int)
                or rank != expected_rank
            ):
                raise ValueError("retrieval hit ranks must be contiguous from 1")
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                raise ValueError("retrieval hit requires a numeric score")
            if not isfinite(score):
                raise ValueError("retrieval hit score must be finite")
            source_ids.add(document_id)
            evidence_refs.append(
                EvidenceRef(
                    source_type="retrieval_document",
                    source_id=document_id,
                    rank=rank,
                    score=float(score),
                    metadata={
                        "module_id": module_id,
                        "subsystem": subsystem,
                    },
                )
            )
        return tuple(evidence_refs)


class ExperimentRunner:
    """Runs one method against one public task without exposing Gold data."""

    def __init__(
        self,
        repository: FileDatasetRepository,
        trace_sink: TraceSink | None = None,
    ) -> None:
        self._repository = repository
        self._trace_sink = (
            trace_sink if trace_sink is not None else InMemoryTraceSink()
        )

    @property
    def trace_sink(self) -> TraceSink:
        return self._trace_sink

    def run_task(
        self,
        method: DesignMethod,
        task_id: str,
        config: RunConfig,
    ) -> DesignResult:
        self._validate_config(method, config)
        request = self._repository.get_request(task_id)
        target_trace: TraceSink = (
            _NoOpTraceSink()
            if config.trace_level is TraceLevel.NONE
            else self._trace_sink
        )
        # 即使关闭持久 Trace，包装层仍统计本次运行的调用次数和 Token。
        trace = _RunTraceSink(target_trace, config.run_id)
        started_at = perf_counter()

        self._emit(
            trace,
            config.run_id,
            "run.started",
            {
                "task_id": request.task_id,
                "method_id": config.method_id,
                "dataset_version": config.dataset_version,
                "config": config.model_dump(mode="json"),
            },
        )

        try:
            artifact = PreparedArtifact.model_validate(
                method.prepare(self._repository.method_view(), config)
            )
            self._validate_artifact(artifact, config)
        except TimeoutError as error:
            return self._failure(
                trace, request.task_id, config, RunStatus.TIMEOUT, error, started_at
            )
        except Exception as error:
            return self._failure(
                trace,
                request.task_id,
                config,
                RunStatus.METHOD_ERROR,
                error,
                started_at,
            )

        self._emit(
            trace,
            config.run_id,
            "method.prepared",
            {"artifact_id": artifact.artifact_id},
        )

        try:
            raw_solution = method.solve(request, artifact, config, trace)
        # 下列异常映射是统一实验状态的一部分，各方法不应自行改写状态语义。
        except TimeoutError as error:
            return self._failure(
                trace, request.task_id, config, RunStatus.TIMEOUT, error, started_at
            )
        except MethodOutputError as error:
            return self._failure(
                trace,
                request.task_id,
                config,
                RunStatus.INVALID_OUTPUT,
                error,
                started_at,
            )
        except LLMProviderError as error:
            return self._failure(
                trace,
                request.task_id,
                config,
                RunStatus.MODEL_ERROR,
                error,
                started_at,
            )
        except Exception as error:
            return self._failure(
                trace,
                request.task_id,
                config,
                RunStatus.METHOD_ERROR,
                error,
                started_at,
            )

        try:
            solution = CandidateSolution.model_validate(raw_solution)
        except ValidationError as error:
            return self._failure(
                trace,
                request.task_id,
                config,
                RunStatus.INVALID_OUTPUT,
                error,
                started_at,
            )

        self._emit(
            trace,
            config.run_id,
            "method.solved",
            {"module_count": len(solution.modules)},
        )
        return self._finish(
            trace=trace,
            task_id=request.task_id,
            config=config,
            status=RunStatus.SUCCESS,
            started_at=started_at,
            solution=solution,
        )

    def _failure(
        self,
        trace: _RunTraceSink,
        task_id: str,
        config: RunConfig,
        status: RunStatus,
        error: Exception,
        started_at: float,
    ) -> DesignResult:
        return self._finish(
            trace=trace,
            task_id=task_id,
            config=config,
            status=status,
            started_at=started_at,
            error_message=f"{type(error).__name__}: {error}",
        )

    def _finish(
        self,
        trace: _RunTraceSink,
        task_id: str,
        config: RunConfig,
        status: RunStatus,
        started_at: float,
        solution: CandidateSolution | None = None,
        error_message: str | None = None,
    ) -> DesignResult:
        latency_ms = max(0, round((perf_counter() - started_at) * 1000))
        result = DesignResult(
            run_id=config.run_id,
            task_id=task_id,
            method_id=config.method_id,
            status=status,
            solution=solution,
            evidence_refs=trace.evidence_refs(),
            usage=trace.usage(latency_ms),
            error_message=error_message,
        )
        payload: dict[str, JsonValue] = {"status": status.value}
        if error_message:
            payload["error"] = error_message
        self._emit(trace, config.run_id, "run.finished", payload)
        return result

    def _validate_config(self, method: DesignMethod, config: RunConfig) -> None:
        if config.method_id != method.method_id:
            raise ValueError("RunConfig.method_id does not match DesignMethod.method_id")
        if config.dataset_version != self._repository.version:
            raise ValueError("RunConfig.dataset_version does not match repository")
        if config.dataset_hash != self._repository.content_hash:
            raise ValueError("RunConfig.dataset_hash does not match repository")

    @staticmethod
    def _validate_artifact(
        artifact: PreparedArtifact, config: RunConfig
    ) -> None:
        if artifact.method_id != config.method_id:
            raise ValueError("prepared artifact method does not match RunConfig")
        if artifact.dataset_version != config.dataset_version:
            raise ValueError("prepared artifact dataset version does not match RunConfig")
        if artifact.dataset_hash != config.dataset_hash:
            raise ValueError("prepared artifact dataset hash does not match RunConfig")

    @staticmethod
    def _emit(
        trace: TraceSink,
        run_id: str,
        event_type: str,
        payload: dict[str, JsonValue],
    ) -> None:
        trace.emit(
            TraceEvent(run_id=run_id, event_type=event_type, payload=payload)
        )
