"""Experiment method implementations."""

from __future__ import annotations

import json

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


class FullContextCoTMethod:
    """B0 baseline that presents the complete module catalog to one LLM call."""

    method_id = "full_context_cot"
    prompt_version = "b0-full-context-v1"

    def __init__(self, provider: LLMProvider) -> None:
        if not isinstance(provider, LLMProvider):
            raise TypeError("provider must satisfy the LLMProvider protocol")
        self._provider = provider

    def prepare(
        self, dataset: MethodDatasetView, config: RunConfig
    ) -> PreparedArtifact:
        self._validate_config(config)
        # 这里只复制方法可见的公开模块；Gold 和评价规则不在该视图中。
        modules = [dict(module) for module in dataset.iter_modules()]
        if not modules:
            raise ValueError("full-context method requires a non-empty module catalog")
        return PreparedArtifact(
            artifact_id=(
                f"{self.method_id}:{dataset.content_hash[:12]}:{self.prompt_version}"
            ),
            method_id=self.method_id,
            dataset_version=dataset.version,
            dataset_hash=dataset.content_hash,
            metadata={"module_count": len(modules), "module_catalog": modules},
        )

    def solve(
        self,
        request: DesignRequest,
        artifact: PreparedArtifact,
        config: RunConfig,
        trace: TraceSink,
    ) -> CandidateSolution:
        self._validate_config(config)
        module_catalog = artifact.metadata.get("module_catalog")
        if not isinstance(module_catalog, list):
            raise ValueError("prepared artifact has no module catalog")
        messages = self._messages(request, module_catalog)
        llm_request = LLMRequest(
            model=config.model_name,
            messages=messages,
            temperature=config.temperature,
            max_output_tokens=config.max_output_tokens,
            timeout_seconds=config.timeout_seconds,
            max_retries=config.max_retries,
        )
        request_payload: dict[str, JsonValue] = {
            "provider": self._provider.provider_id,
            "model": config.model_name,
            "prompt_version": config.prompt_version,
            "message_count": len(messages),
            "max_retries": config.max_retries,
        }
        if config.trace_level is TraceLevel.FULL:
            # Full Trace 用于复现实验；Basic Trace 只保留模型与版本元数据。
            request_payload["messages"] = [message.model_dump() for message in messages]
        trace.emit(
            TraceEvent(
                run_id=config.run_id,
                event_type="llm.request",
                payload=request_payload,
            )
        )

        try:
            response = self._provider.complete(llm_request)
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
            # 先保存模型原文，再做严格解析，便于区分模型错误与解析错误。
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
                event_type="b0.solution_parsed",
                payload={"module_count": len(solution.modules)},
            )
        )
        return solution

    def _validate_config(self, config: RunConfig) -> None:
        if config.prompt_version != self.prompt_version:
            raise ValueError(
                f"prompt_version must be {self.prompt_version} for {self.method_id}"
            )
        if config.model_provider != self._provider.provider_id:
            raise ValueError("RunConfig.model_provider does not match LLMProvider")

    @staticmethod
    def _messages(
        request: DesignRequest,
        module_catalog: list[JsonValue],
    ) -> tuple[ChatMessage, ...]:
        # B0 的定义是一次性提供完整目录，不执行检索或候选裁剪。
        schema = CandidateSolution.model_json_schema()
        system = (
            "You generate conceptual module-selection solutions for a research "
            "benchmark. Analyze the requirement using only the supplied catalog. "
            "Select exactly one catalog module for every required subsystem slot. "
            "Return only one JSON object matching the supplied schema; do not use "
            "Markdown or invent module IDs."
        )
        user_payload = {
            "task": request.model_dump(mode="json"),
            "candidate_solution_schema": schema,
            "complete_module_catalog": module_catalog,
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
