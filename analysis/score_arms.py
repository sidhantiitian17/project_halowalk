#!/usr/bin/env python3
"""Emit comparable per-run metrics as JSON. Reads results/raw without changing it."""

import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import analyze
else:
    import analyze


class ArmRun(analyze.Run):
    def telemetry(self):
        if self.cfg == "C2U":
            if "tel" not in self._cache:
                self._cache["tel"] = self.upstream_telemetry()
            return self._cache["tel"]
        if self.cfg == "C1L" and self.scn == "S3":
            rate = analyze.fnum(self.meta.get("static_cake", {}).get("rate_dl_kbps"))
            if rate and self.t("end") is not None:
                return {"t": analyze.np.array([self.t("end")]), "r_dl": analyze.np.array([rate / 1000])}
        return super().telemetry()

    def upstream_telemetry(self):
        log = self.meta.get("cake_autorate", {}).get("log_file")
        if not log or Path(log).name != log:
            return None
        rows = []
        # The latest rotation, if any, is kept alongside the active upstream log.
        for filename in (log + ".old", log):
            path = Path(self.f(filename))
            if not path.is_file():
                continue
            with path.open(errors="replace") as stream:
                for line in stream:
                    if not line.startswith("SUMMARY;"):
                        continue
                    fields = line.split(";")
                    if len(fields) != 13:
                        continue
                    t, dl, ul = map(analyze.fnum, (fields[2], fields[-2], fields[-1]))
                    if t is not None and dl and ul and min(dl, ul) > 0:
                        rows.append((t, dl / 1000, ul / 1000))
        if rows:
            return dict(zip(("t", "r_dl", "r_ul"), analyze.np.asarray(sorted(rows)).T))
        return None


def score_run(run, harness):
    iperf = run.iperf()
    score = {"rep": run.rep, "bulk_goodput_mbps": iperf["mean_mbps"] if iperf else None}
    flow = "game" if run.scn == "S3" else "call"
    score[flow] = analyze.call_metrics(run, flow, harness)
    if run.scn == "S2":
        metrics = analyze.s2_metrics(run, harness)
        if metrics and run.cfg == "C1L":
            metrics["t_adapt_note"] = "fixed oracle-low CAKE rate"
        elif metrics and run.cfg == "C2U":
            if metrics["rate_source"]:
                metrics["rate_source"] = "cake-autorate SUMMARY reported shaper rate"
            else:
                metrics["t_adapt_note"] = "no cake-autorate SUMMARY samples"
        score["capacity_step"] = metrics
    elif run.scn == "S3":
        metrics = analyze.s3_metrics(run, harness)
        if run.cfg in ("C1L", "C2U") and "R_src" in metrics:
            if metrics["R_src"].startswith("median telemetry"):
                metrics["R_src"] = ("meta.static_cake" if run.cfg == "C1L" else
                                    "median cake-autorate SUMMARY reported shaper rate")
            else:
                # The legacy fallback assumes a plan-rate shaper, which these arms do not use.
                for key in ("jain", "x", "share", "R", "demand", "game_down_mbps"):
                    metrics.pop(key, None)
                metrics["R_src"] = "missing shaper evidence in the load window"
        score["tv"] = {key: value for key, value in metrics.items() if key != "game"}
    elif run.scn == "S4":
        score["intent_lease"] = analyze.s4_metrics(run)
    elif run.scn == "S5":
        score["override"] = analyze.s5_metrics(run)
    elif run.scn == "S6":
        score["rollback"] = analyze.s6_metrics(run)
    elif run.scn == "CPU":
        score["cpu"] = run.meta.get("cpu")
    elif run.scn.startswith("EST") and run.cfg in ("C2", "C3", "C4") and analyze.est_valid(run):
        score["estimation"] = analyze.est_metrics(run)
    return score


def score_arms(root):
    harness = analyze.parse_harness(str(root))
    scores = {}
    for found in analyze.discover(str(root / "results" / "raw")):
        if found.cfg not in (*analyze.CONFIGS, "C1L", "C2U"):
            continue
        run = ArmRun(found.path, found.scn, found.cfg, found.rep)
        if run.scn == "S2X":
            run.scn = "S2"  # S2X uses the same timing and windows with different rates.
        scores.setdefault(found.scn, {}).setdefault(run.cfg, []).append(score_run(run, harness))
    return analyze.sanitize(scores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    print(json.dumps(score_arms(args.root), indent=2, allow_nan=False))
    for message in analyze.NOTES:
        print(message, file=sys.stderr)


if __name__ == "__main__":
    main()
