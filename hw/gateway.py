"""Hold HALO-Walk up as the household gateway for a live product demonstration.

Every device that joins the same-radio access point (SSID HALO-Walk-WiFi) reaches the real ISP only through HALO:
hostapd and dnsmasq (DHCP for any number of clients) and NAT come from the reviewed hw.wifi_ap code, the unchanged
HALO engine shapes the AP interface (download) and the Wi-Fi uplink (upload), and the intent API serves /ui/ on the
AP gateway address. No client is singled out: there is no MAC or address guard.

    sudo env HALO_PYTHON=... python -B -m hw.gateway            # or add --dry-run to print the plan only
    echo 20      | sudo tee /run/halo-gateway/rate              # plan rate in Mbit/s, 1..1000
    echo static  | sudo tee /run/halo-gateway/mode              # static CAKE at the plan rate (or: halo)
    sudo touch /run/halo-gateway/stop                           # tear down; restore is verified against the snapshot

The plan rate is a deliberate setting: CAKE shapes the line to that rate so a 100 -> 20 Mbit/s plan change can be
shown on a faster real line. It is not a measurement of the ISP. A rate or mode change restarts the arm (verified
restore of the previous arm, then a fresh install), so the dashboard reconnects for a few seconds.
Failure, signals, the stop file and HALO_GATEWAY_MAX_S (default 4 hours) all end in the same verified restore.
IPv4 by default; HALO_IPV6=on adds a masqueraded unique-local IPv6 /64 on the AP (see hw/wifi_ap.py).
"""

import subprocess
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import signal
import stat
import sys
import time
import traceback

import ipaddress

from halo.rtt_probe import DEFAULT_HOSTS as RTT_DEFAULT_HOSTS
from hw import common, run as hw, state, wifi_ap
from hw.common import (
    PYTHON, STOP_SIGNALS, WIFI_AP, WIFI_STA, Runner, cleanup_signals, emit, on_signal, root_only, write_json,
)

CTL = Path("/run/halo-gateway")
RATE_MIN, RATE_MAX = 1, 1000
MODES = ("static", "halo")
DEFAULT_RATE, DEFAULT_MODE = 100, "halo"
DEFAULT_MAX_S = 4 * 3600
POLL_S = 0.5
CLASS = "gateway (all access-point clients, real ISP via the Wi-Fi uplink)"
CLASSES = {
    "wifi": CLASS,
    "ethernet": "gateway (all access-point clients, real ISP via the Ethernet uplink)",
}



def rtt_hosts(env=None):
    """public IPv4 hosts for the live capacity estimator's ICMP round-trip probes (HALO_RTT_REFLECTORS, space or comma
    separated; "off" disables adaptive estimation, so HALO holds the plan rate)"""
    raw = (os.environ if env is None else env).get("HALO_RTT_REFLECTORS", "").replace(",", " ").split()
    if raw == ["off"]:
        return ()
    hosts = tuple(raw) or RTT_DEFAULT_HOSTS
    for h in hosts:
        if ipaddress.ip_address(h).version != 4:
            raise ValueError(f"HALO_RTT_REFLECTORS: IPv4 addresses only (probes use IPv4): {h}")
    if len(hosts) < 2:
        raise ValueError("HALO_RTT_REFLECTORS: at least 2 hosts (the estimator needs 2 healthy reflectors)")
    return hosts

def class_description(kind):
    return CLASSES.get(kind, CLASS)


def parse_rate(text):
    """Integer Mbit/s in RATE_MIN..RATE_MAX, nothing else."""
    text = text.strip()
    if not (text.isascii() and text.isdigit()) or not RATE_MIN <= int(text) <= RATE_MAX:
        raise ValueError(f"rate must be an integer from {RATE_MIN} to {RATE_MAX} Mbit/s")
    return int(text)


def parse_mode(text):
    text = text.strip().lower()
    if text not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    return text


def max_seconds(environ=os.environ):
    raw = environ.get("HALO_GATEWAY_MAX_S", "")
    if not raw:
        return float(DEFAULT_MAX_S)
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if not 0 < value < float("inf"):
        raise ValueError("HALO_GATEWAY_MAX_S must be a positive number of seconds")
    return value


def initial(environ=os.environ):
    rate = parse_rate(environ.get("HALO_GATEWAY_RATE", str(DEFAULT_RATE)))
    mode = parse_mode(environ.get("HALO_GATEWAY_MODE", DEFAULT_MODE))
    upload_rate(rate, environ)
    return mode, rate


def upload_rate(rate, environ=os.environ):
    """Upload plan rate: the plan rate unless HALO_GATEWAY_UL_MBIT (validated like the rate) says otherwise."""
    raw = environ.get("HALO_GATEWAY_UL_MBIT")
    return float(rate if raw is None else parse_rate(raw))


def verify_uplink_retry(run, uplink, *, tries=3, wait=2.0, sleep=time.sleep):
    """One lost ping while a rate or mode switch reconfigures the radio is not an outage: retry, bounded."""
    for attempt in range(tries):
        try:
            return wifi_ap.verify_uplink(run, uplink)
        except (OSError, RuntimeError):
            if attempt == tries - 1:
                raise
            sleep(wait)


def prepare_control(ctl=CTL):
    """Create the root-only control folder and the two credential files; return (dashboard, admin) tokens."""
    ctl.mkdir(mode=0o700, exist_ok=True)
    info = ctl.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
        raise RuntimeError(f"{ctl} must be a directory owned by the current user")
    ctl.chmod(0o700)
    for name in ("stop", "rate", "mode"):
        (ctl / name).unlink(missing_ok=True)
    tokens = []
    for name in ("token", "admin-token"):
        token = secrets.token_hex(16)
        fd = os.open(ctl / name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(token + "\n")
        tokens.append(token)
    return tuple(tokens)


def clear_control(ctl=CTL):
    for name in ("token", "admin-token", "stop", "rate", "mode"):
        (ctl / name).unlink(missing_ok=True)
    try:
        ctl.rmdir()
    except OSError:
        pass


def take_control(ctl, name, parse, log):
    """Consume one control file; return the parsed value or None. Bad input is logged and discarded."""
    path = ctl / name
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            path.unlink()
            log("rejected", control=name, value="<not a regular file>")
            return None
        with path.open() as stream:
            text = stream.read(64)
        path.unlink(missing_ok=True)
    except FileNotFoundError:
        return None
    try:
        return parse(text)
    except ValueError as error:
        log("rejected", control=name, value=repr(text.strip()[:32]), reason=str(error))
        return None


def make_log(path, *, echo=True):
    def log(event, **fields):
        now = time.time()
        stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        line = f"{stamp} {now:.3f} {event} " + " ".join(f"{key}={value}" for key, value in fields.items())
        line = line.rstrip()
        if path is not None:
            with path.open("a") as stream:
                stream.write(line + "\n")
        if echo:
            emit(f"GATEWAY {line}")
    return log


def serve(ctl, open_session, log, *, mode, rate, max_s, now=time.monotonic, sleep=time.sleep, poll=POLL_S):
    """Run one arm at a time until the stop file, the deadline, a signal or an error.

    open_session(mode, rate) returns a context manager; leaving it restores that arm and verifies the restore.
    """
    stack = ExitStack()
    deadline = now() + max_s
    reason = "stop file"
    try:
        session = stack.enter_context(open_session(mode, rate))
        log("arm", mode=mode, plan_rate_mbit=rate, note="deliberate plan-rate setting, not an ISP measurement")
        while not (ctl / "stop").exists():
            exited = getattr(session, "exited", lambda: [])()
            if exited:
                log("child-exited", processes=",".join(exited), action="tearing down")
                raise RuntimeError(f"HALO process exited: {', '.join(exited)}")
            if now() >= deadline:
                reason = f"maximum duration {max_s:g} s"
                break
            new_rate = take_control(ctl, "rate", parse_rate, log)
            new_mode = take_control(ctl, "mode", parse_mode, log)
            target = (new_mode or mode, new_rate or rate)
            if target != (mode, rate):
                with cleanup_signals():
                    stack.close()
                stack = ExitStack()
                mode, rate = target
                session = stack.enter_context(open_session(mode, rate))
                log("arm", mode=mode, plan_rate_mbit=rate,
                    note="deliberate plan-rate setting, not an ISP measurement")
            elif new_rate or new_mode:
                log("unchanged", mode=mode, plan_rate_mbit=rate)
            sleep(poll)
        log("stopping", reason=reason)
    finally:
        with cleanup_signals():
            stack.close()


class Children:
    """Delegates to the Runner and remembers the service processes started through it."""

    def __init__(self, run):
        self._run = run
        self.procs = {}

    def __getattr__(self, name):
        return getattr(self._run, name)

    @contextmanager
    def service(self, *command, log, env=None):
        with self._run.service(*command, log=log, env=env) as proc:
            if proc is not None:
                words = [str(word) for word in command]
                name = words[words.index("-m") + 1] if "-m" in words else words[0]
                self.procs[name] = proc
            yield proc

    def exited(self):
        return [name for name, proc in self.procs.items() if proc.poll() is not None]


class Gateway:
    def __init__(self, run, out, uplink, network, tokens):
        self.run, self.out, self.uplink, self.network = run, out, uplink, network
        self.token, self.admin = tokens
        self.count = 0
        self.passphrase = None
        self.announced = False
        hw.mkdir(run, out / "api-data")

    @contextmanager
    def session(self, mode, rate):
        """One arm (static CAKE or the HALO controller) plus the API, under its own verified checkpoint."""
        run, network = self.run, self.network
        self.count += 1
        folder = self.out / f"arm-{self.count:03d}-{mode}-{rate}mbit"
        upload = upload_rate(rate)
        verify_uplink_retry(run, self.uplink)
        hw.mkdir(run, folder)
        hw.describe(run, folder, "physical", **{"class": class_description(self.uplink.kind)}, arm=mode,
                    plan_mbit=[rate, upload], lan=network.lan, wan=self.uplink.dev, subnet=network.subnet,
                    gateway=True, uplink=self.uplink.kind, plan_note="deliberate plan-rate setting",
                    rtt_reflectors=list(rtt_hosts()))
        with hw.checkpoint(run, folder / "host") as (baseline, journal), hw.services() as processes:
            if not run.dry:
                state.check_original(baseline, wan=self.uplink.dev, lan=network.lan, wifi=True, uplink=self.uplink.dev)
            journal.claim(modules=True, uplink=self.uplink.dev)
            children = Children(run)
            hw.start_arm(children, folder, "physical", mode, self.uplink.dev, journal, processes, network=network,
                         rates=(float(rate), upload), rtt_reflectors=rtt_hosts())
            api_env = {"HALO_LAN": network.lan, "HALO_WAN": self.uplink.dev,
                       "HALO_LAN_CIDRS": " ".join(filter(None, (network.subnet, network.subnet6))),
                       "HALO_STATE": str(folder / "halo-state"), "HALO_CTL_OUT": str(folder / "controller"),
                       "HALO_DATA_DIR": str(self.out / "api-data"), "HALO_API_TOKEN": self.token,
                       "HALO_DASHBOARD_AUTOLOGIN": "1", "HALO_API_BIND": network.host_source,
                       "HALO_API_ADMIN_TOKEN": self.admin,
                       "HALO_ENVIRONMENT": "live", "HALO_RTT_PROBES": "on" if rtt_hosts() else "off",
                       "HALO_GATEWAY_CTL": str(CTL),
                       "HALO_GATEWAY_MODE_NOW": str(mode),
                       "HALO_GATEWAY_RATE_NOW": str(rate),
                       "HALO_WIFI_SSID": wifi_ap.SSID,
                       "HALO_WIFI_PASSPHRASE_FILE": str(self.passphrase or ""),
                       "HALO_RESULTS_DIR": str(self.out)}
            if site_dir := os.environ.get("HALO_SITE_DIR"):
                api_env["HALO_SITE_DIR"] = site_dir
            processes.enter_context(children.service(PYTHON, "-m", "halo.api", env=api_env, log=folder / "api.log"))
            # A fresh controller only learns flows from new conntrack entries; drop the household's
            # existing entries so ongoing calls and streams re-register (NAT re-creates them on the next packet).
            if not run.dry:
                for net in filter(None, (network.subnet, network.subnet6)):
                    subprocess.run(["conntrack", "-D", "-s", net], capture_output=True, check=False)
            if not self.announced and not run.dry:
                self.announced = True
                emit(ready_line(network, self.passphrase))
            yield children


def ready_line(network, passphrase, ctl=CTL):
    return (f"GATEWAY READY: http://{network.host_source}:8080/ui/  wifi: {wifi_ap.SSID}  "
            f"passphrase: {passphrase}  token: {ctl / 'token'}  admin: {ctl / 'admin-token'}")


def failure(run, folder, error, *, filename="failure.json"):
    emit(f"{folder.name}: {error}", file=sys.stderr)
    if not run.dry:
        folder.mkdir(mode=0o700, exist_ok=True)
        write_json(folder / filename, {"error": str(error), "traceback": traceback.format_exc()})


def hold(run, out, mode, rate, max_s):
    wifi_ap.check_tools(run)
    hw.preflight_tools(run, out, "physical")
    wifi_ap.check_available(run)
    kind = wifi_ap.detect_uplink_kind(dry=run.dry)
    if kind == "wifi":
        wifi_ap.check_radio(run)
        uplink = wifi_ap.discover_uplink(run, kind=kind)
    else:
        uplink = wifi_ap.discover_uplink(run, kind=kind)
        wifi_ap.check_radio(run, need_concurrency=uplink.sta_associated)
    host = out / "host"
    hw.mkdir(run, host)
    print("Pin the host snapshot (nft, tc, routes, sysctls, NetworkManager) before adding the AP.", flush=True)
    baseline = state.collect(run, host / "before")
    if not run.dry:
        state.check_original(baseline, lan=WIFI_STA, wan=uplink.dev, wifi=True, uplink=uplink.dev)
        write_json(host / "owned.json", {"uplink": uplink.dev}, durable=True)
    if not run.dry:
        common.FALLBACK_LOG = out / "console-fallback.log"
    ap = wifi_ap.AccessPoint(run, out, uplink)
    log = make_log(None if run.dry else out / "gateway-changes.log", echo=not run.dry)
    try:
        tokens = ("dry-run-token", "dry-run-admin-token") if run.dry else prepare_control()
        with hw.active_checkpoints(), wifi_ap.guard(run, uplink, out):
            try:
                ap.up()
                address = wifi_ap.shared_address(run)
                network = hw.PhoneNetwork(WIFI_AP, str(address.ip), str(address.network), str(address.ip),
                                          uplink.gateway, wifi=True, host_source=str(address.ip),
                                          subnet6=str(wifi_ap.AP_ADDRESS6.network) if ap.ipv6 else None)
                gateway = Gateway(run, out, uplink, network, tokens)
                gateway.passphrase = ap.passphrase_path
                with hw.checkpoint(run, out / "ap-host") as (_, ap_journal):
                    if not run.dry:
                        ap_journal.claim(uplink=uplink.dev)
                    if run.dry:
                        print(ready_line(network, ap.passphrase_path), flush=True)
                        # Show the command plan of a rate change and of a static/halo switch.
                        for plan in ((mode, rate), ("static", rate), ("halo", 20)):
                            print(f"# arm {plan[0]} at plan rate {plan[1]} Mbit/s", flush=True)
                            with gateway.session(*plan):
                                pass
                    else:
                        serve(CTL, gateway.session, log, mode=mode, rate=rate, max_s=max_s)
            finally:
                with cleanup_signals():
                    try:
                        wifi_ap.teardown(ap, host, baseline)
                    except Exception as error:
                        failure(run, out, error, filename="restore-failure.json")
                        raise
        log("restored", note="host verified against the pre-AP snapshot")
    finally:
        if not run.dry:
            clear_control()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print every command without executing")
    args = parser.parse_args(argv)
    try:
        mode, rate = initial()
        max_s = max_seconds()
    except ValueError as error:
        parser.error(str(error))
    run = Runner(args.dry_run)
    run.expanded_forwarding = True
    try:
        if not run.dry:
            root_only()
        for sig in STOP_SIGNALS:
            signal.signal(sig, on_signal)
        with hw.locked_results(run, label="GATEWAY") as out, wifi_ap.ap_lock(run):
            try:
                hold(run, out, mode, rate, max_s)
            except (Exception, SystemExit, KeyboardInterrupt) as error:
                failure(run, out, error)
                if isinstance(error, (SystemExit, KeyboardInterrupt)):
                    raise
                sys.exit(1)
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
