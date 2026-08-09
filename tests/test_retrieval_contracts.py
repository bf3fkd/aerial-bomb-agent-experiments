import unittest

from pydantic import ValidationError

from aerial_bomb_agent import (
    EmbeddingInputType,
    EmbeddingProvider,
    EmbeddingRequest,
    EmbeddingResponse,
    RetrievalHit,
)


class FakeEmbeddingProvider:
    provider_id = "fake"
    provider_version = "fake-v1"

    def embed(self, request):
        return EmbeddingResponse(
            vectors=tuple((1.0, 0.0) for _ in request.texts),
            model=request.model,
        )


class RetrievalContractTest(unittest.TestCase):
    def test_retrieval_hit_is_strict_immutable_and_cosine_scored(self):
        fields = {
            "document_id": "doc-guidance",
            "module_id": "GS-INS",
            "subsystem": "guidance",
            "rank": 1,
            "score": 0.75,
            "text": "Inertial guidance module.",
            "metadata": {"source_version": "reconstructed-v1.0.0"},
        }
        hit = RetrievalHit(**fields)

        self.assertEqual(hit.rank, 1)
        with self.assertRaises(ValidationError):
            hit.rank = 2
        with self.assertRaises(ValidationError):
            RetrievalHit(
                document_id="doc-guidance",
                module_id="GS-INS",
                subsystem="guidance",
                rank=0,
                score=0.75,
                text="Inertial guidance module.",
            )
        for invalid_score in (-1.01, 1.01, float("nan"), float("inf")):
            with self.subTest(score=invalid_score), self.assertRaises(
                ValidationError
            ):
                RetrievalHit(**(fields | {"score": invalid_score}))

    def test_embedding_request_preserves_input_kind_and_text_order(self):
        request = EmbeddingRequest(
            model="embedding-model",
            dimensions=2,
            input_type=EmbeddingInputType.DOCUMENT,
            texts=("first", "second"),
        )

        self.assertEqual(request.input_type, EmbeddingInputType.DOCUMENT)
        self.assertEqual(request.texts, ("first", "second"))
        with self.assertRaises(ValidationError):
            EmbeddingRequest(
                model="embedding-model",
                dimensions=2,
                input_type=EmbeddingInputType.QUERY,
                texts=(),
            )
        for dimensions in (0, True):
            with self.subTest(dimensions=dimensions), self.assertRaises(
                ValidationError
            ):
                EmbeddingRequest(
                    model="embedding-model",
                    dimensions=dimensions,
                    input_type=EmbeddingInputType.QUERY,
                    texts=("query",),
                )

    def test_embedding_response_requires_uniform_finite_nonzero_vectors(self):
        response = EmbeddingResponse(
            vectors=((1.0, 0.0), (0.5, -0.5)),
            model="embedding-model",
            input_tokens=4,
        )

        self.assertEqual(len(response.vectors), 2)
        invalid_vectors = (
            (),
            ((),),
            ((1.0,), (1.0, 2.0)),
            ((float("inf"), 1.0),),
            ((0.0, 0.0),),
        )
        for vectors in invalid_vectors:
            with self.subTest(vectors=vectors), self.assertRaises(ValidationError):
                EmbeddingResponse(vectors=vectors)

    def test_embedding_provider_is_structural(self):
        provider = FakeEmbeddingProvider()
        request = EmbeddingRequest(
            model="embedding-model",
            dimensions=2,
            input_type=EmbeddingInputType.QUERY,
            texts=("query",),
        )

        self.assertIsInstance(provider, EmbeddingProvider)
        self.assertEqual(provider.embed(request).vectors, ((1.0, 0.0),))


if __name__ == "__main__":
    unittest.main()
