import unittest
from pathlib import Path

from aerial_bomb_agent import (
    FileDatasetRepository,
    MethodDatasetView,
    TaskNotFoundError,
)


ROOT = Path(__file__).resolve().parents[1]


class FileDatasetRepositoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = FileDatasetRepository(ROOT / "data")

    def test_method_view_contains_only_public_method_data(self):
        view = self.repository.method_view()

        self.assertIsInstance(view, MethodDatasetView)
        self.assertEqual(view.version, "reconstructed-v1.0.0")
        self.assertEqual(len(view.content_hash), 64)
        self.assertEqual(len(list(view.iter_modules())), 33)
        self.assertEqual(len(list(view.iter_retrieval_documents())), 33)
        self.assertFalse(hasattr(view, "get_gold"))
        self.assertFalse(hasattr(view, "iter_gold_annotations"))
        self.assertFalse(hasattr(view, "_gold_lines"))

    def test_method_records_are_fresh_copies(self):
        first_read = next(iter(self.repository.method_view().iter_modules()))
        original_id = first_read["module_id"]
        first_read["module_id"] = "tampered"

        second_read = next(iter(self.repository.method_view().iter_modules()))
        self.assertEqual(second_read["module_id"], original_id)

    def test_public_task_maps_to_design_request_without_gold(self):
        request = self.repository.get_request("D01-GENERAL-FIXED-TARGET")

        self.assertEqual(request.metadata["split"], "dev")
        self.assertEqual(len(request.required_slots), 6)
        serialized = request.model_dump()
        self.assertNotIn("preferred_solution", serialized)
        self.assertNotIn("evaluation_spec", serialized)
        self.assertEqual(len(list(self.repository.iter_requests("test"))), 10)

        with self.assertRaises(TaskNotFoundError):
            self.repository.get_request("missing-task")

    def test_evaluation_view_reads_gold_and_rules_separately(self):
        view = self.repository.evaluation_view()

        self.assertEqual(len(list(view.iter_gold_annotations())), 14)
        annotation = view.get_gold("T01-LOW-COST-ANTI-CONVOY")
        self.assertIn("preferred_solution", annotation)
        self.assertEqual(
            view.validation_rules()["ruleset_id"],
            "concept-validity-rules-v1.0.0",
        )


if __name__ == "__main__":
    unittest.main()
