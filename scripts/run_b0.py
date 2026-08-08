#!/usr/bin/env python3
"""Run one B0 Full-context CoT task through Model Studio."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from aerial_bomb_agent import (
    DashScopeOpenAIProvider,
    EvaluatorSuite,
    ExperimentRunner,
    FileDatasetRepository,
    FullContextCoTMethod,
    JSONLTraceSink,
    MethodRegistry,
    RunConfig,
    RunStatus,
    TraceLevel,
    emit_experiment_outcome,
)


ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run and independently evaluate one B0 development task."
    )
    parser.add_argument("--task-id", default="D01-GENERAL-FIXED-TARGET")
    parser.add_argument("--model", default="deepseek-r1")
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    parser.add_argument(
        "--trace-path", type=Path, default=ROOT / "runs" / "b0-trace.jsonl"
    )
    parser.add_argument("--max-output-tokens", type=int, default=8192)
    parser.add_argument("--timeout-seconds", type=float, default=300.0)
    parser.add_argument("--max-retries", type=int, default=2)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    repository = FileDatasetRepository(args.data_root)
    method = FullContextCoTMethod(DashScopeOpenAIProvider())
    registry = MethodRegistry([method])
    run_id = datetime.now(timezone.utc).strftime("b0-%Y%m%dT%H%M%S%fZ")
    config = RunConfig(
        run_id=run_id,
        method_id=method.method_id,
        dataset_version=repository.version,
        dataset_hash=repository.content_hash,
        prompt_version=method.prompt_version,
        model_provider="dashscope",
        model_name=args.model,
        temperature=0.0,
        max_output_tokens=args.max_output_tokens,
        timeout_seconds=args.timeout_seconds,
        max_retries=args.max_retries,
        trace_level=TraceLevel.FULL,
    )
    trace = JSONLTraceSink(args.trace_path)
    # 生成阶段只能访问公开方法视图；此时不会读取 Gold。
    result = ExperimentRunner(repository, trace).run_task(
        registry.get(config.method_id),
        args.task_id,
        config,
    )
    # 生成结束后再独立评价，评价结果不会反馈给 B0 重新生成。
    evaluation = EvaluatorSuite().evaluate(
        result, repository.evaluation_view()
    )
    # 将规范化结果和评价追加到同一 run 的 Trace，便于后续批量聚合。
    emit_experiment_outcome(trace, result, evaluation)
    print(
        json.dumps(
            {
                "result": result.model_dump(mode="json"),
                "evaluation": evaluation.model_dump(mode="json"),
                "trace_path": str(args.trace_path.resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result.status is RunStatus.SUCCESS else 1


if __name__ == "__main__":
    raise SystemExit(main())
