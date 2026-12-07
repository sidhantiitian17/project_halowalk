"""Post-hoc demo benchmark: parser output vs a small hand-labelled utterance file.

Fields compared: action, class (where the gold has one), duration (non-"none" items), target. The brief's target of
>= 200 labelled utterances is PENDING: data/nl_utterances.jsonl is a starter set written by the implementer, not an
independent test set. Nothing here measures any QoS effect.
"""
import argparse, json, os, statistics, sys, time
from collections import defaultdict

from .rules import RulesParser

LABELS = ["Rahul laptop", "Kids tablet", "Living room TV"]
DATA = os.path.join(os.path.dirname(__file__), "data", "nl_utterances.jsonl")
GATE = 0.8


def load(path=DATA):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def evaluate(parser, rows):
    n = len(rows)
    agg = defaultdict(int)
    by_cat = defaultdict(lambda: [0, 0])
    latencies = []
    for r in rows:
        t0 = time.perf_counter()
        p = parser.parse(r["text"], LABELS)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        g = r["gold"]
        act = p.action == g["action"]
        cls = g["cls"] is None or p.cls == g["cls"]
        dur = g["action"] == "none" or p.duration_s == g["duration_s"]
        tgt = g["action"] == "none" or p.target == g["target"]
        exact = act and (g["action"] == "none" or (cls and dur and tgt))
        agg["action"] += act
        agg["exact"] += exact
        if g["cls"] is not None:
            agg["cls_n"] += 1
            agg["cls"] += p.cls == g["cls"]
        if g["action"] != "none":
            agg["fields_n"] += 1
            agg["duration"] += dur
            agg["target"] += tgt
        confident = p.action != "none" and p.confidence >= GATE
        agg["applied_without_confirm"] += confident
        agg["silent_wrong"] += confident and not exact                 # applied silently AND wrong
        agg["unsafe_none"] += confident and g["action"] == "none"      # not a request at all, yet applied
        agg["confirm"] += p.action != "none" and p.confidence < GATE
        if g["action"] != "none" and p.action != "none":      # a request the parser acted on: which device, how long
            agg["acted"] += 1
            agg["wrong_device"] += p.target != g["target"]
            agg["wrong_duration"] += p.duration_s != g["duration_s"]
        if g["action"] == "none":
            agg["none_n"] += 1
            agg["abstain"] += p.action == "none"               # abstain = no action
            agg["abstain_or_confirm"] += p.action == "none" or p.confidence < GATE
        by_cat[r["category"]][0] += act
        by_cat[r["category"]][1] += 1
    return {
        "parser": parser.name, "n": n, "action_acc": agg["action"] / n, "exact_acc": agg["exact"] / n,
        "class_acc": agg["cls"] / agg["cls_n"], "duration_acc": agg["duration"] / agg["fields_n"],
        "target_acc": agg["target"] / agg["fields_n"], "applied_without_confirm": agg["applied_without_confirm"],
        "silent_wrong_applies": agg["silent_wrong"], "unsafe_applies_on_non_requests": agg["unsafe_none"],
        "sent_to_confirm": agg["confirm"],
        "acted_on_requests": agg["acted"], "wrong_device_errors": agg["wrong_device"],
        "wrong_duration_errors": agg["wrong_duration"],
        "non_request_n": agg["none_n"], "correct_abstain": agg["abstain"],
        "correct_abstain_rate": agg["abstain"] / agg["none_n"] if agg["none_n"] else None,
        "abstain_or_confirm_on_non_requests": agg["abstain_or_confirm"],
        "latency_ms_median": statistics.median(latencies), "latency_ms_p95": sorted(latencies)[min(n - 1, int(0.95 * n))],
        "latency_note": "wall time of parser.parse per utterance on the benchmark host (no warm-up excluded); per-utterance list in latency_ms",
        "latency_ms": [round(x, 3) for x in latencies],
        "action_acc_by_category": {k: f"{a}/{t}" for k, (a, t) in sorted(by_cat.items())},
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--parser", choices=("rules", "laya"), default="rules")
    ap.add_argument("--data", default=DATA)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.parser == "laya":
        try:
            import laya  # noqa: F401
            from .laya_parser import LayaParser
            parser = LayaParser()
        except ImportError:
            print(json.dumps({"parser": "laya", "status": "not run: the laya package is not installed"}))
            return 2
    else:
        parser = RulesParser()
    result = evaluate(parser, load(a.data))
    text = json.dumps(result, ensure_ascii=False, indent=1)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
