#!/usr/bin/env python3
"""POST-HOC scorer for G4C (scenarios/run.py G4C C3 REP): operator correction of an elephant-rule misclassification.
Read-only on run artifacts; not part of the pre-registered analysis.

  python3 experiments/g4-correction/score.py RUN_DIR [RUN_DIR ...] [--out results.json]

RUN_DIR is <raw>/G4C/C3/rNN (or a raw/ directory; every directory with a meta.json holding "g4c" is scored).
Files read: meta.json -> g4c {flow, override{request,t_post,t_ret,status,body}, expires_at, t_corrected,
voice_pkts_before_after, t_expired, heur_size_acts}; flows_misclassified.json, flows_corrected.json,
flows_expired.json (copies of /run/halo/flows.json).

Criteria (all three required for overall PASS):
  a  flows_misclassified.json holds the tcp/443 stream after > 8 MB, and the live controller did not identify it as a
     call (cls != "call" and tin != "Voice").
  b  override POST answered 200 with applied true; flows_corrected.json shows that exact flow with tin == "Voice" and
     override == "call"; correction latency = t_corrected - override t_ret <= 2.0 s (t_corrected is the harness
     poll time, 50 ms cadence); Voice-tin packet counter (tc -s, lan0 = download direction) increased.
  c  flows_expired.json shows that flow with override null and tin != "Voice" (back to the classifier decision).
"""
import argparse, json, sys
from pathlib import Path

LATENCY_MAX_S = 2.0


def _load(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def _flow(doc, key):
    for f in (doc or {}).get("flows", []):
        if f.get("key") == key:
            return f
    return None


def score_run(run):
    run = Path(run)
    meta = _load(run / "meta.json") or {}
    g = meta.get("g4c") or {}
    key = g.get("flow")
    res = {"run": str(run), "heur_size_acts": g.get("heur_size_acts"), "flow": key, "failure": g.get("failure")}
    # (a)
    mis = _load(run / "flows_misclassified.json")
    f = _flow(mis, key) if key else None
    res["a"] = {"pass": bool(f and f.get("cls") != "call" and f.get("tin") != "Voice" and key[0] == "tcp" and key[4] == 443),
                "cls": f and f.get("cls"), "tin": f and f.get("tin")}
    # (b)
    ov = g.get("override") or {}
    cor = _load(run / "flows_corrected.json")
    fc = _flow(cor, key) if key else None
    t_ret, t_cor = ov.get("t_ret"), g.get("t_corrected")
    lat = round(t_cor - t_ret, 3) if t_ret is not None and t_cor is not None else None
    try:
        applied = bool(json.loads(ov.get("body") or "{}").get("applied"))
    except (ValueError, AttributeError):
        applied = False
    ba = g.get("voice_pkts_before_after") or [None, None]
    inc = ba[1] - ba[0] if None not in ba else None
    reqf = (ov.get("request") or {}).get("flow")
    sub = {"override_status_200_applied": ov.get("status") == 200 and applied,
           "override_targets_misclassified_flow": reqf == key and key is not None,
           "voice_and_override_call": bool(fc and fc.get("tin") == "Voice" and fc.get("override") == "call"),
           "latency_le_2s": lat is not None and lat <= LATENCY_MAX_S,
           "voice_counter_increased": inc is not None and inc > 0}
    res["b"] = {"pass": all(sub.values()), **sub, "latency_s": lat, "voice_pkts_before_after": ba,
                "voice_pkts_increase": inc, "post_to_response_s":
                    round(ov["t_ret"] - ov["t_post"], 3) if ov.get("t_ret") and ov.get("t_post") else None}
    # (c)
    exp = _load(run / "flows_expired.json")
    fe = _flow(exp, key) if key else None
    t_exp, exp_at = g.get("t_expired"), g.get("expires_at")
    res["c"] = {"pass": bool(fe and fe.get("override") is None and fe.get("tin") != "Voice"),
                "tin": fe and fe.get("tin"), "cls": fe and fe.get("cls"),
                "seconds_after_expires_at": round(t_exp - exp_at, 3) if t_exp and exp_at else None}
    res["overall"] = "PASS" if all(res[k]["pass"] for k in "abc") else "FAIL"
    return res


def find_runs(paths):
    out = []
    for p in map(Path, paths):
        cands = [p] if (p / "meta.json").is_file() else sorted(q.parent for q in p.rglob("meta.json"))
        out += [c for c in cands if "g4c" in (_load(c / "meta.json") or {})]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    results = [score_run(r) for r in find_runs(a.runs)]
    for r in results:
        print("%s  a=%s b=%s c=%s  latency=%s s  voice_pkts+=%s  -> %s" % (
            r["run"], *("PASS" if r[k]["pass"] else "FAIL" for k in "abc"), r["b"]["latency_s"],
            r["b"]["voice_pkts_increase"], r["overall"]))
    print("overall: %d/%d runs PASS" % (sum(r["overall"] == "PASS" for r in results), len(results)))
    if a.out:
        Path(a.out).write_text(json.dumps(results, indent=1))
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
