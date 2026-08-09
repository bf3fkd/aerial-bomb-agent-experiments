import json
import math
import re
import tempfile
import unittest
from pathlib import Path

from aerial_bomb_agent import (
    EmbeddingInputType,
    EmbeddingResponse,
    ExperimentRunner,
    FileDatasetRepository,
    FlatRAGMethod,
    InMemoryTraceSink,
    LLMResponse,
    RunConfig,
    RunStatus,
    TraceLevel,
)
from aerial_bomb_agent.index_cache import (
    EmbeddingCacheIdentity,
    FlatRAGIndexCacheStore,
)


ROOT = Path(__file__).resolve().parents[1]


class MockLLMProvider:
    provider_id = "dashscope"

    def __init__(self, response):
        self.response = response
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        return self.response


class SemanticFakeEmbeddingProvider:
    provider_id = "fake-embedding"
    provider_version = "semantic-fake-v1"
    resolved_model = "text-embedding-v3"

    def __init__(self, query_error=None):
        self.query_error = query_error
        self.requests = []

    def embed(self, request):
        self.requests.append(request)
        if request.input_type is EmbeddingInputType.QUERY:
            if self.query_error:
                raise self.query_error
            return EmbeddingResponse(
                vectors=((1.0,) + (0.0,) * (request.dimensions - 1),),
                model=self.resolved_model,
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
            model=self.resolved_model,
            input_tokens=len(request.texts),
        )


class FlatRAGMethodTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = FileDatasetRepository(ROOT / "data")
        cls.modules = tuple(cls.repository.method_view().iter_modules())

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.cache_dir = Path(self.temporary_directory.name) / "flat-rag"

    def method(self, llm_provider, embedding_provider):
        return FlatRAGMethod(
            llm_provider,
            embedding_provider,
            index_cache_dir=self.cache_dir,
        )

    def config(self, trace_level=TraceLevel.FULL, method_params=None):
        resolved_method_params = (
            {
                "embedding_provider": "fake-embedding",
                "embedding_model": "text-embedding-v3",
                "embedding_dimension": 1024,
                "top_k": 10,
            }
            if method_params is None
            else method_params
        )
        return RunConfig(
            run_id="run-b1",
            method_id=FlatRAGMethod.method_id,
            dataset_version=self.repository.version,
            dataset_hash=self.repository.content_hash,
            prompt_version=FlatRAGMethod.prompt_version,
            model_provider="dashscope",
            model_name="deepseek-v3",
            temperature=0.0,
            max_output_tokens=8192,
            timeout_seconds=300,
            max_retries=2,
            trace_level=trace_level,
            method_params=resolved_method_params,
        )

    def valid_response(self):
        first_by_slot = {}
        for module in self.modules:
            first_by_slot.setdefault(module["subsystem"], module)
        request = self.repository.get_request("D01-GENERAL-FIXED-TARGET")
        return LLMResponse(
            content=json.dumps(
                {
                    "modules": [
                        {
                            "subsystem_slot": slot,
                            "module_id": first_by_slot[slot]["module_id"],
                            "module_name": first_by_slot[slot]["name"],
                            "rationale": "Selected from retrieved evidence.",
                        }
                        for slot in request.required_slots
                    ],
                    "overall_rationale": "Evidence covers every required slot.",
                }
            ),
            reasoning_content="Compared the retrieved candidates.",
            model="deepseek-v3",
            response_id="mock-b1-response",
            input_tokens=800,
            output_tokens=200,
        )

    def test_b1_runs_global_retrieval_then_one_llm_call_with_full_trace(self):
        llm = MockLLMProvider(self.valid_response())
        embedding = SemanticFakeEmbeddingProvider()
        trace = InMemoryTraceSink()
        result = ExperimentRunner(self.repository, trace).run_task(
            self.method(llm, embedding),
            "D01-GENERAL-FIXED-TARGET",
            self.config(),
        )

        self.assertEqual(result.status, RunStatus.SUCCESS)
        self.assertEqual(result.usage.llm_call_count, 1)
        self.assertEqual(result.usage.input_tokens, 800)
        self.assertEqual(result.usage.output_tokens, 200)
        self.assertEqual(len(result.evidence_refs), 10)
        self.assertEqual(len(llm.requests), 1)
        self.assertEqual(len(embedding.requests), 2)
        self.assertEqual(
            [request.input_type for request in embedding.requests],
            [EmbeddingInputType.DOCUMENT, EmbeddingInputType.QUERY],
        )
        self.assertEqual(
            [request.dimensions for request in embedding.requests],
            [1024, 1024],
        )
        source_request = self.repository.get_request("D01-GENERAL-FIXED-TARGET")
        self.assertEqual(embedding.requests[1].texts, (source_request.requirement_text,))

        prompt = json.loads(llm.requests[0].messages[1].content)
        evidence = prompt["retrieved_evidence"]
        self.assertEqual(len(evidence), 10)
        self.assertNotIn("complete_module_catalog", prompt)
        self.assertEqual(
            set(evidence[0]),
            {"rank", "document_id", "module_id", "subsystem", "text"},
        )
        self.assertTrue(
            {module.module_id for module in result.solution.modules}
            <= {item["module_id"] for item in evidence}
        )
        self.assertEqual(
            [ref.source_id for ref in result.evidence_refs],
            [item["document_id"] for item in evidence],
        )
        self.assertEqual(
            [ref.rank for ref in result.evidence_refs], list(range(1, 11))
        )
        self.assertTrue(
            all(ref.source_type == "retrieval_document" for ref in result.evidence_refs)
        )
        self.assertTrue(all(ref.excerpt is None for ref in result.evidence_refs))
        self.assertEqual(
            result.evidence_refs[0].metadata,
            {
                "module_id": evidence[0]["module_id"],
                "subsystem": evidence[0]["subsystem"],
            },
        )

        events = trace.events(result.run_id)
        self.assertEqual(
            [event.event_type for event in events],
            [
                "run.started",
                "method.prepared",
                "retrieval.completed",
                "llm.request",
                "llm.response",
                "b1.solution_parsed",
                "method.solved",
                "run.finished",
            ],
        )
        retrieval = events[2].payload
        self.assertEqual(retrieval["query"], source_request.requirement_text)
        self.assertEqual(retrieval["top_k"], 10)
        self.assertEqual(retrieval["embedding_dimension"], 1024)
        self.assertEqual(retrieval["similarity"], "cosine")
        self.assertTrue(retrieval["artifact_id"].startswith("flat_rag:"))
        self.assertEqual(len(retrieval["index_hash"]), 64)
        self.assertIn("score", retrieval["hits"][0])
        self.assertIn("text", retrieval["hits"][0])
        self.assertIn("metadata", retrieval["hits"][0])

    def test_document_index_cache_is_reused_but_queries_remain_per_task(self):
        embedding = SemanticFakeEmbeddingProvider()
        method = self.method(
            MockLLMProvider(self.valid_response()), embedding
        )
        runner = ExperimentRunner(self.repository, InMemoryTraceSink())

        first = runner.run_task(
            method,
            "D01-GENERAL-FIXED-TARGET",
            self.config().model_copy(update={"run_id": "cache-run-1"}),
        )
        second_params = dict(self.config().method_params)
        second_params["top_k"] = 5
        second_config = self.config().model_copy(
            update={
                "run_id": "cache-run-2",
                "model_name": "different-llm",
                "method_params": second_params,
            }
        )
        second = runner.run_task(
            method,
            "D02-MOBILE-SOFT-PRECISION",
            second_config,
        )

        self.assertEqual(first.status, RunStatus.SUCCESS)
        self.assertEqual(second.status, RunStatus.SUCCESS)
        self.assertEqual(
            [request.input_type for request in embedding.requests],
            [
                EmbeddingInputType.DOCUMENT,
                EmbeddingInputType.QUERY,
                EmbeddingInputType.QUERY,
            ],
        )
        self.assertEqual(
            embedding.requests[-1].texts,
            (
                self.repository.get_request(
                    "D02-MOBILE-SOFT-PRECISION"
                ).requirement_text,
            ),
        )
        cache_files = tuple(self.cache_dir.glob("*.json"))
        self.assertEqual(len(cache_files), 1)
        reused_artifact = method.prepare(
            self.repository.method_view(), second_config
        )
        self.assertTrue(reused_artifact.metadata["index_cache_hit"])
        self.assertEqual(
            cache_files[0].stem,
            reused_artifact.metadata["index_cache_key"],
        )
        self.assertEqual(
            reused_artifact.metadata["index_cache_format"],
            "flat-rag-index-cache-v1",
        )
        payload = json.loads(cache_files[0].read_text(encoding="utf-8"))
        self.assertEqual(payload["format_version"], "flat-rag-index-cache-v1")
        self.assertEqual(
            set(payload),
            {
                "format_version",
                "embedding_identity",
                "index_hash",
                "index",
                "content_hash",
            },
        )
        identity = payload["embedding_identity"]
        self.assertEqual(identity["dataset_hash"], self.repository.content_hash)
        self.assertEqual(identity["provider_id"], "fake-embedding")
        self.assertEqual(identity["provider_version"], "semantic-fake-v1")
        self.assertEqual(identity["model"], "text-embedding-v3")
        self.assertEqual(identity["embedding_dimension"], 1024)
        self.assertNotIn("top_k", identity)
        self.assertNotIn("prompt_version", identity)
        self.assertFalse(tuple(self.cache_dir.glob("*.tmp")))

    def test_corrupt_cache_is_rebuilt_then_reused(self):
        embedding = SemanticFakeEmbeddingProvider()
        method = self.method(
            MockLLMProvider(self.valid_response()), embedding
        )
        config = self.config()

        first = method.prepare(self.repository.method_view(), config)
        cache_file = next(self.cache_dir.glob("*.json"))
        corrupted = json.loads(cache_file.read_text(encoding="utf-8"))
        corrupted["content_hash"] = "0" * 64
        cache_file.write_text(json.dumps(corrupted), encoding="utf-8")
        rebuilt = method.prepare(self.repository.method_view(), config)
        reused = method.prepare(self.repository.method_view(), config)

        document_requests = [
            request
            for request in embedding.requests
            if request.input_type is EmbeddingInputType.DOCUMENT
        ]
        self.assertEqual(len(document_requests), 2)
        self.assertFalse(first.metadata["index_cache_hit"])
        self.assertFalse(rebuilt.metadata["index_cache_hit"])
        self.assertTrue(reused.metadata["index_cache_hit"])
        self.assertEqual(
            rebuilt.metadata["index_cache_key"],
            reused.metadata["index_cache_key"],
        )
        self.assertEqual(
            json.loads(cache_file.read_text(encoding="utf-8"))["format_version"],
            "flat-rag-index-cache-v1",
        )

    def test_cache_key_uses_every_frozen_embedding_identity_field(self):
        identity = EmbeddingCacheIdentity(
            dataset_hash="dataset-hash",
            retrieval_document_schema_version="retrieval-document-v1",
            provider_id="provider",
            provider_version="provider-v1",
            model="embedding-model",
            embedding_dimension=1024,
        )
        base_key = FlatRAGIndexCacheStore.cache_key(identity)
        variants = {
            "dataset_hash": "other-dataset",
            "retrieval_document_schema_version": "retrieval-document-v2",
            "provider_id": "other-provider",
            "provider_version": "provider-v2",
            "model": "other-model",
            "embedding_dimension": 768,
        }

        for field, value in variants.items():
            with self.subTest(field=field):
                changed = identity.model_copy(update={field: value})
                self.assertNotEqual(
                    FlatRAGIndexCacheStore.cache_key(changed), base_key
                )

    def test_basic_trace_omits_raw_query_evidence_and_llm_content(self):
        trace = InMemoryTraceSink()
        result = ExperimentRunner(self.repository, trace).run_task(
            self.method(
                MockLLMProvider(self.valid_response()),
                SemanticFakeEmbeddingProvider(),
            ),
            "D01-GENERAL-FIXED-TARGET",
            self.config(TraceLevel.BASIC),
        )

        self.assertEqual(result.status, RunStatus.SUCCESS)
        events = trace.events(result.run_id)
        retrieval = next(
            event for event in events if event.event_type == "retrieval.completed"
        )
        llm_request = next(
            event for event in events if event.event_type == "llm.request"
        )
        llm_response = next(
            event for event in events if event.event_type == "llm.response"
        )
        self.assertNotIn("query", retrieval.payload)
        self.assertEqual(
            set(retrieval.payload["hits"][0]),
            {"document_id", "module_id", "subsystem", "rank", "score"},
        )
        self.assertNotIn("messages", llm_request.payload)
        self.assertNotIn("content", llm_response.payload)
        self.assertNotIn("reasoning_content", llm_response.payload)

    def test_evidence_refs_are_identical_for_all_trace_levels(self):
        references = []
        for index, trace_level in enumerate(TraceLevel):
            with self.subTest(trace_level=trace_level):
                trace = InMemoryTraceSink()
                config = self.config(trace_level).model_copy(
                    update={"run_id": f"run-b1-evidence-{index}"}
                )
                result = ExperimentRunner(self.repository, trace).run_task(
                    self.method(
                        MockLLMProvider(self.valid_response()),
                        SemanticFakeEmbeddingProvider(),
                    ),
                    "D01-GENERAL-FIXED-TARGET",
                    config,
                )
                self.assertEqual(result.status, RunStatus.SUCCESS)
                self.assertEqual(len(result.evidence_refs), 10)
                references.append(result.evidence_refs)
                if trace_level is TraceLevel.NONE:
                    self.assertEqual(trace.events(result.run_id), ())

        self.assertEqual(references[0], references[1])
        self.assertEqual(references[1], references[2])

    def test_config_rejects_mismatched_or_unfrozen_method_params(self):
        method = self.method(
            MockLLMProvider(self.valid_response()),
            SemanticFakeEmbeddingProvider(),
        )
        cases = (
            ({}, "does not match EmbeddingProvider"),
            (
                {
                    "embedding_provider": "other-provider",
                    "embedding_model": "text-embedding-v3",
                    "embedding_dimension": 1024,
                    "top_k": 10,
                },
                "does not match EmbeddingProvider",
            ),
            (
                {
                    "embedding_provider": "fake-embedding",
                    "embedding_model": "",
                    "embedding_dimension": 1024,
                    "top_k": 10,
                },
                "embedding_model",
            ),
            (
                {
                    "embedding_provider": "fake-embedding",
                    "embedding_model": "text-embedding-v3",
                    "top_k": 10,
                },
                "embedding_dimension must be an integer",
            ),
            (
                {
                    "embedding_provider": "fake-embedding",
                    "embedding_model": "text-embedding-v3",
                    "embedding_dimension": 1024,
                    "top_k": 10,
                    "rerank": True,
                },
                "unsupported",
            ),
            (
                {
                    "embedding_provider": "fake-embedding",
                    "embedding_model": "text-embedding-v3",
                    "embedding_dimension": 1024,
                    "top_k": True,
                },
                "top_k must be an integer",
            ),
            (
                {
                    "embedding_provider": "fake-embedding",
                    "embedding_model": "text-embedding-v3",
                    "embedding_dimension": True,
                    "top_k": 10,
                },
                "embedding_dimension must be an integer",
            ),
            (
                {
                    "embedding_provider": "fake-embedding",
                    "embedding_model": "text-embedding-v3",
                    "embedding_dimension": 0,
                    "top_k": 10,
                },
                "embedding_dimension must be at least 1",
            ),
        )
        for params, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(
                (TypeError, ValueError), message
            ):
                method.prepare(
                    self.repository.method_view(),
                    self.config(method_params=params),
                )

        unversioned = SemanticFakeEmbeddingProvider()
        unversioned.provider_version = ""
        with self.assertRaisesRegex(ValueError, "provider_version"):
            self.method(
                MockLLMProvider(self.valid_response()), unversioned
            )

    def test_query_embedding_failure_is_traced_before_llm_call(self):
        llm = MockLLMProvider(self.valid_response())
        trace = InMemoryTraceSink()
        result = ExperimentRunner(self.repository, trace).run_task(
            self.method(
                llm,
                SemanticFakeEmbeddingProvider(
                    query_error=RuntimeError("query embedding failed")
                ),
            ),
            "D01-GENERAL-FIXED-TARGET",
            self.config(),
        )

        self.assertEqual(result.status, RunStatus.METHOD_ERROR)
        self.assertEqual(llm.requests, [])
        event_types = [event.event_type for event in trace.events(result.run_id)]
        self.assertIn("retrieval.error", event_types)
        self.assertNotIn("llm.request", event_types)

    def test_tampered_serialized_index_is_rejected_before_query(self):
        embedding = SemanticFakeEmbeddingProvider()
        method = self.method(
            MockLLMProvider(self.valid_response()),
            embedding,
        )
        config = self.config()
        artifact = method.prepare(self.repository.method_view(), config)
        index_payload = dict(artifact.metadata["index"])
        index_payload["requested_model"] = "tampered-model"
        metadata = dict(artifact.metadata)
        metadata["index"] = index_payload
        tampered = artifact.model_copy(update={"metadata": metadata})

        with self.assertRaisesRegex(ValueError, "index hash does not match"):
            method.solve(
                self.repository.get_request("D01-GENERAL-FIXED-TARGET"),
                tampered,
                config,
                InMemoryTraceSink(),
            )

        self.assertEqual(len(embedding.requests), 1)


if __name__ == "__main__":
    unittest.main()
