"""Deterministic validation utilities for reconstructed-v1.0.0."""

from __future__ import annotations

from itertools import product


def validate_solution(modules_by_id, scenario, solution):
    violations = []
    required_slots = scenario["required_slots"]

    if set(solution) != set(required_slots):
        violations.append(
            {
                "rule_id": "RULE-ONE-MODULE-PER-SLOT",
                "message": "Solution slots do not exactly match required slots.",
                "details": {
                    "required": sorted(required_slots),
                    "actual": sorted(solution),
                },
            }
        )

    selected = []
    for slot in required_slots:
        module_id = solution.get(slot)
        module = modules_by_id.get(module_id)
        if module is None:
            violations.append(
                {
                    "rule_id": "RULE-ONE-MODULE-PER-SLOT",
                    "message": f"Unknown module {module_id!r} for slot {slot}.",
                    "details": {"slot": slot, "module_id": module_id},
                }
            )
            continue
        if module["subsystem"] != slot:
            violations.append(
                {
                    "rule_id": "RULE-ONE-MODULE-PER-SLOT",
                    "message": f"Module {module_id} belongs to {module['subsystem']}, not {slot}.",
                    "details": {"slot": slot, "module_id": module_id},
                }
            )
        selected.append(module)

    if len(selected) != len(required_slots):
        return {"valid": False, "violations": violations}

    selected_ids = {m["module_id"] for m in selected}
    provided = set(scenario.get("external_interfaces", []))
    for module in selected:
        provided.update(module["provides_interfaces"])

    for module in selected:
        missing = sorted(set(module["requires_interfaces"]) - provided)
        if missing:
            violations.append(
                {
                    "rule_id": "RULE-INTERFACE-CLOSURE",
                    "message": f"{module['module_id']} has unresolved required interfaces.",
                    "details": {
                        "module_id": module["module_id"],
                        "missing_interfaces": missing,
                    },
                }
            )

        missing_dependencies = sorted(set(module["dependencies"]) - selected_ids)
        if missing_dependencies:
            violations.append(
                {
                    "rule_id": "RULE-DEPENDENCY-CLOSURE",
                    "message": f"{module['module_id']} has unresolved dependencies.",
                    "details": {
                        "module_id": module["module_id"],
                        "missing_dependencies": missing_dependencies,
                    },
                }
            )

        conflicts = sorted(set(module["incompatible_with"]) & selected_ids)
        if conflicts:
            violations.append(
                {
                    "rule_id": "RULE-INCOMPATIBILITY",
                    "message": f"{module['module_id']} conflicts with selected modules.",
                    "details": {
                        "module_id": module["module_id"],
                        "conflicts": conflicts,
                    },
                }
            )

    for slot, constraints in scenario["slot_requirements"].items():
        module = modules_by_id[solution[slot]]
        tags = set(module["capability_tags"])
        missing_tags = sorted(set(constraints["all_tags"]) - tags)
        if missing_tags:
            violations.append(
                {
                    "rule_id": "RULE-SLOT-CONSTRAINTS",
                    "message": f"{module['module_id']} misses mandatory capability tags.",
                    "details": {
                        "slot": slot,
                        "module_id": module["module_id"],
                        "missing_tags": missing_tags,
                    },
                }
            )
        any_tags = set(constraints["any_tags"])
        if any_tags and not (any_tags & tags):
            violations.append(
                {
                    "rule_id": "RULE-SLOT-CONSTRAINTS",
                    "message": f"{module['module_id']} does not match any alternative capability tag.",
                    "details": {
                        "slot": slot,
                        "module_id": module["module_id"],
                        "required_any_tags": sorted(any_tags),
                    },
                }
            )
        attrs = module["attributes"]
        for attr_name, op_name in [
            ("reliability_level", "min_reliability_level"),
            ("environment_level", "min_environment_level"),
        ]:
            if attrs[attr_name] < constraints[op_name]:
                violations.append(
                    {
                        "rule_id": "RULE-SLOT-CONSTRAINTS",
                        "message": f"{module['module_id']} fails {op_name}.",
                        "details": {
                            "slot": slot,
                            "module_id": module["module_id"],
                            "actual": attrs[attr_name],
                            "required": constraints[op_name],
                        },
                    }
                )
        if attrs["cost_score"] > constraints["max_cost_score"]:
            violations.append(
                {
                    "rule_id": "RULE-SLOT-CONSTRAINTS",
                    "message": f"{module['module_id']} exceeds the slot cost limit.",
                    "details": {
                        "slot": slot,
                        "module_id": module["module_id"],
                        "actual": attrs["cost_score"],
                        "required_max": constraints["max_cost_score"],
                    },
                }
            )

    total_cost = sum(m["attributes"]["cost_score"] for m in selected)
    average_reliability = sum(
        m["attributes"]["reliability_level"] for m in selected
    ) / len(selected)
    system_requirements = scenario["system_requirements"]
    if total_cost > system_requirements["max_total_cost_score"]:
        violations.append(
            {
                "rule_id": "RULE-SYSTEM-BUDGET",
                "message": "Solution exceeds the total conceptual cost score.",
                "details": {
                    "actual": total_cost,
                    "required_max": system_requirements["max_total_cost_score"],
                },
            }
        )
    if average_reliability < system_requirements["min_average_reliability"]:
        violations.append(
            {
                "rule_id": "RULE-SYSTEM-BUDGET",
                "message": "Solution falls below the minimum average reliability.",
                "details": {
                    "actual": round(average_reliability, 4),
                    "required_min": system_requirements["min_average_reliability"],
                },
            }
        )

    return {
        "valid": not violations,
        "violations": violations,
        "summary": {
            "total_cost_score": total_cost,
            "average_reliability": round(average_reliability, 4),
            "provided_interfaces": sorted(provided),
        },
    }


def enumerate_valid_solutions(modules, scenario):
    by_subsystem = {slot: [] for slot in scenario["required_slots"]}
    modules_by_id = {}
    for module in modules:
        modules_by_id[module["module_id"]] = module
        by_subsystem[module["subsystem"]].append(module["module_id"])

    valid_solutions = []
    slots = scenario["required_slots"]
    candidates = [sorted(by_subsystem[slot]) for slot in slots]
    for combination in product(*candidates):
        solution = dict(zip(slots, combination))
        result = validate_solution(modules_by_id, scenario, solution)
        if result["valid"]:
            valid_solutions.append(solution)
    return valid_solutions


def collect_dataset_errors(modules, interfaces, scenarios):
    errors = []
    module_ids = [m["module_id"] for m in modules]
    modules_by_id = {m["module_id"]: m for m in modules}
    interface_ids = {i["interface_id"] for i in interfaces}

    if len(modules) != 33:
        errors.append(f"Expected 33 modules, found {len(modules)}.")
    if len(module_ids) != len(set(module_ids)):
        errors.append("Module IDs are not unique.")

    expected_counts = {
        "bomb_body": 5,
        "warhead": 8,
        "fuze": 5,
        "stabilization_control": 5,
        "guidance": 6,
        "power_propulsion": 4,
    }
    actual_counts = {
        slot: sum(1 for module in modules if module["subsystem"] == slot)
        for slot in expected_counts
    }
    if actual_counts != expected_counts:
        errors.append(
            f"Unexpected subsystem distribution: {actual_counts}; expected {expected_counts}."
        )

    for module in modules:
        if not module.get("provenance"):
            errors.append(f"{module['module_id']} has no provenance.")
        unknown_interfaces = (
            set(module["provides_interfaces"])
            | set(module["requires_interfaces"])
        ) - interface_ids
        if unknown_interfaces:
            errors.append(
                f"{module['module_id']} references unknown interfaces: {sorted(unknown_interfaces)}."
            )
        unknown_dependencies = set(module["dependencies"]) - set(module_ids)
        if unknown_dependencies:
            errors.append(
                f"{module['module_id']} has unknown dependencies: {sorted(unknown_dependencies)}."
            )

    test_scenarios = [s for s in scenarios if s["split"] == "test"]
    dev_scenarios = [s for s in scenarios if s["split"] == "dev"]
    if len(test_scenarios) != 10:
        errors.append(f"Expected 10 test scenarios, found {len(test_scenarios)}.")
    if len(dev_scenarios) != 4:
        errors.append(f"Expected 4 development scenarios, found {len(dev_scenarios)}.")

    task_ids = [s["task_id"] for s in scenarios]
    if len(task_ids) != len(set(task_ids)):
        errors.append("Scenario task IDs are not unique.")

    for scenario in scenarios:
        if set(scenario["required_slots"]) != set(expected_counts):
            errors.append(f"{scenario['task_id']} does not require the six canonical slots.")
        if set(scenario["slot_requirements"]) != set(expected_counts):
            errors.append(f"{scenario['task_id']} has incomplete slot constraints.")
        if set(scenario["reference_solution"]) != set(expected_counts):
            errors.append(f"{scenario['task_id']} has incomplete reference solution.")
        if set(scenario["distractor_module_ids_by_slot"]) != set(expected_counts):
            errors.append(f"{scenario['task_id']} has incomplete distractor coverage.")

        for slot, module_id in scenario["reference_solution"].items():
            module = modules_by_id.get(module_id)
            if module is None:
                errors.append(f"{scenario['task_id']} references unknown module {module_id}.")
            elif module["subsystem"] != slot:
                errors.append(
                    f"{scenario['task_id']} uses {module_id} in wrong slot {slot}."
                )
        for slot, distractors in scenario["distractor_module_ids_by_slot"].items():
            if not distractors:
                errors.append(f"{scenario['task_id']} has no distractor for {slot}.")
            for module_id in distractors:
                module = modules_by_id.get(module_id)
                if module is None:
                    errors.append(
                        f"{scenario['task_id']} references unknown distractor {module_id}."
                    )
                elif module["subsystem"] != slot:
                    errors.append(
                        f"{scenario['task_id']} distractor {module_id} is in wrong slot {slot}."
                    )

        reference_result = validate_solution(
            modules_by_id, scenario, scenario["reference_solution"]
        )
        if not reference_result["valid"]:
            errors.append(
                f"{scenario['task_id']} reference solution is invalid: "
                f"{reference_result['violations']}"
            )

    return errors

