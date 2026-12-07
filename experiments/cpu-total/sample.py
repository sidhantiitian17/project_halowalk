"""POST-HOC total-CPU sampler (KVM guest only). Wraps one `scenarios/run.py SC CF REP` run without changing it.

Every second it records /proc/stat (guest-wide jiffies), per-process CPU of HALO gateway processes
(halo.controller, halo.watchdog, halo.api, halo.autointent; the traffic generators halo.gen are excluded)
and the bytes transmitted on every interface of the gateway namespace `gw` (= forwarded traffic).

Measurement window: the seconds in which the gateway forwarded more than 1 Mbit/s (first to last such sample).
Output: results/cpu-total/<SC>_<CF>_r<REP>.json. Usage: python3 experiments/cpu-total/sample.py SC CF REP
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HZ = os.sysconf("SC_CLK_TCK")
HALO = re.compile(r"-m halo\.(controller|watchdog|api|autointent)\b")


def stat():
    f = open("/proc/stat").readline().split()[1:9]
    user, nice, system, idle, iowait, irq, softirq, steal = map(int, f)
    return {"user": user + nice, "system": system, "irq": irq, "softirq": softirq,
            "busy": user + nice + system + irq + softirq + steal, "all": sum(map(int, f))}


def halo_cpu():
    total = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode()
            m = HALO.search(cmd)
            if not m:
                continue
            f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
            total[m.group(1)] = total.get(m.group(1), 0) + int(f[11]) + int(f[12])
        except OSError:
            pass
    return total


def gw_tx():
    try:
        out = subprocess.run(["ip", "netns", "exec", "gw", "cat", "/proc/net/dev"], capture_output=True,
                             text=True, timeout=5).stdout
    except subprocess.TimeoutExpired:
        return None
    rows = [line.split(":", 1) for line in out.splitlines()[2:] if ":" in line]
    tx = [int(v.split()[8]) for name, v in rows if name.strip() != "lo"]
    return sum(tx) if tx else None


def main():
    sc, cf, rep = sys.argv[1:4]
    py = sys.executable
    proc = subprocess.Popen([py, "scenarios/run.py", sc, cf, rep], cwd=ROOT,
                            stdout=open(ROOT / f"results/cpu-total-{sc}_{cf}_r{rep}.log", "w"), stderr=subprocess.STDOUT)
    samples = []
    while proc.poll() is None:
        samples.append({"t": time.time(), "stat": stat(), "halo": halo_cpu(), "tx": gw_tx()})
        time.sleep(1.0)
    rc = proc.returncode
    subprocess.run(["bash", "rig/rig_down.sh"], cwd=ROOT, capture_output=True)
    # Window: samples whose following interval forwarded > 1 Mbit/s.
    active = [i for i in range(len(samples) - 1)
              if samples[i]["tx"] is not None and samples[i + 1]["tx"] is not None
              and (samples[i + 1]["tx"] - samples[i]["tx"]) * 8 / (samples[i + 1]["t"] - samples[i]["t"]) > 1e6]
    result = {"scenario": sc, "config": cf, "rep": int(rep), "run_rc": rc, "ncpu": os.cpu_count(),
              "class": "emulation (disposable KVM guest), POST-HOC", "n_samples": len(samples)}
    if active:
        a, b = samples[active[0]], samples[active[-1] + 1]
        wall = b["t"] - a["t"]
        d = {k: b["stat"][k] - a["stat"][k] for k in a["stat"]}
        procs = {k: (b["halo"].get(k, 0) - a["halo"].get(k, 0)) / HZ for k in set(a["halo"]) | set(b["halo"])}
        mbps = (b["tx"] - a["tx"]) * 8 / wall / 1e6

        def cores(j):
            return 100 * j / HZ / wall   # percent of one core
        result.update({
            "window_s": round(wall, 2),
            "halo_procs_pct_of_core": {k: round(100 * v / wall, 4) for k, v in procs.items()},
            "halo_total_pct_of_core": round(100 * sum(procs.values()) / wall, 4),
            "system_pct_of_core": round(cores(d["system"]), 4),
            "softirq_pct_of_core": round(cores(d["softirq"]), 4),
            "irq_pct_of_core": round(cores(d["irq"]), 4),
            "user_pct_of_core": round(cores(d["user"]), 4),
            "total_busy_pct_of_core": round(cores(d["busy"]), 4),
            "total_busy_pct_of_all_cores": round(100 * d["busy"] / d["all"], 4),
            "gw_forwarded_mbps": round(mbps, 3),
            "total_busy_pct_of_core_per_mbps": round(cores(d["busy"]) / mbps, 5) if mbps > 0 else None,
        })
    out = ROOT / "results/cpu-total"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{sc}_{cf}_r{int(rep):02d}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result.get(k) for k in ("scenario", "config", "rep", "run_rc", "window_s",
                                                  "halo_total_pct_of_core", "total_busy_pct_of_core",
                                                  "gw_forwarded_mbps")}))
    sys.exit(0 if rc == 0 else 1)


if __name__ == "__main__":
    main()
