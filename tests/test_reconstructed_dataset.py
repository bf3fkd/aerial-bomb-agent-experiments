import sys
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "dataset"))

from validate_reconstructed_dataset import check_release  # noqa: E402


class ReconstructedDatasetReleaseTest(unittest.TestCase):
    def test_release_passes_all_hard_checks(self):
        report = check_release()
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertTrue(all(check["passed"] for check in report["checks"]))

    def test_release_has_paper_scale(self):
        report = check_release()
        self.assertEqual(report["summary"]["modules"], 33)
        self.assertEqual(report["summary"]["test_scenarios"], 10)

    def test_public_tasks_do_not_expose_gold_fields(self):
        forbidden = {
            "slot_requirements",
            "system_requirements",
            "external_interfaces",
            "reference_solution",
            "distractor_module_ids_by_slot",
            "difficulty_tags",
        }
        for filename in ("core_test_10.jsonl", "dev_scenarios.jsonl"):
            path = ROOT / "data" / "benchmarks" / filename
            for line in path.read_text(encoding="utf-8").splitlines():
                task = json.loads(line)
                self.assertFalse(forbidden & set(task), task["task_id"])


if __name__ == "__main__":
    unittest.main()
