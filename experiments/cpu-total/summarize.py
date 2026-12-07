"""Summarize POST-HOC total-CPU runs: medians per scenario and arm, HALO increment over C1. Usage: summarize.py RAW_DIR"""
import glob, json, statistics as st, sys
rows = [json.load(open(f)) for f in sorted(glob.glob(sys.argv[1] + "/*.json"))]
keys = ["halo_total_pct_of_core", "system_pct_of_core", "softirq_pct_of_core", "total_busy_pct_of_core",
        "gw_forwarded_mbps", "total_busy_pct_of_core_per_mbps"]
med = {}
print("| Scenario | Arm | N | HALO processes (% core) | System (% core) | Softirq (% core) | Total busy (% core) | Forwarded Mbit/s | Total % core per Mbit/s |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for sc in ("S1", "S9"):
    for cf in ("C1", "C3"):
        g = [r for r in rows if r["scenario"] == sc and r["config"] == cf and r["run_rc"] == 0]
        med[sc, cf] = {k: st.median(r[k] for r in g) for k in keys}
        m = med[sc, cf]
        print(f"| {sc} | {cf} | {len(g)} | " + " | ".join(f"{m[k]:.4g}" for k in keys) + " |")
print()
print("| Scenario | Incremental total busy, C3 − C1 (% core, medians) | Incremental HALO processes | Incremental softirq | Incremental % core per Mbit/s |")
print("| --- | --- | --- | --- | --- |")
for sc in ("S1", "S9"):
    a, b = med[sc, "C1"], med[sc, "C3"]
    print(f"| {sc} | {b['total_busy_pct_of_core'] - a['total_busy_pct_of_core']:+.3f} | {b['halo_total_pct_of_core'] - a['halo_total_pct_of_core']:+.3f} | "
          f"{b['softirq_pct_of_core'] - a['softirq_pct_of_core']:+.3f} | {(b['total_busy_pct_of_core'] - a['total_busy_pct_of_core']) / b['gw_forwarded_mbps']:+.4f} |")
