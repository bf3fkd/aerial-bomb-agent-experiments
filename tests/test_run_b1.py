import io
import json
import math
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from aerial_bomb_agent import (
    DesignResult,
    EmbeddingInputType,
    EmbeddingResponse,
    EvaluationReport,
    JSONLTraceSink,
    LLMResponse,
    RunStatus,
)
from scripts import run_b1


ROOT = Path(__file__).resolve().parents[1]


class OfflineEmbeddingProvider:
    provider_id = "dashscope"
    provider_version = "offline-test-v1"

    def __init__(self):
        self.requests = []

    def embed(self, request):
        self.requests.append(request)
        if request.input_type is EmbeddingInputType.QUERY:
            return EmbeddingResponse(
                vectors=((1.0,) + (0.0,) * (request.dimensions - 1),),
                model=request.model,
                input_tokens=1,
            )

        seen_subsystems = set()
        vectors = []
        for text in request.texts:
            match = re.search(r"Subsystem: ([a-z_]+)\.", text)
            if not match:
                raise AssertionError("test document has no subsystem")
            subsystem = match.group(1)
            if subsystem not in seen_subsystems:
                score = 0.99 - len(seen_subsystems) * 0.01
                seen_subsystems.add(subsystem)
            else:
                score = -0.5
            vectors.append(
                (score, math.sqrt(1.0 - score * score))
                + (0.0,) * (request.dimensions - 2)
            )
        return EmbeddingResponse(
            vectors=tuple(vectors),
            model=request.model,
            input_tokens=len(request.texts),
        )


class OfflineLLMProvider:
    provider_id = "dashscope"

    def __init__(self):
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        payload = json.loads(request.messages[1].content)
        first_by_subsystem = {}
        for evidence in payload["retrieved_evidence"]:
            first_by_subsystem.setdefault(evidence["subsystem"], evidence)
        modules = [
            {
                "subsystem_slot": slot,
                "module_id": first_by_subsystem[slot]["module_id"],
                "rationale": "Selected from retrieved evidence.",
            }
            for slot in payload["task"]["required_slots"]
        ]
        return LLMResponse(
            content=json.dumps({"modules": modules}),
            model=request.model,
            input_tokens=100,
            output_tokens=20,
        )


class RunB1ScriptTest(unittest.TestCase):
    def test_defaults_freeze_paper_configuration(self):
        args = run_b1.parse_args([])

        self.assertEqual(args.model, "deepseek-v3")
        self.assertEqual(args.embedding_model, "text-embedding-v3")
        self.assertEqual(args.embedding_dimension, 1024)
        self.assertEqual(args.top_k, 10)
        self.assertEqual(
            args.index_cache_dir, ROOT / "runs" / "indexes" / "flat-rag"
        )

    def test_main_wires_offline_run_trace_evaluation_and_cache(self):
        embedding = OfflineEmbeddingProvider()
        llm = OfflineLLMProvider()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            trace_path = root / "b1.jsonl"
            cache_dir = root / "indexes"
            output = io.StringIO()
            with redirect_stdout(output):
                exit_code = run_b1.main(
                    [
                        "--data-root",
                        str(ROOT / "data"),
                        "--trace-path",
                        str(trace_path),
                        "--index-cache-dir",
                        str(cache_dir),
                    ],
                    llm_provider=llm,
                    embedding_provider=embedding,
                )

            payload = json.loads(output.getvalue())
            run_id = payload["result"]["run_id"]
            evaluation = EvaluationReport.model_validate(payload["evaluation"])
            events = JSONLTraceSink(trace_path).events(run_id)
            stored_result = DesignResult.model_validate(
                events[-2].payload["result"]
            )
            stored_evaluation = EvaluationReport.model_validate(
                events[-1].payload["evaluation"]
            )

            self.assertEqual(exit_code, 0)
            self.assertEqual(payload["result"]["status"], RunStatus.SUCCESS.value)
            self.assertIsNotNone(evaluation.retrieval)
            self.assertEqual(stored_result.model_dump(mode="json"), payload["result"])
            self.assertEqual(stored_evaluation, evaluation)
            self.assertEqual(
                [event.event_type for event in events[-2:]],
                ["run.result", "evaluation.completed"],
            )
            config = events[0].payload["config"]
            self.assertEqual(config["model_name"], "deepseek-v3")
            self.assertEqual(
                config["method_params"],
                {
                    "embedding_provider": "dashscope",
                    "embedding_model": "text-embedding-v3",
                    "embedding_dimension": 1024,
                    "top_k": 10,
                },
            )
            self.assertEqual(
                [request.input_type for request in embedding.requests],
                [EmbeddingInputType.DOCUMENT, EmbeddingInputType.QUERY],
            )
            self.assertEqual(len(llm.requests), 1)
            cache_files = tuple(cache_dir.glob("*.json"))
            self.assertEqual(len(cache_files), 1)
            self.assertEqual(
                json.loads(cache_files[0].read_text(encoding="utf-8"))[
                    "format_version"
                ],
                "flat-rag-index-cache-v1",
            )
            self.assertEqual(payload["trace_path"], str(trace_path.resolve()))
            self.assertEqual(
                payload["index_cache_dir"], str(cache_dir.resolve())
            )


if __name__ == "__main__":
    unittest.main()
