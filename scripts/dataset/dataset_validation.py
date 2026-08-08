"""Deterministic validation utilities for reconstructed-v1.0.0."""

from __future__ import annotations

from itertools import product

from aerial_bomb_agent.validation_rules import validate_solution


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
