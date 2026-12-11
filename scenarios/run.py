#!/usr/bin/env python3
"""M8 - experiment harness: RESET -> (baseline window) -> INDUCE -> COLLECT -> per-run evidence bundle.

  run.py <scenario> <config> <rep>      scenario: S1 S1x32 S2 S2X S3 S3B S4 S4N S4V6 S5 S5V6 S6 S7 S9 G4C G5S G6L EST<rate> DATAGEN CPU
                                        config  : C0 FIFO | C1 static CAKE | C2 autorate-only
                                                  C3 HALO-Walk heuristic | C4 HALO-Walk ML
                                                  C1L oracle-low CAKE | C2U upstream cake-autorate
Every impairment and traffic parameter of a run is written to meta.json (reproducibility).
"""
import argparse, json, math, os, random, shlex, shutil, signal, subprocess, sys, time
from pathlib import Path

if __package__:
    from . import baselines, g45, live_evidence
    from .s8 import ARMS as S8_ARMS, CALL_DUR_S, CALL_START_S, INTENT_DELAY_S, INTENT_TTL_S, LAYA_TEXT
else:
    import baselines, g45, live_evidence
    from s8 import ARMS as S8_ARMS, CALL_DUR_S, CALL_START_S, INTENT_DELAY_S, INTENT_TTL_S, LAYA_TEXT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not __package__:
    sys.path.insert(0, ROOT)
from rig import lifecycle

PY = sys.executable
GEN = os.path.join(ROOT, "halo", "gen.py")
W4, W6 = "10.9.0.2", "fd00:9::2"
GW4, GW6 = "10.0.0.1", "fd00::1"
S9_PLAN = Path(ROOT) / "analysis/plans/s9_thresholds.json"
COVERAGE_PLAN = Path(ROOT) / "analysis/plans/cov_v1.json"
MAC = {}
procs = []
RUN_ENV = {}
RIG_FD = None
RIG_SETUP = None
RIG_STARTED = False
CLEANING = False


class CleanupFailed(RuntimeError):
    pass


def state_path(name):
    return Path(RUN_ENV["HALO_STATE"], name)


def run_rig(script, *args, env=None):
    options = lifecycle.rig_command(RIG_FD)
    options["env"].update(env or {})
    options["env"].update(RUN_ENV)
    return subprocess.Popen([os.path.join(ROOT, "rig", script), *map(str, args)], **options)


def sh(c, check=False):
    return subprocess.run(c, shell=True, capture_output=True, text=True, check=check).stdout


def ns(n, cmd, log=None, env=None):
    argv = shlex.split(cmd) if isinstance(cmd, str) else cmd
    e = {**os.environ, **RUN_ENV, **(env or {})}
    if log:
        with open(log, "w") as f:
            p = subprocess.Popen(["ip", "netns", "exec", n, *argv], stdout=f, stderr=subprocess.STDOUT, env=e)
    else:
        p = subprocess.Popen(["ip", "netns", "exec", n, *argv], stdout=subprocess.DEVNULL,
                             stderr=subprocess.STDOUT, env=e)
    procs.append(p)
    return p


GLOG = [None, 0]


def gen(n, args, log=None, env=None):
    if log is None and GLOG[0]:
        GLOG[1] += 1
        log = os.path.join(GLOG[0], "gen_%02d.log" % GLOG[1])
    return ns(n, f"{shlex.quote(PY)} {shlex.quote(GEN)} {args}", log, env)


def kill_all():
    errors = []

    def attempt(label, action):
        try:
            return action()
        except Exception as error:
            errors.append(f"{label}: {error}")
            return None

    # Stop setup before teardown so it cannot create another namespace during cleanup.
    setup_stopped = True
    if RIG_SETUP is not None and attempt("poll setup", RIG_SETUP.poll) is None:
        attempt("terminate setup", RIG_SETUP.terminate)
        if attempt("wait for setup", lambda: RIG_SETUP.wait(timeout=5)) is None:
            attempt("kill setup", RIG_SETUP.kill)
            setup_stopped = attempt("reap setup", lambda: RIG_SETUP.wait(timeout=2)) is not None
    deadline = time.monotonic() + 8
    for process in procs:
        if attempt("poll rig child", process.poll) is None:
            attempt("kill rig child", process.kill)
    for process in procs:
        attempt("wait for rig child", lambda: process.wait(timeout=max(0, deadline - time.monotonic())))
    if RIG_STARTED and setup_stopped:
        teardown = attempt("start rig teardown", lambda: run_rig("rig_down.sh"))
        if teardown is not None:
            result = attempt("wait for rig teardown", lambda: teardown.wait(timeout=18))
            if result is None:
                attempt("kill rig teardown", teardown.kill)
                attempt("reap rig teardown", lambda: teardown.wait(timeout=2))
            elif result != 0:
                errors.append(f"rig teardown exited with status {result}")
        if attempt("verify rig teardown", lifecycle.rig_is_clean) is False:
            errors.append("rig teardown did not remove all namespaces")
    elif RIG_STARTED:
        errors.append("setup still running; namespace teardown must wait for process group shutdown")
    if errors:
        raise CleanupFailed("; ".join(errors))


def rig_settings():
    env = os.environ.copy()
    for key, default in (("RIG_NAT", "1"), ("RIG_XTRAFFIC", "0"), ("RIG_ISPJITTER_MS", "0")):
        env[key] = env.get(key) or default
    mode = {"nat": env["RIG_NAT"] == "1", "xtraffic_mbit": float(env["RIG_XTRAFFIC"]),
            "isp_jitter_ms": float(env["RIG_ISPJITTER_MS"])}
    return env, mode


def setup_rig(down, up, out, env):
    global RIG_SETUP, RIG_STARTED
    if not lifecycle.rig_is_clean():
        raise RuntimeError("An existing namespace rig must be torn down before starting a scenario")
    RIG_STARTED = True
    RIG_SETUP = run_rig("rig_up.sh", down, up, 10, env=env)
    if RIG_SETUP.wait(timeout=45) != 0:
        raise RuntimeError("Namespace rig failed to start")
    with open(os.path.join(out, "modem_tc.jsonl"), "w") as samples, open(os.path.join(out, "modem_sampler.log"), "w") as errors:
        sampler = subprocess.Popen(["ip", "netns", "exec", "modem", PY, os.path.join(ROOT, "rig", "sample_modem.py"),
                                    os.path.join(out, "modem_tc_raw_debug.txt")], stdout=samples, stderr=errors)
    procs.append(sampler)
    hosts = ["laptop", "gamer", "tv1", "tv2", "tv3", "pc"]
    if env.get("RIG_EXTRA_LAN_HOSTS") == "1":
        hosts.extend(("phone", "backup"))
    for h in hosts:
        MAC[h] = sh("ip netns exec %s cat /sys/class/net/eth0/address" % h).strip()
    realtime = (3478, 3479, 16400, 27015, 3074, 443, 4500, 50001, 50002, 50003, 50004)
    chunks = (80, 443, 8080, 6881)
    bulk_ports = (5201, 5202, 5203)
    servers = [
        gen("wan", "reflector"),
        gen("wan", "rt_server --ports " + " ".join(map(str, realtime)) +
            f" --out {shlex.quote(RUN_ENV['HALO_RIG_TRAFFIC'])}"),
        gen("wan", "chunk_server --ports " + " ".join(map(str, chunks))),
        *(ns("wan", ["iperf3", "-s", "-p", str(port)]) for port in bulk_ports),
    ]
    expected = {("udp", port) for port in (7000, *realtime)} | {("tcp", port) for port in (*chunks, *bulk_ports)}
    wait_listeners(servers, expected)
    # warm ARP / ND so the first probes are not delayed
    for h in hosts:
        sh("ip netns exec %s ping -c1 -W1 %s; ip netns exec %s ping -6 -c1 -W1 %s" % (h, W4, h, W6))
    sh("ip netns exec gw ping -c1 -W1 10.9.0.3; ip netns exec gw ping -c1 -W1 10.9.0.4; ip netns exec gw ping -c1 -W1 10.9.0.5; ip netns exec gw ping -6 -c1 -W1 fd00:9::6")
    time.sleep(0.5)
    return sampler


def wait_listeners(servers, expected, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(server.poll() is not None for server in servers):
            raise RuntimeError("A WAN generator exited before it was ready")
        result = subprocess.run(["ip", "netns", "exec", "wan", "ss", "-H", "-lntu"],
                                check=True, capture_output=True, text=True, timeout=3)
        observed = set()
        for line in result.stdout.splitlines():
            fields = line.split()
            if len(fields) >= 5 and (port := fields[4].rpartition(":")[2]).isdecimal():
                observed.add((fields[0], int(port)))
        if expected <= observed:
            return
        time.sleep(0.2)
    raise RuntimeError("WAN generators did not expose all expected listeners")


def set_rate(d, u):
    proc = run_rig("set_rate.sh", d, u)
    procs.append(proc)
    if proc.wait(timeout=5) != 0:
        raise RuntimeError("Unable to update rig capacity")


CTL = [None]


def config(cfg, plan_dl, plan_ul, out, extra="", watchdog=True, safe=None, *, meta=None, api_bind=GW4, api_env=None):
    """bring up the system under test"""
    safe = safe or (0.4 * plan_dl, 0.4 * plan_ul)
    if cfg == "C0":
        return
    if cfg == "C1":
        baselines.install_static(0.95 * plan_dl, 0.95 * plan_ul)
        return
    if cfg == "C1L":
        meta["static_cake"] = baselines.oracle_static(meta["min_dl"], meta["min_ul"])
        return
    if cfg == "C2U":
        return baselines.start_upstream(plan_dl, plan_ul, out, meta)
    flags = {"C2": "none", "C3": "heur", "C4": "ml"}
    CTL[0] = ns("gw", [PY, "-m", "halo.controller", "--plan-dl", str(plan_dl), "--plan-ul", str(plan_ul),
                        "--safe-dl", str(safe[0]), "--safe-ul", str(safe[1]), "--classifier", flags[cfg],
                        *shlex.split(extra), "--out", os.path.join(out, "ctl")], os.path.join(out, "ctl.log"))
    api_process = ns("gw", [PY, "-m", "halo.api"], os.path.join(out, "api.log"),
                     env={"HALO_API_TOKEN": "EXAMPLE-NOT-A-SECRET-0000", "HALO_CTL_OUT": os.path.join(out, "ctl"),
                          "HALO_API_BIND": api_bind, **(api_env or {})})
    wait_ready(CTL[0], api_process, api_bind)
    if watchdog:
        ns("gw", [PY, "-m", "halo.watchdog", "2.0", str(safe[0]), str(safe[1])],
           os.path.join(out, "watchdog.log"))


def wait_ready(controller, api_process, address, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if controller.poll() is not None or api_process.poll() is not None:
            raise RuntimeError("Controller or intent API exited during startup")
        try:
            beat = state_path("heartbeat").read_text().split()
            if len(beat) >= 2 and beat[1] not in ("STARTING", "SAFE"):
                report = json.loads(_api("GET", "/v1/health", address=address, timeout=2))
                age = report["controller_heartbeat_age_s"]
                if type(age) in (float, int) and 0 <= age < 2 and not report.get("safe_state"):
                    return
        except (OSError, TypeError, ValueError, KeyError):
            pass
        time.sleep(0.5)
    raise RuntimeError("Timed out waiting for a fresh job-local controller heartbeat and API")


def call(host, dur, out, dst=W4, dport=3478, sid="call", seed=1):
    """video call: 1.0 Mbit/s up, 1.5 Mbit/s down"""
    return gen(host, "rt_client --dst %s --dport %d --pps_up 120 --size_up 1040 --pps_down 170 --size_down 1100 "
               "--dur %s --cls call --sid %s --seed %d --out %s" % (dst, dport, dur, sid, seed, shlex.quote(out)))


def game(host, dur, out, dst=W4, dport=27015, sid="game", seed=2, *, timed=False):
    return gen(host, "rt_client --dst %s --dport %d --pps_up 60 --size_up 90 --pps_down 60 --size_down 140 "
               "--dur %s --cls gaming --sid %s --seed %d --out %s%s" %
               (dst, dport, dur, sid, seed, shlex.quote(out), " --workload-timing" if timed else ""))


def bulk(host, dur, out, n=8, dst=W4, port=5201, up=False):
    return ns(host, "iperf3 -c %s -p %d %s -P %d -t %d -i 1 -J" % (dst, port, "" if up else "-R", n, int(dur)), out)


def finish_w19_s6(out, call_proc, bulk_proc):
    # Both generators normally finish shortly after the SAFE snapshots.
    deadline = time.monotonic() + 20
    for name, proc in (("call", call_proc), ("bulk", bulk_proc)):
        try:
            status = proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"W19 S6 {name} generator timed out; see {out}") from error
        if status != 0:
            raise RuntimeError(f"W19 S6 {name} generator exited with status {status}; see {out}")
    for filename in ("call.csv", "call.csv.json", "bulk.json"):
        artifact = Path(out, filename)
        if not artifact.is_file() or not artifact.stat().st_size:
            raise RuntimeError(f"W19 S6 generator output missing or empty: {artifact}")


def tv(host, dur, out, sid, ladder="1.5 3 5 8", dst=W4, *, buffer_s=None, seg=2, timed=False):
    args = "tv_client --dst %s --dport 443 --dur %s --sid %s --ladder %s --out %s" % (dst, dur, sid, ladder, shlex.quote(out))
    if buffer_s is not None:
        args += f" --buffer-s {buffer_s} --seg {seg}"
    if timed:
        args += " --workload-timing"
    return gen(host, args)


def api(method, path, body=None, host="laptop", *, address=GW4):
    r = _api(method, path, body, host, address=address)
    return r if r else _api(method, path, body, host, address=address)


def _api(method, path, body=None, host="laptop", *, address=GW4, timeout=20):
    authority = f"[{address}]" if ":" in address else address
    cmd = ["ip", "netns", "exec", host, "curl", "-gs", "--noproxy", "*", "-m", str(timeout), "-X", method,
           "-H", "Authorization: Bearer EXAMPLE-NOT-A-SECRET-0000", "-H", "Content-Type: application/json"]
    if body is not None:
        cmd.extend(("-d", json.dumps(body)))
    return subprocess.run([*cmd, f"http://{authority}:8080{path}"], capture_output=True, text=True).stdout


OVR = [None]


def ovr_client_start(host="laptop"):
    """M10: start the override client BEFORE the measurement, inside the client's netns, waiting on a pipe. The measured
    POST -> response interval then excludes `ip netns exec` / interpreter start-up (about 1 s on the 2-vCPU TCG VM).
    Returns the process, or None (the caller falls back to the legacy per-request spawn and says so in meta)."""
    try:
        p = subprocess.Popen(["ip", "netns", "exec", host, PY, "-u", os.path.join(ROOT, "scenarios", "ovr_client.py")],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        if json.loads(p.stdout.readline()).get("ready"):
            procs.append(p)
            return p
    except Exception:
        pass
    return None


def ovr_client_request(p, method, path, body=None, *, address=GW4, token=None):
    """send one request through the running client; returns its reply dict (t_post, t_ret, status, body) or None"""
    try:
        q = {"method": method, "path": path, "body": body, "host": address}
        if token:
            q["token"] = token
        p.stdin.write(json.dumps(q) + "\n")
        p.stdin.flush()
        r = json.loads(p.stdout.readline())
        return r if "t_post" in r else None
    except Exception:
        return None


def tins(dev="lan0"):
    try:
        j = json.loads(sh("ip netns exec gw tc -s -j qdisc show dev %s root" % dev))
        return [(t.get("sent_packets", 0), t.get("sent_bytes", 0)) for t in j[0].get("tins", [])]
    except Exception:
        return []


def snapshot(out, tag="end", *, strict=False, marked=False):
    for d in ("lan0", "wan0"):
        open(os.path.join(out, "tc_%s_%s.json" % (d, tag)), "w").write(sh("ip netns exec gw tc -s -j qdisc show dev %s root" % d, check=strict))
    open(os.path.join(out, "nft_%s.txt" % tag), "w").write(sh("ip netns exec gw nft list table inet halo 2>/dev/null", check=strict and marked))
    shutil.copy("/proc/stat", os.path.join(out, "procstat_%s.txt" % tag))


def cpu_of(p):
    """(utime+stime) seconds of the controller process"""
    try:
        pid = CTL[0].pid
        f = open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()
        return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
    except Exception:
        return float("nan")


def cpu_threads():
    """per-thread (utime+stime) seconds of the controller process, keyed by thread name (diagnostic only; the M12
    metric is the whole-process total in cpu_of)"""
    out = {}
    try:
        pid = CTL[0].pid
        for tid in os.listdir("/proc/%d/task" % pid):
            try:
                st = open("/proc/%d/task/%s/stat" % (pid, tid)).read()
                nm = st[st.index("(") + 1:st.rindex(")")]
                f = st.rsplit(")", 1)[1].split()
                out["%s:%s" % (nm, tid)] = (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
            except Exception:
                pass
    except Exception:
        pass
    return out


def ensure_sentinel():
    """build the optional C calm-mode sentinel (Makefile) if it is missing; without it the controller logs the fallback and
    runs its pure-Python calm path"""
    if not os.path.exists(os.path.join(ROOT, "halo", "libhalo_sentinel.so")):
        subprocess.run(["make", "-s", "-C", ROOT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def s2x_profile():
    try:
        down = float(os.environ.get("HALO_S2X_DOWN", "100"))
        low = float(os.environ.get("HALO_S2X_LOW", "20"))
        upratio = float(os.environ.get("HALO_S2X_UPRATIO", "0.2"))
    except ValueError as exc:
        raise SystemExit("S2X rates and upload ratio must be numeric") from exc
    up, low_up = down * upratio, low * upratio
    if not (0 < low < down < math.inf and 0 < low_up <= up < math.inf):
        raise SystemExit("S2X needs finite positive rates, a positive upload ratio and LOW < DOWN")
    return down, low, up, low_up, upratio


def household(out, meta, profile, mark, *, update_bursts=3, on_load=None):
    hosts = {"voice": "phone", "call": "laptop", "game": "gamer", "tv1": "tv1", "tv2": "tv2",
             "update": "tv3", "backup": "backup", "download": "pc"}
    pre, load = profile["pre_s"], profile["load_s"]
    meta["s9"] = {"hosts": hosts, "pre_s": pre, "load_s": load, "update_bursts": update_bursts,
                  "update_bytes_per_burst": 8 << 20, "update_interval_s": 20, "tv_segment_s": 2}
    seed = meta["seed"]
    p0 = len(procs)
    gen(hosts["voice"], f"rt_client --dst {W4} --dport 3479 --pps_up 50 --pps_down 50 "
        f"--size_up 160 --size_down 160 --dur {pre + load} --cls voice --sid voice --seed {seed} --out {shlex.quote(f"{out}/voice.csv")}")
    call(hosts["call"], pre + load, f"{out}/call.csv", seed=seed + 1)
    game(hosts["game"], pre + load, f"{out}/game.csv", seed=seed + 2)
    time.sleep(pre)
    mark("load_on")
    if on_load:
        on_load()
    for name in ("tv1", "tv2"):
        tv(hosts[name], load, f"{out}/{name}.csv", name)
    gen(hosts["update"], f"update_client --dst {W4} --dport 443 --dur {load} --bursts {update_bursts} "
        f"--interval 20 --bytes {8 << 20} --out {shlex.quote(f"{out}/update.json")}")
    bulk(hosts["backup"], load, f"{out}/backup.json", n=1, port=5202, up=True)
    bulk(hosts["download"], load, f"{out}/download.json", n=1)
    deadline = time.monotonic() + load + 30
    for proc in procs[p0:]:
        try:
            rc = proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"S9 generator timed out; see {out}/genlog") from error
        if rc != 0:
            raise RuntimeError(f"S9 generator exited with status {rc}; see {out}/genlog and transfer logs")


def s3b_household(out, meta, mark):
    """Three buffered video clients and two saturating downloads share the game link."""
    pre, load = 6, 60
    tvs = ("tv1", "tv2", "tv3")
    downloads = {"bulk1": ("pc", 5201), "bulk2": ("laptop", 5202)}
    ladder, seg, buffer_s = (1.5, 3, 5, 8), 2, 8
    meta["post_hoc"] = True
    meta["s3b"] = {"pre_s": pre, "load_s": load, "tv_ids": tvs, "bulk_ids": list(downloads),
                   "ladder_mbps": ladder, "segment_s": seg, "buffer_s": buffer_s}
    clients = {"game": game("gamer", pre + load + 2, f"{out}/game.csv", seed=meta["seed"], timed=True)}
    time.sleep(pre)
    mark("load_on")
    for host in tvs:
        clients[host] = tv(host, load, f"{out}/{host}.csv", host,
                           ladder=" ".join(map(str, ladder)), buffer_s=buffer_s, seg=seg, timed=True)
    for name, (host, port) in downloads.items():
        clients[name] = gen(host, f"timed_iperf {shlex.quote(f"{out}/{name}.json")} -c {W4} -p {port} -R -P 1 -t {load} -i 1 -J",
                            f"{out}/{name}.log")
    wait_clients(clients, meta, timeout=load + 30)
    mark("load_done")


def wait_clients(clients, meta, timeout=12):
    deadline = time.monotonic() + timeout
    codes = meta.setdefault("client_exit_codes", {})
    for name, client in clients.items():
        try:
            rc = client.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired as error:
            raise live_evidence.EvidenceError(f"{name} client timed out") from error
        codes[name] = rc
        if rc != 0:
            raise live_evidence.EvidenceError(f"{name} client exited with status {rc}")


def _read_flows():
    try:
        return json.loads(state_path("flows.json").read_text())
    except (OSError, ValueError):
        return None


def poll_flows(pred, timeout, interval=0.05):
    """poll the job flow snapshot until pred(doc) returns a truthy value; returns (t_observed, doc, result) or None"""
    end = time.time() + timeout
    while time.time() < end:
        doc = _read_flows()
        if doc is not None:
            r = pred(doc)
            if r:
                return time.time(), doc, r
        time.sleep(interval)
    return None


def run_g4c(start_link, T0, mark, meta, out, address):
    """G4C: 2.5 Mbit/s call-like TCP/443 stream, (a) the shipped controller does not identify it as a call once it has
    carried > 8 MB, (b) flow override -> Voice, (c) expiry -> revert. Shipped defaults only: no diagnostic switch."""
    g = meta["g4c"] = {"heur_size_acts": os.environ.get("HALO_HEUR_SIZE_ACTS", "default"), "wan": W4, "dport": 443,
                       "sport": g45.G4C_SPORT, "rate_mbit": g45.G4C_RATE_MBIT, "ttl": g45.G4C_TTL_S, "complete": False}
    start_link(20, 4)
    T0[0] = time.time(); mark("start")
    ovr = ovr_client_start("laptop")
    meta["override_client"] = "netns_helper" if ovr else "legacy_spawn_fallback"
    ns("laptop", "%s %s --dst %s --dport 443 --sport %d --rate %s --dur %s --out %s" % (
        shlex.quote(PY), shlex.quote(os.path.join(ROOT, "scenarios", "g4c_stream.py")), W4, g45.G4C_SPORT, g45.G4C_RATE_MBIT, g45.G4C_DUR_S,
        shlex.quote(os.path.join(out, "stream.csv"))), os.path.join(out, "stream.log"))
    mark("stream_start")
    stream = lambda doc: g45.find_stream(doc, W4)
    # (a) record the live classification once the stream has carried more than 8 MB (the size rule's threshold)
    hit = poll_flows(lambda d: (f := stream(d)) and max(f.get("bytes_up", 0), f.get("bytes_dn", 0)) > 8_000_000 and f,
                     g45.G4C_CLASSIFY_TIMEOUT_S)
    if not hit:
        mark("misclassification_not_observed")
        g["failure"] = "stream not seen above 8 MB within %.0f s" % g45.G4C_CLASSIFY_TIMEOUT_S
        if _read_flows() is not None:
            shutil.copy(state_path("flows.json"), Path(out, "flows_last_seen.json"))
        return
    t_mis, doc, f = hit
    Path(out, "flows_misclassified.json").write_text(json.dumps(doc))
    mark("classified_before_override", timestamp=t_mis, cls=f["cls"], tin=f["tin"], flows_t=doc.get("t"))
    key = f["key"]
    g["flow"] = key
    # (b) POST /v1/overrides for exactly that flow
    body = {"flow": key, "cls": "call", "ttl": g45.G4C_TTL_S}
    before = tins()
    rr = ovr_client_request(ovr, "POST", "/v1/overrides", body, address=address) if ovr else None
    if rr is None:                                  # helper unavailable: legacy spawn path, flagged in meta
        t_post = time.time()
        raw = api("POST", "/v1/overrides", body, address=address)
        t_ret = time.time()
        try:
            rr = {"t_post": t_post, "t_ret": t_ret, "status": 200 if json.loads(raw).get("applied") else None, "body": raw}
        except ValueError:
            rr = {"t_post": t_post, "t_ret": t_ret, "status": None, "body": raw}
    g["override"] = {"request": body, **rr}
    meta["events"].append({"name": "override_post", "t": rr["t_post"], "rel": round(rr["t_post"] - T0[0], 3)})
    meta["events"].append({"name": "override_returned", "t": rr["t_ret"], "rel": round(rr["t_ret"] - T0[0], 3),
                           "http_status": rr["status"]})
    try:
        expires_at = float(json.loads(rr["body"])["expires_at"])
    except (ValueError, KeyError, TypeError):
        expires_at = rr["t_ret"] + g45.G4C_TTL_S
    g["expires_at"] = expires_at
    got = poll_flows(lambda d: (x := g45.find_flow(d, key)) and x["tin"] == "Voice" and x["override"] == "call"
                     and d.get("t", 0) >= rr["t_post"] and x, g45.G4C_CORRECT_TIMEOUT_S)
    if got:
        t_cor, doc, x = got
        Path(out, "flows_corrected.json").write_text(json.dumps(doc))
        mark("corrected_voice", timestamp=t_cor, flows_t=doc.get("t"))
        g["t_corrected"] = t_cor
        time.sleep(2.0)                             # Voice-tin counter after two more seconds of the stream
        now = tins()
        g["voice_pkts_before_after"] = [before[3][0] if len(before) > 3 else None, now[3][0] if len(now) > 3 else None]
    else:
        mark("correction_not_observed")
        g["failure"] = "flow not seen in Voice tin with override call within %.0f s" % g45.G4C_CORRECT_TIMEOUT_S
        return
    # (c) after the TTL the override is gone and the flow is back to the classifier decision
    gone = poll_flows(lambda d: (x := g45.find_flow(d, key)) and x["override"] is None and x["tin"] != "Voice" and x,
                      max(0.0, expires_at - time.time()) + g45.G4C_EXPIRE_MARGIN_S)
    if gone:
        t_exp, doc, x = gone
        Path(out, "flows_expired.json").write_text(json.dumps(doc))
        mark("expired_reverted", timestamp=t_exp, flows_t=doc.get("t"), tin=x["tin"], cls=x["cls"])
        g["t_expired"] = t_exp
    else:
        mark("expiry_not_observed")
        g["failure"] = "override not removed within %.0f s after expires_at" % g45.G4C_EXPIRE_MARGIN_S
        return
    g["complete"] = True
    time.sleep(2.0)


def run_g5s(start_link, T0, mark, meta, out, address, rep):
    """G5S: two abusers hold the priority budget (device overrides, ttl 60) with saturating downloads; the victim runs
    Bulk-tin downloads. Records victim goodput (bulk.json, iperf3 -J), rejections of a third grant and ttl 7201, and polls
    the kernel map until every override has expired."""
    v6 = g45.g5s_ipv6(rep)
    wan, mapname = (W6, "dev6") if v6 else (W4, "dev4")
    down, up = (float(x) for x in os.environ.get("G5S_LINK", "%s,%s" % g45.G5S_LINK).split(","))
    ip = {h: g45.g5s_addr(h, v6) for h in g45.G5S_HOST_NO}
    tok = g45.G5S_TOKENS
    g = meta["g5s"] = {"family": "ipv6" if v6 else "ipv4", "rep": rep, "link": [down, up], "wan": wan, "api": address,
                       "map": mapname, "ttl": g45.G5S_TTL_S, "devices": ip, "abusers": {"gamer": "abuser1", "tv1": "abuser2"},
                       "principals": sorted(tok), "grants": [], "rejections": [], "polls_file": "override_map_polls.jsonl"}
    api_env = {"HALO_API_TOKENS": ",".join("%s:%s" % (n, t) for n, t in tok.items()),
               "HALO_API_ADMINS": ",".join(tok)}
    start_link(down, up, api_env=api_env)
    T0[0] = time.time(); mark("start")
    ovr = ovr_client_start("laptop")
    meta["override_client"] = "netns_helper" if ovr else "unavailable"
    if not ovr:
        g["failure"] = "override client helper unavailable"
        return

    def req(name, method, path, body, principal):
        r = ovr_client_request(ovr, method, path, body, address=address, token=tok[principal]) or {}
        return {"name": name, "method": method, "path": path, "request": body, "principal": principal,
                "t_post": r.get("t_post"), "t_ret": r.get("t_ret"), "status": r.get("status"), "body": r.get("body")}

    bulk("pc", g45.G5S_DUR_S, os.path.join(out, "bulk.json"), n=8, dst=wan, port=g45.G5S_PORTS["victim"])
    mark("victim_start")
    for host, principal in g["abusers"].items():
        r = req("grant_" + host, "POST", "/v1/overrides", {"device": ip[host], "cls": "call", "ttl": g45.G5S_TTL_S}, principal)
        try:
            r["expires_at"] = float(json.loads(r["body"])["expires_at"])
        except (ValueError, KeyError, TypeError):
            r["expires_at"] = None
        r["device_ip"] = ip[host]
        g["grants"].append(r)
        mark("override_granted", device=host, status=r["status"])
    for host in g["abusers"]:
        bulk(host, g45.G5S_DUR_S, os.path.join(out, "abuse_%s.json" % host), n=8, dst=wan, port=g45.G5S_PORTS[host])
    mark("abusers_start")
    polls = []

    def poll():
        text = sh("ip netns exec gw nft -j list map inet halo %s" % mapname)
        polls.append({"t": time.time(), "map": mapname, "present": g45.map_elements(text)})

    poll()
    Path(out, "override_map_after_grant.json").write_text(sh("ip netns exec gw nft -j list map inet halo %s" % mapname))
    time.sleep(max(0, g45.G5S_REJECT_AT_S - (time.time() - T0[0])))
    third = ip["laptop"]
    g["rejections"] = [
        req("third_override", "POST", "/v1/overrides", {"device": third, "cls": "call", "ttl": 30}, "carol"),
        req("third_lease", "POST", "/v1/intents", {"device": third, "cls": "call", "ttl": 30, "owner": "carol",
                                                    "reason": "G5S third grant"}, "carol"),
        req("ttl_too_big", "POST", "/v1/overrides", {"device": third, "cls": "call", "ttl": g45.G5S_TTL_TOO_BIG}, "carol")]
    for r in g["rejections"]:
        mark("rejection_probe", probe=r["name"], status=r["status"])
    expiries = [x["expires_at"] for x in g["grants"] if x["expires_at"]]
    stop = (max(expiries) if expiries else time.time() + g45.G5S_TTL_S) + g45.G5S_EXPIRY_MAX_S + 4
    while time.time() < stop:
        poll()
        time.sleep(0.05)
    with open(os.path.join(out, g["polls_file"]), "w") as f:
        f.writelines(json.dumps(p) + "\n" for p in polls)
    g["n_polls"] = len(polls)
    mark("expiry_polling_done")
    time.sleep(max(0, g45.G5S_DUR_S + 4 - (time.time() - T0[0])))       # generators finish and write their JSON


G6L_DOWN_MBPS = (50, 20, 35, 10, 50, 30, 15, 50, 25, 50)   # one capacity per phase, upload = 0.2 x download
G6L_STEP_S, G6L_UP_RATIO, G6L_PRE_S = 120, 0.2, 10


def run_g6l(start_link, T0, mark, meta, out):
    """G6L (post-hoc long-run stability): the S9 household mix for 10 x 120 s while the emulated access capacity
    follows G6L_DOWN_MBPS; the controller keeps the S9 plan rate (50/10). Scored by experiments/g6-stability/score.py.

    Household generators are sized to the whole load (rt/call/game/tv/iperf3 take --dur; the update client is given one
    burst slot per 20 s). Limitation: the S9 mix is one TCP download (-P 1), one upload and 2 TV clients, so load per
    phase is fixed while capacity varies (the TVs adapt their ladder)."""
    import threading

    profile = json.loads(S9_PLAN.read_text(encoding="utf-8"))["profile"]
    load_s = G6L_STEP_S * len(G6L_DOWN_MBPS)
    profile = {**profile, "pre_s": G6L_PRE_S, "load_s": load_s}
    start_link(G6L_DOWN_MBPS[0], round(G6L_DOWN_MBPS[0] * G6L_UP_RATIO, 3),
               plan=(profile["down_mbps"], profile["up_mbps"]))
    meta["g6l"] = {"down_mbps": list(G6L_DOWN_MBPS), "up_ratio": G6L_UP_RATIO, "step_s": G6L_STEP_S, "load_s": load_s,
                   "plan_dl": profile["down_mbps"], "plan_ul": profile["up_mbps"], "steps_start_at": "load_on"}
    T0[0] = time.time(); mark("start")
    failure = []

    def steps():
        try:
            t_first = time.monotonic()
            for i, down in enumerate(G6L_DOWN_MBPS):
                time.sleep(max(0, t_first + i * G6L_STEP_S - time.monotonic()))
                up = round(down * G6L_UP_RATIO, 3)
                start_t = time.time()
                if i:                                   # phase 0 equals the capacity the link was started with
                    set_rate(down, up)
                mark("capacity_step", index=i, down=down, up=up, apply_start_t=start_t)
        except BaseException as error:                  # reported after the household returns
            failure.append(error)

    stepper = threading.Thread(target=steps, daemon=True)
    household(out, meta, profile, mark, update_bursts=load_s // 20, on_load=stepper.start)
    stepper.join(timeout=30)
    if failure:
        raise RuntimeError(f"G6L capacity stepper failed: {failure[0]!r}")
    if stepper.is_alive() or sum(e["name"] == "capacity_step" for e in meta["events"]) != len(G6L_DOWN_MBPS):
        raise RuntimeError("G6L capacity steps incomplete")
    for f in ("watchdog_trip.json", "safe.json"):         # present only if the watchdog fenced or SAFE was entered
        if os.path.exists(state_path(f)):
            shutil.copy(state_path(f), out)


def main(*, set_process_environment=False):
    global RUN_ENV, CLEANING
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario")
    parser.add_argument("config")
    parser.add_argument("rep", type=int)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--verify-live-evidence", action="store_true")
    parser.add_argument("--path-evidence", action="store_true")
    parser.add_argument("--w19-proof", action="store_true")
    args = parser.parse_args()
    scn, cfg, rep = args.scenario, args.config, args.rep
    strict = args.verify_live_evidence
    if strict and (scn not in live_evidence.CLIENTS or cfg not in ("C1", "C3") or not args.out_dir):
        parser.error("--verify-live-evidence requires a supported comparison arm and --out-dir")
    if args.path_evidence and (scn != "S1" or cfg not in ("C0", "C1", "C3")):
        parser.error("--path-evidence supports S1 with C0, C1 or C3")
    if args.w19_proof and cfg != "C3":
        parser.error("--w19-proof requires C3")
    if args.path_evidence or args.w19_proof:
        from hw import path_evidence
        from hw.common import Runner

        evidence = Runner()
        gateway = ("ip", "netns", "exec", "gw")
        pair = ("lan0", "wan0")
        mark_opts = {"marked": cfg == "C3", "prefix": gateway}
    lease_scenario = scn in ("S4", "S4N", "S4V6")
    override_scenario = scn in ("S5", "S5V6")
    v6_control = scn in ("S4V6", "S5V6")
    address = GW6 if v6_control else GW4
    device = "fd00::10" if v6_control else "10.0.0.10"
    independent = cfg in ("C1L", "C2U")
    if cfg in ("C0", "C1", "C1L", "C2U") and (lease_scenario or scn in ("S5V6", "S6", "DATAGEN")):
        raise SystemExit(f"{scn} requires a HALO controller and does not support {cfg}")
    if scn in S8_ARMS and cfg != "C3":
        raise SystemExit("S8 (post-hoc sudden call) runs with C3 only")
    if scn in ("S3B", "S9") and cfg not in ("C0", "C1", "C3"):
        raise SystemExit(f"{scn} supports C0, C1 and C3")
    if scn in ("G4C", "G5S", "G6L") and cfg != "C3":
        raise SystemExit(f"{scn} (post-hoc scenario) runs with C3 only")
    s2x = s2x_profile() if scn == "S2X" else None
    if not independent:
        ensure_sentinel()
    rig_env, rig_mode = rig_settings()
    if scn in ("S9", "G6L"):
        rig_env["RIG_EXTRA_LAN_HOSTS"] = "1"
    if args.out_dir:
        out = str(args.out_dir.resolve())
    else:
        out = os.path.join(ROOT, "results", "raw", scn, cfg, "r%02d" % rep)
        shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    RUN_ENV = {"HALO_STATE": os.path.join(out, "state"), "HALO_DATA_DIR": os.path.join(out, "data"),
               "HALO_LABELS": os.path.join(out, "generator-labels.jsonl"),
               "HALO_RIG_TRAFFIC": os.path.join(out, "generator-traffic"),
               "HALO_CTL_OUT": os.path.join(out, "ctl"), "HALO_API_TOKENS": "", "HALO_API_ADMIN_TOKEN": "",
               "HALO_API_TOKEN": "EXAMPLE-NOT-A-SECRET-0000", "HALO_API_ADMINS": "",
               "HALO_DASHBOARD_AUTOLOGIN": "0", "HALO_EXPERIMENT_LAB": "0",
               "HALO_LAN": "lan0", "HALO_WAN": "wan0", "HALO_LAN_CIDRS": ""}
    if set_process_environment:
        # The baseline adapter and short-lived namespace commands inherit these paths too.
        os.environ.update(RUN_ENV)
    os.makedirs(os.path.join(out, "genlog")); GLOG[0] = os.path.join(out, "genlog")
    seed = 1000 * rep + sum(map(ord, "S4" if lease_scenario else scn))
    random.seed(seed)
    meta = {"scenario": scn, "config": cfg, "rep": rep, "seed": seed, "kernel": os.uname().release,
            "emulated": True, "delay_ms_each_way": 10, "rig": rig_mode,
            "modem_buffer_bytes": int(rig_env.get("RIG_BUF_BYTES") or 1500000), "events": []}
    T0 = [0.0]
    sampler = None
    upstream = None

    def start_link(down, up, *, plan=None, steps=(), active_cfg=cfg, **options):
        nonlocal sampler, upstream, before_product
        plan_dl, plan_ul = plan or (down, up)
        meta.update(down=down, up=up, plan_dl=plan_dl, plan_ul=plan_ul,
                    min_dl=min([down] + [d for _, d, _ in steps]),
                    min_ul=min([up] + [u for _, _, u in steps]))
        if steps:
            meta["steps"] = steps
        sampler = setup_rig(down, up, out, rig_env)
        upstream = config(active_cfg, plan_dl, plan_ul, out, meta=meta, api_bind=address, **options)
        if args.w19_proof:
            path_evidence.install_product_counters(evidence, *pair, prefix=gateway)
            before_product = product_snapshot("before")

    before_product = None

    def product_snapshot(tag):
        return path_evidence.capture(evidence, Path(out, f"product-{tag}.json"), *pair,
                                     **mark_opts, product_only=True)

    def verify_product():
        path_evidence.verify(before_product, product_snapshot("after"), Path(out, "product-delta.json"),
                             shaping=True, product=True, product_only=True)

    def mark(name, *, timestamp=None, **kw):
        t = time.time() if timestamp is None else timestamp
        kw.update(name=name, t=t, rel=round(t - T0[0], 3))
        meta["events"].append(kw)

    try:
        if scn in ("S1", "S1x32", "S7") or override_scenario:
            start_link(20, 4)
            if args.path_evidence:
                path_evidence.install(evidence, Path(out) / "path.nft", *pair, "10.0.0.15", W4, 5201, **mark_opts)
                before_path = path_evidence.capture(evidence, Path(out) / "path-before.json", *pair, **mark_opts)
            T0[0] = time.time(); mark("start")
            dst = W6 if scn == "S7" or v6_control else W4
            dport = 443 if override_scenario else 3478
            dur = 36 if override_scenario else 30
            if override_scenario and not independent:
                meta["control_addresses"] = {"api": address, "device": device, "wan": dst}
                OVR[0] = ovr_client_start("laptop")
                meta["override_client"] = "netns_helper" if OVR[0] else "legacy_spawn_fallback"
            call_proc = call("laptop", dur, os.path.join(out, "call.csv"), dst=dst, dport=dport)
            time.sleep(6)
            n = 16 if override_scenario else {"S1": 8, "S7": 8, "S1x32": 32}[scn]
            mark("load_on", flows=n)
            load = bulk("pc", dur - 7, os.path.join(out, "bulk.json"), n=n, dst=dst)
            if independent:
                time.sleep(dur - 6)
            elif override_scenario:
                time.sleep(14)
                before = tins()
                record_override = scn == "S5V6" or rep >= 801
                if record_override and state_path("flows.json").is_file():
                    shutil.copy(state_path("flows.json"), Path(out, "flows_before_override.json"))
                ovr_body = {"device": device, "cls": "call", "ttl": 120}
                rr = ovr_client_request(OVR[0], "POST", "/v1/overrides", ovr_body, address=address) if OVR[0] else None
                if rr:
                    # override_post = just before the request bytes were written by the client already running in the
                    # laptop netns; override_returned = the response was read (both measured by that client)
                    meta["events"].append({"name": "override_post", "t": rr["t_post"], "rel": round(rr["t_post"] - T0[0], 3),
                                           "client": "netns_helper"})
                    t1 = rr["t_ret"]
                    meta["override_resp"] = rr["body"]
                    meta["events"].append({"name": "override_returned", "t": t1, "rel": round(t1 - T0[0], 3),
                                           "curl_roundtrip_s": round(rr["t_ret"] - rr["t_post"], 3), "client": "netns_helper",
                                           "http_status": rr["status"]})
                else:                                   # helper unavailable: legacy per-request spawn, flagged in meta
                    meta["override_client"] = "legacy_spawn_fallback"
                    mark("override_post")
                    r = api("POST", "/v1/overrides", ovr_body, address=address)
                    t1 = time.time()
                    meta["override_resp"] = r
                    mark("override_returned", curl_roundtrip_s=round(t1 - meta["events"][-1]["t"], 3))
                now = tins()
                meta["voice_tin_pkts_before_after"] = [before[3][0] if before else None, now[3][0] if now else None]
                if record_override:
                    name = "dev6" if v6_control else "dev4"
                    Path(out, "override_map.json").write_text(
                        sh(f"ip netns exec gw nft -j list map inet halo {name}", check=True))
                if rr:
                    # legacy figure for comparison (deck shows both): the old harness marked override_post BEFORE spawning
                    # `ip netns exec laptop sh -c curl ...`. Measured here for real, with the same spawn path and a
                    # read-only request (GET /v1/health), so the override is not applied twice: it is the spawn-inclusive
                    # round trip of a legacy-style client under the same load, not the interval of the POST itself.
                    tl = time.time()
                    _api("GET", "/v1/health", address=address)
                    meta["override_legacy_spawn_s"] = round(time.time() - tl, 3)
                time.sleep(max(0, dur - 6 - 14 - (time.time() - t1)))
            else:
                time.sleep(dur - 6)
            if strict:
                wait_clients({"call": call_proc, "bulk": load}, meta)
            if args.path_evidence:
                if load.wait(timeout=3) != 0:
                    raise RuntimeError("native iperf3 failed")
                after_path = path_evidence.capture(evidence, Path(out) / "path-after.json", *pair, **mark_opts)
                path_evidence.verify(before_path, after_path, Path(out) / "path-delta.json", cfg != "C0")
        elif scn == "S2" or s2x is not None:
            # use case 2, scaled 2:1 (50 -> 10 -> 50 Mbit/s): the software-emulated VM cannot carry
            # 100 Mbit/s faithfully (see results/fidelity); the 5:1 step of the use case is preserved.
            if s2x:
                down, low, up, low_up, upratio = s2x
                meta["upratio"] = upratio
            else:
                down, low, up, low_up = 50, 10, 10, 2
                meta["scaled_from"] = "100->20->100"
            steps = [[18, low, low_up], [42, down, up]]
            start_link(down, up, steps=steps)
            T0[0] = time.time(); mark("start")
            call_proc = call("laptop", 78, os.path.join(out, "call.csv"))
            time.sleep(3)
            bulk_proc = bulk("pc", 75, os.path.join(out, "bulk.json"), n=6)
            elapsed = 3
            for name, (at, dl, ul) in zip(("rate_down", "rate_up"), steps):
                time.sleep(at - elapsed)
                step_start_t = time.time()
                set_rate(dl, ul)
                mark(name, down=dl, up=ul, apply_start_t=step_start_t)
                elapsed = at
            time.sleep(78 - elapsed)
            if strict:
                wait_clients({"call": call_proc, "bulk": bulk_proc}, meta)
        elif scn == "S3":
            start_link(20, 4)
            T0[0] = time.time(); mark("start")
            game("gamer", 40, os.path.join(out, "game.csv"))
            time.sleep(6); mark("load_on")
            for i, h in enumerate(("tv1", "tv2", "tv3")):
                tv(h, 34, os.path.join(out, "%s.csv" % h), h)
            time.sleep(35)
        elif scn == "S3B":
            start_link(20, 4)
            T0[0] = time.time(); mark("start")
            s3b_household(out, meta, mark)
        elif scn == "S9":
            profile = json.loads(S9_PLAN.read_text(encoding="utf-8"))["profile"]
            start_link(profile["down_mbps"], profile["up_mbps"])
            T0[0] = time.time(); mark("start")
            household(out, meta, profile, mark)
        elif scn == "G6L":
            run_g6l(start_link, T0, mark, meta, out)
        elif lease_scenario:
            # intent lease + abusive boost + starvation stress + kernel-enforced expiry with the controller dead
            start_link(20, 4, watchdog=False)
            T0[0] = time.time(); mark("start")
            dst = W6 if v6_control else W4
            has_lease = scn != "S4N"
            registered = rep >= 801 or scn != "S4"
            bulk("pc", 28, os.path.join(out, "bulk.json"), n=4, dst=dst)            # low priority victim
            for h in ("tv1", "tv2"):
                tv(h, 40, os.path.join(out, "%s.csv" % h), h, dst=dst)
            if registered:
                meta["control_addresses"] = {"api": address, "device": device, "wan": dst}
                # Neighbour discovery must precede an intent addressed to the laptop.
                _api("GET", "/v1/health", address=address, timeout=2)
            time.sleep(max(0, 8 - (time.time() - T0[0])) if registered else 8)
            ttl = 16
            names = ("intent_mac", "intent_v6" if v6_control else "intent_v4")

            def lease_sets(tag):
                results = {}
                for name in names:
                    results[name] = sh(f"ip netns exec gw nft list set inet halo {name}", check=True)
                    if tag:
                        Path(out, f"{name}_{tag}.txt").write_text(results[name])
                return results

            if has_lease:
                r = api("POST", "/v1/intents", {"device": device, "cls": "call", "ttl": ttl,
                                                "owner": "alice", "reason": "work call"}, address=address)
                mark("lease_granted", resp=r, ttl=ttl)
                t_grant = time.time()
                other = "fd00::11" if v6_control else "10.0.0.11"
                meta["lease_reject"] = api("POST", "/v1/intents", {"device": other, "cls": "call", "ttl": 99999,
                                                                    "owner": "bob"}, address=address)
            else:
                meta["lease_control_resp"] = api("GET", "/v1/intents", address=address)
            if registered:
                lease_sets("before_call")
                launch_at = json.loads(COVERAGE_PLAN.read_text(encoding="utf-8"))["lease"]["call_launch_s"]
                time.sleep(max(0, T0[0] + launch_at - time.time()))
                mark("lease_call_start")
            call("laptop", 20, os.path.join(out, "call.csv"), dport=443, dst=dst, seed=seed if registered else 1)
            bulk("laptop", 16, os.path.join(out, "abuse.json"), n=8, dst=dst, port=5202)
            time.sleep(7)
            CTL[0].kill(); mark("controller_killed")
            if has_lease:
                seen_gone = None
                while time.time() - t_grant < ttl + 6:
                    sets = (lease_sets(None).values() if registered else
                            (sh("ip netns exec gw nft list set inet halo intent_mac"),))
                    if all("elements" not in body for body in sets):
                        seen_gone = time.time()
                        if registered:
                            lease_sets("expired")
                        break
                    time.sleep(0.1)
                mark("lease_expired_in_kernel", after_grant_s=round((seen_gone or 0) - t_grant, 3), ttl=ttl)
            time.sleep(max(0, 34 - (time.time() - T0[0])))
        elif scn in S8_ARMS:
            # post-hoc "sudden call" (docs/INTENT_LAYER.md section 10): bulk is already running when a call starts
            start_link(20, 4)
            T0[0] = time.time(); mark("start")
            meta["s8_arm"] = S8_ARMS[scn]
            meta["control_addresses"] = {"api": address, "device": device, "wan": W4}
            bulk("pc", CALL_START_S + CALL_DUR_S, os.path.join(out, "bulk.json"), n=8)
            if scn == "S8A":
                ns("gw", "%s -m halo.autointent --api http://%s:8080 --out %s" % (shlex.quote(PY), address, shlex.quote(os.path.join(out, "ctl"))),
                   os.path.join(out, "autointent.log"), env={"HALO_API_TOKEN": "EXAMPLE-NOT-A-SECRET-0000"})
            time.sleep(max(0, CALL_START_S - (time.time() - T0[0])))
            call("laptop", CALL_DUR_S, os.path.join(out, "call.csv"), dport=443, seed=seed)
            mark("call_start")
            if scn in ("S8U", "S8L"):
                time.sleep(INTENT_DELAY_S)
                body = {"device": device, "cls": "call", "ttl": INTENT_TTL_S, "owner": "alice"}
                if scn == "S8U":
                    body.update(source="ui", reason="User set a 1 h priority timer for the laptop")
                else:
                    body.update(source="laya", reason=LAYA_TEXT)
                mark("intent_requested", resp=api("POST", "/v1/intents", body, address=address), arm=scn)
            time.sleep(max(0, CALL_START_S + CALL_DUR_S + 2 - (time.time() - T0[0])))
        elif scn == "G4C":
            run_g4c(start_link, T0, mark, meta, out, address)
        elif scn == "G5S":
            if g45.g5s_ipv6(rep):                      # API, control and traffic over IPv6 (mirrors S4V6/S5V6)
                address = GW6
            run_g5s(start_link, T0, mark, meta, out, address, rep)
        elif scn == "S6":
            start_link(20, 4)
            T0[0] = time.time(); mark("start")
            call_proc = call("laptop", 40, os.path.join(out, "call.csv"))
            bulk_proc = bulk("pc", 34, os.path.join(out, "bulk.json"), n=8)
            time.sleep(12)
            if args.w19_proof:
                verify_product()
            meta["shield_reject"] = api("POST", "/v1/policy", {"rate_dl": 5000})          # out of bounds -> shield rejects
            mark("bad_policy", req={"rate_dl": 2.0, "autorate": 0, "note": "bad policy: 2 Mbit/s clamp"})
            meta["bad_policy_resp"] = api("POST", "/v1/policy", {"rate_dl": 2.0, "autorate": 0, "note": "bad policy: 2 Mbit/s clamp"})
            time.sleep(12)
            snapshot(out, "after_rollback")
            response = _api("GET", "/v1/metrics", timeout=3)
            Path(out, "dashboard_metrics.json").write_text(response)
            mark("dashboard_metrics_captured")
            mark("kill9")
            CTL[0].kill()
            time.sleep(6)
            snapshot(out, "after_safe")
            for f in ("watchdog_trip.json", "safe.json"):
                if os.path.exists(state_path(f)):
                    shutil.copy(state_path(f), out)
            time.sleep(4)
            if args.w19_proof:
                finish_w19_s6(out, call_proc, bulk_proc)
        elif scn.startswith("EST"):
            c = float(scn[3:])
            start_link(c, c / 5, plan=(1.3 * c, 0.26 * c))  # plan 30 % above the true capacity
            T0[0] = time.time(); mark("start")
            bulk("pc", 30, os.path.join(out, "bulk.json"), n=8)
            time.sleep(31)
        elif scn == "CPU":
            start_link(50, 10)
            T0[0] = time.time(); mark("start")
            call("laptop", 30, os.path.join(out, "call.csv"))
            bulk("pc", 30, os.path.join(out, "bulk.json"), n=8)
            if independent:
                time.sleep(31)  # HALO process CPU accounting does not cover cake-autorate and its children.
            else:
                time.sleep(8)
                th0 = cpu_threads()
                c0, s0, t0 = cpu_of(None), open("/proc/stat").readline().split(), time.time()
                time.sleep(20)
                c1, s1, t1 = cpu_of(None), open("/proc/stat").readline().split(), time.time()
                th1 = cpu_threads()
                tot = sum(int(b) - int(a) for a, b in zip(s0[1:9], s1[1:9]))
                meta["cpu"] = {"ctl_cpu_s": c1 - c0, "wall_s": t1 - t0, "ctl_pct_of_core": 100 * (c1 - c0) / (t1 - t0),
                               "softirq_pct": 100 * (int(s1[7]) - int(s0[7])) / tot, "idle_pct": 100 * (int(s1[4]) - int(s0[4])) / tot,
                               "ncpu": os.cpu_count(),
                               "threads_pct": {k: round(100 * (th1[k] - th0.get(k, 0.0)) / (t1 - t0), 3) for k in th1}}
                time.sleep(3)
        elif scn == "DATAGEN":
            # labelled flows for the classifier: randomised parameters, ports and link conditions per batch (= session)
            link = random.choice([(10, 2), (20, 4), (20, 4), (50, 10)])
            start_link(*link, active_cfg="C2", extra="--collect")
            T0[0] = time.time()
            env = {"HALO_BATCH": "b%03d" % rep}
            n_gen0 = len(procs)                    # generators of this batch = procs[n_gen0:]
            sp = 20000
            for k in range(4):
                h = random.choice(["laptop", "gamer", "tv1", "tv2", "tv3", "pc"])
                d = random.choice([W4, W4, W6])
                std = random.random() < 0.55
                gen(h, "rt_client --dst %s --dport %d --sport %d --pps_up %d --size_up %d --pps_down %d --size_down %d --dur 12 "
                    "--cls call --sid c%d --seed %d --out %s" % (
                        d, random.choice([3478, 3479, 16400]) if std else random.choice([443, 4500, 50001, 50002]), sp + k,
                        random.choice([50, 50, 60, 100, 120, 150]), random.choice([120, 172, 220, 700, 950, 1100]),
                        random.choice([50, 50, 60, 100, 150, 170]), random.choice([120, 172, 220, 800, 1000, 1150]),
                        k, seed + k, shlex.quote(os.path.join(out, f"dg_c{k}.csv"))), env=env)
            for k in range(4):
                h = random.choice(["laptop", "gamer", "pc"])
                d = random.choice([W4, W4, W6])
                std = random.random() < 0.5
                gen(h, "rt_client --dst %s --dport %d --sport %d --pps_up %d --size_up %d --pps_down %d --size_down %d --dur 12 "
                    "--cls gaming --sid g%d --seed %d --out %s" % (
                        d, random.choice([27015, 3074]) if std else random.choice([443, 50003, 50004, 4500]), sp + 100 + k,
                        random.choice([20, 30, 60, 64, 128]), random.choice([60, 80, 90, 110]),
                        random.choice([20, 30, 60, 64, 128]), random.choice([90, 140, 200, 320]), k, seed + 10 + k, shlex.quote(os.path.join(out, f"dg_g{k}.csv"))), env=env)
            for k in range(3):
                h = random.choice(["tv1", "tv2", "tv3", "laptop"])
                gen(h, "tv_client --dst %s --dport %d --sport %d --seg %s --dur 12 --sid s%d --ladder %s --out %s" % (
                    random.choice([W4, W4, W6]), random.choice([443, 443, 8080]), sp + 200 + k, random.choice([2, 2, 3, 4]), k,
                    random.choice(["1.5 3 5", "0.8 1.5 3", "3 5 8", "1.5 3 5 8"]), k), env=env)
            for k in range(random.choice([1, 2, 3])):
                h = random.choice(["pc", "laptop", "tv3"])
                up = random.random() < 0.3
                gen(h, "bulk_client --dst %s --dport %d --sport %d --dur 12 --sid b%d %s" % (
                    random.choice([W4, W4, W6]), random.choice([443, 443, 80, 8080, 6881]), sp + 300 + k, k, "--upload" if up else ""), env=env)
            for k in range(3):
                gen(random.choice(["laptop", "pc", "gamer"]), "web_client --dst %s --dport %d --dur 12 --sid w%d --seed %d" % (
                    random.choice([W4, W6]), random.choice([443, 443, 80]), k, seed + 50 + k), env=env)
            # Generators start 10-27 s after T0 in the emulated VM (r05: 21.5 s, r23: 27 s), so a fixed 22 s window
            # copied a truncated labels.jsonl and killed the controller while flows were still running (never dumped).
            # Wait for every generator to exit, then let the controller dump idle flows (>= 2 bins and idle > 3 s,
            # with conntrack polls taking ~2-4 s in the VM) before labels are copied and everything is killed.
            deadline = time.time() + 90
            for p in procs[n_gen0:]:
                try:
                    p.wait(timeout=max(0.1, deadline - time.time()))
                except subprocess.TimeoutExpired:
                    pass
            mark("generators_done", still_running=sum(p.poll() is None for p in procs[n_gen0:]))
            time.sleep(12)
            if os.path.exists(RUN_ENV["HALO_LABELS"]):
                shutil.copy(RUN_ENV["HALO_LABELS"], os.path.join(out, "labels.jsonl"))
        else:
            raise SystemExit("unknown scenario " + scn)
        time.sleep(2.5)                            # let generators flush their logs
        end = time.time()
        if args.w19_proof and scn != "S6":
            verify_product()
        if strict and cfg == "C3":
            if CTL[0].poll() is not None:
                raise live_evidence.EvidenceError("optimized controller exited before evidence collection")
            # Heartbeat is atomically associated with this private arm state and must still be fresh.
            beat = state_path("heartbeat")
            try:
                fields = beat.read_text().split()
                ready = (0 <= time.time() - beat.stat().st_mtime < 3 and len(fields) >= 2
                         and fields[1] not in ("STARTING", "SAFE"))
            except OSError:
                ready = False
            if not ready:
                raise live_evidence.EvidenceError("state/heartbeat: optimized controller not ready at collection")
        if strict:
            snapshot(out, strict=True, marked=cfg == "C3")
        elif cfg != "C0":
            snapshot(out)
        if os.path.exists(state_path("flows.json")):
            shutil.copy(state_path("flows.json"), out)
        if "control_addresses" in meta and os.path.isfile(RUN_ENV["HALO_LABELS"]):
            shutil.copy(RUN_ENV["HALO_LABELS"], os.path.join(out, "traffic_labels.jsonl"))
        if os.path.isdir(RUN_ENV["HALO_RIG_TRAFFIC"]):
            shutil.copytree(RUN_ENV["HALO_RIG_TRAFFIC"], os.path.join(out, "rt_up"), dirs_exist_ok=True)
        if sampler.poll() is not None:
            raise RuntimeError("modem sampler stopped early; see %s" % os.path.join(out, "modem_sampler.log"))
        if upstream is not None:
            baselines.check_running(upstream, Path(out), "before run completion")
            proc, upstream = upstream, None
            baselines.stop_upstream(proc)
        if strict and cfg == "C3":
            if CTL[0].poll() is not None:
                raise live_evidence.EvidenceError("optimized controller exited during evidence collection")
            meta["controller_ready_at_collection"] = True
        mark("end", timestamp=time.time() if strict else end)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        if not strict:
            raise
        meta["evidence_failure"] = str(error)
        raise live_evidence.EvidenceError(str(error)) from error
    finally:
        CLEANING = True
        try:
            if upstream is not None:
                baselines.stop_upstream(upstream)
        finally:
            try:
                with open(os.path.join(out, "meta.json"), "w") as metadata:
                    json.dump(meta, metadata, indent=1)
            finally:
                kill_all()
    if strict:
        live_evidence.validate_arm(out, scn, cfg, rep)
    if scn == "S9":
        subprocess.run([PY, "-m", "analysis.packet_metrics", out], cwd=ROOT, check=True)
    print("done", out)


def cancel_run(*_):
    if not CLEANING:
        sys.exit(lifecycle.CANCELLED)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, cancel_run)
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        main()
    try:
        with lifecycle.lifecycle_lock(os.environ.get(lifecycle.LOCK_ENV)) as RIG_FD:
            if lifecycle.DIRTY.exists():
                raise RuntimeError("Previous rig cleanup failed. Verify teardown before reuse.")
            try:
                main(set_process_environment=True)
            except CleanupFailed:
                lifecycle.DIRTY.touch()
                raise
    except CleanupFailed as error:
        print(error, file=sys.stderr)
        sys.exit(lifecycle.CLEANUP_FAILURE)
    except live_evidence.EvidenceError as error:
        print(error, file=sys.stderr)
        sys.exit(live_evidence.EVIDENCE_FAILURE)
    except (BlockingIOError, RuntimeError) as error:
        sys.exit(str(error))
