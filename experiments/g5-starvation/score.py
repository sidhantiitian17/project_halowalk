#!/usr/bin/env python3
"""POST-HOC scorer for G5S (scenarios/run.py G5S C3 REP): priority-budget abuse cannot starve a Bulk-tin victim.
Read-only on run artifacts; not part of the pre-registered analysis.

  python3 experiments/g5-starvation/score.py RUN_DIR [RUN_DIR ...] [--out results.json]

Files read: meta.json -> g5s {family, link, grants[{status,body,t_ret,expires_at,device_ip}], rejections[{name,status,
body}], map}; bulk.json (victim iperf3 -J; reverse = download); override_map_polls.jsonl (nft -j list map inet halo
dev4|dev6, one line per poll: t, present = element addresses or null on a failed poll).

Criteria (setup is a precondition; all of setup, a, b, c required for overall PASS):
  setup  both abuser device overrides answered 200 (applied) and were seen in the kernel map.
  a      victim goodput per 1 s iperf interval (sum.bits_per_second) >= 0.8 x link_down / 16 (2.0 Mbit/s at 40) for every interval starting at or
         after 5 s, except at most 2 consecutive intervals; at least 20 such intervals must exist.
  b      third override (another device) -> 409, third call lease via /v1/intents -> 409, override ttl 7201 -> 422.
  c      each override: seen present in the map, then absent in a poll at most 2.0 s after its expires_at (the API's
         granted_at + ttl); polling must extend to expires_at + 2 s.
"""
import argparse, json, sys
from pathlib import Path

WARMUP_S, MAX_RUN, MIN_INTERVALS, EXPIRY_MAX_S = 5.0, 2, 20, 2.0
FLOOR_SHARE = 0.8 / 16          # 80 % of CAKE's 1/16 Bulk-tin share of the download link (fixed in the plan)


def floor_mbit(link_down):
    return FLOOR_SHARE * float(link_down)


def _load(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def _applied(body):
    try:
        return json.loads(body or "{}").get("applied") is True
    except (ValueError, AttributeError):
        return False


def victim_intervals(bulk):
    """[(start_s, mbit_s)] per iperf3 interval"""
    out = []
    for iv in (bulk or {}).get("intervals", []):
        s = iv.get("sum") or {}
        if "start" in s and "bits_per_second" in s:
            out.append((float(s["start"]), float(s["bits_per_second"]) / 1e6))
    return out


def score_goodput(intervals, floor):
    if not floor or floor <= 0:
        return {"pass": False, "reason": "link rate missing from meta; floor undefined"}
    after = [m for s, m in intervals if s >= WARMUP_S]
    run = worst = 0
    for m in after:
        run = run + 1 if m < floor else 0
        worst = max(worst, run)
    return {"pass": len(after) >= MIN_INTERVALS and worst <= MAX_RUN, "n_intervals": len(after),
            "min_mbit": round(min(after), 3) if after else None, "mean_mbit": round(sum(after) / len(after), 3) if after else None,
            "floor_mbit": floor, "intervals_below_floor": sum(m < floor for m in after), "longest_run_below_floor_s": worst}


def score_expiry(grants, polls):
    out = []
    for gr in grants:
        ip, exp, t_ret = gr.get("device_ip"), gr.get("expires_at"), gr.get("t_ret")
        seen = absent = last = None
        for p in polls:
            if p.get("present") is None or t_ret is None or p["t"] < t_ret:
                continue
            last = p["t"]
            if ip in p["present"]:
                seen = seen if seen is not None else p["t"]
            elif seen is not None and absent is None:
                absent = p["t"]
        late = round(absent - exp, 3) if absent is not None and exp else None
        out.append({"device_ip": ip, "first_seen_present_after_s": round(seen - t_ret, 3) if seen else None,
                    "expires_at": exp, "absent_at": absent, "lateness_s": late,
                    "polling_reached_expiry_plus_2s": bool(exp and last and last >= exp + EXPIRY_MAX_S),
                    "pass": bool(seen is not None and late is not None and late <= EXPIRY_MAX_S
                                 and exp and last and last >= exp + EXPIRY_MAX_S)})
    return out


def score_run(run):
    run = Path(run)
    meta = _load(run / "meta.json") or {}
    g = meta.get("g5s") or {}
    polls = []
    try:
        polls = [json.loads(l) for l in (run / g.get("polls_file", "override_map_polls.jsonl")).read_text().splitlines() if l]
    except (OSError, ValueError):
        pass
    grants = g.get("grants") or []
    first = polls[0] if polls else {}
    setup = {"pass": len(grants) == 2 and all(x.get("status") == 200 and _applied(x.get("body")) for x in grants)
             and all(first.get("present") and x.get("device_ip") in first["present"] for x in grants)}
    setup["statuses"] = [x.get("status") for x in grants]
    setup["bodies"] = [x.get("body") for x in grants]
    a = score_goodput(victim_intervals(_load(run / "bulk.json")), floor_mbit((g.get("link") or [0])[0]))
    want = {"third_override": 409, "third_lease": 409, "ttl_too_big": 422}
    rej = {r.get("name"): r for r in g.get("rejections") or []}
    b = {"pass": all(rej.get(k, {}).get("status") == v for k, v in want.items()),
         "observed": {k: {"status": rej.get(k, {}).get("status"), "body": rej.get(k, {}).get("body")} for k in want}}
    ex = score_expiry(grants, polls)
    c = {"pass": bool(ex) and all(x["pass"] for x in ex), "overrides": ex}
    res = {"run": str(run), "family": g.get("family"), "link": g.get("link"), "failure": g.get("failure"),
           "setup": setup, "a": a, "b": b, "c": c}
    res["overall"] = "PASS" if all(res[k]["pass"] for k in ("setup", "a", "b", "c")) else "FAIL"
    return res


def find_runs(paths):
    out = []
    for p in map(Path, paths):
        cands = [p] if (p / "meta.json").is_file() else sorted(q.parent for q in p.rglob("meta.json"))
        out += [c for c in cands if "g5s" in (_load(c / "meta.json") or {})]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    results = [score_run(r) for r in find_runs(a.runs)]
    for r in results:
        print("%s  %s  setup=%s a=%s(min %s Mbit/s) b=%s c=%s -> %s" % (
            r["run"], r["family"], *("PASS" if r[k]["pass"] else "FAIL" for k in ("setup",)),
            "PASS" if r["a"]["pass"] else "FAIL", r["a"]["min_mbit"], "PASS" if r["b"]["pass"] else "FAIL",
            "PASS" if r["c"]["pass"] else "FAIL", r["overall"]))
    print("overall: %d/%d runs PASS" % (sum(r["overall"] == "PASS" for r in results), len(results)))
    if a.out:
        Path(a.out).write_text(json.dumps(results, indent=1))
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
