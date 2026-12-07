"""POST-HOC G3 scorer: added call p99 for S7 (IPv6) per arm, using the frozen analysis.analyze.call_metrics (read-only).
Usage: python3 experiments/ipv6-s7/score.py RAW_ROOT   (RAW_ROOT contains S7/<cfg>/rNN)"""
import glob, json, os, statistics, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from analysis.analyze import Run, call_metrics
root = sys.argv[1]
res = {}
for path in sorted(glob.glob(os.path.join(root, "S7", "*", "r*"))):
    cfg, rep = path.split(os.sep)[-2], int(path.split(os.sep)[-1][1:])
    m = call_metrics(Run(path, "S7", cfg, rep)) or {}
    res.setdefault(cfg, []).append(m.get("added_p99_ms"))
    print(f"S7 {cfg} r{rep}: added_p99_ms={m.get('added_p99_ms')}")
med = {c: statistics.median(v) for c, v in res.items() if v and None not in v}
print(json.dumps({"median_added_p99_ms": med, "n": {c: len(v) for c, v in res.items()}}))
if {"C0", "C1", "C3"} <= med.keys():
    ok = med["C3"] <= med["C1"] + 5 and med["C3"] * 10 <= med["C0"]
    print("G3", "PASS" if ok else "FAIL")
