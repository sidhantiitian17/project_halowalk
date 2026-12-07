#!/usr/bin/env python3
"""Generate vmlab jobs as SCENARIO CONFIG REP, with a seeded arm order per block."""

import argparse
import json
import random
import re
from pathlib import Path


ARMS = ("C0", "C1", "C1L", "C2", "C2U", "C3", "C4")
SCENARIO = re.compile(r"S[1-7]|S9|S1x32|S2X|S3B|S4N|S[45]V6|EST[0-9]+(?:\.[0-9]+)?|CPU|DATAGEN|G4C|G5S|G6L")
CONTROLLER_ONLY = {"S4", "S4N", "S4V6", "S5V6", "S6"}


def load_plan(path):
    with path.open(encoding="utf-8") as stream:
        plan = json.load(stream)
    if not isinstance(plan, dict):
        raise ValueError("plan must be a JSON object")
    scenarios = plan.get("scenarios")
    if not isinstance(scenarios, dict) or not scenarios:
        raise ValueError("scenarios must map each scenario to a nonempty list of arms")
    for scenario, arms in scenarios.items():
        if not SCENARIO.fullmatch(scenario):
            raise ValueError(f"unknown scenario {scenario!r}")
        if (not isinstance(arms, list) or not arms or any(arm not in ARMS for arm in arms)
                or len(set(arms)) != len(arms)):
            raise ValueError(f"{scenario} needs a list of distinct known arms")
        if scenario in CONTROLLER_ONLY and set(arms) - {"C2", "C3", "C4"}:
            raise ValueError(f"{scenario} requires a HALO controller (C2, C3 or C4)")
        if scenario in ("S3B", "S9") and set(arms) - {"C0", "C1", "C3"}:
            raise ValueError(f"{scenario} supports C0, C1 and C3")
        if scenario == "DATAGEN" and set(arms) & {"C1L", "C2U"}:
            raise ValueError("DATAGEN does not support C1L or C2U")
    reps = plan.get("reps")
    if (not isinstance(reps, list) or not reps or any(type(rep) is not int or rep < 1 for rep in reps)
            or len(set(reps)) != len(reps)):
        raise ValueError("reps must be a nonempty list of distinct positive integers")
    if type(plan.get("seed", 0)) is not int:
        raise ValueError("seed must be an integer")
    groups = plan.get("paired_scenarios", [])
    if not isinstance(groups, list) or any(
        not isinstance(group, list) or len(group) < 2 or any(not isinstance(name, str) for name in group)
        for group in groups
    ):
        raise ValueError("paired_scenarios must list groups of two or more scenario names")
    names = [name for group in groups for name in group]
    if len(set(names)) != len(names) or set(names) - scenarios.keys():
        raise ValueError("paired scenario groups must contain distinct registered scenarios")
    return plan


def job_lines(plan):
    rng = random.Random(plan.get("seed", 0))
    scenarios = plan["scenarios"]
    paired = plan.get("paired_scenarios", [])
    paired_names = {name for group in paired for name in group}
    groups = [*paired, *((name,) for name in sorted(scenarios.keys() - paired_names))]
    for group in groups:
        for rep in sorted(plan["reps"]):
            shuffled = [(name, arm) for name in sorted(group) for arm in sorted(scenarios[name])]
            rng.shuffle(shuffled)
            for scenario, arm in shuffled:
                yield f"{scenario} {arm} {rep}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="job list path (default: stdout)")
    args = parser.parse_args()
    try:
        jobs = "".join(job_lines(load_plan(args.plan)))
        if args.out:
            args.out.write_text(jobs, encoding="utf-8", newline="\n")
        else:
            print(jobs, end="")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
