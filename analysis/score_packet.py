#!/usr/bin/env python3
"""Score guest results and write a deterministic evaluation packet."""

import argparse
from collections import defaultdict
import csv
from decimal import Decimal, ROUND_HALF_EVEN
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from scenarios.matrix import ARMS, load_plan

from . import analyze, score_arms, stats_core as stats
from .packet_acceptance import acceptance, median_summary, observations
from .packet_metrics import (
    HIGHER_IS_BETTER, LATENCY_MARGINS, METADATA_COLUMNS, METRIC_COLUMNS, S9_PLAN,
    comparison_metrics, discover, extract, harness_for,
)


COMPARISONS = [("C3", arm) for arm in ("C0", "C1", "C1L", "C2", "C2U")] + [("C4", "C3")]
MIN_BLOCKS = 6


def _rules(plan):
    overrides = plan.get("metrics", {}) if plan else {}
    metrics = {metric for scn in (
        "S1", "S1x32", "S2", "S2X", "S3", "S4", "S5", "S6", "S7", "CPU", "EST10"
    ) for metric in comparison_metrics(scn)}
    if not isinstance(overrides, dict) or set(overrides) - metrics:
        raise ValueError("plan metrics must be keyed by comparable CSV metric names")
    rules = {}
    for metric in sorted(metrics):
        entry = overrides.get(metric, {})
        if not isinstance(entry, dict) or entry.keys() - {"margin", "band"}:
            raise ValueError(f"{metric} must define a margin and/or band as decimal text")
        margin = entry.get("margin", LATENCY_MARGINS.get(metric, "0"))
        band = entry.get("band")
        stats.parse_ms(margin)
        if "band" in entry and stats.parse_ms(band) <= 0:
            raise ValueError(f"{metric} equivalence band must be positive")
        order = "comparator - arm" if metric in HIGHER_IS_BETTER else "arm - comparator"
        rules[metric] = {"margin": margin, "band": band, "difference_order": order}
    return rules


def _decimal(value):
    if value == float("inf"):
        return "+inf"
    if value == float("-inf"):
        return "-inf"
    return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


def _pair_text(value):
    return format(Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_EVEN), "f")


def _inventory(root, plan):
    rows, manifest = [], []
    arms_by_scenario = defaultdict(set)
    if plan:
        for scenario, arms in plan["scenarios"].items():
            arms_by_scenario[scenario].update(arms)
    groups = defaultdict(lambda: defaultdict(list))
    duplicates = defaultdict(list)
    harness = harness_for(root)
    for path, scenario, arm, rep in discover(root / "raw"):
        rel = path.relative_to(root).as_posix()
        meta_path = path / "meta.json"
        meta_hash = sha256(meta_path.read_bytes()).hexdigest() if meta_path.is_file() else None
        manifest.append({"run_path": rel, "meta_sha256": meta_hash})
        meta = analyze.load_json(meta_path)
        meta = meta if isinstance(meta, dict) else {}
        row = {"run_path": rel, "scenario": scenario, "config": arm, "rep": rep,
               "seed": meta.get("seed"), "rig_mode": meta.get("rig", meta.get("rig_mode"))}
        rows.append(row)

        if plan:
            selected = arm in plan["scenarios"].get(scenario, ()) and rep in plan["reps"]
        else:
            if scenario == "S9":
                selected = arm in S9_PLAN["scenarios"]["S9"] and rep in S9_PLAN["reps"]
            else:
                selected = arm in ARMS and analyze.REP_MIN <= rep <= analyze.REP_MAX
            if selected:
                arms_by_scenario[scenario].add(arm)
        row["status"] = "complete" if selected else "outside plan" if plan else "outside matrix"
        events = meta.get("events")
        if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
            row["status"] = "missing or invalid metadata"
            continue
        if any(key in meta and meta[key] != expected for key, expected in
               (("scenario", scenario), ("config", arm), ("rep", rep))):
            row["status"] = "metadata disagrees with run path"
            continue
        run = score_arms.ArmRun(str(path), scenario, arm, rep)
        if not run.complete:
            row["status"] = "aborted (no end event)"
            continue
        try:
            row.update(extract(run, harness))
        except (KeyError, TypeError, ValueError, ArithmeticError, IndexError) as error:
            row["status"] = "unreadable metrics"
            analyze.note(f"{run.id} metrics are unreadable ({type(error).__name__}).")
        if selected:
            duplicates[scenario, arm, rep].append(row)

    for (scenario, arm, _), found in duplicates.items():
        if len(found) > 1:
            for row in found:
                row["status"] = "duplicate rep"
        elif found[0]["status"] == "complete":
            groups[scenario][arm].append(found[0])
    return rows, manifest, groups, {key: sorted(arms) for key, arms in sorted(arms_by_scenario.items())}


def paired_metric(arm_rows, comparator_rows, reps, metric, rule, m, frozen):
    differences, used, dropped = [], [], []
    for rep in reps:
        arm, base = arm_rows.get(rep), comparator_rows.get(rep)
        if arm is None or base is None:
            reason = "missing complete run"
        elif type(arm["seed"]) is not int or type(base["seed"]) is not int or arm["seed"] != base["seed"]:
            reason = "missing or mismatched seed"
        elif arm.get(metric) in (None, "never") or base.get(metric) in (None, "never"):
            reason = "missing or non-finite metric"
        else:
            try:
                a, b = _pair_text(arm[metric]), _pair_text(base[metric])
                if metric in HIGHER_IS_BETTER:
                    a, b = b, a
                difference = stats.pair_difference(a, b)
            except (stats.InvalidBlock, ArithmeticError):
                reason = "metric outside reference decimal format"
            else:
                differences.append(difference)
                used.append({"rep": rep, "seed": arm["seed"], "difference": _decimal(difference)})
                continue
        dropped.append({"rep": rep, "reason": reason})

    n = len(differences)
    alpha = stats.ALPHA / m
    within_cap = 0 < n <= stats.N_CAP
    result = {"n": n, "n_frozen": len(reps) if frozen else None, "blocks": used, "dropped_blocks": dropped,
              "hl": _decimal(stats.hodges_lehmann(differences)) if within_cap else None,
              "walsh_interval": [_decimal(bound(differences, alpha)) for bound in
                                 (stats.lower_bound, stats.upper_bound)] if within_cap else None,
              "p_superiority": None, "p_equivalence": None, "p_harm": None,
              "superiority": None, "equivalence": None, "harm_veto": None, "harm_claim": None}
    if n < MIN_BLOCKS:
        return dict(result, decision="descriptive only (N<6)")
    if not within_cap:
        return dict(result, decision=f"descriptive only (N>{stats.N_CAP})")
    margin = stats.parse_ms(rule["margin"])
    sup = stats.superiority(differences, m, margin=margin)
    eq = stats.equivalence(differences, m, band=stats.parse_ms(rule["band"])) if rule["band"] else None
    harm = stats.harm_claim(differences, m)
    veto = stats.harm_veto(differences, m)
    result.update(p_superiority=str(sup["p"]), p_equivalence=str(eq["p"]) if eq else None, p_harm=str(harm["p"]))
    if frozen and dropped:
        return dict(result, decision="withheld (incomplete planned blocks)")
    result.update(superiority=sup["release"], equivalence=eq["release"] if eq else None,
                  harm_veto=veto["veto"], harm_claim=harm["claim"])
    if harm["claim"]:
        decision = "harm demonstrated"
    elif veto["veto"]:
        decision = "possible harm (veto)"
    elif sup["release"]:
        decision = "non-inferior" if margin > 0 else "superior"
    elif eq and eq["release"]:
        decision = "equivalent"
    else:
        decision = "inconclusive"
    return dict(result, decision=decision)


def _scenarios(groups, arms_by_scenario, rules, plan):
    scenarios = {}
    for scenario, arms in arms_by_scenario.items():
        metrics = comparison_metrics(scenario)
        pairs = [(arm, base) for arm, base in COMPARISONS if arm in arms and base in arms and scenario != "S9"]
        m = len(pairs)
        rows = groups.get(scenario, {})
        counts = {arm: len(rows.get(arm, ())) for arm in arms}
        primary = metrics[0] if metrics else None
        summaries = {arm: median_summary(observations(rows.get(arm, ()), primary)) for arm in arms}
        comparisons = {}
        for arm, base in pairs:
            a = {row["rep"]: row for row in rows.get(arm, ())}
            b = {row["rep"]: row for row in rows.get(base, ())}
            reps = sorted(plan["reps"] if plan else a.keys() | b.keys())
            comparisons[f"{arm} vs {base}"] = {
                "arm": arm, "comparator": base,
                "metrics": {key: paired_metric(a, b, reps, key, rules[key], m, plan is not None) for key in metrics},
            }
        scenarios[scenario] = {"m": m, "alpha_per_comparison": str(stats.ALPHA / m) if m else None,
                               "complete_runs": counts, "primary_metric": primary,
                               "primary_summaries": summaries, "comparisons": comparisons}
    return scenarios


def _md_interval(bounds):
    return "unavailable" if bounds is None else f"[{bounds[0]}, {bounds[1]}]"


def _markdown(report):
    lines = [
        "# HALO-Walk evaluation packet", "",
        ("Planned arms and repetitions define the comparison families." if report["plan"] else
         "Observed matrix arms define the comparison families."), "",
        "Each scenario uses a per-metric Bonferroni family with one member per listed comparison. "
        "Negative differences favor the candidate arm. Walsh bounds use one-sided α/m in each tail.", "",
        "P-values are exact fractions where available. An em dash indicates missing evidence or an unregistered test. "
        "Acceptance intervals are exact 95% sign-test intervals for the median.", "",
    ]
    for scenario, data in report["scenarios"].items():
        primary = data["primary_metric"]
        lines.extend([f"## {scenario}", ""])
        if scenario == "S9":
            lines.extend(["Household workload endpoints are in `per_run.csv`. S9 uses absolute delivery thresholds "
                          "registered in `analysis/plans/s9_thresholds.json`.", ""])
            continue
        if primary:
            lines.extend([f"Primary endpoint for the summary is `{primary}`.", "",
                          "| Arm | Complete runs | Endpoint N | Median | Median 95% CI |",
                          "|---|---:|---:|---:|---|"])
            for arm, summary in data["primary_summaries"].items():
                center = summary["median"] if summary["median"] is not None else "—"
                lines.append(f"| {arm} | {data['complete_runs'][arm]} | {summary['n']} | "
                             f"{center} | {_md_interval(summary['ci95'])} |")
            lines.append("")
        if not data["comparisons"] or not primary:
            lines.extend(["No eligible head-to-head result for this scenario.", ""])
            continue
        lines.extend([f"Family size {data['m']}, with α/m = {data['alpha_per_comparison']}.", ""])
        for label, comp in data["comparisons"].items():
            outcome = comp["metrics"][primary]["decision"]
            if outcome == "superior":
                headline = f"{comp['arm']} wins against {comp['comparator']} on the primary endpoint."
            elif outcome == "harm demonstrated":
                headline = f"The primary endpoint favors {comp['comparator']}. Harm from {comp['arm']} was demonstrated."
            else:
                headline = f"Primary result for {label}: {outcome}."
            lines.extend([headline, ""])
        lines.extend([
            "| Comparison | Metric | N | HL | Walsh interval | Margin | Band | p (superiority) | p (equivalence) | p (harm) | Decision |",
            "|---|---|---:|---:|---|---:|---:|---:|---:|---:|---|",
        ])
        for label, comp in data["comparisons"].items():
            for metric, v in comp["metrics"].items():
                rule = report["metric_rules"][metric]
                lines.append(f"| {label} | {metric} | {v['n']} | {v['hl'] or '—'} | {_md_interval(v['walsh_interval'])} | "
                             f"{rule['margin']} | {rule['band'] or '—'} | "
                             f"{v['p_superiority'] or '—'} | {v['p_equivalence'] or '—'} | {v['p_harm'] or '—'} | "
                             f"{v['decision']} |")
        lines.append("")
    lines.extend(["## M1–M12 acceptance", "",
                  "Checks apply the registered thresholds to available evidence. M2 retains its registered "
                  "Mann–Whitney and Holm checks. M9 retains its registered three-scenario gate.", ""])
    for mid in analyze.CRIT:
        lines.extend([f"### M{mid} {analyze.NAMES[mid]}", "", analyze.CRIT[mid], "",
                      "| Scope | Arm | Result | Metrics (N, median and 95% CI) |",
                      "|---|---|---|---|"])
        for check in report["acceptance"]:
            if check["id"] != f"M{mid}":
                continue
            summaries = ", ".join(
                f"{key} ({summary['n']}, {summary['median']}, {_md_interval(summary['ci95'])})"
                for key, summary in check["summaries"].items() if summary["n"]
            )
            outcome = {True: "Pass", False: "Fail", None: "Pending"}[check["pass"]]
            if mid == 9:
                outcome += f" ({check['detail']['outcome']})"
            lines.append(f"| {check['scope']} | {check['arm'] or '—'} | {outcome} | {summaries or '—'} |")
        lines.append("")
    if report["notes"]:
        lines.extend(["## Run notes", "", *(f"- {note}" for note in report["notes"]), ""])
    return "\n".join(lines)


def _csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, (*METADATA_COLUMNS, *METRIC_COLUMNS), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        rig = row["rig_mode"]
        writer.writerow(dict(row, rig_mode=json.dumps(rig, sort_keys=True, separators=(",", ":"))
                             if isinstance(rig, dict) else rig))
    return stream.getvalue()


def _write(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staging = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            staging.replace(path)
        finally:
            staging.unlink(missing_ok=True)


def score_packet(root, out, plan=None):
    if not root.is_dir():
        raise ValueError(f"results directory does not exist: {root}")
    rules = _rules(plan)
    analyze.NOTES.clear()
    rows, manifest, groups, arms = _inventory(root, plan)
    inputs = []
    report = {"plan": plan, "metric_rules": rules, "scenarios": _scenarios(groups, arms, rules, plan),
              "acceptance": acceptance(root, groups, arms, inputs), "notes": sorted(analyze.NOTES)}
    contents = {
        "report.md": _markdown(report),
        "report.json": json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        "per_run.csv": _csv(rows),
    }
    files = {name: content.encode("utf-8") for name, content in contents.items()}
    entries = [f"{sha256(content).hexdigest()}  {name}" for name, content in sorted(files.items())]
    entries.append(f"{sha256(Path(stats.__file__).read_bytes()).hexdigest()}  analysis/stats_core.py")
    entries.extend(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root).as_posix()}"
                   for path in sorted(inputs))
    entries.append("# Run directory manifest (meta.json SHA-256)")
    entries.extend(f"{entry['meta_sha256'] or 'MISSING'}  {entry['run_path']}" for entry in manifest)
    payload = ("\n".join(entries) + "\n").encode("utf-8")
    files["report_digest.txt"] = f"{sha256(payload).hexdigest()}  report_digest\n".encode("ascii") + payload
    out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        _write(out / name, content)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="results directory containing raw/")
    parser.add_argument("--out", type=Path, required=True, help="report directory")
    parser.add_argument("--plan", type=Path, help="matrix plan with frozen cells and optional metric rules")
    args = parser.parse_args(argv)
    try:
        score_packet(args.root, args.out, load_plan(args.plan) if args.plan else None)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
