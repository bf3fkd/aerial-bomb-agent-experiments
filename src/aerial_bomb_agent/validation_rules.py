"""Authoritative deterministic rules for conceptual solution validation."""

from __future__ import annotations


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
                    "message": (
                        f"{module['module_id']} does not match any alternative "
                        "capability tag."
                    ),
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
                    "required_min": system_requirements[
                        "min_average_reliability"
                    ],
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
