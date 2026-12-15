#!/usr/bin/env python3
"""Build the evidence data the HALO-Walk UI shows (ui/src/data/evidence.json).

Every number on the homepage and in the dashboard's Experiments page comes from this file, and every claim here is
checked against the repository: the `quote` must appear verbatim in `file`. A missing quote fails the build, so a
number cannot drift from its source. Recorded replays (flow table, controller events) are copied from archived run
files, never synthesised.

Usage: python3 scripts/build_ui_evidence.py [--check]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ui" / "src" / "data" / "evidence.json"
REPO_URL = "https://github.com/sidhantiitian17/project_halowalk/blob/main/"

FR = "FINAL_REPORT.md"
EMU, NAT, HYB, PHY = "emulation", "native", "hybrid", "physical"
REG, POST = "registered", "post-hoc"

# id, label, value, unit, environment, status, n, revision, file, quote (must appear verbatim in file)
CLAIMS = [
    # S1: call during a bulk download (illustrative use case 1)
    ("s1_fifo", "S1 added call p99, FIFO (no QoS)", 599.57, "ms", EMU, REG, "paired seed blocks", "f0749ea", FR,
     "FIFO **599.57 ms** → static CAKE **1.16 ms** → HALO **1.09 ms**"),
    ("s1_cake", "S1 added call p99, static CAKE", 1.16, "ms", EMU, REG, "paired seed blocks", "f0749ea", FR,
     "FIFO **599.57 ms** → static CAKE **1.16 ms** → HALO **1.09 ms**"),
    ("s1_halo", "S1 added call p99, HALO (C3)", 1.09, "ms", EMU, REG, "paired seed blocks", "f0749ea", FR,
     "FIFO **599.57 ms** → static CAKE **1.16 ms** → HALO **1.09 ms**"),
    ("s1_jitter_fifo", "S1 call jitter, FIFO", 0.7434, "ms", EMU, REG, "paired seed blocks", "f0749ea", FR, "jitter 0.7434 → 0.3294 ms"),
    ("s1_jitter_halo", "S1 call jitter, HALO", 0.3294, "ms", EMU, REG, "paired seed blocks", "f0749ea", FR, "jitter 0.7434 → 0.3294 ms"),
    ("s1_loss_fifo", "S1 loss under load, FIFO", 0.594, "%", EMU, REG, "paired seed blocks", "f0749ea", FR, "load loss 0.594 % → **0 %**"),
    ("s1_loss_halo", "S1 loss under load, HALO", 0, "%", EMU, REG, "paired seed blocks", "f0749ea", FR, "load loss 0.594 % → **0 %**"),
    ("s1_hardened", "S1 call p99 on hardened code", 12.2, "ms", EMU, POST, "1", "adaa3f1", FR, "S1 call p99 was 12.2 ms"),
    # S2X: capacity drop 100 -> 20 Mbit/s (illustrative use case 2)
    ("s2x_cake", "S2X low-phase call p99, static CAKE", 599.46, "ms", EMU, REG, "12", "f0749ea", FR, "**599.46 ms** with static CAKE"),
    ("s2x_autorate", "S2X low-phase call p99, cake-autorate", 132.53, "ms", EMU, REG, "12", "f0749ea", FR, "**132.53 ms** with cake-autorate"),
    ("s2x_halo", "S2X low-phase call p99, HALO", 101.31, "ms", EMU, REG, "12", "f0749ea", FR, "**101.31 ms** with HALO"),
    ("s2x_bulk_halo", "S2X bulk goodput, HALO", 51.6, "Mbit/s", EMU, REG, "12", "f0749ea", FR, "bulk goodput: 51.6"),
    ("s2x_bulk_cake", "S2X bulk goodput, static CAKE", 66.2, "Mbit/s", EMU, REG, "12", "f0749ea", FR, "vs 66.2 (static)"),
    ("s2x_bulk_autorate", "S2X bulk goodput, cake-autorate", 60.5, "Mbit/s", EMU, REG, "12", "f0749ea", FR, "60.5 (cake-autorate)"),
    # Hybrid: real phone, real Wi-Fi, emulated WAN bottleneck
    ("hyb_off", "Hybrid (earlier cohort) download echo p95, unshaped", 862, "ms", HYB, REG, "3 per arm", "f0749ea", FR, "81 / 840 / 862 ms download p95"),
    ("hyb_cake", "Hybrid (earlier cohort) download echo p95, static CAKE at plan rate", 840, "ms", HYB, REG, "3 per arm", "f0749ea", FR, "81 / 840 / 862 ms download p95"),
    ("hyb_halo", "Hybrid (earlier cohort) download echo p95, HALO", 81, "ms", HYB, REG, "3 per arm", "f0749ea", FR, "81 / 840 / 862 ms download p95"),
    ("hyb2_off", "Hybrid (latest cohort) download echo p95, unshaped", 847.38, "ms", HYB, POST, "3 per arm", "20261207T112945", FR, "842.67 ms with static CAKE and 847.38 ms unshaped"),
    ("hyb2_cake", "Hybrid (latest cohort) download echo p95, static CAKE at plan rate", 842.67, "ms", HYB, POST, "3 per arm", "20261207T112945", FR, "842.67 ms with static CAKE and 847.38 ms unshaped"),
    ("hyb2_halo", "Hybrid (latest cohort) download echo p95, HALO", 70.88, "ms", HYB, POST, "3 per arm", "20261207T112945", FR, "**70.88 ms with HALO**"),
    # S3B: three TVs + gaming (illustrative use case 3)
    ("s3b_fifo", "S3B game p95, FIFO", "≈ 600", "ms", EMU, POST, "2 per arm", "post-hoc", FR, "| FIFO | ≈ 600 | 0 | none |"),
    ("s3b_cake", "S3B game p95, static CAKE", "12–17", "ms", EMU, POST, "2 per arm", "post-hoc", FR, "| Static CAKE | 12–17 | 0 | none |"),
    ("s3b_halo", "S3B game p95, HALO", "12–17", "ms", EMU, POST, "2 per arm", "post-hoc", FR, "| HALO | 12–17 | 0 | none |"),
    # Adaptation, stability
    ("m4_100_20", "Adaptation time 100→20 Mbit/s (median; Team-defined target 2 s)", 1.6, "s", EMU, REG, "registered", "f0749ea", FR, "Median **1.6 s** at 100→20 Mbit/s"),
    ("m4_50_10", "Adaptation time 50→10 Mbit/s (median; Team-defined target 2 s)", 2.4, "s", EMU, REG, "registered", "f0749ea", FR, "**2.4 s** at 50→10 Mbit/s"),
    ("m4_recovery", "Recovery after capacity returns", "≈ 15", "s", EMU, REG, "registered", "f0749ea", FR, "recovery ≈ 15 s"),
    ("g6_changes", "G6 download-rate changes per minute below plan rate (Team-defined bound 12)", 24.0, "/min", EMU, POST, "3", "post-hoc", "docs/evidence/g6-stability/README.md", "18.7–24.0 changes/min"),
    # Estimator accuracy
    ("est_10", "Estimator median error at 10 Mbit/s", 0.43, "%", EMU, REG, "fixed-rate links", "f0749ea", FR, "**0.43 % / 0.17 % / 0.062 % / 0.038 %**"),
    ("est_20", "Estimator median error at 20 Mbit/s", 0.17, "%", EMU, REG, "fixed-rate links", "f0749ea", FR, "**0.43 % / 0.17 % / 0.062 % / 0.038 %**"),
    ("est_50", "Estimator median error at 50 Mbit/s", 0.062, "%", EMU, REG, "fixed-rate links", "f0749ea", FR, "**0.43 % / 0.17 % / 0.062 % / 0.038 %**"),
    ("est_100", "Estimator median error at 100 Mbit/s", 0.038, "%", EMU, REG, "fixed-rate links", "f0749ea", FR, "**0.43 % / 0.17 % / 0.062 % / 0.038 %**"),
    # Safety
    ("rollback_detect", "Bad change detected and rolled back", 1.52, "s", EMU, POST, "3", "follow-up", FR, "regression detected in **1.52 s**"),
    ("safe_reg", "SAFE state reached, registered experiment (median)", 0.077, "s", EMU, REG, "12", "f0749ea", FR, "registered experiment 0.077 s (median)"),
    ("safe_reach", "SAFE state reached, follow-up experiment (upper bound)", 0.05, "s", EMU, POST, "3", "follow-up", FR, "SAFE in **0.04–0.05 s**"),
    # CPU
    ("m12", "Controller CPU (registered, % of one core)", 0.3748, "%", EMU, REG, "registered", "f0749ea", FR, "**0.3748 %** of one core (median)"),
    ("m12_hardened", "Controller CPU on hardened code", 0.45, "%", EMU, POST, "1", "adaa3f1", FR, "Controller CPU was 0.45 % of one core."),
    ("cpu_s1_inc", "Total gateway CPU increment over static CAKE, S1", 1.0, "% core", EMU, POST, "3 per arm", "post-hoc", FR, "| S1 (15.9 Mbit/s) | 16.63 → 17.66 | **+1.0**"),
    ("cpu_s9_inc", "Total gateway CPU increment over static CAKE, S9", 3.9, "% core", EMU, POST, "3 per arm", "post-hoc", FR, "| S9 (≈ 41.5 Mbit/s) | 27.74 → 31.69 | **+3.9**"),
    # Classification
    ("cls_heur_old", "Heuristic classifier macro-F1 (before)", 0.4855, "", EMU, POST, "628 flows", "post-hoc", FR, "Macro-F1 improved from **0.4855 to 0.5701**"),
    ("cls_heur", "Heuristic classifier macro-F1 (shipped)", 0.5701, "", EMU, POST, "628 flows", "post-hoc", FR, "Macro-F1 improved from **0.4855 to 0.5701**"),
    ("cls_ml", "ML (XGBoost) macro-F1 offline", 0.9333, "", EMU, REG, "offline", "f0749ea", FR, "macro-F1 **0.9333** vs **0.4798**"),
    ("cls_correct", "Correction latency, wrong class → Voice tin", 1.006, "s", EMU, POST, "3", "post-hoc", "docs/evidence/g4-correction/README.md", "| 1.006 s |"),
    # Fairness / starvation / IPv6
    ("g5_min", "Lowest victim bulk goodput under max priority use (floor 2.0)", 3.14, "Mbit/s", EMU, POST, "6", "post-hoc", "docs/evidence/g5-starvation/README.md", "| r1404 | IPv6 | 3.14 / 9.82 Mbit/s |".replace(" Mbit/s |", " |")),
    ("s7_fifo", "IPv6 S7 added call p99, FIFO", 599.53, "ms", EMU, POST, "3 per arm", "post-hoc", "docs/evidence/ipv6-s7/README.md", "| C0 (FIFO) | 599.49 | 599.53 | 599.53 | **599.53** |"),
    ("s7_cake", "IPv6 S7 added call p99, static CAKE", 1.15, "ms", EMU, POST, "3 per arm", "post-hoc", "docs/evidence/ipv6-s7/README.md", "| C1 (static CAKE) | 1.18 | 1.15 | 1.10 | **1.15** |"),
    ("s7_halo", "IPv6 S7 added call p99, HALO", 1.10, "ms", EMU, POST, "3 per arm", "post-hoc", "docs/evidence/ipv6-s7/README.md", "| C3 (HALO) | 1.10 | 1.16 | 1.06 | **1.10** |"),
    # Intent
    ("s8_none", "S8 whole-call p99, no intent", 11.19, "ms", EMU, POST, "6 per arm", "post-hoc", FR, "| no intent | 11.19 | 11.19 | 16.44 |"),
    ("s8_auto", "S8 whole-call p99, auto-detected intent", 11.14, "ms", EMU, POST, "6 per arm", "post-hoc", FR, "| auto-detect | 11.13 | 11.14 | 16.44 |"),
    ("laya_rules", "Intent parser action accuracy, rules", 0.749, "", EMU, POST, "227 utterances", "post-hoc", FR, "| Action accuracy | **0.749** | 0.405 |"),
    ("laya_llm", "Intent parser action accuracy, Laya", 0.405, "", EMU, POST, "227 utterances", "post-hoc", FR, "| Action accuracy | **0.749** | 0.405 |"),
    # Requirements
    ("req_mand", "Mandatory clauses VERIFIED (of 77)", 45, "", EMU, POST, "ledger", "main", FR, "| Mandatory (77) | 45 | 9 | 23 | — | — |"),
    ("req_eval", "Evaluation criteria reported as MEASURED (of 17)", 17, "", EMU, POST, "ledger", "main", FR, "| Evaluation (17) | — | — | — | 17 | — |"),
]

FACTS = {  # short verified statements used as captions (quote must appear verbatim)
    "capture": (FR, "bounded header prefixes only (24/28/64-byte IPv4 copies, 58-byte IPv6)"),
    "verify_rule": (FR, "Only a measured NEUTRAL or\n   IMPROVED result is committed as last-known-good."),
    "lease_timeout": (FR, "its\n   kernel timeout is `max(1, TTL − 1)` s, so a lease can end up to 1 s early but never late."),
    "slew": (FR, "limits slew (≤ 6 changes per minute)"),
    "ml_no_gain": (FR, "The ML classifier is better offline but showed **no live gain**, so the heuristic ships."),
    "s3_tv": (FR, "TV fairness inconclusive"),
    "s9": (FR, "6 trials met all 7 Team-defined household activity thresholds concurrently"),
    "physical": (FR, "**No QoS-benefit claim is made:**"),
    "hybrid_history": (FR, "Cleanup order fixed. 2026-12-07 cohort: 9/9 trials, campaign COMPLETE"),
    "s8": (FR, "the intent layer gave no practically meaningful latency benefit over C3 alone (≤ 0.1 ms)"),
    "laya": (FR, "Laya is an optional multilingual front end, not a QoS improvement."),
    "m4_cause": (FR, "The cause: the gateway shapes downloads after the access queue"),
    "g5": ("docs/evidence/g5-starvation/README.md", "**PASS, 6/6**"),
    "g6": ("docs/evidence/g6-stability/README.md", "internal bound ≤ 12/min not met"),
}


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _replays():
    """Archived run files the dashboard's RECORDED mode replays (copied, not synthesised)."""
    flows_src = "docs/evidence/ipv6-s7/raw/S7/C3/r1313/flows.json"
    flows = json.loads(_read(flows_src))
    rows = [{"proto": f["key"][0], "device": f["key"][1], "cls": f.get("cls"), "p": f.get("p"),
             "abstain": f.get("abstain"), "tin": f.get("tin"), "override": f.get("override"),
             "rate_dn": f.get("rate_dn")} for f in flows.get("flows", [])]   # remote endpoints dropped on purpose

    ev_src = "docs/evidence/g6-stability/raw/G6L/C3/r1501/ctl/events.jsonl"
    events, rates, t0 = [], [], None
    for line in _read(ev_src).splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("kind") == "start":
            t0 = e.get("t")
            continue
        if t0 is None:
            continue
        t = round(e.get("t", t0) - t0, 2)
        if e.get("kind") == "rate":
            rates.append({"t": t, "dir": e.get("dir"), "old": e.get("old"), "new": e.get("new"), "why": e.get("why")})
        if e.get("kind") in ("rate", "commit", "rollback", "safe_state", "degraded", "voice_to_video", "video_to_voice"):
            events.append({"t": t, "kind": e.get("kind"), "dir": e.get("dir"), "why": e.get("why") or e.get("lkg"),
                           "new": e.get("new")})
    meta = json.loads(_read("docs/evidence/g6-stability/raw/G6L/C3/r1501/meta.json"))
    steps = [{"t": round(e["t"] - t0, 2), "down": e["down"], "up": e["up"]}
             for e in meta.get("events", []) if e.get("name") == "capacity_step" and t0 is not None]
    return {
        "capacity": {"source": "docs/evidence/g6-stability/raw/G6L/C3/r1501/meta.json", "environment": EMU,
                     "status": POST, "run": "G6L/C3/r1501", "rows": steps},
        "flows": {"source": flows_src, "environment": EMU, "status": POST, "run": "S7/C3/r1313", "rows": rows},
        "rates": {"source": ev_src, "environment": EMU, "status": POST, "run": "G6L/C3/r1501",
                  "rows": [r for r in rates if r["dir"] == "dl"]},
        "events": {"source": ev_src, "environment": EMU, "status": POST, "run": "G6L/C3/r1501", "rows": events[-60:]},
    }


def _requirements():
    """Every official Case Study 3 requirement with its reconciled status (same sources as docs/REQUIREMENTS_MAPPING.md)."""
    reg = {r["id"]: r for r in json.loads(_read("research/requirements/requirements.json"))["requirements"]}
    ledger = json.loads(_read("research/requirements/REQUIREMENT_STATUS.json"))
    rows = []
    for e in ledger["requirements"]:
        r = reg[e["id"]]
        src = r.get("source") or {}
        rows.append({"id": e["id"], "parent": e["parent"], "text": r.get("clause") or r["text"],
                     "section": src.get("section") or "", "page": src.get("page"), "modality": e["modality"],
                     "status": e["status"], "evidence_class": e.get("evidence_class") or "", "scope": e.get("scope") or "",
                     "implementation": e.get("source_implementation_paths") or [],
                     "mapping": "docs/REQUIREMENTS_MAPPING.md#" + e["id"].lower()})
    assert len(rows) == len(reg), "ledger and registry disagree"
    return {"source": "research/requirements/REQUIREMENT_STATUS.json", "counts": ledger["counts"], "rows": rows}


def build():
    errors, claims, facts = [], {}, {}
    cache = {}
    for cid, label, value, unit, env, status, n, rev, rel, quote in CLAIMS:
        text = cache.setdefault(rel, _read(rel))
        if quote not in text:
            errors.append(f"{cid}: quote not found in {rel}: {quote!r}")
        claims[cid] = {"label": label, "value": value, "unit": unit, "environment": env, "status": status, "n": n,
                       "revision": rev, "source": rel, "url": REPO_URL + rel, "quote": quote}
    for fid, (rel, quote) in FACTS.items():
        text = cache.setdefault(rel, _read(rel))
        if quote not in text:
            errors.append(f"fact {fid}: quote not found in {rel}")
        facts[fid] = {"text": " ".join(quote.replace("*", "").replace("`", "").split()), "source": rel, "url": REPO_URL + rel}
    return errors, {"generated_by": "scripts/build_ui_evidence.py", "repo": REPO_URL, "claims": claims, "facts": facts,
                    "replays": _replays(), "requirements": _requirements()}


def main():
    errors, data = build()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print(f"{OUT.relative_to(ROOT)} is stale: run scripts/build_ui_evidence.py", file=sys.stderr)
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(data['claims'])} claims, {len(data['facts'])} facts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
