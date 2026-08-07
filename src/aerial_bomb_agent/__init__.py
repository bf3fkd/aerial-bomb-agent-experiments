"""Public contracts for aerial-bomb Agent experiments."""

from .contracts import (
    CandidateSolution,
    DesignMethod,
    DesignRequest,
    DesignResult,
    EvidenceRef,
    MethodDatasetView,
    ModuleSelection,
    PreparedArtifact,
    RunConfig,
    RunStatus,
    TraceEvent,
    TraceLevel,
    TraceSink,
    UsageStats,
)
from .data import (
    DatasetLoadError,
    EvaluationDatasetView,
    FileDatasetRepository,
    TaskNotFoundError,
)
from .evaluation import (
    EntityLinkResult,
    EvaluationReport,
    EvaluationStatus,
    EvaluatorSuite,
    RequirementSatisfactionResult,
    RuleViolation,
    SolutionValidityResult,
)
from .registry import DuplicateMethodError, MethodRegistry, UnknownMethodError
from .runtime import ExperimentRunner, InMemoryTraceSink
from .tracing import JSONLTraceSink, TraceStoreError

__all__ = [
    "CandidateSolution",
    "DesignMethod",
    "DesignRequest",
    "DesignResult",
    "DatasetLoadError",
    "DuplicateMethodError",
    "EvidenceRef",
    "EntityLinkResult",
    "EvaluationDatasetView",
    "EvaluationReport",
    "EvaluationStatus",
    "EvaluatorSuite",
    "ExperimentRunner",
    "FileDatasetRepository",
    "InMemoryTraceSink",
    "JSONLTraceSink",
    "MethodDatasetView",
    "MethodRegistry",
    "ModuleSelection",
    "PreparedArtifact",
    "RunConfig",
    "RunStatus",
    "RequirementSatisfactionResult",
    "RuleViolation",
    "SolutionValidityResult",
    "TraceEvent",
    "TraceLevel",
    "TraceSink",
    "TraceStoreError",
    "TaskNotFoundError",
    "UnknownMethodError",
    "UsageStats",
]
