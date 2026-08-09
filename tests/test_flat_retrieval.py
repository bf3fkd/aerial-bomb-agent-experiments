import unittest

from aerial_bomb_agent import EmbeddingInputType, EmbeddingResponse
from aerial_bomb_agent.retrieval import (
    DEFAULT_TOP_K,
    ExactCosineRetriever,
    FlatVectorIndex,
)


def document(number, subsystem="guidance"):
    return {
        "document_id": f"doc-{number}",
        "module_id": f"module-{number}",
        "text": f"retrieval document {number}",
        "metadata": {"subsystem": subsystem, "source_version": "v1"},
    }


class RecordingEmbeddingProvider:
    provider_id = "fake-embedding"
    provider_version = "recording-fake-v1"

    def __init__(self, *responses, provider_id=None):
        if provider_id is not None:
            self.provider_id = provider_id
        self.responses = list(responses)
        self.requests = []

    def embed(self, request):
        self.requests.append(request)
        return self.responses.pop(0)


class ExactCosineRetrieverTest(unittest.TestCase):
    def test_search_is_global_exact_and_deterministically_ranked(self):
        documents = (
            document("z", "bomb_body"),
            document("b", "guidance"),
            document("a", "warhead"),
            document("n", "fuzing"),
        )
        provider = RecordingEmbeddingProvider(
            EmbeddingResponse(
                vectors=((1.0, 0.0), (0.0, 1.0), (0.0, 1.0), (-1.0, 0.0)),
                model="resolved-model",
            ),
            EmbeddingResponse(vectors=((1.0, 0.0),), model="resolved-model"),
        )
        retriever = ExactCosineRetriever(provider, "requested-model", 2)

        built = retriever.build(documents)
        index = FlatVectorIndex.model_validate(built.model_dump(mode="json"))
        hits = retriever.search(index, "original requirement", top_k=4)

        self.assertEqual(
            [hit.document_id for hit in hits],
            ["doc-z", "doc-a", "doc-b", "doc-n"],
        )
        self.assertEqual([hit.rank for hit in hits], [1, 2, 3, 4])
        self.assertEqual([hit.score for hit in hits], [1.0, 0.0, 0.0, -1.0])
        self.assertEqual(index.embedding_dimension, 2)
        self.assertEqual(
            [hit.subsystem for hit in hits],
            ["bomb_body", "warhead", "guidance", "fuzing"],
        )
        self.assertEqual(provider.requests[0].input_type, EmbeddingInputType.DOCUMENT)
        self.assertEqual(provider.requests[0].dimensions, 2)
        self.assertEqual(
            provider.requests[0].texts,
            tuple(item["text"] for item in documents),
        )
        self.assertEqual(provider.requests[1].input_type, EmbeddingInputType.QUERY)
        self.assertEqual(provider.requests[1].dimensions, 2)
        self.assertEqual(provider.requests[1].texts, ("original requirement",))

    def test_default_top_k_is_ten_and_ties_use_document_id(self):
        documents = tuple(document(f"{number:02d}") for number in reversed(range(12)))
        provider = RecordingEmbeddingProvider(
            EmbeddingResponse(vectors=tuple((1.0, 0.0) for _ in documents)),
            EmbeddingResponse(vectors=((1.0, 0.0),)),
        )
        retriever = ExactCosineRetriever(provider, "embedding-model", 2)

        hits = retriever.search(retriever.build(documents), "query")

        self.assertEqual(DEFAULT_TOP_K, 10)
        self.assertEqual(len(hits), 10)
        self.assertEqual(
            [hit.document_id for hit in hits],
            [f"doc-{number:02d}" for number in range(10)],
        )

    def test_build_rejects_malformed_or_ambiguous_document_indexes(self):
        cases = (
            (
                (document("a"), document("b")),
                EmbeddingResponse(vectors=((1.0, 0.0),)),
                "embedding count",
            ),
            (
                (document("a"), document("a")),
                EmbeddingResponse(vectors=((1.0, 0.0), (0.0, 1.0))),
                "duplicate document IDs",
            ),
            (
                (document("a"), document("b") | {"module_id": "module-a"}),
                EmbeddingResponse(vectors=((1.0, 0.0), (0.0, 1.0))),
                "duplicate module IDs",
            ),
            (
                (document("a") | {"metadata": {}},),
                EmbeddingResponse(vectors=((1.0, 0.0),)),
                "metadata.subsystem",
            ),
            (
                (document("a"), document("b")),
                EmbeddingResponse(
                    vectors=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
                ),
                "requested dimension",
            ),
        )
        for documents, response, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(
                ValueError, message
            ):
                ExactCosineRetriever(
                    RecordingEmbeddingProvider(response), "embedding-model", 2
                ).build(documents)

    def test_search_rejects_invalid_k_dimension_and_resolved_model(self):
        for dimension, error_type in ((0, ValueError), (True, TypeError)):
            with self.subTest(dimension=dimension), self.assertRaises(error_type):
                ExactCosineRetriever(
                    RecordingEmbeddingProvider(),
                    "embedding-model",
                    dimension,
                )

        for top_k, error_type in ((0, ValueError), (3, ValueError), (True, TypeError)):
            with self.subTest(top_k=top_k), self.assertRaises(error_type):
                provider = RecordingEmbeddingProvider(
                    EmbeddingResponse(vectors=((1.0, 0.0), (0.0, 1.0)))
                )
                retriever = ExactCosineRetriever(
                    provider, "embedding-model", 2
                )
                retriever.search(
                    retriever.build((document("a"), document("b"))),
                    "query",
                    top_k=top_k,
                )

        builder = ExactCosineRetriever(
            RecordingEmbeddingProvider(
                EmbeddingResponse(vectors=((1.0, 0.0), (0.0, 1.0)))
            ),
            "embedding-model",
            2,
        )
        index = builder.build((document("a"), document("b")))
        mismatched_retrievers = (
            (
                ExactCosineRetriever(
                    RecordingEmbeddingProvider(provider_id="other-provider"),
                    "embedding-model",
                    2,
                ),
                "provider",
            ),
            (
                ExactCosineRetriever(
                    RecordingEmbeddingProvider(), "other-model", 2
                ),
                "index model",
            ),
            (
                ExactCosineRetriever(
                    RecordingEmbeddingProvider(), "embedding-model", 3
                ),
                "index dimension",
            ),
        )
        for retriever, message in mismatched_retrievers:
            with self.subTest(message=message), self.assertRaisesRegex(
                ValueError, message
            ):
                retriever.search(index, "query", top_k=1)

        incompatible_queries = (
            (
                EmbeddingResponse(vectors=((1.0, 0.0, 0.0),)),
                "requested dimension",
            ),
            (
                EmbeddingResponse(vectors=((1.0, 0.0),), model="other-model"),
                "different models",
            ),
            (
                EmbeddingResponse(vectors=((1.0, 0.0), (0.0, 1.0))),
                "one vector",
            ),
        )
        for query_response, message in incompatible_queries:
            with self.subTest(message=message), self.assertRaisesRegex(
                ValueError, message
            ):
                provider = RecordingEmbeddingProvider(
                    EmbeddingResponse(
                        vectors=((1.0, 0.0), (0.0, 1.0)),
                        model="resolved-model",
                    ),
                    query_response,
                )
                retriever = ExactCosineRetriever(
                    provider, "embedding-model", 2
                )
                retriever.search(
                    retriever.build((document("a"), document("b"))),
                    "query",
                    top_k=1,
                )


if __name__ == "__main__":
    unittest.main()
