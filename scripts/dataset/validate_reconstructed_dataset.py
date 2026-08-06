#!/usr/bin/env python3
"""Validate the generated reconstructed-v1.0.0 release."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from dataset_validation import (
    collect_dataset_errors,
    enumerate_valid_solutions,
    validate_solution,
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
REPORTS = ROOT / "reports"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path):
    records = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number}: {exc}") from exc
    return records


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_release():
    errors = []
    warnings = []
    checks = []

    modules = load_jsonl(DATA / "reconstructed" / "modules.jsonl")
    interfaces = load_json(DATA / "reconstructed" / "interfaces.json")
    public_test_scenarios = load_jsonl(DATA / "benchmarks" / "core_test_10.jsonl")
    public_dev_scenarios = load_jsonl(DATA / "benchmarks" / "dev_scenarios.jsonl")
    public_scenarios = public_test_scenarios + public_dev_scenarios
    gold = load_jsonl(DATA / "benchmarks" / "gold_annotations.jsonl")
    kg_nodes = load_jsonl(DATA / "reconstructed" / "kg_nodes.jsonl")
    kg_edges = load_jsonl(DATA / "reconstructed" / "kg_edges.jsonl")
    retrieval_documents = load_jsonl(
        DATA / "reconstructed" / "retrieval_documents.jsonl"
    )
    release = load_json(DATA / "RELEASE.json")

    gold_by_id = {annotation["task_id"]: annotation for annotation in gold}
    public_scenarios_by_id = {
        scenario["task_id"]: scenario for scenario in public_scenarios
    }
    if set(gold_by_id) != set(public_scenarios_by_id):
        errors.append("Gold annotation task IDs do not match public scenario task IDs.")

    scenarios = []
    for task_id, public_task in public_scenarios_by_id.items():
        annotation = gold_by_id.get(task_id)
        if annotation is None:
            continue
        reconstructed = dict(public_task)
        reconstructed.update(annotation["evaluation_spec"])
        reconstructed["reference_solution"] = annotation["preferred_solution"]
        reconstructed["distractor_module_ids_by_slot"] = annotation[
            "distractor_module_ids_by_slot"
        ]
        reconstructed["difficulty_tags"] = []
        scenarios.append(reconstructed)

    source_errors = collect_dataset_errors(modules, interfaces, scenarios)
    errors.extend(source_errors)
    checks.append(
        {
            "check": "canonical_counts_and_references",
            "passed": not source_errors,
            "details": {"error_count": len(source_errors)},
        }
    )

    modules_by_id = {module["module_id"]: module for module in modules}
    scenarios_by_id = {scenario["task_id"]: scenario for scenario in scenarios}

    gold_count_mismatches = []
    narrow_gold_tasks = []
    for task_id, scenario in scenarios_by_id.items():
        annotation = gold_by_id.get(task_id)
        if annotation is None:
            continue
        result = validate_solution(
            modules_by_id, scenario, annotation["preferred_solution"]
        )
        if not result["valid"]:
            errors.append(f"Gold preferred solution is invalid for {task_id}.")
        valid_solutions = enumerate_valid_solutions(modules, scenario)
        if len(valid_solutions) != annotation["valid_solution_count"]:
            gold_count_mismatches.append(
                {
                    "task_id": task_id,
                    "stored": annotation["valid_solution_count"],
                    "computed": len(valid_solutions),
                }
            )
        if len(valid_solutions) == 1:
            narrow_gold_tasks.append(task_id)
    if gold_count_mismatches:
        errors.append(f"Gold valid-solution count mismatches: {gold_count_mismatches}")
    if narrow_gold_tasks:
        warnings.append(
            "Some scenarios currently have a single valid solution and should be "
            "reviewed for acceptable alternatives: " + ", ".join(narrow_gold_tasks)
        )
    checks.append(
        {
            "check": "gold_recomputation",
            "passed": not gold_count_mismatches,
            "details": {
                "task_count": len(gold),
                "single_valid_solution_tasks": narrow_gold_tasks,
            },
        }
    )

    node_ids = [node["node_id"] for node in kg_nodes]
    edge_ids = [edge["edge_id"] for edge in kg_edges]
    endpoint_errors = []
    if len(node_ids) != len(set(node_ids)):
        errors.append("KG node IDs are not unique.")
    if len(edge_ids) != len(set(edge_ids)):
        errors.append("KG edge IDs are not unique.")
    node_id_set = set(node_ids)
    for edge in kg_edges:
        for endpoint_name in ("source_node_id", "target_node_id"):
            if edge[endpoint_name] not in node_id_set:
                endpoint_errors.append(
                    {
                        "edge_id": edge["edge_id"],
                        "endpoint": endpoint_name,
                        "node_id": edge[endpoint_name],
                    }
                )
    if endpoint_errors:
        errors.append(f"KG contains unresolved endpoints: {endpoint_errors[:10]}")
    checks.append(
        {
            "check": "kg_integrity",
            "passed": not endpoint_errors
            and len(node_ids) == len(set(node_ids))
            and len(edge_ids) == len(set(edge_ids)),
            "details": {
                "node_count": len(kg_nodes),
                "edge_count": len(kg_edges),
                "unresolved_endpoint_count": len(endpoint_errors),
            },
        }
    )

    retrieval_module_ids = [doc["module_id"] for doc in retrieval_documents]
    retrieval_ok = (
        len(retrieval_documents) == 33
        and len(retrieval_module_ids) == len(set(retrieval_module_ids))
        and set(retrieval_module_ids) == set(modules_by_id)
    )
    if not retrieval_ok:
        errors.append("Retrieval documents are not in one-to-one correspondence with modules.")
    checks.append(
        {
            "check": "retrieval_document_alignment",
            "passed": retrieval_ok,
            "details": {"document_count": len(retrieval_documents)},
        }
    )

    distractor_errors = []
    forbidden_public_fields = {
        "slot_requirements",
        "system_requirements",
        "external_interfaces",
        "reference_solution",
        "distractor_module_ids_by_slot",
        "difficulty_tags",
    }
    leakage = {
        scenario["task_id"]: sorted(forbidden_public_fields & set(scenario))
        for scenario in public_scenarios
        if forbidden_public_fields & set(scenario)
    }
    if leakage:
        errors.append(f"Public scenarios contain evaluation leakage: {leakage}")
    checks.append(
        {
            "check": "public_task_gold_separation",
            "passed": not leakage,
            "details": {"leaking_task_count": len(leakage)},
        }
    )

    for scenario in [s for s in scenarios if s["split"] == "test"]:
        for slot in scenario["required_slots"]:
            reference_id = scenario["reference_solution"][slot]
            distractors = scenario["distractor_module_ids_by_slot"][slot]
            if not distractors or reference_id in distractors:
                distractor_errors.append(
                    {"task_id": scenario["task_id"], "slot": slot}
                )
    if distractor_errors:
        errors.append(f"Invalid test distractor coverage: {distractor_errors}")
    checks.append(
        {
            "check": "test_distractor_coverage",
            "passed": not distractor_errors,
            "details": {
                "test_task_count": len(public_test_scenarios),
                "required_slots_per_task": 6,
            },
        }
    )

    known_case = load_json(DATA / "reconstructed" / "validation_rules.json")[
        "known_case"
    ]
    known_scenario = scenarios_by_id[known_case["task_id"]]
    bad_solution = dict(known_scenario["reference_solution"])
    replacement = known_case["invalid_replacement"]
    replaced_slot = modules_by_id[replacement["replace"]]["subsystem"]
    bad_solution[replaced_slot] = replacement["with"]
    bad_result = validate_solution(modules_by_id, known_scenario, bad_solution)
    known_case_rule_ids = {item["rule_id"] for item in bad_result["violations"]}
    known_case_missing = {
        interface_id
        for violation in bad_result["violations"]
        for interface_id in violation.get("details", {}).get(
            "missing_interfaces", []
        )
    }
    known_case_ok = (
        not bad_result["valid"]
        and known_case["expected_violation"] in known_case_rule_ids
        and set(known_case["expected_missing_interfaces"]).issubset(
            known_case_missing
        )
    )
    if not known_case_ok:
        errors.append("The paper-derived disconnected-guidance negative case did not fail as expected.")
    checks.append(
        {
            "check": "paper_qualitative_negative_case",
            "passed": known_case_ok,
            "details": {
                "observed_rule_ids": sorted(known_case_rule_ids),
                "observed_missing_interfaces": sorted(known_case_missing),
            },
        }
    )

    source_types = Counter(
        module["provenance"][0]["source_type"] for module in modules
    )
    pending_fields = sum(
        entry["review_status"] == "pending_author_review"
        for module in modules
        for entry in module["provenance"]
    )
    warnings.append(
        f"{pending_fields} module provenance entries remain pending author review."
    )
    checks.append(
        {
            "check": "provenance_coverage",
            "passed": all(module.get("provenance") for module in modules),
            "details": {
                "module_id_source_counts": dict(sorted(source_types.items())),
                "pending_module_provenance_entries": pending_fields,
            },
        }
    )

    checksum_errors = []
    checksum_path = DATA / "SHA256SUMS"
    if checksum_path.exists():
        for line in checksum_path.read_text(encoding="utf-8").splitlines():
            expected, relative_path = line.split("  ", 1)
            path = DATA / relative_path
            if not path.exists() or sha256(path) != expected:
                checksum_errors.append(relative_path)
    else:
        checksum_errors.append("SHA256SUMS missing")
    if checksum_errors:
        errors.append(f"Checksum verification failed: {checksum_errors}")
    checks.append(
        {
            "check": "sha256_manifest",
            "passed": not checksum_errors,
            "details": {"mismatch_count": len(checksum_errors)},
        }
    )

    release_count_errors = []
    actual_release_counts = {
        "modules": len(modules),
        "interfaces": len(interfaces),
        "kg_nodes": len(kg_nodes),
        "kg_edges": len(kg_edges),
        "test_scenarios": len(public_test_scenarios),
        "dev_scenarios": len(public_dev_scenarios),
        "evidence_records": len(
            load_jsonl(DATA / "evidence" / "paper_evidence.jsonl")
        ),
    }
    for key, actual in actual_release_counts.items():
        if release["counts"].get(key) != actual:
            release_count_errors.append(
                {"field": key, "stored": release["counts"].get(key), "actual": actual}
            )
    if release_count_errors:
        errors.append(f"Release manifest count mismatches: {release_count_errors}")
    checks.append(
        {
            "check": "release_manifest_counts",
            "passed": not release_count_errors,
            "details": actual_release_counts,
        }
    )

    return {
        "dataset_version": release["version"],
        "status": "PASS" if not errors else "FAIL",
        "summary": actual_release_counts,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def write_reports(report):
    REPORTS.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS / "reconstructed-v1.0.0-quality.json"
    md_path = REPORTS / "reconstructed-v1.0.0-quality.md"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# reconstructed-v1.0.0 Quality Report",
        "",
        f"Status: **{report['status']}**",
        "",
        "## Summary",
        "",
    ]
    for key, value in report["summary"].items():
        lines.append(f"- `{key}`: {value}")
    lines.extend(["", "## Checks", ""])
    for check in report["checks"]:
        marker = "PASS" if check["passed"] else "FAIL"
        lines.append(f"- **{marker}** `{check['check']}`: `{json.dumps(check['details'], ensure_ascii=False, sort_keys=True)}`")
    lines.extend(["", "## Warnings", ""])
    if report["warnings"]:
        lines.extend(f"- {warning}" for warning in report["warnings"])
    else:
        lines.append("- None")
    lines.extend(["", "## Errors", ""])
    if report["errors"]:
        lines.extend(f"- {error}" for error in report["errors"])
    else:
        lines.append("- None")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-report", action="store_true")
    args = parser.parse_args()
    report = check_release()
    if args.write_report:
        write_reports(report)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    raise SystemExit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
