"""Model provider boundaries and Aliyun Model Studio adapters."""

from __future__ import annotations

import os
from typing import Any, Literal, Protocol, runtime_checkable

from openai import APIError, APITimeoutError, OpenAI
from pydantic import Field

from .contracts import ContractModel, NonEmptyStr
from .retrieval import EmbeddingRequest, EmbeddingResponse


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider cannot complete a request."""


class EmbeddingProviderError(RuntimeError):
    """Raised when an embedding provider returns no usable response."""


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
        self._client = _dashscope_client(
            api_key=api_key,
            base_url=base_url,
            default_base_url=self.default_base_url,
            client=client,
        )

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


class DashScopeEmbeddingProvider:
    """Calls Model Studio's OpenAI-compatible embedding endpoint."""

    provider_id = "dashscope"
    provider_version = "dashscope-openai-embedding-v1"
    default_base_url = DashScopeOpenAIProvider.default_base_url
    _batch_size = 10

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        self._client = _dashscope_client(
            api_key=api_key,
            base_url=base_url,
            default_base_url=self.default_base_url,
            client=client,
        )

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        vectors: list[tuple[float, ...]] = []
        resolved_model: str | None = None
        input_tokens = 0
        for start in range(0, len(request.texts), self._batch_size):
            batch = request.texts[start : start + self._batch_size]
            completion = self._create(
                request.model, request.dimensions, batch
            )
            data = sorted(completion.data, key=lambda item: item.index)
            if [item.index for item in data] != list(range(len(batch))):
                raise EmbeddingProviderError(
                    "Embedding provider returned invalid input indexes"
                )
            if resolved_model is not None and completion.model != resolved_model:
                raise EmbeddingProviderError(
                    "Embedding provider returned inconsistent models"
                )
            resolved_model = completion.model
            vectors.extend(tuple(item.embedding) for item in data)
            if completion.usage:
                input_tokens += completion.usage.prompt_tokens

        response = EmbeddingResponse(
            vectors=tuple(vectors),
            model=resolved_model,
            input_tokens=input_tokens,
        )
        if any(len(vector) != request.dimensions for vector in response.vectors):
            raise EmbeddingProviderError(
                "Embedding provider response does not match requested dimensions"
            )
        return response

    def _create(
        self, model: str, dimensions: int, texts: tuple[str, ...]
    ) -> Any:
        try:
            return self._client.embeddings.create(
                model=model,
                input=list(texts),
                dimensions=dimensions,
                encoding_format="float",
            )
        except APITimeoutError as error:
            raise TimeoutError("Embedding request exceeded its timeout") from error
        except APIError as error:
            raise EmbeddingProviderError(
                f"Embedding provider request failed: {error}"
            ) from error


def _dashscope_client(
    *,
    api_key: str | None,
    base_url: str | None,
    default_base_url: str,
    client: Any | None,
) -> Any:
    if client is not None:
        return client
    resolved_key = api_key or os.getenv("DASHSCOPE_API_KEY")
    if not resolved_key:
        raise ProviderConfigurationError(
            "DASHSCOPE_API_KEY is not set in this process"
        )
    resolved_url = (
        base_url or os.getenv("DASHSCOPE_BASE_URL") or default_base_url
    )
    return OpenAI(api_key=resolved_key, base_url=resolved_url)
