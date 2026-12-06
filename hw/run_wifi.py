"""Run the W22 Wi-Fi-only hybrid and physical testbed campaign."""

import argparse
import ipaddress
import re
import signal
import sys
import time
import traceback

from analysis.score_hw import wifi_report
from hw import phone, run as hw, state, wifi_ap
from hw.common import (
    STOP_SIGNALS, W19_REPS, WIFI_AP, WIFI_STA, Runner, cleanup_signals, on_signal,
    root_only, write_json,
)

PHONE_WAIT = 600
MODES = ("hybrid", "physical")


def preflight(run, out):
    wifi_ap.check_tools(run)
    hw.preflight_tools(run, out, "physical")
    wifi_ap.check_available(run)
    wifi_ap.check_radio(run)
    return wifi_ap.discover_uplink(run)


def wait_for_phone(run, out, uplink):
    address = wifi_ap.shared_address(run)
    lease_file = out / wifi_ap.LEASES

    def network(client):
        return hw.PhoneNetwork(WIFI_AP, str(client), str(address.network), str(address.ip),
                               uplink.gateway, wifi=True)

    print(f"Waiting up to {PHONE_WAIT // 60} minutes for the OPPO on {wifi_ap.SSID}.", flush=True)
    if run.dry:
        print(f"# Read active phone leases from {lease_file} and verify the SSH identity.", flush=True)
        selected = network(wifi_ap.DHCP_FIRST)
        hw.ssh(run, "ready", out=out / "phone-preflight.json", network=selected)
        return selected

    expires = time.monotonic() + PHONE_WAIT
    error = "no current DHCP lease from an associated station"
    while time.monotonic() < expires:
        info = run.call("iw", "dev", WIFI_AP, "station", "dump", capture=True, timeout=2)
        stations = {mac.lower() for mac in re.findall(r"^Station ([\da-fA-F:]+) ", info, re.M)}
        for client in wifi_ap.leases(lease_file, stations, address.network, address.ip, now=time.time()):
            selected = network(client)
            route = state.json_cmd(run, "ip", "-j", "-4", "route", "get", selected.client)
            if not route or route[0].get("dev") != WIFI_AP:
                raise RuntimeError(f"the route to the leased OPPO address must use {WIFI_AP}")
            remaining = expires - time.monotonic()
            if remaining <= 0:
                break
            try:
                hw.ssh(run, "ready", out=out / "phone-preflight.json", timeout=min(8, remaining), network=selected)
            except (OSError, RuntimeError):
                error = "the leased station did not pass OPPO SSH preflight"
                continue
            write_json(out / "phone.json", {"address": selected.client, "ap_gateway": selected.gateway,
                                            "venue_gateway": selected.router, "subnet": selected.subnet})
            return selected
        time.sleep(max(0, min(2, expires - time.monotonic())))
    raise RuntimeError(f"OPPO discovery timed out: {error}")


def failure(run, folder, error, *, filename="failure.json"):
    print(f"{folder.name}: {error}", file=sys.stderr, flush=True)
    if not run.dry:
        folder.mkdir(mode=0o700, exist_ok=True)
        write_json(folder / filename, {"error": str(error), "traceback": traceback.format_exc()})


def campaign(run, out, args):
    uplink = preflight(run, out)
    host = out / "host"
    hw.mkdir(run, host)
    print("Pin the host snapshot before adding the AP.", flush=True)
    baseline = state.collect(run, host / "before")
    if not run.dry:
        state.check_original(baseline, lan=WIFI_STA, wan=WIFI_STA, wifi=True)

    ap = wifi_ap.AccessPoint(run, out, uplink)
    failed = False
    with hw.active_checkpoints(), wifi_ap.guard(run, uplink, out):
        try:
            ap.up()
            network = wait_for_phone(run, out, uplink)
            shared_host = out / "ap-host"
            with hw.checkpoint(run, shared_host):
                for mode in MODES:
                    try:
                        wifi_ap.verify_uplink(run, uplink)
                        hw.stage(run, out / mode, mode, args, network=network)
                    except Exception as error:
                        failed = True
                        failure(run, out / mode, error)
                    finally:
                        # A stage failure can be followed by the next stage once rollback is verified.
                        with cleanup_signals():
                            try:
                                state.restore(run, shared_host, active=True)
                            except Exception as error:
                                failure(run, out / mode, error, filename="restore-failure.json")
                                raise
        finally:
            with cleanup_signals():
                try:
                    wifi_ap.teardown(ap, host, baseline)
                except Exception as error:
                    failure(run, out, error, filename="restore-failure.json")
                    raise
    return not failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    args.no_bottleneck = False
    args.step = False
    if len(W19_REPS) * max(phone.DOWNLOAD_BYTES, phone.UPLOAD_BYTES) > 200_000_000:
        parser.error("physical trials exceed the 200 MB per-arm, per-direction cap")
    run = Runner(args.dry_run)
    run.expanded_forwarding = True
    try:
        if not run.dry:
            root_only()
        for sig in STOP_SIGNALS:
            signal.signal(sig, on_signal)
        with hw.locked_results(run, label="W22") as out, wifi_ap.ap_lock(run):
            if run.dry:
                campaign(run, out, args)
                run.log((sys.executable, "-m", "analysis.score_hw", "--wifi", out), out=out / "HW_WIFI_REPORT.md")
                return
            ok = False
            try:
                ok = campaign(run, out, args)
            except (Exception, SystemExit, KeyboardInterrupt) as error:
                failure(run, out, error)
                if isinstance(error, (SystemExit, KeyboardInterrupt)):
                    raise
            finally:
                report, complete = wifi_report(out)
                path = out / "HW_WIFI_REPORT.md"
                path.write_text(report)
                print(f"Wi-Fi campaign report {path}", flush=True)
            if not ok or not complete:
                sys.exit(1)
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
