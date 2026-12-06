#!/usr/bin/env python3
"""Render README charts from the committed evidence JSON and score summaries."""

import json
from pathlib import Path
import re
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"
OUTPUT = ROOT / "docs/images"
ARMS = ("off", "static", "halo")
COLORS = ("#68778d", "#4e7cc4", "#087d69")


def save(figure, name):
    figure.savefig(OUTPUT / name, dpi=140, metadata={"Software": "HALO-Walk"})
    plt.close(figure)


def format_axis(axis, title, ylabel):
    axis.set_title(title, loc="left", fontweight="bold")
    axis.set_ylabel(ylabel)
    axis.spines[["top", "right"]].set_visible(False)
    axis.grid(axis="y", color="#dfe5ec")
    axis.set_axisbelow(True)


def plot_hardware(kind, title, target, caption):
    summary = EVIDENCE / "hardware" / f"w23_{kind}_summary.txt"
    rows = {}
    for line in summary.read_text(encoding="utf-8").splitlines()[1:]:
        arm, load, *rest = line.split()
        measure, values = " ".join(rest[:-4]), rest[-4:]
        if measure == target:
            _, p95, _, goodput = map(float, values)
            rows[load, arm] = p95, goodput
    assert len(rows) == 6, f"Expected both directions for each arm in {summary.name}"
    figure, axes = plt.subplots(1, 2, figsize=(10, 4.1), layout="constrained")
    figure.suptitle(title, fontweight="bold")
    for index, (axis, metric, ylabel) in enumerate(zip(
        axes, ("Probe tail latency", "Transfer goodput"),
        ("Median trial p95 RTT (ms)", "Median (Mbit/s)"), strict=True
    )):
        format_axis(axis, metric, ylabel)
        for offset, (arm, color) in enumerate(zip(ARMS, COLORS, strict=True), start=-1):
            values = [rows[load, arm][index] for load in ("download", "upload")]
            bars = axis.bar([offset * 0.24, 1 + offset * 0.24], values, 0.22, color=color, label=arm)
            axis.bar_label(bars, padding=3, fontsize=9, fmt="%g")
        axis.set_xticks([0, 1], ["Download load", "Upload load"])
        axis.margins(y=0.23)
    axes[1].legend(frameon=False)
    figure.supxlabel(caption, fontsize=9)
    save(figure, f"w23-{kind}.png")


def plot_registered(confirmatory):
    figure, (delay, adaptation) = plt.subplots(1, 2, figsize=(10, 4.2), layout="constrained")
    figure.suptitle("Preregistered KVM emulation", fontweight="bold")
    s1 = confirmatory["scenarios"]["S1"]["endpoint_summaries"]
    format_axis(delay, "S1 · call during bulk download", "Median added call p99 (ms, log scale)")
    for index, (arm, color) in enumerate(zip(("C0", "C1", "C3"), COLORS, strict=True)):
        summary = s1[arm]["call_added_p99_ms"]
        value = summary["median"]
        low, high = summary["ci95"]
        delay.errorbar(index, value, yerr=[[value - low], [high - value]], fmt="o", color=color, capsize=4)
        delay.annotate(f"{value:.2f}", (index, value), xytext=(0, 9), textcoords="offset points", ha="center")
    delay.set_yscale("log")
    delay.set_xticks(range(3), ["FIFO", "Static CAKE", "HALO"])
    delay.set_xlim(-0.5, 2.5)
    delay.margins(y=0.17)

    format_axis(adaptation, "M4 · time to adapt", "Median adaptation time (s)")
    for index, scenario in enumerate(("S2", "S2X")):
        row = next(item for item in confirmatory["acceptance"]
                   if item["id"] == "M4" and item["scope"] == scenario and item["arm"] == "C3")
        summary = row["summaries"]["t_adapt_s"]
        value = summary["median"]
        low, high = summary["ci95"]
        color = COLORS[2] if row["pass"] else "#b45334"
        adaptation.errorbar(index, value, yerr=[[value - low], [high - value]], fmt="o", color=color, capsize=4)
        verdict = "PASS" if row["pass"] else "FAIL"
        adaptation.annotate(f"{value:.1f} s · {verdict}", (index, high),
                            xytext=(0, 8), textcoords="offset points", ha="center")
    adaptation.axhline(2, linestyle="--", linewidth=1, color=COLORS[0], label="M4 adaptation limit")
    adaptation.set_xticks(range(2), ["50→10 Mbit/s", "100→20 Mbit/s"])
    adaptation.set_xlim(-0.5, 1.5)
    adaptation.margins(y=0.24)
    adaptation.legend(frameon=False, loc="lower left")
    figure.supxlabel("Markers show medians with exact 95% intervals. M4 also checks recovery and stability.", fontsize=9)
    save(figure, "kvm-registered.png")


def plot_follow_up():
    ledger = ROOT / "experiments/w27/W27_REPORT.md"
    rows = re.findall(
        r"^\| `(final-w(?:22|26))/cb/results/raw/S2/C3/(r\d+)` \| ([\d.]+) \| [\d.]+ \| \d+ \| (PASS|FAIL) \|$",
        ledger.read_text(encoding="utf-8"), re.MULTILINE,
    )
    assert len(rows) == 6, "Expected six follow-up S2 rows in the W27 ledger"
    figure, axis = plt.subplots(figsize=(10, 3.6), layout="constrained")
    format_axis(axis, "KVM follow-ups · S2 HALO at 50→10 Mbit/s", "Adaptation time (s)")
    for index, (_, _, time, verdict) in enumerate(rows):
        seconds = float(time)
        axis.scatter(index, seconds, color=COLORS[2] if verdict == "PASS" else "#b45334")
        axis.annotate(f"{seconds:.2f} · {verdict}", (index, seconds), xytext=(0, 10),
                      textcoords="offset points", ha="center")
    axis.axhline(2, linestyle="--", linewidth=1, color=COLORS[0], label="M4 adaptation limit")
    axis.set_xticks(range(len(rows)), [f"{campaign}\n{run}" for campaign, run, *_ in rows])
    axis.set_xlim(-0.6, len(rows) - 0.4)
    axis.margins(y=0.30)
    axis.legend(frameon=False, loc="upper left")
    save(figure, "kvm-follow-ups.png")


def render_traceability_excerpt():
    report = (EVIDENCE / "EVIDENCE.md").read_text(encoding="utf-8")
    section = report.split("## PDF requirement traceability", 1)[1]
    ids = ("CS3-BG-01.1", "CS3-CN-02", "CS3-CN-04.1", "CS3-EV-04.1")
    rows = []
    for identifier in ids:
        row = next(line for line in section.splitlines() if line.startswith(f"| {identifier} |"))
        _, ident, modality, statement, clause, *_ = (value.strip() for value in row.split("|"))
        rows.append([ident, modality, textwrap.fill(statement, 68), textwrap.fill(clause, 23)])
    figure, axis = plt.subplots(figsize=(10, 3.5), layout="constrained")
    axis.axis("off")
    axis.set_title("Evidence report · PDF requirement traceability", loc="left", fontweight="bold")
    table = axis.table(
        cellText=rows, colLabels=["Official ID", "Modality", "PDF text", "Clause"],
        cellLoc="left", colLoc="left", colWidths=[0.14, 0.11, 0.55, 0.20],
        bbox=[0, 0.08, 1, 0.87],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    for (row, _), table_cell in table.get_celld().items():
        table_cell.set_edgecolor("white")
        table_cell.set_facecolor("#23354a" if row == 0 else ("#eef3f8" if row % 2 else "#f7f9fb"))
        if row == 0:
            table_cell.set_text_props(color="white", weight="bold")
    axis.text(0, 0.015, "Selected rows from docs/evidence/EVIDENCE.md", transform=axis.transAxes, fontsize=9)
    save(figure, "evidence-traceability.png")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    evidence = json.loads((EVIDENCE / "evidence.json").read_text(encoding="utf-8"))
    plot_registered(evidence["confirmatory"])
    plot_follow_up()
    render_traceability_excerpt()
    plot_hardware("hybrid", "W23 hybrid · physical Wi-Fi, emulated WAN", "UDP echo RTT",
                  "UDP echo to the emulated WAN · three repetitions per arm · stage INCOMPLETE")
    plot_hardware("physical", "W23 physical IPv4 · real cellular WAN", "gw",
                  "ICMP to the gateway · three repetitions per arm · traversal and enforcement campaign")


if __name__ == "__main__":
    main()
