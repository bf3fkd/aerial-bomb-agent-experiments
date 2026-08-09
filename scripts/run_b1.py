#!/usr/bin/env python3
"""Run one B1 Flat RAG task through Model Studio."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from aerial_bomb_agent import (
    DashScopeEmbeddingProvider,
    DashScopeOpenAIProvider,
    EmbeddingProvider,
    EvaluatorSuite,
    ExperimentRunner,
    FileDatasetRepository,
    FlatRAGMethod,
    JSONLTraceSink,
    LLMProvider,
    MethodRegistry,
    RunConfig,
    RunStatus,
    TraceLevel,
    emit_experiment_outcome,
)


ROOT = Path(__file__).resolve().parents[1]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run and independently evaluate one B1 Flat RAG task."
    )
    parser.add_argument("--task-id", default="D01-GENERAL-FIXED-TARGET")
    parser.add_argument("--model", default="deepseek-v3")
    parser.add_argument("--embedding-model", default="text-embedding-v3")
    parser.add_argument("--embedding-dimension", type=int, default=1024)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    parser.add_argument(
        "--trace-path", type=Path, default=ROOT / "runs" / "b1-trace.jsonl"
    )
    parser.add_argument(
        "--index-cache-dir",
        type=Path,
        default=ROOT / "runs" / "indexes" / "flat-rag",
    )
    parser.add_argument("--max-output-tokens", type=int, default=8192)
    parser.add_argument("--timeout-seconds", type=float, default=300.0)
    parser.add_argument("--max-retries", type=int, default=2)
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    llm_provider: LLMProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> int:
    args = parse_args(argv)
    repository = FileDatasetRepository(args.data_root)
    llm = (
        llm_provider
        if llm_provider is not None
        else DashScopeOpenAIProvider()
    )
    embedding = (
        embedding_provider
        if embedding_provider is not None
        else DashScopeEmbeddingProvider()
    )
    method = FlatRAGMethod(
        llm,
        embedding,
        index_cache_dir=args.index_cache_dir,
    )
    registry = MethodRegistry([method])
    run_id = datetime.now(timezone.utc).strftime("b1-%Y%m%dT%H%M%S%fZ")
    config = RunConfig(
        run_id=run_id,
        method_id=method.method_id,
        dataset_version=repository.version,
        dataset_hash=repository.content_hash,
        prompt_version=method.prompt_version,
        model_provider=llm.provider_id,
        model_name=args.model,
        temperature=0.0,
        max_output_tokens=args.max_output_tokens,
        timeout_seconds=args.timeout_seconds,
        max_retries=args.max_retries,
        trace_level=TraceLevel.FULL,
        method_params={
            "embedding_provider": embedding.provider_id,
            "embedding_model": args.embedding_model,
            "embedding_dimension": args.embedding_dimension,
            "top_k": args.top_k,
        },
    )
    trace = JSONLTraceSink(args.trace_path)
    result = ExperimentRunner(repository, trace).run_task(
        registry.get(config.method_id),
        args.task_id,
        config,
    )
    evaluation = EvaluatorSuite().evaluate(
        result, repository.evaluation_view()
    )
    emit_experiment_outcome(trace, result, evaluation)
    print(
        json.dumps(
            {
                "result": result.model_dump(mode="json"),
                "evaluation": evaluation.model_dump(mode="json"),
                "trace_path": str(args.trace_path.resolve()),
                "index_cache_dir": str(args.index_cache_dir.resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result.status is RunStatus.SUCCESS else 1


if __name__ == "__main__":
    raise SystemExit(main())
