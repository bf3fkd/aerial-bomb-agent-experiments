import unittest
from pathlib import Path

from aerial_bomb_agent import (
    CandidateSolution,
    ExperimentRunner,
    FileDatasetRepository,
    InMemoryTraceSink,
    ModuleSelection,
    PreparedArtifact,
    RunConfig,
    RunStatus,
    TraceEvent,
    TraceLevel,
)


ROOT = Path(__file__).resolve().parents[1]


class StubMethod:
    method_id = "stub"

    def prepare(self, dataset, config):
        module_ids = {}
        for module in dataset.iter_modules():
            module_ids.setdefault(module["subsystem"], module["module_id"])
        return PreparedArtifact(
            artifact_id="stub-artifact",
            method_id=self.method_id,
            dataset_version=dataset.version,
            dataset_hash=dataset.content_hash,
            metadata={"module_ids": module_ids},
        )

    def solve(self, request, artifact, config, trace):
        module_ids = artifact.metadata["module_ids"]
        solution = CandidateSolution(
            modules=tuple(
                ModuleSelection(
                    subsystem_slot=slot,
                    module_id=module_ids[slot],
                    rationale="Deterministic stub selection.",
                )
                for slot in request.required_slots
            ),
            overall_rationale="Deterministic runtime test.",
        )
        trace.emit(
            TraceEvent(
                run_id=config.run_id,
                event_type="stub.selected",
                payload={"module_count": len(solution.modules)},
            )
        )
        return solution


class InvalidOutputMethod(StubMethod):
    method_id = "invalid"

    def solve(self, request, artifact, config, trace):
        return {"modules": []}


class ErrorMethod(StubMethod):
    method_id = "error"

    def prepare(self, dataset, config):
        raise RuntimeError("prepare failed")


class TimeoutMethod(StubMethod):
    method_id = "timeout"

    def solve(self, request, artifact, config, trace):
        raise TimeoutError("model deadline exceeded")


class MalformedRetrievalMethod(StubMethod):
    method_id = "malformed_retrieval"

    def solve(self, request, artifact, config, trace):
        trace.emit(
            TraceEvent(
                run_id=config.run_id,
                event_type="retrieval.completed",
                payload={
                    "hits": [
                        {
                            "document_id": "doc-1",
                            "module_id": "module-1",
                            "subsystem": "guidance",
                            "rank": 2,
                            "score": 0.5,
                        }
                    ]
                },
            )
        )
        return super().solve(request, artifact, config, trace)


class ExperimentRunnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = FileDatasetRepository(ROOT / "data")

    def setUp(self):
        self.trace = InMemoryTraceSink()
        self.runner = ExperimentRunner(self.repository, self.trace)

    def config(self, method_id: str, trace_level=TraceLevel.FULL):
        return RunConfig(
            run_id=f"run-{method_id}",
            method_id=method_id,
            dataset_version=self.repository.version,
            dataset_hash=self.repository.content_hash,
            prompt_version="stub-v1",
            model_provider="none",
            model_name="stub",
            trace_level=trace_level,
        )

    def test_stub_runs_end_to_end_with_ordered_trace(self):
        result = self.runner.run_task(
            StubMethod(),
            "D01-GENERAL-FIXED-TARGET",
            self.config("stub"),
        )

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.solution.modules), 6)
        events = self.trace.events(result.run_id)
        self.assertEqual(
            [event.event_type for event in events],
            [
                "run.started",
                "method.prepared",
                "stub.selected",
                "method.solved",
                "run.finished",
            ],
        )
        self.assertEqual([event.sequence for event in events], list(range(5)))

    def test_invalid_output_has_explicit_status(self):
        result = self.runner.run_task(
            InvalidOutputMethod(),
            "D01-GENERAL-FIXED-TARGET",
            self.config("invalid"),
        )

        self.assertEqual(result.status, RunStatus.INVALID_OUTPUT)
        self.assertIsNone(result.solution)
        self.assertIn("ValidationError", result.error_message)

    def test_method_error_and_timeout_have_distinct_statuses(self):
        error_result = self.runner.run_task(
            ErrorMethod(),
            "D01-GENERAL-FIXED-TARGET",
            self.config("error"),
        )
        timeout_result = self.runner.run_task(
            TimeoutMethod(),
            "D01-GENERAL-FIXED-TARGET",
            self.config("timeout"),
        )

        self.assertEqual(error_result.status, RunStatus.METHOD_ERROR)
        self.assertEqual(timeout_result.status, RunStatus.TIMEOUT)

    def test_trace_can_be_disabled(self):
        result = self.runner.run_task(
            StubMethod(),
            "D01-GENERAL-FIXED-TARGET",
            self.config("stub", TraceLevel.NONE),
        )

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(self.trace.events(result.run_id), ())

    def test_mismatched_dataset_config_is_rejected_before_run(self):
        config = self.config("stub").model_copy(
            update={"dataset_hash": "wrong-snapshot"}
        )

        with self.assertRaisesRegex(ValueError, "dataset_hash"):
            self.runner.run_task(
                StubMethod(), "D01-GENERAL-FIXED-TARGET", config
            )
        self.assertEqual(self.trace.events(config.run_id), ())

    def test_malformed_retrieval_event_cannot_create_business_evidence(self):
        result = self.runner.run_task(
            MalformedRetrievalMethod(),
            "D01-GENERAL-FIXED-TARGET",
            self.config("malformed_retrieval"),
        )

        self.assertEqual(result.status, RunStatus.METHOD_ERROR)
        self.assertEqual(result.evidence_refs, ())
        self.assertIn("ranks must be contiguous", result.error_message)
        self.assertNotIn(
            "retrieval.completed",
            [event.event_type for event in self.trace.events(result.run_id)],
        )


if __name__ == "__main__":
    unittest.main()
