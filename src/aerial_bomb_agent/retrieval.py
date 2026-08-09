"""Strict contracts for embedding-backed retrieval."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from math import isfinite, sqrt
from typing import Protocol, runtime_checkable

from pydantic import Field, JsonValue, model_validator

from .contracts import ContractModel, NonEmptyStr


DEFAULT_TOP_K = 10


class EmbeddingInputType(StrEnum):
    DOCUMENT = "document"
    QUERY = "query"


class EmbeddingRequest(ContractModel):
    model: NonEmptyStr
    dimensions: int = Field(ge=1, strict=True)
    input_type: EmbeddingInputType
    texts: tuple[NonEmptyStr, ...] = Field(min_length=1)


class EmbeddingResponse(ContractModel):
    vectors: tuple[tuple[float, ...], ...] = Field(min_length=1)
    model: str | None = None
    input_tokens: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def vectors_are_usable_for_cosine_similarity(self) -> EmbeddingResponse:
        dimensions = {len(vector) for vector in self.vectors}
        if 0 in dimensions:
            raise ValueError("embedding vectors must not be empty")
        if len(dimensions) != 1:
            raise ValueError("embedding vectors must have equal dimensions")
        for vector in self.vectors:
            if not all(isfinite(value) for value in vector):
                raise ValueError("embedding vectors must contain finite values")
            if not any(value != 0.0 for value in vector):
                raise ValueError("embedding vectors must not be zero vectors")
        return self


@runtime_checkable
class EmbeddingProvider(Protocol):
    provider_id: str
    provider_version: str

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse: ...


class RetrievalHit(ContractModel):
    document_id: NonEmptyStr
    module_id: NonEmptyStr
    subsystem: NonEmptyStr
    rank: int = Field(ge=1)
    score: float = Field(ge=-1.0, le=1.0, allow_inf_nan=False)
    text: NonEmptyStr
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class _RetrievalDocument(ContractModel):
    document_id: NonEmptyStr
    module_id: NonEmptyStr
    text: NonEmptyStr
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    def subsystem(self) -> str:
        value = self.metadata.get("subsystem")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("retrieval document requires metadata.subsystem")
        return value.strip()


class _IndexedDocument(_RetrievalDocument):
    subsystem_name: NonEmptyStr
    vector: tuple[float, ...] = Field(min_length=1)


class FlatVectorIndex(ContractModel):
    provider_id: NonEmptyStr
    requested_model: NonEmptyStr
    embedding_dimension: int = Field(ge=1, strict=True)
    resolved_model: str | None = None
    documents: tuple[_IndexedDocument, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def documents_are_unique_and_vectors_are_compatible(self) -> FlatVectorIndex:
        document_ids = [document.document_id for document in self.documents]
        module_ids = [document.module_id for document in self.documents]
        if len(document_ids) != len(set(document_ids)):
            raise ValueError("flat vector index contains duplicate document IDs")
        if len(module_ids) != len(set(module_ids)):
            raise ValueError("flat vector index contains duplicate module IDs")
        response = EmbeddingResponse(
            vectors=tuple(doc.vector for doc in self.documents)
        )
        if len(response.vectors[0]) != self.embedding_dimension:
            raise ValueError("index vectors do not match embedding_dimension")
        return self

    @property
    def dimension(self) -> int:
        return len(self.documents[0].vector)


class ExactCosineRetriever:
    """Builds and searches one deterministic, unfiltered flat vector index."""

    def __init__(
        self,
        provider: EmbeddingProvider,
        model: str,
        embedding_dimension: int,
    ) -> None:
        if not isinstance(provider, EmbeddingProvider):
            raise TypeError("provider must satisfy the EmbeddingProvider protocol")
        if not isinstance(provider.provider_id, str) or not provider.provider_id.strip():
            raise ValueError("EmbeddingProvider.provider_id must not be empty")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("embedding model must not be empty")
        if isinstance(embedding_dimension, bool) or not isinstance(
            embedding_dimension, int
        ):
            raise TypeError("embedding_dimension must be an integer")
        if embedding_dimension < 1:
            raise ValueError("embedding_dimension must be at least 1")
        self._provider = provider
        self._model = model.strip()
        self._embedding_dimension = embedding_dimension

    def build(
        self, documents: Iterable[Mapping[str, JsonValue]]
    ) -> FlatVectorIndex:
        parsed = tuple(
            _RetrievalDocument.model_validate(dict(document))
            for document in documents
        )
        if not parsed:
            raise ValueError("flat vector index requires at least one document")
        response = self._embed(
            EmbeddingInputType.DOCUMENT,
            tuple(document.text for document in parsed),
        )
        if len(response.vectors) != len(parsed):
            raise ValueError("document embedding count does not match document count")
        indexed = tuple(
            _IndexedDocument(
                **document.model_dump(),
                subsystem_name=document.subsystem(),
                vector=vector,
            )
            for document, vector in zip(parsed, response.vectors, strict=True)
        )
        return FlatVectorIndex(
            provider_id=self._provider.provider_id,
            requested_model=self._model,
            embedding_dimension=self._embedding_dimension,
            resolved_model=response.model,
            documents=indexed,
        )

    def search(
        self,
        index: FlatVectorIndex,
        query: str,
        top_k: int = DEFAULT_TOP_K,
    ) -> tuple[RetrievalHit, ...]:
        if index.provider_id != self._provider.provider_id:
            raise ValueError("index provider does not match EmbeddingProvider")
        if index.requested_model != self._model:
            raise ValueError("index model does not match embedding model")
        if index.embedding_dimension != self._embedding_dimension:
            raise ValueError("index dimension does not match embedding_dimension")
        if isinstance(top_k, bool) or not isinstance(top_k, int):
            raise TypeError("top_k must be an integer")
        if top_k < 1 or top_k > len(index.documents):
            raise ValueError("top_k must be between 1 and the document count")

        response = self._embed(EmbeddingInputType.QUERY, (query,))
        if len(response.vectors) != 1:
            raise ValueError("query embedding response must contain one vector")
        if response.model and index.resolved_model:
            if response.model != index.resolved_model:
                raise ValueError("query and document embeddings use different models")
        query_vector = response.vectors[0]
        if len(query_vector) != index.dimension:
            raise ValueError("query and document embedding dimensions do not match")

        scored = [
            (self._cosine(query_vector, document.vector), document)
            for document in index.documents
        ]
        scored.sort(key=lambda item: (-item[0], item[1].document_id))
        return tuple(
            RetrievalHit(
                document_id=document.document_id,
                module_id=document.module_id,
                subsystem=document.subsystem_name,
                rank=rank,
                score=score,
                text=document.text,
                metadata=document.metadata,
            )
            for rank, (score, document) in enumerate(scored[:top_k], start=1)
        )

    def _embed(
        self, input_type: EmbeddingInputType, texts: tuple[str, ...]
    ) -> EmbeddingResponse:
        request = EmbeddingRequest(
            model=self._model,
            dimensions=self._embedding_dimension,
            input_type=input_type,
            texts=texts,
        )
        response = EmbeddingResponse.model_validate(self._provider.embed(request))
        if any(
            len(vector) != self._embedding_dimension
            for vector in response.vectors
        ):
            raise ValueError(
                "embedding vectors do not match requested dimension"
            )
        return response

    @staticmethod
    def _cosine(left: tuple[float, ...], right: tuple[float, ...]) -> float:
        dot_product = sum(a * b for a, b in zip(left, right, strict=True))
        left_norm = sqrt(sum(value * value for value in left))
        right_norm = sqrt(sum(value * value for value in right))
        score = dot_product / (left_norm * right_norm)
        return max(-1.0, min(1.0, score))
