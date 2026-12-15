#!/usr/bin/env python3
"""End-to-end check of the LIVE Halo Gateway on this laptop (needs root; changes live networking, then restores it).

    sudo python3 scripts/e2e_gateway.py [--installed] [--ipv6] [--rate 50] [--keep-going]

What it proves, against the real kernel, Wi-Fi radio and ISP:
  doctor says LIVE_CAPABLE -> `halo-gateway start` brings up the HALO-Walk-WiFi access point, its NAT and the HALO
  controller -> the laptop keeps its own internet -> the dashboard API answers with the right environment, mode, rate
  and capacity-estimation state, and refuses a request without a token -> the controller's ICMP round-trip probes to
  public hosts are answered (estimators not DEGRADED) -> rate and mode changes through the API take effect -> the
  results export holds no credentials -> `halo-gateway stop` restores the network to the pre-start snapshot
  (interfaces, nftables, forwarding sysctls, default routes, root qdiscs) and the laptop is still online.

What it cannot prove: no client device joins the access point, so client traffic shaping, classification, device
detection and the capacity estimator's reaction to a real drop are NOT exercised here.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from io import BytesIO
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CTL = Path("/run/halo-gateway")
API = "http://10.43.0.1:8080"
AP = "halo_ap"
NAT = "halo_wifi_nat"
FWD4, FWD6 = "net.ipv4.ip_forward", "net.ipv6.conf.all.forwarding"
RESULTS: list[tuple[str, bool, str, float]] = []


class Fail(Exception):
    pass


def sh(*cmd, env=None, check=False, timeout=120):
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    if check and p.returncode:
        raise Fail(f"{' '.join(cmd)} -> exit {p.returncode}: {(p.stderr or p.stdout).strip()[-300:]}")
    return p


def cli(args, installed, env=None, timeout=180):
    base = ["halo-gateway"] if installed else [str(REPO / ".venv/bin/python"), "-m", "halo_gateway"]
    return subprocess.run(base + args, capture_output=True, text=True, env=env, cwd=None if installed else REPO,
                          timeout=timeout)


def step(name, fn, keep_going):
    t0 = time.time()
    try:
        evidence = fn() or ""
        ok = True
    except Exception as e:  # noqa: BLE001 - every failure is reported, not raised
        evidence, ok = f"{type(e).__name__}: {e}", False
    dt = time.time() - t0
    RESULTS.append((name, ok, evidence, dt))
    print(f"{'PASS' if ok else 'FAIL'} {name} ({dt:.1f}s): {evidence}", flush=True)
    if not ok and not keep_going:
        raise Fail(name)
    return ok


def wait(pred, timeout, every=2.0, what="condition"):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            v = pred()
            if v:
                return v
        except Exception as e:  # noqa: BLE001 - the API restarts with the arm; retry
            last = e
        time.sleep(every)
    raise Fail(f"timed out after {timeout}s waiting for {what}" + (f" (last error {last})" if last else ""))


def http(method, path, token=None, body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            payload = r.read()
            return r.status, payload if raw else (json.loads(payload) if payload else None)
    except urllib.error.HTTPError as e:
        return e.code, None


def ping():
    p = sh("ping", "-n", "-c3", "-W2", "1.1.1.1")
    m = re.search(r"(\d+) received", p.stdout)
    if p.returncode or not m or m.group(1) == "0":
        raise Fail("ping 1.1.1.1 failed: " + p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "no output")
    return p.stdout.strip().splitlines()[-1]


def root_qdiscs():
    out = {}
    for q in json.loads(sh("tc", "-j", "qdisc", "show", check=True).stdout):
        if q.get("root"):
            out[q["dev"]] = q["kind"]
    return out


def snapshot():
    return {
        "links": sorted(l["ifname"] for l in json.loads(sh("ip", "-j", "link", "show", check=True).stdout)),
        "tables": sorted(sh("nft", "list", "tables", check=True).stdout.split("\n")),
        "fwd4": sh("sysctl", "-n", FWD4, check=True).stdout.strip(),
        "fwd6": sh("sysctl", "-n", FWD6, check=True).stdout.strip(),
        "route4": sh("ip", "-4", "route", "show", "default", check=True).stdout.strip(),
        "route6": re.sub(r"expires \d+sec ?", "", sh("ip", "-6", "route", "show", "default", check=True).stdout).strip(),
        "qdiscs": root_qdiscs(),
    }


def latest_halo_arm():
    roots = [REPO / "hw/results", Path("/opt/halo-gateway/app/hw/results")]
    arms = [p for r in roots if r.is_dir() for p in r.glob("*/arm-*-halo-*") if (p / "controller").is_dir()]
    if not arms:
        raise Fail("no HALO arm folder with a controller output yet")
    return max(arms, key=lambda p: p.stat().st_mtime)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--installed", action="store_true", help="use the installed halo-gateway command")
    ap.add_argument("--ipv6", action="store_true", help="start with HALO_IPV6=on and check the IPv6 path")
    ap.add_argument("--rate", type=int, default=50)
    ap.add_argument("--keep-going", action="store_true")
    a = ap.parse_args()
    if os.geteuid() != 0:
        sys.exit("run with sudo: this starts and stops the live gateway")
    kg, inst = a.keep_going, a.installed
    env = dict(os.environ, **({"HALO_IPV6": "on"} if a.ipv6 else {}))
    before, tokens, started = {}, {}, False

    def preflight():
        st = cli(["status"], inst).stdout
        if "(active)" in st or "(activating)" in st:
            raise Fail("gateway already running: " + st.strip())
        before.update(snapshot())
        return f"inactive; {ping()}; root qdiscs {before['qdiscs']}"

    def doctor():
        p = cli(["doctor", "--json"], inst)
        v = json.loads(p.stdout)["verdict"]
        if v != "LIVE_CAPABLE":
            raise Fail(f"verdict {v}")
        return v

    def start():
        nonlocal started
        started = True
        p = cli(["start", "--yes", "--rate", str(a.rate), "--mode", "halo"], inst, env=env, timeout=240)
        out = p.stdout + p.stderr
        if p.returncode:
            raise Fail(f"exit {p.returncode}: {out.strip()[-400:]}")
        wait(lambda: "(active)" in cli(["status"], inst).stdout, 90, what="unit active")
        line = next((l for l in out.splitlines() if "GATEWAY READY" in l), "")
        if not line:
            raise Fail("no GATEWAY READY line in start output: " + out.strip()[-300:])
        return re.sub(r"(token|admin): \S+", r"\1: <path>", line.strip())

    def ap_up():
        sh("ip", "link", "show", AP, check=True)
        a4 = sh("ip", "-4", "-br", "addr", "show", "dev", AP, check=True).stdout
        if "10.43.0.1/24" not in a4:
            raise Fail(f"{AP} IPv4: {a4.strip()}")
        sh("nft", "list", "table", "inet", NAT, check=True)
        ev = f"{AP} 10.43.0.1/24, nft inet {NAT}"
        if a.ipv6:
            a6 = sh("ip", "-6", "-br", "addr", "show", "dev", AP, check=True).stdout
            f6 = sh("sysctl", "-n", FWD6, check=True).stdout.strip()
            if "fd43:4841:4c4f::1/64" not in a6 or f6 != "1":
                raise Fail(f"IPv6 not up: addr {a6.strip()} forwarding {f6}")
            ev += ", fd43:4841:4c4f::1/64, IPv6 forwarding 1"
        return ev

    def api():
        for n in ("token", "admin-token"):
            tokens[n] = (CTL / n).read_text().strip()
        code, s = wait(lambda: (lambda r: r if r[0] == 200 else None)(http("GET", "/v1/gateway", tokens["token"])),
                       60, what="GET /v1/gateway")
        want = {"environment": "live", "mode": "halo", "rate_mbit": a.rate, "capacity_estimation": "rtt_probing"}
        bad = {k: s.get(k) for k, v in want.items() if s.get(k) != v}
        if bad:
            raise Fail(f"/v1/gateway mismatches {bad}")
        noauth = http("GET", "/v1/gateway")[0]
        if noauth != 401:
            raise Fail(f"no-token request got {noauth}")
        wc, wifi = http("GET", "/v1/gateway/wifi", tokens["admin-token"])
        if wc != 200 or not (wifi or {}).get("ssid"):
            raise Fail(f"/v1/gateway/wifi {wc}")
        return (f"{want}; no token -> 401; wifi ssid {wifi['ssid']}; "
                f"token lengths {len(tokens['token'])}/{len(tokens['admin-token'])}")

    def rtt_probes():
        def ready():
            arm = latest_halo_arm()
            evs = [json.loads(l) for l in (arm / "controller/events.jsonl").read_text().splitlines() if l.strip()]
            rtt = [e for e in evs if e.get("kind") == "rtt_probe"]
            rows = (arm / "controller/telemetry.csv").read_text().splitlines()
            if not rtt or len(rows) < 30:
                return None
            hdr = rows[0].split(",")
            recent = [dict(zip(hdr, r.split(","))) for r in rows[-100:]]
            t_last = float(recent[-1]["t"])
            recent = [r for r in recent if t_last - float(r["t"]) <= 10]
            states = {(r["st_dl"], r["st_ul"]) for r in recent}
            if any("DEGRADED" in s for s in states) or "INIT" in str(states):
                return None
            return rtt, states
        rtt, states = wait(ready, 90, every=3, what="answered RTT probes (estimators out of DEGRADED/INIT)")
        return f"{rtt[-1]['msg']}; estimator states (last 10 s) {sorted(states)}"

    def poll_gateway(pred, what):
        return wait(lambda: (lambda r: r[1] if r[0] == 200 and pred(r[1]) else None)(
            http("GET", "/v1/gateway", tokens["token"])), 120, every=3, what=what)

    def rate_change():
        code, _ = http("POST", "/v1/gateway/rate", tokens["admin-token"], {"mbit": 30})
        if code != 202:
            raise Fail(f"POST rate -> {code}")
        s = poll_gateway(lambda s: s.get("rate_mbit") == 30, "rate_mbit 30")
        return f"202; now rate {s['rate_mbit']}"

    def mode_switch():
        ev = []
        for mode, cap in (("static", "plan_rate_only"), ("halo", "rtt_probing")):
            code, _ = http("POST", "/v1/gateway/mode", tokens["admin-token"], {"mode": mode})
            if code != 202:
                raise Fail(f"POST mode {mode} -> {code}")
            s = poll_gateway(lambda s, m=mode, c=cap: s.get("mode") == m and s.get("capacity_estimation") == c,
                             f"mode {mode}")
            ev.append(f"{mode}/{s['capacity_estimation']}")
        return " -> ".join(ev)

    def export():
        code, blob = wait(lambda: (lambda r: r if r[0] == 200 else None)(
            http("GET", "/v1/gateway/export", tokens["admin-token"], raw=True)), 60, what="export")
        names = zipfile.ZipFile(BytesIO(blob)).namelist()
        leaked = [n for n in names if re.search(r"(token|passphrase)$", n)]
        if leaked:
            raise Fail(f"credentials in export: {leaked}")
        secrets = [v for v in tokens.values() if v.encode() in blob]
        if secrets:
            raise Fail("a token value appears inside the export")
        return f"{len(blob)} bytes, {len(names)} files, no credential files or token values"

    def stop():
        p = cli(["stop"], inst, timeout=240)
        out = (p.stdout + p.stderr).strip()
        if p.returncode:
            raise Fail(f"exit {p.returncode}: {out[-400:]}")
        if "restore" not in out.lower():
            raise Fail("no restore line in stop output: " + out[-300:])
        return [l for l in out.splitlines() if "restore" in l.lower()][-1][-160:]

    def restored():
        after = snapshot()
        diff = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
        if AP in after["links"]:
            raise Fail(f"{AP} still present")
        if diff:
            raise Fail(f"differs from preflight: {diff}")
        return f"links, nft tables, forwarding, default routes, root qdiscs equal to preflight; {ping()}"

    try:
        step("preflight", preflight, kg)
        step("doctor", doctor, kg)
        step("start", start, kg)
        step("ap_up", ap_up, kg)
        step("uplink_ok", ping, kg)
        step("api", api, kg)
        step("rtt_probes", rtt_probes, kg)
        step("rate_change", rate_change, kg)
        step("mode_switch", mode_switch, kg)
        step("export", export, kg)
    except Fail:
        pass
    finally:
        if started:
            step("stop", stop, True)
            if before:
                step("restored", restored, True)
    print("\nSummary")
    for name, ok, _, dt in RESULTS:
        print(f"  {'PASS' if ok else 'FAIL'}  {name:<12} {dt:6.1f}s")
    ok = bool(RESULTS) and all(r[1] for r in RESULTS)
    print("ALL PASSED" if ok else "SOME STEPS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
