import json
import tempfile
import unittest
from pathlib import Path

from aerial_bomb_agent import (
    CandidateSolution,
    DuplicateMethodError,
    ExperimentRunner,
    FileDatasetRepository,
    JSONLTraceSink,
    MethodRegistry,
    ModuleSelection,
    PreparedArtifact,
    RunConfig,
    RunStatus,
    TraceEvent,
    TraceStoreError,
    UnknownMethodError,
)


ROOT = Path(__file__).resolve().parents[1]


class RegistryStubMethod:
    method_id = "registry_stub"

    def prepare(self, dataset, config):
        module_ids = {}
        for module in dataset.iter_modules():
            module_ids.setdefault(module["subsystem"], module["module_id"])
        return PreparedArtifact(
            artifact_id="registry-stub-artifact",
            method_id=self.method_id,
            dataset_version=dataset.version,
            dataset_hash=dataset.content_hash,
            metadata={"module_ids": module_ids},
        )

    def solve(self, request, artifact, config, trace):
        module_ids = artifact.metadata["module_ids"]
        return CandidateSolution(
            modules=tuple(
                ModuleSelection(
                    subsystem_slot=slot,
                    module_id=module_ids[slot],
                )
                for slot in request.required_slots
            )
        )


class MethodRegistryTest(unittest.TestCase):
    def test_register_get_and_list_are_explicit(self):
        method = RegistryStubMethod()
        registry = MethodRegistry([method])

        self.assertIs(registry.get(method.method_id), method)
        self.assertEqual(registry.method_ids(), ("registry_stub",))
        self.assertIn("registry_stub", registry)
        self.assertEqual(len(registry), 1)

    def test_duplicate_and_unknown_method_ids_are_rejected(self):
        registry = MethodRegistry([RegistryStubMethod()])

        with self.assertRaises(DuplicateMethodError):
            registry.register(RegistryStubMethod())
        with self.assertRaises(UnknownMethodError):
            registry.get("missing")
        with self.assertRaises(TypeError):
            registry.register(object())


class JSONLTraceSinkTest(unittest.TestCase):
    def test_append_read_and_reopen_preserve_per_run_sequences(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.jsonl"
            sink = JSONLTraceSink(path)
            sink.emit(TraceEvent(run_id="run-a", event_type="first"))
            sink.emit(TraceEvent(run_id="run-b", event_type="other"))
            sink.emit(TraceEvent(run_id="run-a", event_type="second"))

            reopened = JSONLTraceSink(path)
            reopened.emit(TraceEvent(run_id="run-a", event_type="third"))

            events = reopened.events("run-a")
            self.assertEqual(
                [event.event_type for event in events],
                ["first", "second", "third"],
            )
            self.assertEqual([event.sequence for event in events], [0, 1, 2])
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 4)
            self.assertTrue(all(isinstance(json.loads(line), dict) for line in lines))

    def test_corrupt_history_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.jsonl"
            path.write_text('{"not":"a trace event"}\n', encoding="utf-8")

            with self.assertRaises(TraceStoreError):
                JSONLTraceSink(path)

    def test_non_contiguous_history_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.jsonl"
            event = TraceEvent(
                run_id="run-gap",
                sequence=2,
                event_type="invalid-gap",
            )
            path.write_text(event.model_dump_json() + "\n", encoding="utf-8")

            with self.assertRaisesRegex(TraceStoreError, "non-contiguous"):
                JSONLTraceSink(path)

    def test_registry_method_runs_with_durable_trace(self):
        repository = FileDatasetRepository(ROOT / "data")
        registry = MethodRegistry([RegistryStubMethod()])

        with tempfile.TemporaryDirectory() as directory:
            sink = JSONLTraceSink(Path(directory) / "trace.jsonl")
            runner = ExperimentRunner(repository, sink)
            config = RunConfig(
                run_id="run-registry-jsonl",
                method_id="registry_stub",
                dataset_version=repository.version,
                dataset_hash=repository.content_hash,
                prompt_version="stub-v1",
                model_provider="none",
                model_name="stub",
            )
            result = runner.run_task(
                registry.get(config.method_id),
                "D01-GENERAL-FIXED-TARGET",
                config,
            )

            self.assertEqual(result.status, RunStatus.SUCCESS)
            events = JSONLTraceSink(sink.path).events(result.run_id)
            self.assertEqual(
                [event.event_type for event in events],
                [
                    "run.started",
                    "method.prepared",
                    "method.solved",
                    "run.finished",
                ],
            )


if __name__ == "__main__":
    unittest.main()
