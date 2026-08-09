import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aerial_bomb_agent import (
    DashScopeEmbeddingProvider,
    EmbeddingInputType,
    EmbeddingProviderError,
    EmbeddingRequest,
    ProviderConfigurationError,
)


class FakeEmbeddingClient:
    def __init__(self, indexes=None, response_dimensions=None):
        self.calls = []
        self.indexes = indexes
        self.response_dimensions = response_dimensions
        self.embeddings = SimpleNamespace(create=self._create)

    def _create(self, **arguments):
        self.calls.append(arguments)
        indexes = self.indexes
        if indexes is None:
            indexes = tuple(reversed(range(len(arguments["input"]))))
        dimensions = self.response_dimensions or arguments["dimensions"]
        return SimpleNamespace(
            model="text-embedding-v3",
            data=[
                SimpleNamespace(
                    index=index,
                    embedding=[float(index + 1)] + [1.0] * (dimensions - 1),
                )
                for index in indexes
            ],
            usage=SimpleNamespace(prompt_tokens=len(arguments["input"])),
        )


class DashScopeEmbeddingProviderTest(unittest.TestCase):
    def request(self):
        return EmbeddingRequest(
            model="text-embedding-v3",
            dimensions=2,
            input_type=EmbeddingInputType.DOCUMENT,
            texts=("first", "second"),
        )

    def test_adapter_maps_batch_response_in_input_order(self):
        client = FakeEmbeddingClient()

        response = DashScopeEmbeddingProvider(client=client).embed(self.request())

        self.assertEqual(response.vectors, ((1.0, 1.0), (2.0, 1.0)))
        self.assertEqual(response.model, "text-embedding-v3")
        self.assertEqual(response.input_tokens, 2)
        self.assertEqual(
            client.calls,
            [
                {
                    "model": "text-embedding-v3",
                    "input": ["first", "second"],
                    "dimensions": 2,
                    "encoding_format": "float",
                }
            ],
        )

    def test_adapter_batches_paper_scale_corpus_and_merges_usage(self):
        client = FakeEmbeddingClient()
        request = self.request().model_copy(
            update={"texts": tuple(f"document-{index}" for index in range(33))}
        )

        response = DashScopeEmbeddingProvider(client=client).embed(request)

        self.assertEqual(len(response.vectors), 33)
        self.assertEqual(response.input_tokens, 33)
        self.assertEqual(
            [len(call["input"]) for call in client.calls], [10, 10, 10, 3]
        )
        self.assertEqual(
            client.calls[0],
            {
                "model": "text-embedding-v3",
                "input": [f"document-{index}" for index in range(10)],
                "dimensions": 2,
                "encoding_format": "float",
            },
        )

    def test_adapter_rejects_missing_or_duplicate_indexes(self):
        for indexes in ((0,), (0, 0)):
            with self.subTest(indexes=indexes):
                provider = DashScopeEmbeddingProvider(
                    client=FakeEmbeddingClient(indexes)
                )
                with self.assertRaisesRegex(
                    EmbeddingProviderError, "invalid input indexes"
                ):
                    provider.embed(self.request())

    def test_adapter_rejects_response_dimension_mismatch(self):
        provider = DashScopeEmbeddingProvider(
            client=FakeEmbeddingClient(response_dimensions=3)
        )

        with self.assertRaisesRegex(
            EmbeddingProviderError, "requested dimensions"
        ):
            provider.embed(self.request())

    def test_adapter_requires_key_without_injected_client(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ProviderConfigurationError):
                DashScopeEmbeddingProvider()


if __name__ == "__main__":
    unittest.main()
