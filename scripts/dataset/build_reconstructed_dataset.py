#!/usr/bin/env python3
"""Build all deterministic artifacts for reconstructed-v1.0.0."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from dataset_validation import (
    collect_dataset_errors,
    enumerate_valid_solutions,
    validate_solution,
)
from reconstructed_v1_source import (
    INTERFACES,
    MODULES,
    ONTOLOGY,
    PAPER_EVIDENCE,
    RELEASE_DATE,
    SCENARIOS,
    SUBSYSTEMS,
    VALIDATION_RULES,
    VERSION,
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        for record in records
    )
    path.write_text(text, encoding="utf-8")


def slug(value):
    return (
        str(value)
        .lower()
        .replace("_", "-")
        .replace(" ", "-")
        .replace("/", "-")
    )


def edge_id(kind, source, target):
    raw = f"{kind}|{source}|{target}".encode("utf-8")
    return "edge-" + hashlib.sha1(raw).hexdigest()[:16]


def build_retrieval_documents():
    records = []
    for module in MODULES:
        attrs = module["attributes"]
        text = (
            f"Module {module['module_id']} ({module['name']}). "
            f"Subsystem: {module['subsystem']}. {module['description']} "
            f"Capabilities: {', '.join(module['capability_tags'])}. "
            f"Target classes: {', '.join(module['target_classes']) or 'not specified'}. "
            f"Mission types: {', '.join(module['mission_types']) or 'not specified'}. "
            f"Concept attributes: cost score {attrs['cost_score']}, reliability "
            f"{attrs['reliability_level']}, environment {attrs['environment_level']}, "
            f"production {attrs['production_level']}, mass class {attrs['mass_class']}, "
            f"range class {attrs['range_class']}, effect-control level "
            f"{attrs['effect_control_level']}. "
            f"Provides interfaces: {', '.join(module['provides_interfaces']) or 'none'}. "
            f"Requires interfaces: {', '.join(module['requires_interfaces']) or 'none'}."
        )
        records.append(
            {
                "document_id": "doc-" + module["module_id"].lower(),
                "module_id": module["module_id"],
                "text": text,
                "metadata": {
                    "subsystem": module["subsystem"],
                    "source_version": VERSION,
                    "paper_exact_id": any(
                        p["field"] == "module_id"
                        and p["source_type"] == "paper_exact"
                        for p in module["provenance"]
                    ),
                },
            }
        )
    return records


def build_kg():
    nodes = {}
    edges = {}

    def add_node(node_id, node_type, name, description="", provenance_type="derived"):
        nodes[node_id] = {
            "node_id": node_id,
            "node_type": node_type,
            "name": name,
            "description": description,
            "provenance_type": provenance_type,
        }

    def add_edge(kind, source, target, provenance_type="derived"):
        key = (kind, source, target)
        edges[key] = {
            "edge_id": edge_id(kind, source, target),
            "relation_type": kind,
            "source_node_id": source,
            "target_node_id": target,
            "provenance_type": provenance_type,
        }

    root_id = "platform:aerial-bomb-concept"
    add_node(
        root_id,
        "WeaponPlatform", "Aerial bomb conceptual platform", "Benchmark root node."
    )
    for subsystem in SUBSYSTEMS:
        subsystem_id = "subsystem:" + subsystem
        add_node(subsystem_id, "Subsystem", subsystem.replace("_", " ").title())
        add_edge("isPartOf", subsystem_id, root_id)
        add_edge("composedOf", root_id, subsystem_id)

    for interface in INTERFACES:
        add_node(
            "interface:" + interface["interface_id"],
            "Interface",
            interface["name"],
            interface["description"],
            interface["provenance"][0]["source_type"],
        )

    component_type_by_subsystem = {
        "warhead": "Warhead",
        "guidance": "GuidanceSystem",
        "power_propulsion": "PropulsionSystem",
    }
    for module in MODULES:
        module_node = "module:" + module["module_id"]
        add_node(
            module_node,
            component_type_by_subsystem.get(module["subsystem"], "Component"),
            module["name"],
            module["description"],
            module["provenance"][0]["source_type"],
        )
        subsystem_node = "subsystem:" + module["subsystem"]
        add_edge("isPartOf", module_node, subsystem_node)
        add_edge("composedOf", subsystem_node, module_node)

        for tag in module["capability_tags"]:
            node_id = "capability:" + slug(tag)
            add_node(node_id, "Capability", tag.replace("_", " "))
            add_edge("hasFunction", module_node, node_id)
        for interface_id in module["provides_interfaces"]:
            add_edge(
                "providesInterface",
                module_node,
                "interface:" + interface_id,
                "paper_exact"
                if interface_id == "CTRL-GUIDE-LINK"
                and module["module_id"] == "GDS-COMP-MAIN"
                else "synthetic",
            )
        for interface_id in module["requires_interfaces"]:
            add_edge(
                "requiresInterface",
                module_node,
                "interface:" + interface_id,
                "paper_exact"
                if interface_id == "CTRL-GUIDE-LINK"
                and module["module_id"] == "SCS-ACT-ELEC"
                else "synthetic",
            )
        for target in module["target_classes"]:
            node_id = "target:" + slug(target)
            add_node(node_id, "TargetType", target.replace("_", " "))
            add_edge("isEffectiveAgainst", module_node, node_id)
        for mission in module["mission_types"]:
            node_id = "mission:" + slug(mission)
            add_node(node_id, "MissionConcept", mission.replace("_", " "))
            add_edge("usedInMission", module_node, node_id)
        for attr_name, attr_value in module["attributes"].items():
            node_id = f"parameter:{module['module_id']}:{slug(attr_name)}"
            add_node(
                node_id,
                "PerformanceParameter",
                attr_name.replace("_", " "),
                str(attr_value),
            )
            add_edge("hasParameter", module_node, node_id)

    # An explicit paper-derived dependency for the qualitative case.
    add_edge(
        "controlledBy",
        "module:SCS-ACT-ELEC",
        "module:GDS-COMP-MAIN",
        "paper_exact",
    )
    return (
        sorted(nodes.values(), key=lambda item: item["node_id"]),
        sorted(edges.values(), key=lambda item: item["edge_id"]),
    )


def build_gold_annotations():
    annotations = []
    modules_by_id = {m["module_id"]: m for m in MODULES}
    for scenario in SCENARIOS:
        valid_solutions = enumerate_valid_solutions(MODULES, scenario)
        if not valid_solutions:
            raise RuntimeError(f"No valid solution for {scenario['task_id']}")
        reference_result = validate_solution(
            modules_by_id, scenario, scenario["reference_solution"]
        )
        if not reference_result["valid"]:
            raise RuntimeError(
                f"Invalid reference solution for {scenario['task_id']}: "
                f"{reference_result['violations']}"
            )
        relevant_by_slot = {slot: set() for slot in scenario["required_slots"]}
        for solution in valid_solutions:
            for slot, module_id in solution.items():
                relevant_by_slot[slot].add(module_id)
        representative = [scenario["reference_solution"]]
        for solution in valid_solutions:
            if solution != scenario["reference_solution"]:
                representative.append(solution)
            if len(representative) >= 3:
                break
        annotations.append(
            {
                "task_id": scenario["task_id"],
                "split": scenario["split"],
                "ruleset_id": VALIDATION_RULES["ruleset_id"],
                "evaluation_spec": {
                    "required_slots": scenario["required_slots"],
                    "slot_requirements": scenario["slot_requirements"],
                    "system_requirements": scenario["system_requirements"],
                    "external_interfaces": scenario["external_interfaces"],
                },
                "preferred_solution": scenario["reference_solution"],
                "distractor_module_ids_by_slot": scenario[
                    "distractor_module_ids_by_slot"
                ],
                "representative_valid_solutions": representative,
                "valid_solution_count": len(valid_solutions),
                "relevant_module_ids_by_slot": {
                    slot: sorted(values) for slot, values in relevant_by_slot.items()
                },
                "preferred_solution_validation": reference_result,
                "annotation_status": "provisional_pending_author_review",
            }
        )
    return annotations


def public_scenario(scenario):
    """Return the model-visible task without evaluation labels or rules."""
    return {
        "task_id": scenario["task_id"],
        "split": scenario["split"],
        "title": scenario["title"],
        "language": scenario["language"],
        "requirement_text": scenario["requirement_text"],
        "required_slots": scenario["required_slots"],
        "provenance": [scenario["provenance"][0]],
    }


def schemas():
    provenance_schema = {
        "type": "object",
        "required": [
            "field",
            "source_type",
            "source_ref",
            "confidence",
            "note",
            "review_status",
        ],
        "properties": {
            "field": {"type": "string"},
            "source_type": {
                "enum": ["paper_exact", "author_confirmed", "inferred", "synthetic"]
            },
            "source_ref": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "note": {"type": "string"},
            "review_status": {"type": "string"},
        },
        "additionalProperties": False,
    }
    module_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "module.schema.json",
        "title": "Reconstructed conceptual module",
        "type": "object",
        "required": [
            "module_id",
            "name",
            "subsystem",
            "description",
            "capability_tags",
            "provides_interfaces",
            "requires_interfaces",
            "attributes",
            "provenance",
        ],
        "properties": {
            "module_id": {"type": "string", "pattern": "^[A-Z0-9-]+$"},
            "name": {"type": "string"},
            "subsystem": {"enum": SUBSYSTEMS},
            "description": {"type": "string"},
            "capability_tags": {"type": "array", "items": {"type": "string"}},
            "provides_interfaces": {"type": "array", "items": {"type": "string"}},
            "requires_interfaces": {"type": "array", "items": {"type": "string"}},
            "dependencies": {"type": "array", "items": {"type": "string"}},
            "incompatible_with": {"type": "array", "items": {"type": "string"}},
            "target_classes": {"type": "array", "items": {"type": "string"}},
            "mission_types": {"type": "array", "items": {"type": "string"}},
            "attributes": {"type": "object"},
            "provenance": {"type": "array", "items": provenance_schema},
        },
        "additionalProperties": False,
    }
    scenario_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "scenario.schema.json",
        "title": "Reconstructed benchmark scenario",
        "type": "object",
        "required": [
            "task_id",
            "split",
            "requirement_text",
            "required_slots",
            "provenance",
        ],
        "properties": {
            "task_id": {"type": "string"},
            "split": {"enum": ["dev", "test"]},
            "title": {"type": "string"},
            "language": {"const": "en"},
            "requirement_text": {"type": "string"},
            "required_slots": {"type": "array", "items": {"enum": SUBSYSTEMS}},
            "provenance": {"type": "array", "items": provenance_schema},
        },
        "additionalProperties": False,
    }
    gold_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "gold-annotation.schema.json",
        "title": "Deterministically generated gold annotation",
        "type": "object",
        "required": [
            "task_id",
            "split",
            "preferred_solution",
            "evaluation_spec",
            "distractor_module_ids_by_slot",
            "valid_solution_count",
            "relevant_module_ids_by_slot",
            "preferred_solution_validation",
        ],
        "properties": {
            "task_id": {"type": "string"},
            "split": {"enum": ["dev", "test"]},
            "ruleset_id": {"type": "string"},
            "preferred_solution": {"type": "object"},
            "evaluation_spec": {"type": "object"},
            "distractor_module_ids_by_slot": {"type": "object"},
            "representative_valid_solutions": {"type": "array"},
            "valid_solution_count": {"type": "integer", "minimum": 1},
            "relevant_module_ids_by_slot": {"type": "object"},
            "preferred_solution_validation": {"type": "object"},
            "annotation_status": {"type": "string"},
        },
        "additionalProperties": False,
    }
    return {
        "module.schema.json": module_schema,
        "scenario.schema.json": scenario_schema,
        "gold-annotation.schema.json": gold_schema,
    }


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    errors = collect_dataset_errors(MODULES, INTERFACES, SCENARIOS)
    if errors:
        raise SystemExit("Source validation failed:\n- " + "\n- ".join(errors))

    retrieval_documents = build_retrieval_documents()
    kg_nodes, kg_edges = build_kg()
    gold_annotations = build_gold_annotations()

    write_jsonl(DATA / "evidence" / "paper_evidence.jsonl", PAPER_EVIDENCE)
    write_jsonl(DATA / "reconstructed" / "modules.jsonl", MODULES)
    write_json(DATA / "reconstructed" / "interfaces.json", INTERFACES)
    write_json(DATA / "reconstructed" / "ontology.json", ONTOLOGY)
    write_json(DATA / "reconstructed" / "validation_rules.json", VALIDATION_RULES)
    write_jsonl(
        DATA / "reconstructed" / "retrieval_documents.jsonl", retrieval_documents
    )
    write_jsonl(DATA / "reconstructed" / "kg_nodes.jsonl", kg_nodes)
    write_jsonl(DATA / "reconstructed" / "kg_edges.jsonl", kg_edges)
    write_jsonl(
        DATA / "benchmarks" / "core_test_10.jsonl",
        [public_scenario(s) for s in SCENARIOS if s["split"] == "test"],
    )
    write_jsonl(
        DATA / "benchmarks" / "dev_scenarios.jsonl",
        [public_scenario(s) for s in SCENARIOS if s["split"] == "dev"],
    )
    write_jsonl(DATA / "benchmarks" / "gold_annotations.jsonl", gold_annotations)
    for filename, schema in schemas().items():
        write_json(DATA / "schemas" / filename, schema)

    module_source_counts = Counter(
        module["provenance"][0]["source_type"] for module in MODULES
    )
    release = {
        "dataset_id": "aerial-bomb-concept-paper-reconstructed-benchmark",
        "version": VERSION,
        "release_date": RELEASE_DATE,
        "release_status": "internal_provisional_pending_author_review",
        "original_dataset_recovered": False,
        "license": "Internal research use; author confirmation required before redistribution",
        "language": "English",
        "counts": {
            "modules": len(MODULES),
            "interfaces": len(INTERFACES),
            "kg_nodes": len(kg_nodes),
            "kg_edges": len(kg_edges),
            "test_scenarios": sum(s["split"] == "test" for s in SCENARIOS),
            "dev_scenarios": sum(s["split"] == "dev" for s in SCENARIOS),
            "evidence_records": len(PAPER_EVIDENCE),
        },
        "module_id_source_counts": dict(sorted(module_source_counts.items())),
        "subsystem_counts": dict(
            sorted(Counter(m["subsystem"] for m in MODULES).items())
        ),
        "notes": [
            "This release is a transparent reconstructed benchmark, not the lost original dataset.",
            "Paper-exact identifiers and claims are distinguished from inferred and synthetic content.",
            "Gold annotations are generated by deterministic rules and remain provisional until author review.",
        ],
    }
    write_json(DATA / "RELEASE.json", release)
    (DATA / "VERSION").write_text(VERSION + "\n", encoding="utf-8")

    files = sorted(
        path
        for path in DATA.rglob("*")
        if path.is_file()
        and path.name != "SHA256SUMS"
        and path.name != ".DS_Store"
    )
    checksums = "".join(
        f"{sha256(path)}  {path.relative_to(DATA).as_posix()}\n" for path in files
    )
    (DATA / "SHA256SUMS").write_text(checksums, encoding="utf-8")

    print(json.dumps(release, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
