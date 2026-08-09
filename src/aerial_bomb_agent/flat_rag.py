"""B1 flat retrieval-augmented generation baseline."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import JsonValue, ValidationError

from .contracts import (
    CandidateSolution,
    DesignRequest,
    MethodDatasetView,
    MethodOutputError,
    PreparedArtifact,
    RunConfig,
    TraceEvent,
    TraceLevel,
    TraceSink,
)
from .providers import ChatMessage, LLMProvider, LLMRequest
from .index_cache import (
    CACHE_FORMAT_VERSION,
    EmbeddingCacheIdentity,
    FlatRAGIndexCacheStore,
)
from .retrieval import (
    DEFAULT_TOP_K,
    EmbeddingProvider,
    ExactCosineRetriever,
    FlatVectorIndex,
    RetrievalHit,
)


class FlatRAGMethod:
    """B1 baseline using one global exact Top-K and one LLM call."""

    method_id = "flat_rag"
    prompt_version = "b1-flat-rag-v1"
    retrieval_document_schema_version = "retrieval-document-v1"
    default_index_cache_dir = Path("runs/indexes/flat-rag")
    _method_param_names = frozenset(
        {
            "embedding_provider",
            "embedding_model",
            "embedding_dimension",
            "top_k",
        }
    )

    def __init__(
        self,
        llm_provider: LLMProvider,
        embedding_provider: EmbeddingProvider,
        *,
        index_cache_dir: str | Path = default_index_cache_dir,
    ) -> None:
        if not isinstance(llm_provider, LLMProvider):
            raise TypeError("llm_provider must satisfy the LLMProvider protocol")
        if not isinstance(embedding_provider, EmbeddingProvider):
            raise TypeError(
                "embedding_provider must satisfy the EmbeddingProvider protocol"
            )
        provider_version = getattr(embedding_provider, "provider_version", None)
        if not isinstance(provider_version, str) or not provider_version.strip():
            raise ValueError("EmbeddingProvider.provider_version must not be empty")
        self._llm_provider = llm_provider
        self._embedding_provider = embedding_provider
        self._embedding_provider_version = provider_version.strip()
        self._index_cache = FlatRAGIndexCacheStore(index_cache_dir)

    def prepare(
        self, dataset: MethodDatasetView, config: RunConfig
    ) -> PreparedArtifact:
        embedding_model, embedding_dimension, top_k = self._validate_config(config)
        retriever = ExactCosineRetriever(
            self._embedding_provider, embedding_model, embedding_dimension
        )
        cache_identity = EmbeddingCacheIdentity(
            dataset_hash=dataset.content_hash,
            retrieval_document_schema_version=(
                self.retrieval_document_schema_version
            ),
            provider_id=self._embedding_provider.provider_id,
            provider_version=self._embedding_provider_version,
            model=embedding_model,
            embedding_dimension=embedding_dimension,
        )
        cached = self._index_cache.load(cache_identity)
        cache_hit = cached is not None
        if cached is None:
            index = retriever.build(dataset.iter_retrieval_documents())
            cached = self._index_cache.write(cache_identity, index)
        index = cached.index
        index_hash = cached.index_hash
        index_payload = index.model_dump(mode="json")
        identity = {
            "dataset_hash": dataset.content_hash,
            "index_hash": index_hash,
            "embedding_dimension": embedding_dimension,
            "top_k": top_k,
            "prompt_version": self.prompt_version,
        }
        digest = self._json_hash(identity)[:12]
        return PreparedArtifact(
            artifact_id=f"{self.method_id}:{dataset.content_hash[:12]}:{digest}",
            method_id=self.method_id,
            dataset_version=dataset.version,
            dataset_hash=dataset.content_hash,
            metadata={
                "index": index_payload,
                "index_hash": index_hash,
                "document_count": len(index.documents),
                "embedding_dimension": index.dimension,
                "top_k": top_k,
                "index_cache_format": CACHE_FORMAT_VERSION,
                "index_cache_key": self._index_cache.cache_key(cache_identity),
                "index_cache_hit": cache_hit,
            },
        )

    def solve(
        self,
        request: DesignRequest,
        artifact: PreparedArtifact,
        config: RunConfig,
        trace: TraceSink,
    ) -> CandidateSolution:
        embedding_model, embedding_dimension, top_k = self._validate_config(config)
        index_payload = artifact.metadata.get("index")
        index_hash = artifact.metadata.get("index_hash")
        if not isinstance(index_payload, dict) or not isinstance(index_hash, str):
            raise ValueError("prepared artifact has no valid flat vector index")
        if self._json_hash(index_payload) != index_hash:
            raise ValueError("prepared flat vector index hash does not match")
        if artifact.metadata.get("top_k") != top_k:
            raise ValueError("prepared artifact top_k does not match RunConfig")
        if artifact.metadata.get("embedding_dimension") != embedding_dimension:
            raise ValueError(
                "prepared artifact embedding_dimension does not match RunConfig"
            )
        index = FlatVectorIndex.model_validate(index_payload)
        retriever = ExactCosineRetriever(
            self._embedding_provider, embedding_model, embedding_dimension
        )
        try:
            hits = retriever.search(index, request.requirement_text, top_k)
        except Exception as error:
            trace.emit(
                TraceEvent(
                    run_id=config.run_id,
                    event_type="retrieval.error",
                    payload={
                        "error_type": type(error).__name__,
                        "message": str(error),
                    },
                )
            )
            raise
        trace.emit(
            TraceEvent(
                run_id=config.run_id,
                event_type="retrieval.completed",
                payload=self._retrieval_payload(
                    request,
                    artifact.artifact_id,
                    index_hash,
                    index,
                    hits,
                    top_k,
                    config.trace_level,
                ),
            )
        )

        messages = self._messages(request, hits)
        llm_request = LLMRequest(
            model=config.model_name,
            messages=messages,
            temperature=config.temperature,
            max_output_tokens=config.max_output_tokens,
            timeout_seconds=config.timeout_seconds,
            max_retries=config.max_retries,
        )
        request_payload: dict[str, JsonValue] = {
            "provider": self._llm_provider.provider_id,
            "model": config.model_name,
            "prompt_version": config.prompt_version,
            "message_count": len(messages),
            "max_retries": config.max_retries,
        }
        if config.trace_level is TraceLevel.FULL:
            request_payload["messages"] = [message.model_dump() for message in messages]
        trace.emit(
            TraceEvent(
                run_id=config.run_id,
                event_type="llm.request",
                payload=request_payload,
            )
        )

        try:
            response = self._llm_provider.complete(llm_request)
        except Exception as error:
            trace.emit(
                TraceEvent(
                    run_id=config.run_id,
                    event_type="llm.error",
                    payload={
                        "error_type": type(error).__name__,
                        "message": str(error),
                    },
                )
            )
            raise

        response_payload: dict[str, JsonValue] = {
            "model": response.model,
            "response_id": response.response_id,
            "input_tokens": response.input_tokens,
            "output_tokens": response.output_tokens,
        }
        if config.trace_level is TraceLevel.FULL:
            response_payload["content"] = response.content
            response_payload["reasoning_content"] = response.reasoning_content
        trace.emit(
            TraceEvent(
                run_id=config.run_id,
                event_type="llm.response",
                payload=response_payload,
            )
        )

        try:
            solution = self._parse_solution(response.content)
        except MethodOutputError as error:
            trace.emit(
                TraceEvent(
                    run_id=config.run_id,
                    event_type="llm.parse_failed",
                    payload={"message": str(error)},
                )
            )
            raise
        trace.emit(
            TraceEvent(
                run_id=config.run_id,
                event_type="b1.solution_parsed",
                payload={"module_count": len(solution.modules)},
            )
        )
        return solution

    def _validate_config(self, config: RunConfig) -> tuple[str, int, int]:
        if config.prompt_version != self.prompt_version:
            raise ValueError(
                f"prompt_version must be {self.prompt_version} for {self.method_id}"
            )
        if config.model_provider != self._llm_provider.provider_id:
            raise ValueError("RunConfig.model_provider does not match LLMProvider")
        unknown = set(config.method_params) - self._method_param_names
        if unknown:
            raise ValueError(f"unsupported flat_rag method params: {sorted(unknown)}")
        provider_id = config.method_params.get("embedding_provider")
        if provider_id != self._embedding_provider.provider_id:
            raise ValueError(
                "method_params.embedding_provider does not match EmbeddingProvider"
            )
        embedding_model = config.method_params.get("embedding_model")
        if not isinstance(embedding_model, str) or not embedding_model.strip():
            raise ValueError("method_params.embedding_model must not be empty")
        embedding_dimension = config.method_params.get("embedding_dimension")
        if isinstance(embedding_dimension, bool) or not isinstance(
            embedding_dimension, int
        ):
            raise TypeError(
                "method_params.embedding_dimension must be an integer"
            )
        if embedding_dimension < 1:
            raise ValueError(
                "method_params.embedding_dimension must be at least 1"
            )
        top_k = config.method_params.get("top_k", DEFAULT_TOP_K)
        if isinstance(top_k, bool) or not isinstance(top_k, int):
            raise TypeError("method_params.top_k must be an integer")
        if top_k < 1:
            raise ValueError("method_params.top_k must be at least 1")
        return embedding_model.strip(), embedding_dimension, top_k

    @staticmethod
    def _retrieval_payload(
        request: DesignRequest,
        artifact_id: str,
        index_hash: str,
        index: FlatVectorIndex,
        hits: tuple[RetrievalHit, ...],
        top_k: int,
        trace_level: TraceLevel,
    ) -> dict[str, JsonValue]:
        serialized_hits: list[dict[str, JsonValue]] = []
        for hit in hits:
            serialized: dict[str, JsonValue] = {
                "document_id": hit.document_id,
                "module_id": hit.module_id,
                "subsystem": hit.subsystem,
                "rank": hit.rank,
                "score": hit.score,
            }
            if trace_level is TraceLevel.FULL:
                serialized["text"] = hit.text
                serialized["metadata"] = hit.metadata
            serialized_hits.append(serialized)
        payload: dict[str, JsonValue] = {
            "artifact_id": artifact_id,
            "index_hash": index_hash,
            "embedding_provider": index.provider_id,
            "embedding_model": index.requested_model,
            "resolved_model": index.resolved_model,
            "embedding_dimension": index.dimension,
            "document_count": len(index.documents),
            "similarity": "cosine",
            "top_k": top_k,
            "hits": serialized_hits,
        }
        if trace_level is TraceLevel.FULL:
            payload["query"] = request.requirement_text
        return payload

    @staticmethod
    def _json_hash(payload: JsonValue) -> str:
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _messages(
        request: DesignRequest,
        hits: tuple[RetrievalHit, ...],
    ) -> tuple[ChatMessage, ...]:
        evidence = [
            {
                "rank": hit.rank,
                "document_id": hit.document_id,
                "module_id": hit.module_id,
                "subsystem": hit.subsystem,
                "text": hit.text,
            }
            for hit in hits
        ]
        system = (
            "You generate conceptual module-selection solutions for a research "
            "benchmark. Use only the supplied retrieved evidence. Select exactly "
            "one evidence-backed module for every required subsystem slot. Return "
            "only one JSON object matching the supplied schema; do not use Markdown "
            "or invent module IDs."
        )
        user_payload = {
            "task": request.model_dump(mode="json"),
            "candidate_solution_schema": CandidateSolution.model_json_schema(),
            "retrieved_evidence": evidence,
        }
        return (
            ChatMessage(role="system", content=system),
            ChatMessage(
                role="user",
                content=json.dumps(
                    user_payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            ),
        )

    @staticmethod
    def _parse_solution(content: str) -> CandidateSolution:
        candidate = content.strip()
        if candidate.startswith("```") and candidate.endswith("```"):
            lines = candidate.splitlines()
            if len(lines) >= 3:
                candidate = "\n".join(lines[1:-1]).strip()
        try:
            payload = json.loads(candidate)
            return CandidateSolution.model_validate(payload)
        except (json.JSONDecodeError, ValidationError) as error:
            raise MethodOutputError(
                f"model output is not a valid CandidateSolution: {error}"
            ) from error
