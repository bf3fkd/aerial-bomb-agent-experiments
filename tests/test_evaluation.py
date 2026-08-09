import unittest
from pathlib import Path

from aerial_bomb_agent import (
    CandidateSolution,
    DesignResult,
    EvidenceRef,
    EvaluationStatus,
    EvaluatorSuite,
    FileDatasetRepository,
    ModuleSelection,
    RunStatus,
)


ROOT = Path(__file__).resolve().parents[1]
TASK_ID = "T01-LOW-COST-ANTI-CONVOY"


class EvaluatorSuiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        repository = FileDatasetRepository(ROOT / "data")
        cls.dataset = repository.evaluation_view()
        cls.evaluator = EvaluatorSuite()
        cls.preferred = dict(cls.dataset.get_gold(TASK_ID)["preferred_solution"])

    def result(self, solution, evidence_refs=()):
        return DesignResult(
            run_id="run-evaluation",
            task_id=TASK_ID,
            method_id="mock",
            status=RunStatus.SUCCESS,
            solution=CandidateSolution(
                modules=tuple(
                    ModuleSelection(subsystem_slot=slot, module_id=module_id)
                    for slot, module_id in solution.items()
                )
            ),
            evidence_refs=evidence_refs,
        )

    def test_preferred_solution_passes_all_evaluations(self):
        report = self.evaluator.evaluate(
            self.result(self.preferred), self.dataset
        )

        self.assertEqual(report.status, EvaluationStatus.PASSED)
        self.assertEqual(report.dataset_version, "reconstructed-v1.0.0")
        self.assertEqual(len(report.dataset_hash), 64)
        self.assertEqual(report.ruleset_id, "concept-validity-rules-v1.0.0")
        self.assertTrue(report.entity_linking.passed)
        self.assertEqual(report.entity_linking.accuracy, 1.0)
        self.assertTrue(report.requirement_satisfaction.satisfied)
        self.assertTrue(report.solution_validity.valid)
        self.assertIsNone(report.retrieval)
        self.assertEqual(report.violations, ())

    def test_retrieval_metrics_use_all_relevant_gold_modules(self):
        retrieved = (
            ("GDS-SEEK-IIR", "guidance"),
            ("GDS-COMP-MAIN", "guidance"),
            ("PPS-BATT-TH", "power_propulsion"),
            ("BBS-250-COMP", "bomb_body"),
            ("WHD-FRG-500", "warhead"),
            ("FZE-ELEC-ID", "fuze"),
            ("SCS-ACT-ELEC", "stabilization_control"),
        )
        evidence_refs = tuple(
            EvidenceRef(
                source_type="retrieval_document",
                source_id=f"DOC-{rank:02d}",
                rank=rank,
                score=1.0 - rank / 100,
                metadata={"module_id": module_id, "subsystem": subsystem},
            )
            for rank, (module_id, subsystem) in enumerate(retrieved, start=1)
        )

        report = self.evaluator.evaluate(
            self.result(self.preferred, evidence_refs), self.dataset
        )

        self.assertIsNotNone(report.retrieval)
        retrieval = report.retrieval
        assert retrieval is not None
        self.assertEqual(retrieval.top_k, 7)
        self.assertEqual(
            retrieval.retrieved_module_ids,
            tuple(module_id for module_id, _ in retrieved),
        )
        self.assertEqual(
            retrieval.gold_hit_ranks,
            {
                "GDS-COMP-MAIN": 2,
                "PPS-BATT-TH": 3,
                "WHD-FRG-500": 5,
                "FZE-ELEC-ID": 6,
                "SCS-ACT-ELEC": 7,
            },
        )
        self.assertEqual(len(retrieval.gold_module_ids), 7)
        self.assertAlmostEqual(retrieval.recall_at_k, 5 / 7)
        self.assertEqual(retrieval.reciprocal_rank, 0.5)
        self.assertEqual(retrieval.required_subsystem_coverage, 1.0)
        self.assertEqual(retrieval.missing_required_subsystems, ())

    def test_retrieval_reports_missing_required_subsystems(self):
        evidence_refs = (
            EvidenceRef(
                source_type="retrieval_document",
                source_id="DOC-01",
                rank=1,
                score=0.9,
                metadata={"module_id": "GDS-SEEK-IIR", "subsystem": "guidance"},
            ),
            EvidenceRef(
                source_type="retrieval_document",
                source_id="DOC-02",
                rank=2,
                score=0.8,
                metadata={
                    "module_id": "PPS-BATT-TH",
                    "subsystem": "power_propulsion",
                },
            ),
        )

        report = self.evaluator.evaluate(
            self.result(self.preferred, evidence_refs), self.dataset
        )

        assert report.retrieval is not None
        self.assertAlmostEqual(
            report.retrieval.required_subsystem_coverage, 2 / 6
        )
        self.assertEqual(
            report.retrieval.missing_required_subsystems,
            ("bomb_body", "fuze", "stabilization_control", "warhead"),
        )

    def test_unknown_module_fails_entity_linking(self):
        solution = dict(self.preferred)
        solution["guidance"] = "GDS-UNKNOWN"

        report = self.evaluator.evaluate(self.result(solution), self.dataset)

        self.assertEqual(report.status, EvaluationStatus.FAILED)
        self.assertEqual(
            report.entity_linking.unknown_module_ids, ("GDS-UNKNOWN",)
        )
        self.assertIn(
            "RULE-ONE-MODULE-PER-SLOT",
            report.solution_validity.violation_rule_ids,
        )

    def test_missing_slot_is_reported(self):
        solution = dict(self.preferred)
        solution.pop("guidance")

        report = self.evaluator.evaluate(self.result(solution), self.dataset)

        self.assertEqual(report.entity_linking.missing_slots, ("guidance",))
        self.assertFalse(report.requirement_satisfaction.satisfied)
        self.assertFalse(report.solution_validity.valid)

    def test_interface_incompatibility_uses_shared_rule(self):
        solution = dict(self.preferred)
        solution["guidance"] = "GDS-SEEK-IIR"

        report = self.evaluator.evaluate(self.result(solution), self.dataset)
        interface_violations = [
            violation
            for violation in report.violations
            if violation.rule_id == "RULE-INTERFACE-CLOSURE"
        ]

        self.assertEqual(report.status, EvaluationStatus.FAILED)
        self.assertFalse(report.solution_validity.valid)
        self.assertTrue(interface_violations)
        missing = {
            interface_id
            for violation in interface_violations
            for interface_id in violation.details["missing_interfaces"]
        }
        self.assertIn("CTRL-GUIDE-LINK", missing)
        self.assertIn("GUIDANCE-COMPUTE-SERVICE", missing)

    def test_unsuccessful_run_is_not_evaluated(self):
        result = DesignResult(
            run_id="run-failed",
            task_id=TASK_ID,
            method_id="mock",
            status=RunStatus.METHOD_ERROR,
            error_message="mock failure",
        )

        report = self.evaluator.evaluate(result, self.dataset)

        self.assertEqual(report.status, EvaluationStatus.NOT_EVALUATED)
        self.assertEqual(
            report.violations[0].rule_id, "EVAL-RUN-NOT-SUCCESSFUL"
        )


if __name__ == "__main__":
    unittest.main()
