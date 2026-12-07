#!/usr/bin/env python3
"""Post-hoc replay of the historical heuristic and the C3 controller on DATAGEN."""
import argparse
import hashlib
import json
import sys
import tempfile
import threading
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analysis import train_classifier as historical
from halo import controller, policy


def replay(flows, link, state_dir):
    """Replay each session in one controller with an in-memory nft backend."""
    ctl = controller.Ctl.__new__(controller.Ctl)
    ctl.a = SimpleNamespace(classifier="heur", voice_envelope=6.0)
    ctl.flows, ctl.flock, ctl.wake = {}, threading.Lock(), threading.Event()
    ctl._ovr_cache = ctl._flows_json = (None, None)
    ctl.model = ctl.raw = None
    ctl.promote_p = historical.PROMOTE_P
    ctl.lim = policy.Limits(r_max_dl=link[0], r_max_ul=link[1])
    ctl.enf = SimpleNamespace(rate={controller.LAN: 0.95 * link[0], controller.WAN: 0.95 * link[1]},
                              nft_batch=lambda lines: None)

    def event(kind, **detail):
        if kind == "nft_error":
            raise RuntimeError(detail["err"])

    ctl.event = event
    events = defaultdict(list)
    end = {}
    for raw in flows:
        flow = historical.mask_request(raw)
        key = flow["key"]
        # The historical loader retains the first packet timestamp, but the export
        # gives only delta durations, with no timestamp for the initial CT poll.
        now = flow["pkts"][0][0] + 1.0
        for t, size, ttl in flow["pkts"]:
            events[t].append((key, (size, ttl)))
        for window in flow["bins"]:
            now += window[0]
            events[now].append((key, window))
        end[key] = max(now, flow["pkts"][-1][0])

    observed, requested_voice, marked_voice = {}, set(), set()
    with patch.object(controller, "STATE_DIR", str(state_dir)), patch.object(controller, "HEUR_SIZE_ACTS", False):
        for now, updates in sorted(events.items()):
            for key, data in updates:
                if len(data) == 2:
                    ctl.record_sample(now, (key, *data))
                else:
                    f = ctl.flows[key]
                    dt, ub, db, *_ = data
                    if hasattr(ctl, "record_window"):
                        ctl.record_window(f, data, now)
                    else:  # Pre-W32 controller kept the accounting inline in poll_conntrack.
                        f["bins"].append(data)
                        f["win"], f["win_n"] = data, len(f["bins"])
                        f["rate"] = (ub * 8 / dt / 1e6, db * 8 / dt / 1e6)
                        if ub or db:
                            f["seen"] = now
                    f["tot"] = (f["tot"][0] + ub, f["tot"][1] + db)
            ctl.classify(now)
            for key, f in ctl.flows.items():
                if key in observed:
                    continue
                if policy.tin_for(f["cls"], f["p"], f["abstain"], ctl.promote_p) == 4:
                    requested_voice.add(key)
                if f["tin"] == 4:
                    marked_voice.add(key)
                if now == end[key]:
                    observed[key] = f["cls"], f["abstain"]
    return [(observed[f["key"]], f["key"] in requested_voice, f["key"] in marked_voice) for f in flows]


def score(flows, decisions):
    truth = [historical.CI[f["cls"]] for f in flows]
    predicted = [historical.CI[cls if not abstain else "other"] for (cls, abstain), _, _ in decisions]
    metrics = historical.cls_metrics(truth, predicted)
    non_interactive = [row for f, row in zip(flows, decisions) if f["cls"] not in policy.INTERACTIVE]
    metrics["abstentions"] = sum(abstain for (_, abstain), _, _ in decisions)
    metrics["abstention_rate"] = metrics["abstentions"] / len(decisions)
    metrics["voice"] = {
        "n_non_interactive": len(non_interactive),
        "wrongful_requested": sum(requested for _, requested, _ in non_interactive),
        "wrongful_marked": sum(marked for _, _, marked in non_interactive),
        "interactive_marked": sum(marked for _, _, marked in decisions) - sum(marked for _, _, marked in non_interactive),
    }
    return metrics


def replay_hash(data_sha256, links):
    """Hash the historical corpus digest and the per-batch link rates used by replay."""
    inputs = json.dumps({"data_sha256": data_sha256, "links_mbps": links}, sort_keys=True, allow_nan=False)
    return hashlib.sha256(inputs.encode()).hexdigest()


def evaluate(corpus, state_dir):
    flows, batches, skipped = historical.load(corpus, include_debug=False)
    flows = [flow for flow in flows if len(flow["bins"]) >= 2]  # published h=2 population
    if len(batches) < 5:
        raise ValueError(f"{corpus} needs at least five complete labelled DATAGEN batches")
    links = {b["batch"]: b["link"] for b in batches}
    groups = np.asarray([f["batch"] for f in flows])
    masked = [historical.mask_request(f) for f in flows]
    all_offline, all_runtime, folds = [], [], []
    for train, test in GroupKFold(n_splits=5).split(flows, groups=groups):
        train_groups, test_groups = set(groups[train]), set(groups[test])
        assert train_groups.isdisjoint(test_groups)
        # Rules have no fitted parameters. Keeping each test session intact also
        # preserves its competing flows for the controller's Voice-share shield.
        offline, runtime = {}, {}
        for i, (cls, p, abstain) in zip(test, historical.heuristic_preds(masked, test)):
            voice = policy.tin_for(cls, p, abstain, historical.PROMOTE_P) == 4
            offline[i] = (cls, abstain), voice, voice
        for batch in sorted(test_groups):
            idx = [i for i in test if groups[i] == batch]
            session = [flows[i] for i in idx]
            runtime.update(zip(idx, replay(session, links[batch], state_dir)))
        held_out = [flows[i] for i in test]
        a, b = [offline[i] for i in test], [runtime[i] for i in test]
        all_offline.extend(zip(held_out, a))
        all_runtime.extend(zip(held_out, b))
        folds.append({"test_batches": sorted(test_groups), "offline": score(held_out, a), "c3": score(held_out, b)})
    data_sha256 = historical.data_hash(corpus, links)
    return {
        "label": "post-hoc",
        "data_sha256": data_sha256,
        "replay_sha256": replay_hash(data_sha256, links),
        "input": "results/raw/DATAGEN/C2",
        "request_mask": "historical mask_request (first short upstream TCP payload sample)",
        "skipped": skipped,
        "folds": folds,
        "offline": score(*zip(*all_offline)),
        "c3": score(*zip(*all_runtime)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-root", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix=".replay-", dir=args.out.resolve().parent) as state:
        result = evaluate(args.corpus_root, Path(state))
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
