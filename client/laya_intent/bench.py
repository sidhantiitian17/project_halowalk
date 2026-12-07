"""Post-hoc demo benchmark: parser output vs a small hand-labelled utterance file.

Fields compared: action, class (where the gold has one), duration (non-"none" items), target. The brief's target of
>= 200 labelled utterances is PENDING: data/nl_utterances.jsonl is a starter set written by the implementer, not an
independent test set. Nothing here measures any QoS effect.
"""
import argparse, json, os, sys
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
    for r in rows:
        g, p = r["gold"], parser.parse(r["text"], LABELS)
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
        by_cat[r["category"]][0] += act
        by_cat[r["category"]][1] += 1
    return {
        "parser": parser.name, "n": n, "action_acc": agg["action"] / n, "exact_acc": agg["exact"] / n,
        "class_acc": agg["cls"] / agg["cls_n"], "duration_acc": agg["duration"] / agg["fields_n"],
        "target_acc": agg["target"] / agg["fields_n"], "applied_without_confirm": agg["applied_without_confirm"],
        "silent_wrong_applies": agg["silent_wrong"], "unsafe_applies_on_non_requests": agg["unsafe_none"],
        "sent_to_confirm": agg["confirm"],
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
