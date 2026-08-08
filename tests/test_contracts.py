import unittest

from pydantic import ValidationError

from aerial_bomb_agent import (
    CandidateSolution,
    DesignMethod,
    DesignRequest,
    DesignResult,
    ModuleSelection,
    RunStatus,
)


def selection(slot: str, module_id: str) -> ModuleSelection:
    return ModuleSelection(subsystem_slot=slot, module_id=module_id)


class ContractTest(unittest.TestCase):
    def test_request_is_strict_and_immutable(self):
        request = DesignRequest(
            task_id="D01",
            requirement_text="Select a conceptual configuration.",
            required_slots=("bomb_body", "warhead"),
        )

        with self.assertRaises(ValidationError):
            request.task_id = "changed"
        with self.assertRaises(ValidationError):
            DesignRequest(
                task_id="D01",
                requirement_text="Select a conceptual configuration.",
                required_slots=("bomb_body",),
                hidden_gold="not allowed",
            )
        with self.assertRaisesRegex(ValidationError, "duplicate required slots"):
            DesignRequest(
                task_id="D01",
                requirement_text="Select a conceptual configuration.",
                required_slots=("guidance", "guidance"),
            )

    def test_candidate_rejects_duplicate_slots(self):
        with self.assertRaisesRegex(ValidationError, "duplicate subsystem slots"):
            CandidateSolution(
                modules=(
                    selection("guidance", "GS-INS"),
                    selection("guidance", "GS-GNSS-INS"),
                )
            )

    def test_result_enforces_success_and_failure_payloads(self):
        candidate = CandidateSolution(
            modules=(selection("bomb_body", "BBS-500-AERO"),)
        )
        result = DesignResult(
            run_id="run-1",
            task_id="D01",
            method_id="stub",
            status=RunStatus.SUCCESS,
            solution=candidate,
        )
        self.assertEqual(result.solution, candidate)

        with self.assertRaisesRegex(ValidationError, "requires a candidate solution"):
            DesignResult(
                run_id="run-2",
                task_id="D01",
                method_id="stub",
                status=RunStatus.SUCCESS,
            )
        with self.assertRaisesRegex(ValidationError, "requires an error message"):
            DesignResult(
                run_id="run-3",
                task_id="D01",
                method_id="stub",
                status=RunStatus.TIMEOUT,
            )

    def test_design_method_is_structural(self):
        class StubMethod:
            method_id = "stub"

            def prepare(self, dataset, config):
                raise NotImplementedError

            def solve(self, request, artifact, config, trace):
                raise NotImplementedError

        self.assertIsInstance(StubMethod(), DesignMethod)


if __name__ == "__main__":
    unittest.main()
