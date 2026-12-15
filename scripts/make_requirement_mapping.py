#!/usr/bin/env python3
"""Generate the full requirement mapping (docs/REQUIREMENTS_MAPPING.md) from repository sources."""

import argparse
import ast
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "research/requirements"
OUTPUT = ROOT / "docs/REQUIREMENTS_MAPPING.md"
GROUPS = {
    "BG": "Background",
    "CN": "Constraints",
    "CH": "Challenge",
    "UC": "Use cases",
    "DL": "Deliverables",
    "EV": "Evaluation",
}
STATUSES = ("VERIFIED", "PARTIAL", "DOCUMENTED", "MEASURED", "N/A")
RELOCATED = {
    "docs/CAPTURE_AUDIT.md": "docs/audits/CAPTURE_AUDIT.md",
    "docs/CREDENTIAL_AUDIT.md": "docs/audits/CREDENTIAL_AUDIT.md",
    "docs/LIMITATIONS.md": "docs/limitations/LIMITATIONS.md",
    "docs/REPLAY.md": "docs/setup/REPLAY.md",
    "docs/SETUP.md": "docs/setup/SETUP.md",
    "docs/SETUP_HALO.md": "docs/setup/SETUP.md",
    "halo/dashboard.html": "ui/src/dash/Dashboard.tsx",   # replaced by the ui/ app (served by the API at /ui)
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cell(value):
    return " ".join(value.split()).replace("|", "&#124;").replace("<", "&lt;")


def link_path(path):
    current = RELOCATED.get(path, path)
    if (ROOT / current).exists():
        return f"[{path}](../{quote(current)})"
    return f"`{path}`"


def test_import_index():
    """Index direct imports as component-level coverage pointers."""
    imports = defaultdict(set)
    for path in sorted((ROOT / "tests_halo").glob("test_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                for name in node.names:
                    imports[name.name].add(path.name)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                imports[node.module].add(path.name)
                for name in node.names:
                    imports[f"{node.module}.{name.name}"].add(path.name)
    return imports


def tests_for(requirement, implementation, imports):
    explicit = {}
    for entry in requirement["tests"]:
        filename = entry.split("::", 1)[0]
        if (ROOT / "tests_halo" / filename).is_file():
            explicit[filename] = link_path(f"tests_halo/{filename}")
        elif entry.startswith("tests_halo"):
            explicit["suite"] = "[Suite](../tests_halo/)"
        else:
            explicit[entry] = cell(entry)

    direct = set()
    for path in implementation:
        if path.endswith(".py"):
            direct.update(imports[Path(path).with_suffix("").as_posix().replace("/", ".")])
    pointers = [*(f"{value} (listed)" for value in explicit.values())]
    pointers.extend(f"[{name}](../tests_halo/{name})" for name in sorted(direct - explicit.keys()))
    return ", ".join(pointers) or "—"


def evidence_for(entry):
    grouped = {}
    for path in entry["frozen_report_evidence_paths"]:
        if "/raw/" in path:
            campaign, relative = path.split("/raw/", 1)
            scenario_arm, run = relative.rsplit("/", 1)
            campaign = campaign.removesuffix("/cb/results") or "results"
            grouped.setdefault((campaign, scenario_arm), []).append(run)
        else:
            grouped.setdefault(path, [])
    pointers = []
    for group, runs in grouped.items():
        if runs:
            campaign, scenario_arm = group
            pointers.append(f"`{campaign} {scenario_arm}: {', '.join(runs)}`")
        elif group.startswith("docs/evidence/hardware/") and group.endswith("/W23_RESULTS.md"):
            campaign = Path(group).parent.name
            pointers.append(f"[W23 {campaign}](../{group})")
        else:
            pointers.append(link_path(group))
    if entry["id"] in {"CS3-EV-04", "CS3-EV-04.1", "CS3-EV-04.2"}:
        pointers.extend([
            "[W22 S2/C3 r947–r949 and W26 S2/C3 r966–r968](../experiments/w27/W27_REPORT.md#final-w26-guest-follow-up)",
            "[Native 4217aa9 S2/C3 r01–r03](evidence/hardware/native-4217aa9-frozen-s2.txt)",
        ])
    return "<br>".join(pointers) or "—"


def generate():
    ledger = read_json(REGISTRY / "REQUIREMENT_STATUS.json")
    entries = ledger["requirements"]
    catalog = {row["id"]: row for row in read_json(REGISTRY / "requirements.json")["requirements"]}
    assert len(entries) == len(catalog) and {row["id"] for row in entries} == catalog.keys()
    assert Counter(row["status"] for row in entries) == ledger["counts"]
    imports = test_import_index()
    lines = [
        "# Requirement mapping",
        "",
        "We decomposed the brief into 134 traceable clauses (team-assigned IDs), including parent clauses and "
        "individual sub-clauses. The short text quotes the brief. The final verdict, scope and evidence class come "
        "from the reconciled status ledger. Evaluation criteria have no pass line in the brief and are reported as "
        "MEASURED with the result; clauses the brief words as \u201cshould\u201d are labelled recommended. Any bound "
        "used in the evidence is Team-defined.",
        "[Clause registry](../research/requirements/requirements.json) · "
        "[Status ledger](../research/requirements/REQUIREMENT_STATUS.json)",
        "",
        "Test links marked “listed” come from the registry. The other test links directly import an "
        "implementation module and identify component-level tests. A dash means the inputs identify "
        "no test or artifact for that column. Run coordinates are grouped by campaign and scenario/arm, "
        "with the individual run IDs kept. The adaptation rows also point to the follow-up and "
        "native runs covered by the ledger scope. Historical paths identify artifacts in the original layout. "
        "[Evidence and run traceability](evidence/EVIDENCE.md#pdf-requirement-traceability) · "
        "[Replay archive layout](setup/REPLAY.md)",
        "",
        " · ".join(f"[{name}](#{name.lower().replace(' ', '-')})" for name in GROUPS.values()),
    ]
    summary = ["| Group | IDs | VERIFIED | PARTIAL | DOCUMENTED | MEASURED | N/A |",
               "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    mandatory = ["| Clause ID | Requirement | Final status |", "| --- | --- | --- |"]
    for group, title in GROUPS.items():
        rows = [row for row in entries if row["id"].split("-")[1] == group]
        counts = Counter(row["status"] for row in rows)
        anchor = title.lower().replace(" ", "-")
        summary.append(
            f"| [{title}](docs/REQUIREMENTS_MAPPING.md#{anchor}) | {len(rows)} | "
            + " | ".join(str(counts[status]) for status in STATUSES) + " |"
        )
        lines.extend([
            "", f"## {title}", "",
            "| Clause ID | Requirement | Implementation | tests_halo pointers | Runs and evidence | Final status, evidence class and scope |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for entry in rows:
            identifier = entry["id"]
            requirement = catalog[identifier]
            short_text = cell(requirement["clause"] or requirement["text"])
            if entry["modality"] in {"mandatory", "recommended", "evaluation"}:
                mandatory.append(
                    f"| [{identifier}](docs/REQUIREMENTS_MAPPING.md#{identifier.lower()}) | "
                    f"{short_text} | {entry['status']} |"
                )
            implementation = entry["source_implementation_paths"]
            verdict = f"**{entry['status']}** · {cell(entry['evidence_class'])}<br>{cell(entry['scope'])}"
            fields = (
                f'<a id="{identifier.lower()}"></a>{identifier}',
                f"{short_text}<br>({entry['modality']})",
                ", ".join(map(link_path, implementation)) or "—",
                tests_for(requirement, implementation, imports),
                evidence_for(entry),
                verdict,
            )
            lines.append("| " + " | ".join(fields) + " |")
    summary.append(
        f"| **Total** | **{len(entries)}** | "
        + " | ".join(f"**{ledger['counts'][status]}**" for status in STATUSES) + " |"
    )
    return "\n".join(lines) + "\n", "\n".join(summary), "\n".join(mandatory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--summary", action="store_true", help="print the summary table")
    modes.add_argument("--mandatory", action="store_true", help="print the mandatory and evaluation rows")
    modes.add_argument("--check", action="store_true", help="check that the full mapping is up to date")
    args = parser.parse_args()
    mapping, summary, mandatory = generate()
    if args.summary:
        print(summary)
    elif args.mandatory:
        print(mandatory)
    elif args.check:
        if OUTPUT.read_text(encoding="utf-8") != mapping:
            parser.exit(1, "Requirement mapping is out of date.\n")
    else:
        OUTPUT.write_text(mapping, encoding="utf-8")


if __name__ == "__main__":
    main()
