"""LLM provider boundary and Aliyun Model Studio adapter."""

from __future__ import annotations

import os
from typing import Any, Literal, Protocol, runtime_checkable

from openai import APIError, APITimeoutError, OpenAI
from pydantic import Field

from .contracts import ContractModel, NonEmptyStr


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider cannot complete a request."""


class ProviderConfigurationError(LLMProviderError):
    """Raised when credentials or endpoint configuration is missing."""


class ChatMessage(ContractModel):
    role: Literal["system", "user", "assistant"]
    content: NonEmptyStr


class LLMRequest(ContractModel):
    model: NonEmptyStr
    messages: tuple[ChatMessage, ...] = Field(min_length=1)
    temperature: float = Field(ge=0.0, le=2.0)
    max_output_tokens: int = Field(ge=1)
    timeout_seconds: float = Field(gt=0.0)
    max_retries: int = Field(ge=0)


class LLMResponse(ContractModel):
    content: NonEmptyStr
    reasoning_content: str | None = None
    model: str | None = None
    response_id: str | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)


@runtime_checkable
class LLMProvider(Protocol):
    provider_id: str

    def complete(self, request: LLMRequest) -> LLMResponse: ...


class DashScopeOpenAIProvider:
    """Calls Model Studio through its OpenAI-compatible endpoint."""

    provider_id = "dashscope"
    default_base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        if client is not None:
            # 注入客户端供离线测试使用，避免测试依赖真实网络和密钥。
            self._client = client
            return
        # 密钥仅在客户端初始化时读取，不写入 RunConfig、Prompt 或 Trace。
        resolved_key = api_key or os.getenv("DASHSCOPE_API_KEY")
        if not resolved_key:
            raise ProviderConfigurationError(
                "DASHSCOPE_API_KEY is not set in this process"
            )
        resolved_url = (
            base_url
            or os.getenv("DASHSCOPE_BASE_URL")
            or self.default_base_url
        )
        self._client = OpenAI(api_key=resolved_key, base_url=resolved_url)

    def complete(self, request: LLMRequest) -> LLMResponse:
        # 每次运行独立应用超时和重试参数，避免不同实验共享隐式配置。
        client = self._client.with_options(
            timeout=request.timeout_seconds,
            max_retries=request.max_retries,
        )
        try:
            completion = client.chat.completions.create(
                model=request.model,
                messages=[message.model_dump() for message in request.messages],
                temperature=request.temperature,
                max_tokens=request.max_output_tokens,
                stream=False,
            )
        except APITimeoutError as error:
            raise TimeoutError("LLM request exceeded its timeout") from error
        except APIError as error:
            raise LLMProviderError(f"LLM provider request failed: {error}") from error

        if not completion.choices:
            raise LLMProviderError("LLM provider returned no choices")
        message = completion.choices[0].message
        if not message.content:
            raise LLMProviderError("LLM provider returned empty final content")
        usage = completion.usage
        return LLMResponse(
            content=message.content,
            # reasoning_content 是百炼推理模型在兼容接口上的扩展字段。
            reasoning_content=getattr(message, "reasoning_content", None),
            model=completion.model,
            response_id=completion.id,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )
