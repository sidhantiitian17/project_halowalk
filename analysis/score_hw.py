#!/usr/bin/env python3
"""Score verified hardware runs and emit a Markdown report."""

import argparse
import ipaddress
import math
from pathlib import Path
import sys

# Support both python -m analysis.score_hw and python analysis/score_hw.py.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hw.common import (
    ARMS, CLASSES, GATEWAY, INTERNET, PHONE_NET, ROOT, VETH, W19_NATIVE, W19_REPS,
    WIFI_AP, WIFI_PHYSICAL, WIFI_STA, read_json,
)
from hw.path_evidence import verify_step
from hw.phone import DOWNLOAD_BYTES, PHYSICAL_TARGETS, UPLOAD_BYTES, USB_BYTES, USB_PROBE_BYTES

DIRECTIONS = ("download", "upload")
# RFC 5737 labels used only in the sanitized W23 scorer input format.
W23_REDACTED_SERVER = "192.0.2.1"
W23_REDACTED_PROBE = "192.0.2.2"
W23_REDACTION_RECEIPT = {"format": "w23-address-redaction-v1"}


def number(value, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (positive and not value):
        raise ValueError(f"invalid measurement: {value!r}")
    return value


def quantiles(samples):
    if not samples:
        return [None, None, None]
    ordered = sorted(samples)
    values = []
    for q in (0.5, 0.95, 0.99):
        pos = q * (len(ordered) - 1)
        i, j = math.floor(pos), math.ceil(pos)
        values.append(ordered[i] + (ordered[j] - ordered[i]) * (pos - i))
    return values


def latency(samples, start, end):
    if end <= start:
        raise ValueError("empty transfer interval")
    rows = [r for r in samples if start <= number(r["sent_s"]) < end]
    if not rows:
        raise ValueError("no probes sent during the measured transfer")
    rtts = [number(row["rtt_ms"]) for row in rows if row["rtt_ms"] is not None]
    return (*quantiles(rtts), 100 * (1 - len(rtts) / len(rows)), f"{len(rtts)}/{len(rows)}")


def iperf_load(doc):
    if doc.get("error"):
        raise ValueError(f"iperf3 error: {doc['error']}")
    receiver = doc["end"]["sum_received"]
    number(receiver["bytes"], positive=True)
    return number(receiver["bits_per_second"], positive=True) / 1e6, number(receiver["seconds"], positive=True)


def https_load(doc, direction, endpoint, *, transfer_clock=False, size_limit=None):
    if doc["http_code"] not in range(200, 300) or doc["remote_ip"] != endpoint:
        raise ValueError("HTTPS request failed or used an unexpected peer")
    if direction == "download":
        size, expected = doc["size_download"], DOWNLOAD_BYTES
        start, end = doc["time_starttransfer"], doc["time_total"]
        sample_end = end
    else:
        size, expected = doc["size_upload"], UPLOAD_BYTES
        start, end = doc["time_pretransfer"], doc["time_starttransfer"]
        sample_end = doc.get("time_posttransfer", 0) or end
    if size_limit is not None:
        expected = size_limit
    if size != expected:
        raise ValueError(f"HTTPS {direction} transferred {size} bytes, expected {expected}")
    if transfer_clock:
        end = min(end, sample_end)
    return size * 8 / (number(end - start, positive=True) * 1e6), start, min(end, sample_end)


def verified_path(path, *, product=False, devices=None):
    evidence = read_json(path)
    if evidence.get("verified") is not True:
        raise ValueError(f"path verification failed: {path}")
    if product:
        counters = evidence.get("inet_halo", {})
        tins = evidence.get("cake_tins", {})
        if (set(counters) != {"w19_upload", "w19_download"} or len(tins) != 2
                or (devices is not None and set(tins) != set(devices))
                or any(row["packets"] <= 0 or row["bytes"] <= 0 for row in counters.values())
                or any(not any(tin["sent_packets"] > 0 and tin["sent_bytes"] > 0 for tin in rows)
                       for rows in tins.values())):
            raise ValueError(f"missing positive inet halo and CAKE deltas: {path}")


def verified_restore(host):
    attempts = sorted(host.glob("after-*/restore.diff"))
    if not attempts or attempts[-1].read_text():
        raise ValueError(f"host restoration is unverified: {host}")


def native_row(arm, folder, meta):
    from analysis import analyze

    scenario = folder / "scenario"
    verified_path(scenario / "path-delta.json")
    run = analyze.Run(scenario, "S1", meta["config"], 1)
    if not run.complete:
        raise ValueError(f"incomplete native scenario: {scenario}")
    cm = analyze.call_metrics(run, H=analyze.parse_harness(ROOT)) or {}
    mbps, _ = iperf_load(read_json(scenario / "bulk.json"))
    loss = cm.get("loss_load")
    return (arm, "download", "S1 call OWD", *(cm.get(f"p{q}_ms") for q in (50, 95, 99)),
            None if loss is None else 100 * loss, str(cm.get("n_load", 0)), mbps)


def phone_rows(mode, arm, folder, meta, *, w19=False, wifi=False, usb=False):
    verified_restore(folder / "host")
    for direction in DIRECTIONS:
        devices = (meta["lan"], meta["wan"]) if wifi else None
        verified_path(folder / f"{direction}-delta.json", product=(w19 or wifi) and arm == "halo",
                      devices=devices)
        doc = read_json(folder / f"{direction}.json")
        workload = "usb" if usb else mode
        if (doc["mode"], doc["direction"], doc["server"], doc["returncode"]) != (workload, direction, meta["server"], 0):
            raise ValueError(f"incorrect workload metadata: {folder} {direction}")
        if mode == "hybrid":
            mbps, seconds = iperf_load(doc["load"])
            # Iperf intervals are relative to the test, while probes start at process launch.
            # Trim the first and last second to exclude connection startup/teardown.
            start, end = 1.0, seconds - 1.0
            targets = (doc["server"],)
        else:
            mbps, start, end = https_load(doc["load"], direction, doc["server"], transfer_clock=wifi,
                                          size_limit=USB_BYTES if usb else None)
            targets = meta["targets"] if wifi else PHYSICAL_TARGETS
        for target in targets:
            series = [row for row in doc["samples"] if row["target"] == target]
            kind = "UDP echo RTT" if mode == "hybrid" else f"ICMP RTT to {target}"
            yield (arm, direction, kind, *latency(series, start, end), mbps)


def display(cell):
    if cell is None or isinstance(cell, float) and not math.isfinite(cell):
        return "—"
    return f"{cell:.2f}" if isinstance(cell, float) else str(cell)


def report(root):
    rows = ["# W18 hardware results", "",
            "Percentiles use received probes. Loss is the share of attempted probes without a timely reply.",
            "Native S1 uses the existing call window and estimates loss from the sender schedule.",
            "Hybrid uses iperf3 receiver goodput. Physical HTTPS goodput counts application bytes per transfer",
            "(upload through the first HTTP response byte). Percentiles based on few samples are descriptive.", ""]
    classes = 0
    if (root / "host").exists():
        verified_restore(root / "host")
    for mode, label in CLASSES.items():
        stage = root / mode
        if not stage.exists():
            continue
        classes += 1
        verified_restore(stage / "host")
        rows.extend((f"## {label}", "",
                     "| Arm | Load | Latency measure | p50 (ms) | p95 (ms) | p99 (ms) | Loss (%) | Samples | Mbit/s |",
                     "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"))
        for arm in ARMS:
            folder = stage / arm
            meta = read_json(folder / "run.json")
            if (meta["class"], meta["arm"]) != (label, arm):
                raise ValueError(f"incorrect class or arm metadata: {folder}")
            metrics = [native_row(arm, folder, meta)] if mode == "native" else phone_rows(mode, arm, folder, meta)
            rows.extend("| " + " | ".join(map(display, line)) + " |" for line in metrics)
        rows.append("")
    if not classes:
        raise ValueError(f"no recognized hardware results at {root}")
    if (root / "host").exists() and classes != len(CLASSES):
        raise ValueError(f"incomplete hardware sequence at {root}")
    return "\n".join(rows)


def w19_safety(run):
    from analysis import analyze

    notes = []
    missing = []
    failed = []

    def endpoint(label, value, passed, unit, *, negative_is_failure=False):
        if (type(value) not in (int, float) or not math.isfinite(value)
                or (value < 0 and not negative_is_failure) or type(passed) is not bool):
            missing.append(label)
            return
        detail = f"{label} {display(value)} {unit}" if value >= 0 else f"{label} not observed before polling timeout"
        notes.append(f"{detail} ({'PASS' if passed else 'FAIL'})")
        if not passed:
            failed.append(label)

    if run.scn == "S4":
        metrics = analyze.s4_metrics(run)
        killed = metrics.get("controller_killed_rel_grant_s")
        expired = metrics.get("after_grant_s")
        expiry_ok = metrics.get("expiry_ok") if killed is not None and killed > 0 else None
        if expiry_ok is True:
            expiry_ok = expired >= killed
        endpoint("Crash lease expiry", expired, expiry_ok, "s", negative_is_failure=True)
        endpoint("Bulk floor", metrics.get("min_1s_mbps"), metrics.get("goodput_ok"), "Mbit/s")
    elif run.scn == "S6":
        metrics = analyze.s6_metrics(run)
        restore = metrics.get("restore_s")
        rollback_ok = metrics.get("rollback_ok")
        endpoint("Rollback", restore, rollback_ok and restore <= analyze.RB_MAX
                 if restore is not None and type(rollback_ok) is bool else None, "s")
        seconds = metrics.get("safe_s")
        try:
            safe = read_json(Path(run.f("safe.json")))
            watchdog = read_json(Path(run.f("watchdog_trip.json")))
        except FileNotFoundError:
            safe, watchdog = {}, {}
        flags = (safe.get("verified"), watchdog.get("verified"))
        endpoint("SAFE after kill", seconds, all(flags) and seconds <= analyze.SAFE_MAX
                 if seconds is not None and all(type(flag) is bool for flag in flags) else None, "s")
    if missing:
        notes.append("Incomplete safety evidence: " + ", ".join(missing))
    return "; ".join(notes), bool(missing), bool(failed)


def w19_native_rows(folder, scenario, cfg, rep, meta):
    from analysis import analyze

    verified_restore(folder / "host")
    raw = folder / "scenario"
    if scenario == "S1":
        verified_path(raw / "path-delta.json")
    if cfg == "C3":
        verified_path(raw / "product-delta.json", product=True)
    run = analyze.Run(raw, scenario, cfg, rep)
    if not run.complete or (run.meta.get("scenario"), run.meta.get("config"), run.meta.get("rep")) != (scenario, cfg, rep):
        raise ValueError("scenario completion or identity missing")
    harness = analyze.parse_harness(ROOT)
    call = analyze.call_metrics(run, H=harness)
    if not call or not call.get("n_load"):
        raise ValueError("no call samples in the load window")
    mbps, _ = iperf_load(read_json(raw / "bulk.json"))
    loss = number(call["loss_load"])
    extra = ""
    if scenario == "CPU":
        measurement = run.meta["cpu"]
        if cfg == "C1":
            # scenarios.run.config installs static CAKE and returns before starting HALO.
            values = [measurement["ctl_pct_of_core"]]
            if "ctl_cpu_s" in measurement:
                values.append(measurement["ctl_cpu_s"])
            if meta["arm"] != "static" or measurement["threads_pct"] != {} or any(
                    type(value) not in (int, float)
                    or (value != 0 and not (type(value) is float and math.isnan(value)))
                    for value in values):
                raise ValueError("invalid C1 controller measurement for static CAKE")
            extra = "Controller CPU 0.00% of one core (static CAKE, no controller process)"
        else:
            cpu = number(measurement["ctl_pct_of_core"])
            extra = f"Controller CPU {cpu:.2f}% of one core"
    elif scenario == "S2":
        if any(run.t(event) is None for event in ("rate_down", "rate_up")):
            raise ValueError("capacity step markers missing")
        extra = "Capacity down and up steps recorded"
    safety, missing, failed = w19_safety(run)
    metrics = (meta["arm"], "download", "call OWD", *(call.get(f"p{q}_ms") for q in (50, 95, 99)),
               100 * loss, call["n_load"], mbps, safety or extra)
    return [metrics], missing, failed


def w19_phase_rows(root, mode, *, wifi=False):
    label = WIFI_PHYSICAL if wifi and mode == "physical" else CLASSES[mode]
    rows = []
    safety_failures = 0
    cells = W19_NATIVE if mode == "native" else tuple((arm, "") for arm in ARMS)
    total = len(cells) * len(W19_REPS)
    valid = 0
    rows.extend(("", f"## {label}", "",
                 "| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Notes |",
                 "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"))
    for rep in W19_REPS:
        for cell, cfg in cells:
            trial = f"r{rep:02d}"
            relative = Path(mode, cell, cfg, trial) if cfg else Path(mode, cell, trial)
            folder = root / relative
            try:
                meta = read_json(folder / "run.json")
                identity = (meta["class"], meta["rep"], meta.get("scenario") if cfg else meta["arm"],
                            meta.get("config", ""))
                if identity != (label, rep, cell, cfg):
                    raise ValueError("trial identity mismatch")
                missing = False
                if mode == "native":
                    metrics, missing, failed = w19_native_rows(folder, cell, cfg, rep, meta)
                    safety_failures += int(failed)
                else:
                    if wifi:
                        client = read_json(root / "phone.json")
                        wan = VETH if mode == "hybrid" else WIFI_STA
                        if (meta["lan"], meta["wan"], meta["client"], meta["targets"]) != (
                            WIFI_AP, wan, client["address"], [client["venue_gateway"], INTERNET]
                        ):
                            raise ValueError("Wi-Fi trial topology mismatch")
                        if mode == "physical":
                            calibration = read_json(root / mode / "calibration.json")
                            if (meta["plan_mbit"], meta["server"]) != (calibration["plan_mbit"], calibration["peer"]):
                                raise ValueError("physical trial does not match the shared calibration")
                    elif mode == "hybrid":
                        if meta.get("step") is not True:
                            raise ValueError("hybrid capacity step was not requested")
                        verify_step(folder)
                    options = {"wifi": True} if wifi else {}
                    metrics = [(*row, "") for row in phone_rows(mode, cell, folder, meta, w19=True, **options)]
                valid += int(not missing)
                rows.extend("| " + " | ".join(map(display, (relative, *row))) + " |" for row in metrics)
            except (OSError, ValueError, KeyError, TypeError) as error:
                detail = str(error).replace("|", "/").replace("\n", " ")
                rows.append(f"| {relative} |  |  |  |  |  |  |  |  |  | Incomplete: {detail} |")
    rows.extend(("", f"Verified trials: {valid}/{total}."))
    return rows, valid, total, safety_failures


def w19_report(root, *, modes=tuple(CLASSES)):
    """Report each planned trial and every restore attempt, including an interrupted campaign."""
    scope = ("Scope: native emulation only. Missing native rows remain incomplete." if modes == ("native",)
             else "Physical traffic uses the existing bounded HTTPS transfers. Missing rows remain incomplete.")
    rows = ["# W19 hardware campaign", "",
            "Each metric row is one trial. Native proof for S6 covers the adaptive window before rollback and kill.",
            scope, ""]
    complete = True
    safety_failures = 0
    restore = root / "host"
    checks = [("campaign", restore), *((mode, root / mode / "host") for mode in modes)]
    for label, host in checks:
        attempts = sorted(host.glob("after-*/restore.diff"))
        rows.append(f"- {label} restore: " + (", ".join(
            f"{p.parent.name} {'DIFF' if p.read_text() else 'CLEAN'}" for p in attempts) or "missing"))
        if not attempts or attempts[-1].read_text():
            complete = False
    tags = [f"{edge}-{mode}" for mode in modes for edge in ("before", "after")] + ["final"]
    for tag in tags:
        diff = restore / f"pinned-{tag}" / "restore.diff"
        verdict = "missing" if not diff.is_file() else "DIFF" if diff.read_text() else "CLEAN"
        rows.append(f"- Pinned baseline {tag} {verdict}")
        complete &= verdict == "CLEAN"
    for path in sorted(root.rglob("failure.json")):
        rows.append(f"- Failure recorded in `{path.relative_to(root)}`")
        complete = False

    for mode in modes:
        combined, valid, total, failed = w19_phase_rows(root, mode)
        rows.extend(combined)
        safety_failures += failed
        complete &= valid == total
        receipt = root / mode / "phase-gate.json"
        if receipt.is_file():
            gate = read_json(receipt)
            rows.append(f"Phase gate: {'PASS' if gate['passed'] else 'STOP'}"
                        f" ({gate['verified_trials']}/{gate['required_trials']} verified,"
                        f" {gate['safety_failures']} measured safety failures).")
    rows.extend(("", f"Trials with measured safety failures: {safety_failures}.",
                 f"Campaign evidence: {'COMPLETE' if complete else 'INCOMPLETE'}.", ""))
    return "\n".join(rows), complete


def wifi_report(root):
    """Score all planned W22 trials and compare the final host to the pre-AP snapshot."""
    rows = ["# W22 Wi-Fi hardware campaign", "",
            f"Physical transfer caps per arm and direction are {len(W19_REPS) * DOWNLOAD_BYTES / 1e6:g} MB "
            f"down and {len(W19_REPS) * UPLOAD_BYTES / 1e6:g} MB up. "
            "The physical stage runs one additional bounded calibration in each direction.", ""]
    modes = ("hybrid", "physical")
    complete = True
    for label, host in (("Pinned pre-AP baseline", root / "host"), ("AP stage baseline", root / "ap-host"),
                        *((mode, root / mode / "host") for mode in modes)):
        attempts = sorted(host.glob("after-*/restore.diff"))
        rows.append(f"- {label} restore " + (", ".join(
            f"{p.parent.name} {'DIFF' if p.read_text() else 'CLEAN'}" for p in attempts) or "missing"))
        complete &= bool(attempts) and not attempts[-1].read_text()
    for path in sorted(root.rglob("*failure.json")):
        detail = str(read_json(path)["error"]).replace("\n", " ")
        rows.append(f"- Failure in `{path.relative_to(root)}`. {detail}")
        complete = False

    for mode in modes:
        if mode == "physical":
            path = root / mode / "calibration.json"
            if path.is_file():
                down, up = read_json(path)["plan_mbit"]
                rows.extend(("", f"Measured physical plan rates were {down:g} Mbit/s down and {up:g} Mbit/s up."))
        combined, valid, total, _ = w19_phase_rows(root, mode, wifi=True)
        rows.extend(combined)
        complete &= valid == total
    rows.extend(("", f"Campaign evidence {'COMPLETE' if complete else 'INCOMPLETE'}.", ""))
    return "\n".join(rows), complete


def usb_path(folder, direction, size):
    doc = read_json(folder / f"{direction}-usb-path.json")
    counters = doc["usb_bytes"]
    if (doc["verified"] is not True or doc["payload_bytes"] != size
            or set(counters) != {"usb_up", "usb_down"} or min(counters.values()) <= 0
            or counters["usb_down" if direction == "download" else "usb_up"] < size):
        raise ValueError("missing translated USB path evidence")


def w23_report(root):
    from hw import run_w23 as w23, state

    rows = ["# W23 hardware campaign", "",
            "Goodput uses application bytes. Latency percentiles use received probes within the transfer window.",
            f"The USB matrix schedules {len(W19_REPS) * USB_BYTES / 1e6:g} MB of application data per arm and direction.", ""]
    modes = [mode for mode in w23.CLASSES if (root / mode).is_dir()]
    complete = bool(modes)
    for mode in modes:
        stage = root / mode
        abort = stage / "abort.json"
        rows.extend((f"## {w23.CLASSES[mode]}", ""))
        expected = (VETH, w23.VENUE_CLIENT, w23.VENUE_HOST) if mode == "hybrid" else None
        route_record = stage / "phone-return-route.json"
        if mode == "hybrid" and route_record.is_file() and not (stage / "address-redaction.json").is_file():
            # Venue addresses come from DHCP. The stage's own route record pins the phone; every trial must then
            # share that phone and one gateway address. Archived and sanitized campaigns keep the fixed check above.
            phone_ip = read_json(route_record)[0]["dst"]
            first = stage / ARMS[0] / f"r{W19_REPS[0]:02d}" / "run.json"
            gateway_ip = read_json(first)["server"] if first.is_file() else None
            expected = (VETH, phone_ip, gateway_ip)
        redaction = stage / "address-redaction.json"
        sanitized = redaction.is_file()
        stage_verified = True
        try:
            if sanitized and read_json(redaction) != W23_REDACTION_RECEIPT:
                raise ValueError("unrecognized W23 redaction receipt")
            if mode == "physical":
                network = read_json(stage / "phone.json")
                if (network["lan"] != WIFI_STA or network["gateway"] != GATEWAY
                        or not state.usb_device_name(network["wan"])):
                    raise ValueError("unexpected USB topology")
                expected = (network["wan"], network["address"], network["server"])
            verified_restore(stage / "host")
            if mode == "hybrid":
                verified_restore(stage / "network-host")
                routes = read_json(stage / "phone-return-route.json")
                if len(routes) != 1 or routes[0]["dev"] != WIFI_STA:
                    raise ValueError("phone return route via wlo1 missing")
            else:
                if read_json(stage / "usb-upstream-verified.json")["verified"] is not True:
                    raise ValueError("USB cellular upstream proof missing")
                probe = stage / "phone-path-probe"
                verified_restore(probe / "host")
                verified_path(probe / "download-delta.json", product=True, devices=(WIFI_STA, network["wan"]))
                usb_path(probe, "download", USB_PROBE_BYTES)
                budget = read_json(stage / "mobile-budget.json")
                if (budget["label"] != "stage exit including restoration" or budget["total_bytes"] >= w23.STOP_BYTES
                        or budget["total_bytes"] != budget["rx_bytes"] + budget["tx_bytes"]):
                    raise ValueError("missing final USB budget verification")
                rows.extend((f"USB link traffic through restoration was {budget['total_bytes']:,} bytes.", ""))
            if abort.is_file() or any(stage.glob("*failure.json")):
                raise ValueError("stage recorded an abort or failure")
        except (OSError, ValueError, KeyError, TypeError) as error:
            rows.extend((f"Stage evidence INCOMPLETE. {error}", ""))
            complete = False
            stage_verified = False

        stage_status = "verified" if stage_verified else "stage unverified"
        rows.extend(("| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Stage checks |",
                     "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |"))
        valid = 0
        for rep in W19_REPS:
            for arm in ARMS:
                relative = Path(mode, arm, f"r{rep:02d}")
                folder = root / relative
                try:
                    meta = read_json(folder / "run.json")
                    if ((meta["class"], meta["rep"], meta["arm"], meta["lan"]) !=
                            (w23.CLASSES[mode], rep, arm, WIFI_STA)
                            or (expected is not None and (meta["wan"], meta["client"], meta["server"]) != expected)):
                        raise ValueError("W23 trial identity mismatch")
                    if mode == "hybrid":
                        if meta["step"] is not True or meta["path_server"] != w23.SERVERS[0]:
                            raise ValueError("venue DNAT endpoint or capacity step missing")
                        verify_step(folder)
                    else:
                        server_ok = (meta["server"] == W23_REDACTED_SERVER if sanitized
                                     else ipaddress.IPv4Address(meta["server"]).is_global)
                        if (not state.usb_device_name(meta["wan"]) or meta["client"] == GATEWAY
                                or ipaddress.IPv4Address(meta["client"]) not in ipaddress.IPv4Network(PHONE_NET)
                                or not server_ok):
                            raise ValueError("unexpected USB trial topology")
                        if meta["targets"] != [GATEWAY, W23_REDACTED_PROBE if sanitized else INTERNET]:
                            raise ValueError("USB latency targets do not match the hotspot")
                        for direction in DIRECTIONS:
                            usb_path(folder, direction, USB_BYTES)
                    results = list(phone_rows(mode, arm, folder, meta, wifi=True, usb=mode == "physical"))
                    rows.extend("| " + " | ".join(map(display, (relative, *row, stage_status))) + " |" for row in results)
                    valid += 1
                except (OSError, ValueError, KeyError, TypeError) as error:
                    detail = str(error).replace("|", "/").replace("\n", " ")
                    rows.append(f"| {relative} | {arm} |  | Incomplete. {detail} |  |  |  |  |  |  | {stage_status} |")
        total = len(W19_REPS) * len(ARMS)
        rows.extend(("", f"Verified trials {valid}/{total}.", ""))
        complete &= valid == total
        if abort.is_file():
            doc = read_json(abort)
            rows.extend((f"Stage result **{doc['result']}**. {doc['error']}", ""))
            complete = False

    for path in sorted(root.rglob("*failure.json")):
        detail = str(read_json(path)["error"]).replace("\n", " ")
        rows.append(f"- Failure in `{path.relative_to(root)}`. {detail}")
        complete = False
    rows.extend(("", f"Campaign evidence {'COMPLETE' if complete else 'INCOMPLETE'}.", ""))
    return "\n".join(rows), complete


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("result_dir", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--w19", action="store_true", help="check and score the registered W19 matrix")
    mode.add_argument("--wifi", action="store_true", help="check and score the W22 Wi-Fi matrix")
    mode.add_argument("--w23", action="store_true", help="check and score a W23 hardware stage")
    args = p.parse_args()
    try:
        if args.w19 or args.wifi or args.w23:
            scorer = w23_report if args.w23 else wifi_report if args.wifi else w19_report
            text, complete = scorer(args.result_dir)
            print(text, end="")
            if not complete:
                sys.exit(1)
        else:
            print(report(args.result_dir))
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Cannot score hardware run: {error}")


if __name__ == "__main__":
    main()
