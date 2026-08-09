"""Deterministic evaluation models and suite."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any, cast

from pydantic import Field, JsonValue

from .contracts import ContractModel, DesignResult, EvidenceRef, RunStatus
from .data import EvaluationDatasetView
from .validation_rules import validate_solution


class EvaluationStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_EVALUATED = "not_evaluated"


class RuleViolation(ContractModel):
    rule_id: str = Field(min_length=1)
    message: str = Field(min_length=1)
    details: dict[str, JsonValue] = Field(default_factory=dict)


class EntityLinkResult(ContractModel):
    passed: bool
    expected_slot_count: int = Field(ge=0)
    selected_slot_count: int = Field(ge=0)
    resolved_module_count: int = Field(ge=0)
    correct_subsystem_count: int = Field(ge=0)
    accuracy: float = Field(ge=0.0, le=1.0)
    missing_slots: tuple[str, ...] = ()
    unexpected_slots: tuple[str, ...] = ()
    unknown_module_ids: tuple[str, ...] = ()
    wrong_subsystem_module_ids: tuple[str, ...] = ()


class RequirementSatisfactionResult(ContractModel):
    satisfied: bool
    violation_rule_ids: tuple[str, ...] = ()


class SolutionValidityResult(ContractModel):
    valid: bool
    violation_rule_ids: tuple[str, ...] = ()


class RetrievalEvaluationResult(ContractModel):
    top_k: int = Field(ge=1)
    gold_module_ids: tuple[str, ...]
    retrieved_module_ids: tuple[str, ...]
    gold_hit_ranks: dict[str, int]
    recall_at_k: float = Field(ge=0.0, le=1.0)
    reciprocal_rank: float = Field(ge=0.0, le=1.0)
    required_subsystem_coverage: float = Field(ge=0.0, le=1.0)
    missing_required_subsystems: tuple[str, ...] = ()


class EvaluationReport(ContractModel):
    run_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    method_id: str = Field(min_length=1)
    dataset_version: str = Field(min_length=1)
    dataset_hash: str = Field(min_length=1)
    ruleset_id: str = Field(min_length=1)
    status: EvaluationStatus
    entity_linking: EntityLinkResult
    requirement_satisfaction: RequirementSatisfactionResult
    solution_validity: SolutionValidityResult
    retrieval: RetrievalEvaluationResult | None = None
    violations: tuple[RuleViolation, ...] = ()


class EvaluatorSuite:
    """Evaluates a completed result without access to the generating method."""

    _REQUIREMENT_RULE_IDS = {
        "RULE-SLOT-CONSTRAINTS",
        "RULE-SYSTEM-BUDGET",
    }

    def evaluate(
        self,
        result: DesignResult,
        dataset: EvaluationDatasetView,
    ) -> EvaluationReport:
        annotation = dataset.get_gold(result.task_id)
        evaluation_spec = self._mapping(annotation, "evaluation_spec")
        required_slots = tuple(
            cast(list[str], evaluation_spec["required_slots"])
        )
        ruleset_id = cast(str, annotation["ruleset_id"])
        retrieval = self._evaluate_retrieval(
            result.evidence_refs, annotation, required_slots
        )

        if result.status is not RunStatus.SUCCESS or result.solution is None:
            violation = RuleViolation(
                rule_id="EVAL-RUN-NOT-SUCCESSFUL",
                message="Generation run did not produce a successful solution.",
                details={"run_status": result.status.value},
            )
            return EvaluationReport(
                run_id=result.run_id,
                task_id=result.task_id,
                method_id=result.method_id,
                dataset_version=dataset.version,
                dataset_hash=dataset.content_hash,
                ruleset_id=ruleset_id,
                status=EvaluationStatus.NOT_EVALUATED,
                entity_linking=EntityLinkResult(
                    passed=False,
                    expected_slot_count=len(required_slots),
                    selected_slot_count=0,
                    resolved_module_count=0,
                    correct_subsystem_count=0,
                    accuracy=0.0,
                    missing_slots=tuple(sorted(required_slots)),
                ),
                requirement_satisfaction=RequirementSatisfactionResult(
                    satisfied=False
                ),
                solution_validity=SolutionValidityResult(valid=False),
                retrieval=retrieval,
                violations=(violation,),
            )

        modules = list(dataset.iter_modules())
        modules_by_id = {
            cast(str, module["module_id"]): module for module in modules
        }
        solution = {
            selection.subsystem_slot: selection.module_id
            for selection in result.solution.modules
        }
        raw_validation = validate_solution(
            modules_by_id, evaluation_spec, solution
        )
        violations = tuple(
            RuleViolation.model_validate(item)
            for item in cast(list[dict[str, Any]], raw_validation["violations"])
        )
        entity_linking = self._evaluate_entity_links(
            required_slots, solution, modules_by_id
        )
        requirement_rule_ids = tuple(
            sorted(
                {
                    violation.rule_id
                    for violation in violations
                    if violation.rule_id in self._REQUIREMENT_RULE_IDS
                }
            )
        )
        requirement_satisfaction = RequirementSatisfactionResult(
            satisfied=entity_linking.passed and not requirement_rule_ids,
            violation_rule_ids=requirement_rule_ids,
        )
        all_rule_ids = tuple(
            sorted({violation.rule_id for violation in violations})
        )
        solution_validity = SolutionValidityResult(
            valid=bool(raw_validation["valid"]),
            violation_rule_ids=all_rule_ids,
        )
        passed = (
            entity_linking.passed
            and requirement_satisfaction.satisfied
            and solution_validity.valid
        )
        return EvaluationReport(
            run_id=result.run_id,
            task_id=result.task_id,
            method_id=result.method_id,
            dataset_version=dataset.version,
            dataset_hash=dataset.content_hash,
            ruleset_id=ruleset_id,
            status=(
                EvaluationStatus.PASSED if passed else EvaluationStatus.FAILED
            ),
            entity_linking=entity_linking,
            requirement_satisfaction=requirement_satisfaction,
            solution_validity=solution_validity,
            retrieval=retrieval,
            violations=violations,
        )

    @classmethod
    def _evaluate_retrieval(
        cls,
        evidence_refs: tuple[EvidenceRef, ...],
        annotation: Mapping[str, JsonValue],
        required_slots: tuple[str, ...],
    ) -> RetrievalEvaluationResult | None:
        retrieval_refs = tuple(
            ref
            for ref in evidence_refs
            if ref.source_type == "retrieval_document"
        )
        if not retrieval_refs:
            return None

        ranked_refs = sorted(retrieval_refs, key=cls._retrieval_rank)
        if [ref.rank for ref in ranked_refs] != list(
            range(1, len(ranked_refs) + 1)
        ):
            raise ValueError("retrieval evidence ranks must be contiguous from 1")

        relevant_by_slot = cls._mapping(
            annotation, "relevant_module_ids_by_slot"
        )
        gold_module_ids = tuple(
            sorted(
                {
                    module_id
                    for module_ids in relevant_by_slot.values()
                    for module_id in cls._string_list(
                        module_ids, "relevant_module_ids_by_slot"
                    )
                }
            )
        )
        gold = set(gold_module_ids)
        retrieved_module_ids = tuple(
            cls._evidence_metadata(ref, "module_id") for ref in ranked_refs
        )
        gold_hit_ranks: dict[str, int] = {}
        for rank, module_id in enumerate(retrieved_module_ids, start=1):
            if module_id in gold:
                gold_hit_ranks.setdefault(module_id, rank)

        retrieved_subsystems = {
            cls._evidence_metadata(ref, "subsystem") for ref in ranked_refs
        }
        required = set(required_slots)
        missing = tuple(sorted(required - retrieved_subsystems))
        return RetrievalEvaluationResult(
            top_k=len(ranked_refs),
            gold_module_ids=gold_module_ids,
            retrieved_module_ids=retrieved_module_ids,
            gold_hit_ranks=gold_hit_ranks,
            recall_at_k=(len(gold_hit_ranks) / len(gold) if gold else 0.0),
            reciprocal_rank=(
                1.0 / min(gold_hit_ranks.values()) if gold_hit_ranks else 0.0
            ),
            required_subsystem_coverage=(
                len(required & retrieved_subsystems) / len(required)
                if required
                else 0.0
            ),
            missing_required_subsystems=missing,
        )

    @staticmethod
    def _retrieval_rank(ref: EvidenceRef) -> int:
        if ref.rank is None:
            raise ValueError("retrieval evidence requires a rank")
        return ref.rank

    @staticmethod
    def _evidence_metadata(ref: EvidenceRef, key: str) -> str:
        value = ref.metadata.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"retrieval evidence requires metadata.{key}")
        return value.strip()

    @staticmethod
    def _string_list(value: Any, field: str) -> tuple[str, ...]:
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item.strip() for item in value
        ):
            raise ValueError(f"Gold annotation field {field!r} must contain lists")
        return tuple(item.strip() for item in value)

    @staticmethod
    def _evaluate_entity_links(
        required_slots: tuple[str, ...],
        solution: Mapping[str, str],
        modules_by_id: Mapping[str, Mapping[str, JsonValue]],
    ) -> EntityLinkResult:
        required = set(required_slots)
        actual = set(solution)
        missing_slots = tuple(sorted(required - actual))
        unexpected_slots = tuple(sorted(actual - required))
        unknown_module_ids = []
        wrong_subsystem_module_ids = []
        resolved_count = 0
        correct_count = 0

        for slot, module_id in solution.items():
            module = modules_by_id.get(module_id)
            if module is None:
                unknown_module_ids.append(module_id)
                continue
            resolved_count += 1
            if module.get("subsystem") == slot and slot in required:
                correct_count += 1
            else:
                wrong_subsystem_module_ids.append(module_id)

        expected_count = len(required_slots)
        accuracy = correct_count / expected_count if expected_count else 0.0
        passed = (
            not missing_slots
            and not unexpected_slots
            and not unknown_module_ids
            and not wrong_subsystem_module_ids
            and correct_count == expected_count
        )
        return EntityLinkResult(
            passed=passed,
            expected_slot_count=expected_count,
            selected_slot_count=len(solution),
            resolved_module_count=resolved_count,
            correct_subsystem_count=correct_count,
            accuracy=accuracy,
            missing_slots=missing_slots,
            unexpected_slots=unexpected_slots,
            unknown_module_ids=tuple(sorted(set(unknown_module_ids))),
            wrong_subsystem_module_ids=tuple(
                sorted(set(wrong_subsystem_module_ids))
            ),
        )

    @staticmethod
    def _mapping(
        source: Mapping[str, JsonValue], key: str
    ) -> Mapping[str, Any]:
        value = source.get(key)
        if not isinstance(value, dict):
            raise ValueError(f"Gold annotation field {key!r} must be an object")
        return cast(Mapping[str, Any], value)
