"""Run the W18 hardware testbed with a checkpoint around every stage and arm."""

import argparse
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import unified_diff
import fcntl
from hashlib import sha256
import ipaddress
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import signal
import sys
import time
import traceback
from uuid import uuid4

from halo.enforcer import Enforcer, cake_cmd, nft_table

from hw import path_evidence, phone, state
from hw.common import (
    ARMS, CLASSES, GATEWAY, IFB, INTERNET, LAN, NS, PEER, PHONE, PHONE_NET, PYTHON, ROOT,
    ROUTER, SERVERS, STOP_SIGNALS, VETH, VETH_ADDR, W19_NATIVE, W19_REPS, WAN,
    WIFI_PHYSICAL, WIFI_STA,
    Runner, cleanup_signals, defer_signals, on_signal,
    read_json, root_only, write_json,
)

HW = ROOT / "hw"
PHONE_SCRIPT = HW / "phone.py"
NX = ("ip", "netns", "exec", NS)
CONFIGS = dict(zip(ARMS, ("C0", "C1", "C3")))
PLAN = {"hybrid": (20.0, 4.0), "physical": (100.0, 100.0)}
PINNED_BASELINE = ROOT.parents[1] / ".orchestra/runs/hw/baseline-20261202T102325Z"
PINNED_MANIFEST = "02fd7688b58d71e1d8e3a734aca71c302814ec384974ae28b77ff91c175d2075"


@dataclass(frozen=True)
class PhoneNetwork:
    lan: str = LAN
    client: str = PHONE
    subnet: str = PHONE_NET
    gateway: str = GATEWAY
    router: str = ROUTER
    wifi: bool = False
    host_source: str | None = None
    subnet6: str | None = None

    @property
    def targets(self):
        return (self.router, INTERNET)


DEFAULT_NETWORK = PhoneNetwork()


def ssh(run, *remote, out, timeout=15, network=DEFAULT_NETWORK, check=None):
    # Use the checkout owner's SSH identity and normal host-key verification even under sudo.
    owner = pwd.getpwuid(ROOT.stat().st_uid)
    command = ["runuser", "-u", owner.pw_name, "--", "ssh", "-i", "~/.ssh/halo_oppo",
               "-p", "8022", "-o", "BatchMode=yes"]
    if network.host_source:
        command += ["-b", network.host_source, "-o", "StrictHostKeyChecking=yes",
                    "-o", "UpdateHostKeys=no", "-o", "ControlPath=none",
                    "-o", "ConnectTimeout=4"]
    user = os.environ.get("HALO_PHONE_USER")   # Termux account on the phone (personal detail: set via environment)
    if not user and run.dry:
        user = "<HALO_PHONE_USER>"
    if not user:
        raise RuntimeError("HALO_PHONE_USER is not set (Termux user on the test phone; see .env.example)")
    command.append(f"{user}@{network.client}")
    if network.wifi:
        remote += ("--source", network.client, "--gateway", network.gateway, "--router", network.router)
    options = {"check": check} if check else {}
    return run.call(*command, "LC_ALL=C " + shlex.join(["python3", "-", *remote]),
                    stdin=PHONE_SCRIPT, out=out, timeout=timeout, **options)


def preflight_tools(run, out, mode):
    requirements = ["ip", "tc", "nft", "sysctl", "nmcli", "rmmod"]
    if mode == "native":
        requirements += ["unshare", "mount", "flock", "ethtool", "awk", "ping", "iperf3", "curl"]
    else:
        requirements += ["runuser", "ssh"]
    if mode == "hybrid":
        requirements += ["modprobe", "ss", "iperf3"]
    for name in dict.fromkeys(requirements):
        if run.dry:
            run.log(("command", "-v", name))
        elif not shutil.which(name):
            raise RuntimeError(f"required host command missing: {name}")
    if mode in ("native", "hybrid"):
        run.call("iperf3", "--version", out=out / "host-iperf3.txt")
    if mode == "native":
        run.call(PYTHON, "-c", "import fastapi, uvicorn, xgboost, sklearn, numpy, scipy, matplotlib")
    run.call(PYTHON, "-c", "import halo.controller")


def preflight(run, out, mode):
    preflight_tools(run, out, mode)
    if mode == "native":
        return
    for dev, expected in ((LAN, GATEWAY + "/24"), (WAN, "192.168.1.26/24")):
        rows = state.json_cmd(run, "ip", "-j", "-4", "addr", "show", "dev", dev)
        if not run.dry and (not rows or "UP" not in rows[0]["flags"] or "LOWER_UP" not in rows[0]["flags"] or
                            expected not in {f"{a['local']}/{a['prefixlen']}" for a in rows[0]["addr_info"]}):
            raise RuntimeError(f"{dev} must be up and have {expected}")
    conn = state.text_cmd(run, "nmcli", "-g", "GENERAL.CONNECTION", "device", "show", LAN).strip()
    hotspot = state.text_cmd(run, "nmcli", "-g", "802-11-wireless.mode,802-11-wireless.ssid,ipv4.method",
                             "connection", "show", "HALO-Walk-AP").splitlines()
    forwarding = state.text_cmd(run, "sysctl", "-n", "net.ipv4.ip_forward").strip()
    client_route = state.json_cmd(run, "ip", "-j", "-4", "route", "get", PHONE)
    if not run.dry:
        write_json(out / "preflight.json", {"connection": conn, "hotspot": hotspot, "forwarding": forwarding,
                                            "client_route": client_route, "kernel": os.uname().release})
        if conn != "HALO-Walk-AP" or hotspot != ["ap", "HALO-Walk-Test", "shared"]:
            raise RuntimeError("activate the HALO-Walk-AP NetworkManager hotspot in IPv4 shared mode")
        if forwarding != "1" or not client_route or client_route[0].get("dev") != LAN:
            raise RuntimeError(f"IPv4 forwarding and the route to the phone via {LAN} must already be active")
    if run.dry:
        run.log(("iperf3", "--version"))
        run.log((*phone.PING, GATEWAY))
    ssh(run, "preflight", out=out / "phone-preflight.json")


@contextmanager
def checkpoint(run, path):
    mkdir(run, path)
    before = state.collect(run, path / "before")
    with active_checkpoints():
        journal = state.Checkpoint(run, path, before)
        try:
            yield before, journal
        finally:
            with cleanup_signals():
                state.restore(run, path, active=True)


@contextmanager
def active_checkpoints():
    if state.ACTIVE_CHECKPOINTS.get() is not None:
        yield
        return
    token = state.ACTIVE_CHECKPOINTS.set([])
    try:
        yield
    finally:
        state.ACTIVE_CHECKPOINTS.reset(token)


@contextmanager
def services():
    stack = ExitStack()
    try:
        yield stack
    finally:
        with cleanup_signals():
            stack.close()


def mkdir(run, path):
    if not run.dry:
        path.mkdir(mode=0o700)


def describe(run, path, mode, **fields):
    meta = {"class": CLASSES[mode], **fields}
    if run.dry:
        print(f"# {path}  {meta}", flush=True)
    else:
        write_json(path / "run.json", meta)


def routed_to(run, target, dev, gateway=None, *, network=DEFAULT_NETWORK):
    rows = state.json_cmd(run, "ip", "-j", "-4", "route", "get", target,
                          "from", network.client, "iif", network.lan)
    if not run.dry and (not rows or rows[0].get("dev") != dev or (gateway and rows[0].get("gateway") != gateway)):
        raise RuntimeError(f"forwarded route from {network.client} to {target} must use {dev}"
                           + (f" via {gateway}" if gateway else ""))


def check_native(run, out, *, w19=False):
    # The existing private mount and PID namespaces bound each scenario's lifetime.
    mounts = 'mount -t tmpfs -o mode=755 tmpfs /run && mount -t tmpfs -o mode=1777 tmpfs /tmp && exec "$@"'
    cells = W19_NATIVE if w19 else tuple(("S1", cfg) for cfg in CONFIGS.values())
    if w19:
        for scenario in dict.fromkeys(scenario for scenario, _ in cells):
            mkdir(run, out / scenario)
        for scenario, cfg in cells:
            mkdir(run, out / scenario / cfg)
    for rep in W19_REPS if w19 else (1,):
        for scenario, cfg in cells:
            arm = next(name for name, config in CONFIGS.items() if config == cfg)
            folder = out / scenario / cfg / f"r{rep:02d}" if w19 else out / arm
            mkdir(run, folder)
            fields = {"rep": rep} if w19 else {"plan_mbit": (20, 4)}
            describe(run, folder, "native", arm=arm, scenario=scenario, config=cfg, **fields)
            flags = ["--path-evidence"] if scenario == "S1" else []
            if w19 and cfg == "C3":
                flags.append("--w19-proof")
            with checkpoint(run, folder / "host") as (_, journal):
                journal.claim(modules=True)
                run.call("unshare", "--mount", "--pid", "--fork", "--kill-child", "--mount-proc",
                         "--propagation", "private", "bash", "-c", mounts, "hw-native", PYTHON, "-m",
                         "scenarios.run", scenario, cfg, str(rep), "--out-dir", folder / "scenario",
                         *flags, out=folder / "scenario.log", timeout=180)
            if run.dry and not w19:
                print("# Nested scenario setup and cleanup run in the private mount namespace.", flush=True)
                run.log((ROOT / "rig/rig_up.sh", "20", "4", "10"))
                run.log((ROOT / "rig/rig_down.sh",))


def htb_class(dev, rate, verb="replace"):
    return (*NX, "tc", "class", verb, "dev", dev, "parent", "1:", "classid", "1:1", "htb",
            "rate", f"{rate}mbit", "ceil", f"{rate}mbit", "burst", "15000", "cburst", "15000")


def htb(run, dev, rate):
    run.call(*NX, "tc", "qdisc", "replace", "dev", dev, "root", "handle", "1:", "htb", "default", "1")
    run.call(*htb_class(dev, rate))
    run.call(*NX, "tc", "qdisc", "replace", "dev", dev, "parent", "1:1", "handle", "10:", "netem",
             "delay", "10ms", "limit", "200")


def hybrid_network(run, journal, bottleneck, *, network=DEFAULT_NETWORK, forward_veth=False):
    with defer_signals():
        run.call("ip", "netns", "add", NS)
        identity = None
        try:
            identity = None if run.dry else state.namespace_id(NS)
        finally:
            journal.claim(netns=identity)
        if not run.dry and not identity:
            raise RuntimeError(f"could not identify new namespace: {NS}")
    run.call("ip", "link", "add", VETH, "type", "veth", "peer", "name", PEER, "netns", NS)
    run.call("ip", "-4", "addr", "add", VETH_ADDR, "dev", VETH)
    run.call("ip", "link", "set", VETH, "up")
    if forward_veth:
        run.call("sysctl", "-qw", f"net.ipv4.conf.{VETH}.forwarding=1")
    for dev in ("lo", PEER):
        run.call("ip", "-n", NS, "link", "set", dev, "up")
    for addr in SERVERS:
        run.call("ip", "-n", NS, "-4", "addr", "add", addr + "/29", "dev", PEER)
    run.call("ip", "-n", NS, "-4", "route", "add", network.subnet, "via", VETH_ADDR.split("/")[0])
    routed_to(run, SERVERS[0], VETH, network=network)
    if bottleneck:
        if run.dry or not Path("/sys/module/ifb").exists():
            run.call("modprobe", "ifb", "numifbs=0")
        run.call("ip", "-n", NS, "link", "add", IFB, "type", "ifb")
        run.call("ip", "-n", NS, "link", "set", IFB, "up")
        run.call(*NX, "tc", "qdisc", "add", "dev", PEER, "clsact")
        run.call(*NX, "tc", "filter", "add", "dev", PEER, "ingress", "protocol", "ip", "matchall",
                 "action", "mirred", "egress", "redirect", "dev", IFB)
        htb(run, PEER, 20)
        htb(run, IFB, 4)


def ready(run, *command):
    for _ in range(30):
        if run.call(*command, capture=True).strip() or run.dry:
            return
        time.sleep(0.1)
    raise RuntimeError(f"listener did not start: {shlex.join(command)}")


def install_static(run, journal, wan, rates, *, network=DEFAULT_NETWORK):
    for dev, rate, options in zip((network.lan, wan), rates, (Enforcer.DL_OPTS, Enforcer.UL_OPTS)):
        rate *= 0.95
        handle = state.fresh_cake_handle()
        command = cake_cmd(dev, "add", rate, options, handle=handle).split()
        if run.dry:
            run.call(*command)
            continue
        with defer_signals():
            options = {"download": dev == network.lan, "uplink": wan} if network.host_source else {}
            state.install_static_root(run, journal, dev, handle, rate, command, wifi=network.wifi, **options)


def start_arm(run, out, mode, arm, wan, journal, processes, *, proof_flow=None,
              network=DEFAULT_NETWORK, rates=None, rtt_reflectors=()):
    shaping, marked = arm != "off", arm == "halo"
    rates = PLAN[mode] if rates is None else rates
    cfg = {"HALO_LAN": network.lan, "HALO_WAN": wan,
           "HALO_LAN_CIDRS": " ".join(filter(None, (network.subnet, network.subnet6))),
           "HALO_STATE": str(out / "halo-state")}
    if not marked:
        if shaping:
            install_static(run, journal, wan, rates, network=network)
        return None

    with defer_signals():
        run.call("ip", "link", "add", "mon0", "type", "dummy")
        index = None
        try:
            links = state.json_cmd(run, "ip", "-j", "link", "show", "dev", "mon0")
            index = None if run.dry else links[0]["ifindex"]
        finally:
            journal.claim(monitor=index)
        if not run.dry and (type(index) is not int or index <= 0):
            raise RuntimeError("could not identify new monitor: mon0")
    marker, handle = create_marking_table(run, journal, wan, lan=network.lan)
    if proof_flow is not None:
        client, server, port = proof_flow
        install_path_table(run, out, wan, server, port, False, journal, product=True,
                           client=client, lan=network.lan)
    journal.claim(acct=True, qdiscs=[network.lan, wan], clsact=True)
    dl, ul = rates
    safe = (str(0.4 * dl), str(0.4 * ul))
    reflectors = SERVERS if mode == "hybrid" else ()
    controller = processes.enter_context(run.service(
        PYTHON, "-m", "hw.controller", marker, str(handle), "--plan-dl", str(dl), "--plan-ul", str(ul), "--safe-dl", safe[0],
        "--safe-ul", safe[1], "--classifier", "heur", "--out", out / "controller", "--reflectors", *reflectors,
        *(("--rtt-reflectors", *rtt_reflectors) if rtt_reflectors and not reflectors else ()),
        env=cfg, log=out / "controller.log"))
    probe = ("nft", "-j", "list", "map", "inet", "halo", "gate")
    if run.dry:
        run.log(probe)
    else:
        heartbeat = out / "halo-state" / "heartbeat"
        for _ in range(80):
            if controller.poll() is not None:
                raise RuntimeError(f"controller exited during startup. See {out / 'controller.log'}")
            if heartbeat.is_file():
                maps = state.json_cmd(run, *probe)["nftables"]
                if any(obj.get("map", {}).get("elem") == [[2, {"jump": {"target": "marks"}}]] for obj in maps):
                    if state.marked_table_handle(run, marker) != handle:
                        raise RuntimeError("nft table identity changed during startup: inet halo")
                    break
            time.sleep(0.25)
        else:
            raise RuntimeError(f"controller failed to open its marking gate. See {out / 'controller.log'}")
    processes.enter_context(run.service(PYTHON, "-m", "halo.watchdog", "2.0", *safe, env=cfg, log=out / "watchdog.log"))
    return controller


def create_marking_table(run, journal, wan, *, lan=LAN):
    marker = "hw_owner_" + uuid4().hex
    # nft 1.0.9 expands the body of an add block, but skips it for create.
    rules = f"create table inet halo\nadd counter inet halo {marker}\n" + nft_table((lan, wan))
    with defer_signals():
        journal.claim(marking_table={"marker": marker})
        handle = state.create_table_with_echo(run, "halo", rules)
        if not run.dry:
            journal.claim(marking_table={"marker": marker, "echo_handle": handle})
            if state.marked_table_handle(run, marker) != handle:
                raise RuntimeError("could not verify new nft table: inet halo")
        journal.claim(marking_table={"marker": marker, "handle": handle})
    return marker, handle


def install_path_table(run, out, wan, server, port, marked, journal, *, product=False, client=PHONE, lan=LAN):
    key, table, filename = (
        ("product_path_table", path_evidence.PRODUCT_TABLE, "product-path.nft") if product else
        ("path_table", path_evidence.TABLE, "path.nft")
    )
    marker = "hw_owner_" + uuid4().hex
    with defer_signals():
        journal.claim(**{key: {"marker": marker}})
        path_evidence.install(run, out / filename, lan, wan, client, server, port,
                              marked=marked, owner=marker, product=product)
        handle = state.marked_table_handle(run, marker, table=table)
        if not run.dry and handle is None:
            raise RuntimeError(f"could not identify new nft table: inet {table}")
        journal.claim(**{key: {"marker": marker, "handle": handle}})


def step_commands(out):
    clock = shlex.join((PYTHON, "-c", "import time; print(time.monotonic_ns())"))

    def readback(tag):
        files = out / f"step-{tag}"
        return [
            f"{clock} > {shlex.quote(str(files.with_suffix('.start')))}",
            f"{shlex.join((*NX, 'tc', '-j', 'class', 'show', 'dev', PEER))}"
            f" > {shlex.quote(str(files.with_suffix('.tc.json')))}",
            f"{shlex.join(('nft', '-j', 'list', 'table', 'inet', 'halo_hw'))}"
            f" > {shlex.quote(str(files.with_suffix('.nft.json')))}",
            f"{clock} > {shlex.quote(str(files.with_suffix('.end')))}",
        ]

    return " && ".join(("sleep 10", *readback("before"), shlex.join(htb_class(PEER, 5, "change")),
                        *readback("after")))


def load(run, out, mode, arm, server, wan, step, controller, journal, *, w19=False, network=DEFAULT_NETWORK,
         wire_server=None, directions=("download", "upload"), remote_mode=None, before_load=None,
         after_load=None, check_load=None):
    marked = arm == "halo"
    port = 5201 if mode == "hybrid" else 443
    install_path_table(run, out, wan, server, port, marked, journal, client=network.client, lan=network.lan)
    product = marked and (w19 or network.wifi)
    wire_server = wire_server or server
    remote_mode = remote_mode or mode
    for direction in directions:
        if before_load:
            before_load(direction)
        before = path_evidence.capture(run, out / f"{direction}-before.json", network.lan, wan,
                                       marked=marked, product=product)
        with services() as during:
            stepping = step and direction == "download"
            if stepping:
                change = shlex.join(htb_class(PEER, 5, "change"))
                script = step_commands(out) if w19 else f"sleep 10 && {change} && date -Ins"
                stepper = during.enter_context(run.service("bash", "-c", script, log=out / "step.log"))
            if run.dry:
                device = "wlan0" if remote_mode in ("usb", "usb-probe") else None
                run.log(phone.commands(remote_mode, direction, wire_server, source=network.client, device=device))
                if mode == "physical":
                    for target in network.targets:
                        run.log((*phone.PING[:-1], device or network.client, target))
            started = time.monotonic_ns()
            options = {"check": check_load} if check_load else {}
            ssh(run, remote_mode, direction, wire_server, out=out / f"{direction}.json", timeout=75,
                network=network, **options)
            finished = time.monotonic_ns()
            if stepping:
                if not run.dry and stepper.wait(timeout=2) != 0:
                    raise RuntimeError(f"hybrid bottleneck rate step failed. See {out / 'step.log'}")
                if not w19:
                    run.call(*NX, "tc", "-s", "-j", "class", "show", "dev", PEER, out=out / "step-readback.json")
                elif not run.dry:
                    write_json(out / "step-download-window.json", {"start_ns": started, "end_ns": finished})
        after = path_evidence.capture(run, out / f"{direction}-after.json", network.lan, wan,
                                      marked=marked, product=product)
        path_evidence.verify(before, after, out / f"{direction}-delta.json", arm != "off", product=product)
        if w19 and stepping and not run.dry:
            path_evidence.verify_step(out)
        if controller is not None and controller.poll() is not None:
            raise RuntimeError(f"controller exited during measured load. See {out / 'controller.log'}")
        if after_load:
            after_load(direction)


def live_arms(run, out, mode, server, wan, *, bottleneck=False, step=False, w19=False,
              network=DEFAULT_NETWORK, rates=None):
    repeats = w19 or network.wifi
    rates = PLAN[mode] if rates is None else rates
    if repeats:
        for arm in ARMS:
            mkdir(run, out / arm)
    for rep in W19_REPS if repeats else (1,):
        for arm in ARMS:
            folder = out / arm / f"r{rep:02d}" if repeats else out / arm
            mkdir(run, folder)
            fields = {"rep": rep} if repeats else {}
            if network.wifi:
                fields.update(lan=network.lan, wan=wan, client=network.client, targets=list(network.targets))
                if mode == "physical":
                    fields["class"] = WIFI_PHYSICAL
            describe(run, folder, mode, arm=arm, server=server, plan_mbit=rates, **fields,
                     bottleneck=bottleneck, step=step,
                     controller_reflectors=list(SERVERS) if mode == "hybrid" and arm == "halo" else [])
            with checkpoint(run, folder / "host") as (baseline, journal), services() as processes:
                if not run.dry:
                    state.check_original(baseline, wan=wan, lan=network.lan, wifi=network.wifi)
                if step:
                    processes.callback(run.call, *htb_class(PEER, 20, "change"))
                journal.claim(modules=True)
                proof = {"proof_flow": (network.client, server, 5201 if mode == "hybrid" else 443)} if repeats else {}
                controller = start_arm(run, folder, mode, arm, wan, journal, processes,
                                       network=network, rates=rates, **proof)
                options = {"w19": True} if w19 else {}
                load(run, folder, mode, arm, server, wan, step, controller, journal, network=network, **options)


def physical_rates(run, out, server, network):
    from analysis.score_hw import https_load

    rates = {}
    for direction in ("download", "upload"):
        receipt = out / f"calibration-{direction}.json"
        if run.dry:
            run.log(phone.commands("physical", direction, server, source=network.client))
        ssh(run, "physical", direction, server, network=network, out=receipt, timeout=75)
        if not run.dry:
            doc = read_json(receipt)
            mbps, _, _ = https_load(doc["load"], direction, server, transfer_clock=True)
            # CAKE accepts integer kbit/s. Keep both its plan and 40% SAFE rate representable.
            if mbps < 0.01:
                raise ValueError(f"{direction} calibration too slow for the experiment: {mbps:.3f} Mbit/s")
            rates[direction] = round(mbps, 3)
    if run.dry:
        print("# Use the two measured calibration rates for all physical trials.", flush=True)
        return PLAN["physical"]
    write_json(out / "calibration.json", {"plan_mbit": list(rates.values()), "peer": server})
    return tuple(rates.values())


def stage(run, out, mode, args, *, network=DEFAULT_NETWORK):
    mkdir(run, out)
    w19 = getattr(args, "w19", False)
    labels = {"class": WIFI_PHYSICAL} if network.wifi and mode == "physical" else {}
    describe(run, out, mode, **labels)
    with checkpoint(run, out / "host") as (baseline, journal):
        journal.claim(modules=True)
        if not network.wifi:
            preflight(run, out, mode)
        elif mode == "hybrid":
            preflight_tools(run, out, mode)
            ssh(run, "preflight", out=out / "phone-preflight.json", network=network)
        if mode == "native":
            if w19 and args.mode == "all":
                preflight(run, out, "physical")
            check_native(run, out, w19=w19)
        elif mode == "hybrid":
            if not run.dry:
                if network.wifi:
                    state.check_original(baseline, host=True, lan=network.lan, wan=WIFI_STA, wifi=True)
                else:
                    state.check_original(baseline, host=True)
            hybrid_network(run, journal, not args.no_bottleneck, network=network)
            with services() as servers:
                servers.enter_context(run.service(*NX, "iperf3", "-s", "-B", SERVERS[0], "-p", "5201", log=out / "iperf3.log"))
                servers.enter_context(run.service(*NX, PYTHON, PHONE_SCRIPT, "echo", SERVERS[0], log=out / "echo.log"))
                servers.enter_context(run.service(*NX, PYTHON, "-m", "halo.gen", "reflector", "--addrs", *SERVERS,
                                                  log=out / "reflector.log"))
                for flags, port in (("-lnt", 5201), ("-lnu", 27015), ("-lnu", 7000)):
                    ready(run, *NX, "ss", "-H", flags, "sport", "=", f":{port}")
                live_arms(run, out, mode, SERVERS[0], VETH, bottleneck=not args.no_bottleneck,
                          step=args.step or w19, w19=w19, network=network)
        else:
            wan = WIFI_STA if network.wifi else WAN
            if not run.dry:
                state.check_original(baseline, lan=network.lan, wan=wan, wifi=network.wifi)
            record = out / "cloudflare.json"
            if run.dry:
                run.log(("curl", "--version"))
            ssh(run, "resolve", out=record, network=network)
            server = "198.51.100.1" if run.dry else str(ipaddress.IPv4Address(read_json(record)["endpoint"]))
            for target in (*network.targets, server):
                routed_to(run, target, wan, None if target == network.router else network.router, network=network)
            rates = physical_rates(run, out, server, network) if network.wifi else None
            live_arms(run, out, mode, server, wan, w19=w19, network=network, rates=rates)


def pinned_routes(routes, addresses):
    """Compare eno1 temporary IPv6 local routes by prefix, preserving their multiplicity."""
    device = None
    temporary = {}
    for line in addresses.splitlines():
        header = re.match(r"^\d+: ([^:]+):", line)
        if header:
            device = header[1]
        fields = line.split()
        if device == WAN and fields[:1] == ["inet6"] and "temporary" in fields[2:]:
            address = ipaddress.IPv6Interface(fields[1])
            temporary[str(address.ip)] = str(address.network)

    fixed, rotating = [], []
    for line in routes.splitlines():
        line = re.sub(r" expires [0-9]+sec", "", line).rstrip()
        local = re.fullmatch(r"local (\S+)( dev eno1 table local proto kernel(?: .*)?)", line)
        if local and local[1] in temporary:
            rotating.append(f"local temporary:{temporary[local[1]]}{local[2]}\n")
        else:
            fixed.append(line + "\n")
    # An IID rotation can change the ordering of local entries within the route dump.
    return fixed + sorted(rotating)


def check_pinned_baseline(run, host, tag):
    """Compare the original W19 capture without replaying any of its state."""
    captures = {
        "tc.txt": (("tc", "qdisc", "show", "dev", WAN), ("tc", "qdisc", "show", "dev", LAN)),
        "nft.txt": (("nft", "list", "ruleset"),),
        "netns.txt": (("ip", "netns", "list"),),
        "links.txt": (("ip", "-br", "link", "show"),),
        "nm_active.txt": (("nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show", "--active"),),
        "routes.txt": (("ip", "-4", "route", "show", "table", "all"),
                       ("ip", "-6", "route", "show", "table", "all")),
    }
    if run.dry:
        print(f"# Compare exact W19 pinned baseline configuration: {tag}")
        return
    manifest = (PINNED_BASELINE / "SHA256SUMS").read_bytes()
    if sha256(manifest).hexdigest() != PINNED_MANIFEST:
        raise RuntimeError("W19 pinned baseline manifest changed")
    baseline = {}
    for row in manifest.decode().splitlines():
        digest, name = row.split()
        payload = (PINNED_BASELINE / name).read_bytes()
        if sha256(payload).hexdigest() != digest:
            raise RuntimeError(f"W19 pinned baseline changed: {name}")
        baseline[name] = payload.decode()

    keys = [line.split(" = ", 1)[0] for line in baseline["sysctl.txt"].splitlines()]
    captures["sysctl.txt"] = (("sysctl", *keys),)
    folder = host / f"pinned-{tag}"
    mkdir(run, folder)
    addresses = run.call("ip", "-6", "addr", "show", "dev", WAN, capture=True)
    (folder / "addr-v6.txt").write_text(addresses)
    differences = []
    for name, commands in captures.items():
        current = "".join(run.call(*command, capture=True) for command in commands)
        (folder / name).write_text(current)
        if name == "routes.txt":
            raw_diff = unified_diff(baseline[name].splitlines(keepends=True), current.splitlines(keepends=True),
                                    fromfile=f"pinned/{name}", tofile=f"{tag}/{name}")
            (folder / "routes.raw.diff").write_text("".join(raw_diff))
            differences.extend(unified_diff(pinned_routes(baseline[name], baseline["addr.txt"]),
                                            pinned_routes(current, addresses),
                                            fromfile=f"pinned/{name}", tofile=f"{tag}/{name}"))
            continue

        def configuration(text):
            if name == "nft.txt":
                text = re.sub(r"counter packets [0-9]+ bytes [0-9]+", "counter", text)
                text = "\n".join(line for line in text.splitlines() if not line.startswith("# Warning:"))
            return sorted(line.strip() + "\n" for line in text.splitlines()) if name == "nm_active.txt" else [
                line.rstrip() + "\n" for line in text.splitlines()
            ]

        differences.extend(unified_diff(configuration(baseline[name]), configuration(current),
                                        fromfile=f"pinned/{name}", tofile=f"{tag}/{name}"))
    result = folder / "restore.diff"
    result.write_text("".join(differences))
    if differences:
        raise RuntimeError(f"host differs from W19 pinned baseline: {result}")


def campaign(run, out, args, *, modes=None):
    with active_checkpoints():
        return run_campaign(run, out, args, modes=tuple(CLASSES) if modes is None else modes)


def run_campaign(run, out, args, *, modes):
    host = out / "host"
    baseline = None
    clean = False
    failed = False
    w19 = getattr(args, "w19", False)
    try:
        mkdir(run, host)
        baseline = state.collect(run, host / "before")
        if not run.dry:
            state.check_original(baseline, host=True)
        for mode in modes:
            state.restore(run, host)
            if w19:
                check_pinned_baseline(run, host, f"before-{mode}")
            try:
                stage(run, out / mode, mode, args)
            except Exception as error:
                failed = True
                folder = out / mode
                if not run.dry:
                    folder.mkdir(mode=0o700, exist_ok=True)
                    write_json(folder / "failure.json", {"error": str(error), "traceback": traceback.format_exc()})
                print(f"{mode} stage failed: {error}", file=sys.stderr, flush=True)
            finally:
                # Retry pending rollback and compare to the original campaign snapshot.
                with cleanup_signals():
                    state.restore(run, host, active=True)
                    if w19:
                        check_pinned_baseline(run, host, f"after-{mode}")
            if w19 and failed:
                break
            if w19 and not run.dry:
                from analysis.score_hw import verified_restore, w19_phase_rows

                verified_restore(out / mode / "host")
                _, verified, required, safety_failures = w19_phase_rows(out, mode)
                passed = verified == required and safety_failures == 0
                write_json(out / mode / "phase-gate.json", {
                    "passed": passed, "verified_trials": verified, "required_trials": required,
                    "safety_failures": safety_failures,
                })
                if not passed:
                    print(f"{mode} phase gate rejected the evidence. See {out / mode / 'phase-gate.json'}.",
                          file=sys.stderr, flush=True)
                    failed = True
                    break
    finally:
        try:
            if baseline is not None:
                with cleanup_signals():
                    state.restore(run, host, active=True)
                    if w19:
                        check_pinned_baseline(run, host, "final")
                    clean = True
        finally:
            label = "would verify" if run.dry else "CLEAN" if clean else "DIFF"
            detail = f"against {host / 'before'}" if baseline is not None else "(campaign baseline unavailable)"
            print(f"Campaign host {label} {detail}.", flush=True)
    return not failed


@contextmanager
def locked_results(run, *, label="W18"):
    root = HW / "results"
    if run.dry:
        yield root / "<timestamp>"
        return
    root.mkdir(exist_ok=True)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        out = root / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        mkdir(run, out)
        run.env["MPLCONFIGDIR"] = str(out / "matplotlib")
        print(f"{label} results in {out}", flush=True)
        yield out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("all", *CLASSES))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--w19", action="store_true", help="run the registered W19 workload for all stages or native only")
    bottleneck = parser.add_mutually_exclusive_group()
    bottleneck.add_argument("--step", action="store_true", help="hybrid: change download bottleneck from 20 to 5 Mbit/s")
    bottleneck.add_argument("--no-bottleneck", action="store_true", help="hybrid: omit HTB/netem")
    args = parser.parse_args()
    if args.mode not in ("all", "hybrid") and (args.step or args.no_bottleneck):
        parser.error("bottleneck options apply to hybrid")
    if args.w19 and (args.mode not in ("all", "native") or args.no_bottleneck):
        parser.error("--w19 requires all stages with the hybrid bottleneck, or native only")
    if (args.w19 and args.mode == "all"
            and len(W19_REPS) * max(phone.DOWNLOAD_BYTES, phone.UPLOAD_BYTES) > 200_000_000):
        parser.error("W19 exceeds the physical traffic cap per arm and direction")
    run = Runner(args.dry_run)
    try:
        if not run.dry:
            root_only()
        for sig in STOP_SIGNALS:
            signal.signal(sig, on_signal)
        with locked_results(run) as out:
            if args.w19:
                from analysis.score_hw import w19_report

                modes = ("native",) if args.mode == "native" else tuple(CLASSES)
                ok = False
                try:
                    ok = campaign(run, out, args, modes=modes)
                except (Exception, KeyboardInterrupt) as error:
                    if not run.dry:
                        write_json(out / "failure.json", {"error": str(error), "traceback": traceback.format_exc()})
                    raise
                finally:
                    if not run.dry:
                        report, complete = w19_report(out, modes=modes)
                        (out / "HW_RUN_REPORT.md").write_text(report)
                if not ok or (not run.dry and not complete):
                    sys.exit(f"W19 incomplete. See {out / 'HW_RUN_REPORT.md'}.")
                return
            if args.mode == "all":
                if not campaign(run, out, args):
                    sys.exit(f"Campaign had failed stages. See failure.json files in {out}.")
            else:
                stage(run, out / args.mode, args.mode, args)
            run.call(PYTHON, "-m", "analysis.score_hw", out, out=out / "score.md", timeout=60)
            if not run.dry:
                print(f"Scores written to {out / 'score.md'}")
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
