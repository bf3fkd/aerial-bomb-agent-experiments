import unittest
from pathlib import Path

from aerial_bomb_agent import (
    CandidateSolution,
    DesignResult,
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

    def result(self, solution):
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
        self.assertEqual(report.violations, ())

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
