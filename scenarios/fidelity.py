#!/usr/bin/env python3
"""Measurement 1 - rig fidelity (Mininet-HiFi style invariant): saturate the EMULATED modem with a UDP
flood and compare the inter-dequeue gaps on its egress with the ideal size/rate serialization time.
usage: fidelity.py <rate_mbit> <out.json>"""
import json, os, struct, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from rig import lifecycle


def measure(rate, out, pcap):
    # This test initiates a connection from WAN to a private LAN address.
    srv = subprocess.Popen(["ip", "netns", "exec", "pc", "iperf3", "-s", "-p", "5300"], stdout=subprocess.DEVNULL)
    time.sleep(1.0)
    s0 = open("/proc/stat").readline().split()
    cap = subprocess.Popen(["ip", "netns", "exec", "modem", "tcpdump", "-ni", "m-gw", "-Q", "out", "-s", "64",
                            "-B", "16384", "-w", pcap, "udp"], stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    subprocess.run(["ip", "netns", "exec", "wan", "iperf3", "-c", "10.0.0.15", "-p", "5300", "-u",
                    "-b", f"{int(rate * 1.6)}M", "-l", "1400", "-t", "5"], stdout=subprocess.DEVNULL, check=True, timeout=15)
    time.sleep(0.5); cap.terminate(); cap.wait(); srv.kill(); srv.wait()
    s1 = open("/proc/stat").readline().split()
    tot = sum(int(b) - int(a) for a, b in zip(s0[1:9], s1[1:9]))
    idle = 100.0 * (int(s1[4]) - int(s0[4])) / tot
    d = open(pcap, "rb").read()
    ts, sz, off = [], [], 24
    while off + 16 <= len(d):
        sec, usec, incl, orig = struct.unpack("<IIII", d[off:off + 16])
        ts.append(sec + usec * 1e-6); sz.append(orig); off += 16 + incl
    n = len(ts)
    ts, sz = ts[n // 5:], sz[n // 5:]           # skip ramp-up
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    ideal = [s * 8 / (rate * 1e6) for s in sz[1:]]
    dev = sorted(abs(g - i) for g, i in zip(gaps, ideal))
    mtu_t = 1514 * 8 / (rate * 1e6)
    meas = sum(sz[1:]) * 8 / (ts[-1] - ts[0]) / 1e6
    q = lambda p: dev[min(len(dev) - 1, int(len(dev) * p / 100))]
    res = {"rate": rate, "pkts": len(ts), "measured_mbit": meas, "rate_err_pct": 100 * (meas - rate) / rate, "mtu_time_us": mtu_t * 1e6,
           "dev_p50_us": q(50) * 1e6, "dev_p95_us": q(95) * 1e6, "dev_p99_us": q(99) * 1e6, "cpu_idle_pct": idle,
           "dev_us_sample": [x * 1e6 for x in dev[::max(1, len(dev) // 400)]],
           "pass": bool(q(99) <= mtu_t and abs(meas - rate) / rate <= 0.02)}
    json.dump(res, open(out, "w"))
    print({k: (round(v, 2) if isinstance(v, float) else v) for k, v in res.items() if k != "dev_us_sample"})


if __name__ == "__main__":
    rate, out = float(sys.argv[1]), sys.argv[2]
    with lifecycle.lifecycle_lock() as fd, tempfile.TemporaryDirectory(prefix="halo-fidelity-") as scratch:
        if lifecycle.DIRTY.exists() or not lifecycle.rig_is_clean():
            sys.exit("The namespace rig must be clean before a fidelity run.")
        options = lifecycle.rig_command(fd)
        options["env"]["RIG_NAT"] = "0"
        try:
            subprocess.run([os.path.join(ROOT, "rig", "rig_up.sh"), str(rate), str(rate / 5), "10"],
                           check=True, timeout=45, **options)
            measure(rate, out, os.path.join(scratch, "samples.pcap"))
        finally:
            try:
                subprocess.run([os.path.join(ROOT, "rig", "rig_down.sh")], check=True, timeout=18, **options)
                if not lifecycle.rig_is_clean():
                    raise RuntimeError("Namespace teardown was incomplete")
            except (OSError, subprocess.SubprocessError, RuntimeError):
                lifecycle.DIRTY.touch()
                raise
