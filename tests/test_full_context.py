import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aerial_bomb_agent import (
    ChatMessage,
    DashScopeOpenAIProvider,
    ExperimentRunner,
    EvaluationReport,
    EvaluatorSuite,
    FileDatasetRepository,
    FullContextCoTMethod,
    InMemoryTraceSink,
    JSONLTraceSink,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    ProviderConfigurationError,
    RunConfig,
    RunStatus,
    TraceLevel,
    emit_experiment_outcome,
)


ROOT = Path(__file__).resolve().parents[1]


class MockProvider:
    provider_id = "dashscope"

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.response


class FakeOpenAIClient:
    def __init__(self):
        self.options = None
        self.arguments = None
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def with_options(self, **options):
        self.options = options
        return self

    def _create(self, **arguments):
        self.arguments = arguments
        return SimpleNamespace(
            id="response-1",
            model="deepseek-r1",
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content='{"modules": [{"subsystem_slot": "slot", '
                        '"module_id": "module"}]}',
                        reasoning_content="private reasoning",
                    )
                )
            ],
            usage=SimpleNamespace(prompt_tokens=123, completion_tokens=45),
        )


class FullContextCoTMethodTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = FileDatasetRepository(ROOT / "data")
        cls.modules = tuple(cls.repository.method_view().iter_modules())

    def config(self, trace_level=TraceLevel.FULL):
        return RunConfig(
            run_id="run-b0",
            method_id=FullContextCoTMethod.method_id,
            dataset_version=self.repository.version,
            dataset_hash=self.repository.content_hash,
            prompt_version=FullContextCoTMethod.prompt_version,
            model_provider="dashscope",
            model_name="deepseek-r1",
            temperature=0.0,
            max_output_tokens=8192,
            timeout_seconds=300,
            max_retries=2,
            trace_level=trace_level,
        )

    def valid_response(self):
        first_by_slot = {}
        for module in self.modules:
            first_by_slot.setdefault(module["subsystem"], module)
        request = self.repository.get_request("D01-GENERAL-FIXED-TARGET")
        payload = {
            "modules": [
                {
                    "subsystem_slot": slot,
                    "module_id": first_by_slot[slot]["module_id"],
                    "module_name": first_by_slot[slot]["name"],
                    "rationale": "Selected from the complete catalog.",
                }
                for slot in request.required_slots
            ],
            "overall_rationale": "One module is selected for every required slot.",
        }
        return LLMResponse(
            content=json.dumps(payload),
            reasoning_content="Compared every catalog candidate.",
            model="deepseek-r1",
            response_id="mock-response",
            input_tokens=1500,
            output_tokens=300,
        )

    def test_b0_uses_all_modules_and_returns_usage_and_full_trace(self):
        provider = MockProvider(response=self.valid_response())
        trace = InMemoryTraceSink()
        runner = ExperimentRunner(self.repository, trace)

        result = runner.run_task(
            FullContextCoTMethod(provider),
            "D01-GENERAL-FIXED-TARGET",
            self.config(),
        )

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(len(result.solution.modules), 6)
        self.assertEqual(result.usage.input_tokens, 1500)
        self.assertEqual(result.usage.output_tokens, 300)
        self.assertEqual(result.usage.llm_call_count, 1)
        self.assertEqual(len(provider.requests), 1)
        prompt_payload = json.loads(provider.requests[0].messages[1].content)
        catalog = prompt_payload["complete_module_catalog"]
        self.assertEqual(len(catalog), 33)
        self.assertEqual(
            {module["module_id"] for module in catalog},
            {module["module_id"] for module in self.modules},
        )
        self.assertIn("provenance", catalog[0])
        events = trace.events(result.run_id)
        self.assertEqual(
            [event.event_type for event in events],
            [
                "run.started",
                "method.prepared",
                "llm.request",
                "llm.response",
                "b0.solution_parsed",
                "method.solved",
                "run.finished",
            ],
        )
        response_event = next(
            event for event in events if event.event_type == "llm.response"
        )
        self.assertEqual(
            response_event.payload["reasoning_content"],
            "Compared every catalog candidate.",
        )
        started_event = events[0]
        self.assertEqual(started_event.payload["config"]["timeout_seconds"], 300.0)
        self.assertEqual(started_event.payload["config"]["max_output_tokens"], 8192)

    def test_jsonl_persists_normalized_result_and_independent_evaluation(self):
        provider = MockProvider(response=self.valid_response())
        with tempfile.TemporaryDirectory() as directory:
            trace = JSONLTraceSink(Path(directory) / "b0.jsonl")
            result = ExperimentRunner(self.repository, trace).run_task(
                FullContextCoTMethod(provider),
                "D01-GENERAL-FIXED-TARGET",
                self.config(),
            )
            evaluation = EvaluatorSuite().evaluate(
                result, self.repository.evaluation_view()
            )

            emit_experiment_outcome(trace, result, evaluation)

            events = JSONLTraceSink(trace.path).events(result.run_id)
            self.assertEqual(
                [event.event_type for event in events[-2:]],
                ["run.result", "evaluation.completed"],
            )
            stored_result = type(result).model_validate(
                events[-2].payload["result"]
            )
            stored_evaluation = EvaluationReport.model_validate(
                events[-1].payload["evaluation"]
            )
            self.assertEqual(stored_result, result)
            self.assertEqual(stored_evaluation, evaluation)

            mismatched = evaluation.model_copy(update={"run_id": "other-run"})
            with self.assertRaisesRegex(ValueError, "identities"):
                emit_experiment_outcome(trace, result, mismatched)
            self.assertEqual(len(JSONLTraceSink(trace.path).events(result.run_id)), 9)

    def test_basic_trace_omits_raw_prompt_and_response_but_keeps_usage(self):
        provider = MockProvider(response=self.valid_response())
        trace = InMemoryTraceSink()
        result = ExperimentRunner(self.repository, trace).run_task(
            FullContextCoTMethod(provider),
            "D01-GENERAL-FIXED-TARGET",
            self.config(TraceLevel.BASIC),
        )

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(result.usage.llm_call_count, 1)
        request_event = next(
            event
            for event in trace.events(result.run_id)
            if event.event_type == "llm.request"
        )
        response_event = next(
            event
            for event in trace.events(result.run_id)
            if event.event_type == "llm.response"
        )
        self.assertNotIn("messages", request_event.payload)
        self.assertNotIn("content", response_event.payload)
        self.assertNotIn("reasoning_content", response_event.payload)

    def test_invalid_model_json_has_explicit_status_and_parse_trace(self):
        provider = MockProvider(
            response=LLMResponse(content="not JSON", input_tokens=10, output_tokens=2)
        )
        trace = InMemoryTraceSink()
        result = ExperimentRunner(self.repository, trace).run_task(
            FullContextCoTMethod(provider),
            "D01-GENERAL-FIXED-TARGET",
            self.config(),
        )

        self.assertEqual(result.status, RunStatus.INVALID_OUTPUT)
        self.assertEqual(result.usage.llm_call_count, 1)
        self.assertIn(
            "llm.parse_failed",
            [event.event_type for event in trace.events(result.run_id)],
        )

    def test_provider_error_and_timeout_keep_distinct_run_statuses(self):
        cases = (
            (LLMProviderError("provider unavailable"), RunStatus.MODEL_ERROR),
            (TimeoutError("deadline exceeded"), RunStatus.TIMEOUT),
        )
        for index, (error, expected_status) in enumerate(cases):
            with self.subTest(error=type(error).__name__):
                provider = MockProvider(error=error)
                trace = InMemoryTraceSink()
                config = self.config().model_copy(update={"run_id": f"run-{index}"})
                result = ExperimentRunner(self.repository, trace).run_task(
                    FullContextCoTMethod(provider),
                    "D01-GENERAL-FIXED-TARGET",
                    config,
                )
                self.assertEqual(result.status, expected_status)
                self.assertEqual(result.usage.llm_call_count, 1)
                self.assertIn(
                    "llm.error",
                    [event.event_type for event in trace.events(result.run_id)],
                )


class DashScopeOpenAIProviderTest(unittest.TestCase):
    def request(self):
        return LLMRequest(
            model="deepseek-r1",
            messages=(ChatMessage(role="user", content="test"),),
            temperature=0,
            max_output_tokens=8192,
            timeout_seconds=300,
            max_retries=2,
        )

    def test_adapter_maps_compatible_response_and_options(self):
        client = FakeOpenAIClient()
        response = DashScopeOpenAIProvider(client=client).complete(self.request())

        self.assertEqual(response.reasoning_content, "private reasoning")
        self.assertEqual(response.input_tokens, 123)
        self.assertEqual(response.output_tokens, 45)
        self.assertEqual(client.options, {"timeout": 300.0, "max_retries": 2})
        self.assertEqual(client.arguments["model"], "deepseek-r1")
        self.assertFalse(client.arguments["stream"])

    def test_adapter_requires_key_without_injected_client(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ProviderConfigurationError):
                DashScopeOpenAIProvider()


if __name__ == "__main__":
    unittest.main()
