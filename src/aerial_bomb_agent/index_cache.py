"""Persistent generated cache for B1 flat vector indexes."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import Field

from .contracts import ContractModel, NonEmptyStr
from .retrieval import FlatVectorIndex


CACHE_FORMAT_VERSION = "flat-rag-index-cache-v1"


class EmbeddingCacheIdentity(ContractModel):
    dataset_hash: NonEmptyStr
    retrieval_document_schema_version: NonEmptyStr
    provider_id: NonEmptyStr
    provider_version: NonEmptyStr
    model: NonEmptyStr
    embedding_dimension: int = Field(ge=1, strict=True)


class FlatRAGIndexCache(ContractModel):
    format_version: Literal["flat-rag-index-cache-v1"] = CACHE_FORMAT_VERSION
    embedding_identity: EmbeddingCacheIdentity
    index_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    index: FlatVectorIndex
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class FlatRAGIndexCacheStore:
    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)

    @staticmethod
    def cache_key(identity: EmbeddingCacheIdentity) -> str:
        return canonical_hash(identity.model_dump(mode="json"))

    def path_for(self, identity: EmbeddingCacheIdentity) -> Path:
        return self._root / f"{self.cache_key(identity)}.json"

    def load(
        self, identity: EmbeddingCacheIdentity
    ) -> FlatRAGIndexCache | None:
        path = self.path_for(identity)
        try:
            entry = FlatRAGIndexCache.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return None
        if entry.embedding_identity != identity:
            return None
        if entry.index_hash != canonical_hash(
            entry.index.model_dump(mode="json")
        ):
            return None
        content = entry.model_dump(mode="json", exclude={"content_hash"})
        if entry.content_hash != canonical_hash(content):
            return None
        if (
            entry.index.provider_id != identity.provider_id
            or entry.index.requested_model != identity.model
            or entry.index.embedding_dimension != identity.embedding_dimension
        ):
            return None
        return entry

    def write(
        self,
        identity: EmbeddingCacheIdentity,
        index: FlatVectorIndex,
    ) -> FlatRAGIndexCache:
        if (
            index.provider_id != identity.provider_id
            or index.requested_model != identity.model
            or index.embedding_dimension != identity.embedding_dimension
        ):
            raise ValueError("index does not match embedding cache identity")
        index_payload = index.model_dump(mode="json")
        base = {
            "format_version": CACHE_FORMAT_VERSION,
            "embedding_identity": identity.model_dump(mode="json"),
            "index_hash": canonical_hash(index_payload),
            "index": index_payload,
        }
        entry = FlatRAGIndexCache(
            **base,
            content_hash=canonical_hash(base),
        )
        path = self.path_for(identity)
        self._root.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{self.cache_key(identity)}.",
            suffix=".tmp",
            dir=self._root,
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(
                    entry.model_dump(mode="json"),
                    handle,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, path)
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
        return entry


def canonical_hash(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
