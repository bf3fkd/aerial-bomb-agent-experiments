# reconstructed-v1.0.0 Quality Report

Status: **PASS**

## Summary

- `modules`: 33
- `interfaces`: 16
- `kg_nodes`: 396
- `kg_edges`: 566
- `test_scenarios`: 10
- `dev_scenarios`: 4
- `evidence_records`: 10

## Checks

- **PASS** `canonical_counts_and_references`: `{"error_count": 0}`
- **PASS** `gold_recomputation`: `{"single_valid_solution_tasks": ["T02-REINFORCED-FIXED-TARGET", "T06-LIMITED-PLATFORM-LOAD", "T08-ADVERSE-ENVIRONMENT-RELIABILITY", "T10-CONTROLLED-EFFECT-RESTRICTED-AREA", "D04-ROBUST-AUTONOMOUS"], "task_count": 14}`
- **PASS** `kg_integrity`: `{"edge_count": 566, "node_count": 396, "unresolved_endpoint_count": 0}`
- **PASS** `retrieval_document_alignment`: `{"document_count": 33}`
- **PASS** `public_task_gold_separation`: `{"leaking_task_count": 0}`
- **PASS** `test_distractor_coverage`: `{"required_slots_per_task": 6, "test_task_count": 10}`
- **PASS** `paper_qualitative_negative_case`: `{"observed_missing_interfaces": ["CTRL-GUIDE-LINK", "GUIDANCE-COMPUTE-SERVICE", "PWR-HIGH"], "observed_rule_ids": ["RULE-INTERFACE-CLOSURE", "RULE-SLOT-CONSTRAINTS"]}`
- **PASS** `provenance_coverage`: `{"module_id_source_counts": {"inferred": 2, "paper_exact": 14, "synthetic": 17}, "pending_module_provenance_entries": 77}`
- **PASS** `sha256_manifest`: `{"mismatch_count": 0}`
- **PASS** `release_manifest_counts`: `{"dev_scenarios": 4, "evidence_records": 10, "interfaces": 16, "kg_edges": 566, "kg_nodes": 396, "modules": 33, "test_scenarios": 10}`

## Warnings

- Some scenarios currently have a single valid solution and should be reviewed for acceptable alternatives: T02-REINFORCED-FIXED-TARGET, T06-LIMITED-PLATFORM-LOAD, T08-ADVERSE-ENVIRONMENT-RELIABILITY, T10-CONTROLLED-EFFECT-RESTRICTED-AREA, D04-ROBUST-AUTONOMOUS
- 77 module provenance entries remain pending author review.

## Errors

- None
