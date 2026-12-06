"""Extract run metrics for packet reports and score an individual S9 export."""

import argparse
import csv
import json
import math
from pathlib import Path

from . import analyze, score_arms


RT_FIELDS = ("added_p99_ms", "added_p50_ms", "jitter_ms", "loss_load", "loss_total")
STEP_FIELDS = ("t_adapt_s", "recovery_s", "changes_per_min", "low_phase_added_p99_ms")
LEASE_FIELDS = {
    "min_1s_mbps": "s4_min_bulk_mbps",
    "thr": "s4_bulk_floor_mbps",
    "after_grant_s": "s4_expiry_s",
    "ttl": "s4_ttl_s",
    "goodput_ok": "s4_goodput_ok",
    "expiry_ok": "s4_expiry_ok",
}
S4_RT_FIELDS = (
    "s4_after_expiry_p99_ms", "s4_after_expiry_loss", "s4_whole_p99_ms",
    "s4_whole_loss",
)
TV_GOODPUT = tuple(f"tv{i}_goodput_mbps" for i in range(1, 4))
S9_PLAN_PATH = Path(__file__).with_name("plans") / "s9_thresholds.json"
S9_PLAN = json.loads(S9_PLAN_PATH.read_text(encoding="utf-8"))
S9_RULES = {metric: rule for group in S9_PLAN["per_class"].values() for metric, rule in group.items()}
S9_RT = {"voice": (50, 50), "call": (120, 170), "game": (60, 60)}  # up, down pps
S9_EXTRA = tuple(f"{flow}_{direction}_{field}" for flow in S9_RT for direction in ("up", "down")
                 for field in ("p99_ms", "loss_total")) + ("game_up_loss_load", "game_down_loss_load")
HIGHER_IS_BETTER = {"bulk_goodput_mbps", "tv_jain", "s4_min_bulk_mbps", *TV_GOODPUT}
LATENCY_MARGINS = {
    "call_added_p99_ms": "-5",
    "call_added_p50_ms": "-5",
    "game_added_p99_ms": "-5",
    "game_added_p50_ms": "-5",
    "low_phase_added_p99_ms": "-5",
    "s4_whole_p99_ms": "-5",
    "s4_after_expiry_p99_ms": "-5",
    "override_latency_s": "-0.005",
    "rollback_restore_s": "-0.005",
    "watchdog_safe_s": "-0.005",
}
METRIC_COLUMNS = (
    *(f"{flow}_{field}" for flow in ("call", "game") for field in RT_FIELDS),
    "bulk_goodput_mbps", *STEP_FIELDS, "tv_jain", *TV_GOODPUT,
    "cpu_pct_of_core", "est_error", "est_true_mbps", "est_capacity_mbps",
    *LEASE_FIELDS.values(), *S4_RT_FIELDS,
    "override_latency_s", "rollback_restore_s", "rollback_detect_s", "watchdog_safe_s",
    "s9_profile_ok", *S9_RULES, *S9_EXTRA,
)
METADATA_COLUMNS = ("run_path", "scenario", "config", "rep", "seed", "rig_mode", "status")


def comparison_metrics(scenario):
    """The first endpoint is used for that scenario's head-to-head summary."""
    call = tuple(f"call_{field}" for field in RT_FIELDS)
    bulk = ("bulk_goodput_mbps",)
    if scenario in ("S1", "S1x32", "S7"):
        return call + bulk
    if scenario in ("S2", "S2X"):
        return ("low_phase_added_p99_ms", *STEP_FIELDS[:3]) + call + bulk
    if scenario == "S3":
        return tuple(f"game_{field}" for field in RT_FIELDS) + ("tv_jain", *TV_GOODPUT)
    if scenario == "S4":
        return S4_RT_FIELDS + ("s4_min_bulk_mbps", "call_jitter_ms", "call_loss_load") + bulk
    if scenario == "S5":
        return call + ("override_latency_s",) + bulk
    if scenario == "S6":
        return ("rollback_restore_s", "watchdog_safe_s", *call[2:]) + bulk
    if scenario == "CPU":
        return ("cpu_pct_of_core", "call_jitter_ms", "call_loss_load", "call_loss_total") + bulk
    if scenario.startswith("EST"):
        return ("est_error",) + bulk
    return ()


def _s4_call(run, hint, lease):
    rt = run.rt("call")
    if rt is None:
        return {}
    out = {"s4_whole_p99_ms": analyze.pctl(rt["owd"], 99)}
    sent = rt["side"].get("sent_down")
    if type(sent) is int and sent > 0:
        recv = rt["side"].get("recv_down", len(rt["seq"]))
        if type(recv) is int and 0 <= recv <= sent:
            out["s4_whole_loss"] = 1 - recv / sent
    after = run.t("lease_expired_in_kernel")
    if after is None or (lease.get("after_grant_s") or 0) <= 0:
        return out
    # Delay uses arrival times, as in rt_metrics. Loss uses the sender's sequence
    # schedule and trailer count, so it includes any final burst of lost packets.
    out["s4_after_expiry_p99_ms"] = analyze.pctl(rt["owd"][rt["t"] >= after], 99)
    model = analyze.send_model(rt, hint)
    if model is not None and type(sent) is int and sent > 0:
        start, pps = model
        first = max(0, math.ceil((after - start) * pps))
        if first < sent:
            seq = rt["seq"]
            got = analyze.np.unique(seq[(seq >= first) & (seq < sent)]).size
            out["s4_after_expiry_loss"] = 1 - got / (sent - first)
    return out


def _s9_rt(run, flow, direction, pps, start, load_on, lo, hi):
    rt = run.rt(flow)
    if not rt or not isinstance(rt["side"], dict):
        return {}
    packets = rt
    if direction == "up":
        try:
            t, seq, owd = analyze.np.loadtxt(run.f("rt_up", f"{flow}_up.csv"), delimiter=",", ndmin=2).T
            packets = {"t": t, "seq": seq, "owd": owd}
        except (OSError, ValueError):
            return {}
    sent = rt["side"].get(f"sent_{direction}")
    t, seq, owd = (packets[key] for key in ("t", "seq", "owd"))
    if (type(sent) is not int or sent <= 0 or len(t) < 20
            or not all(analyze.np.isfinite(values).all() for values in (t, seq, owd))
            or (seq < 0).any() or (seq >= sent).any() or (seq % 1 != 0).any()):
        return {}
    prefix = f"{flow}_{direction}_"
    out = {prefix + "loss_total": 1 - analyze.np.unique(seq).size / sent}
    send_t = t - owd / 1000
    origin = float(analyze.np.median(send_t - seq / pps))
    first, stop = math.ceil((lo - origin) * pps), math.ceil((hi - origin) * pps)
    if not 0 <= first < stop <= sent:
        return out  # Sender coverage must include the entire measurement window.
    missing = stop - first - analyze.np.unique(seq[(seq >= first) & (seq < stop)]).size
    out[prefix + "loss_load"] = missing / (stop - first)
    baseline = owd[(send_t >= start) & (t < load_on)]
    loaded = owd[(send_t >= lo) & (send_t < hi)]
    if len(loaded) >= 20:
        out[prefix + "p99_ms"] = analyze.pctl(loaded, 99)
        if len(baseline) >= 20:
            out[prefix + "added_p99_ms"] = out[prefix + "p99_ms"] - float(analyze.np.median(baseline))
    return out


def _s9_tv(run, name, load_on, lo, hi):
    try:
        with open(run.f(f"{name}.csv"), newline="") as stream:
            rows = [(float(r["t"]), float(r["rung_mbps"]), float(r["dl_s"]), int(r["stall"]))
                    for r in csv.DictReader(stream)]
    except (OSError, KeyError, TypeError, ValueError):
        return {}
    if not rows or any(not all(map(math.isfinite, r)) or r[1] <= 0 or r[2] <= 0 or r[3] not in (0, 1) for r in rows):
        return {}
    times, rungs, lengths, stalls = zip(*rows)
    out = {f"{name}_stalls": sum(stalls), f"{name}_stall_s": sum(max(0, dt - 2) for dt in lengths)}
    if load_on <= times[0] <= lo and times[-1] + 2 >= hi and all(a < b for a, b in zip(times, times[1:])):
        out[f"{name}_bitrate_mbps"] = sum(rungs) / len(rungs)
    return out


def _s9_iperf(run, name, reverse, load_on, lo, hi):
    data = analyze.load_json(run.f(f"{name}.json"))
    if not isinstance(data, dict) or data.get("error") or not data.get("intervals"):
        return None
    start = data["start"]
    timestamp = analyze.fnum(start["timestamp"]["timesecs"])
    intervals = data["intervals"]
    finish = analyze.fnum(intervals[-1]["sum"]["end"])
    rate = analyze.fnum(data["end"]["sum_received"]["bits_per_second"])
    if (start["test_start"].get("reverse") == reverse and start["test_start"].get("protocol") == "TCP"
            and rate is not None and rate >= 0
            and timestamp is not None and finish is not None
            and load_on - 1 <= timestamp <= lo and timestamp + finish >= hi):
        return rate / 1e6
    return None


def _s9_update(run, load_on, lo):
    data = analyze.load_json(run.f("update.json"))
    if not isinstance(data, dict):
        return {}
    release = analyze.fnum(data.get("release_t"))
    bursts = data.get("bursts")
    if release is None or not load_on <= release <= lo or not isinstance(bursts, list) or len(bursts) > 3:
        return {}
    completed, last_end = 0, None
    for i, burst in enumerate(bursts):
        begin, end = (analyze.fnum(burst.get(key)) for key in ("start_t", "end_t"))
        if (begin is None or end is None or end < begin or begin < release + i * 20 - 0.01
                or (last_end is not None and begin < last_end + 0.99)):
            return {}
        completed += burst.get("bytes") == (8 << 20) and not burst.get("error")
        last_end = end
    out = {"update_bursts_completed": completed}
    if completed == 3:
        out["update_completion_s"] = last_end - release
    return out


def s9_metrics(run):
    profile = S9_PLAN["profile"]
    row = dict.fromkeys((*S9_RULES, *S9_EXTRA))
    start, load_on, end = (analyze.fnum(run.t(name)) for name in ("start", "load_on", "end"))
    setup = run.meta.get("s9")
    hosts = setup.get("hosts") if isinstance(setup, dict) else None
    row["s9_profile_ok"] = (
        None not in (start, load_on, end) and load_on - start >= profile["pre_s"] - 0.01
        and end - load_on >= profile["load_s"] and run.meta.get("down") == profile["down_mbps"]
        and run.meta.get("up") == profile["up_mbps"] and run.meta.get("emulated") is True
        and isinstance(hosts, dict) and set(hosts) == {*S9_RT, "tv1", "tv2", "download", "backup", "update"}
        and all(isinstance(host, str) and host for host in hosts.values()) and len(set(hosts.values())) == 8
    )
    if not row["s9_profile_ok"]:
        return row
    lo, hi = load_on + profile["edge_s"], load_on + profile["load_s"] - profile["edge_s"]
    for flow, rates in S9_RT.items():
        for direction, pps in zip(("up", "down"), rates):
            row.update(_s9_rt(run, flow, direction, pps, start, load_on, lo, hi))
    for tv in ("tv1", "tv2"):
        row.update(_s9_tv(run, tv, load_on, lo, hi))
    for name, reverse in (("backup", 0), ("download", 1)):
        try:
            row[f"{name}_goodput_mbps"] = _s9_iperf(run, name, reverse, load_on, lo, hi)
        except (KeyError, TypeError, ValueError, IndexError):
            pass
    try:
        row.update(_s9_update(run, load_on, lo))
    except (AttributeError, TypeError, ValueError):
        pass
    return row


def s9_decision(metrics):
    """Return missing endpoints and measured threshold breaches for one run."""
    missing = [] if metrics.get("s9_profile_ok") is True else ["s9_profile_ok"]
    failed = []
    for name, rule in S9_RULES.items():
        value = analyze.fnum(metrics.get(name))
        if value is None:
            missing.append(name)
        elif (("max" in rule and value > rule["max"]) or ("min" in rule and value < rule["min"])
              or ("gt" in rule and value <= rule["gt"])):
            failed.append(name)
    return missing, failed


def extract(run, harness):
    scenario = run.scn
    if scenario == "S9":
        return s9_metrics(run)
    # S2X shares S2's timing and windows, as in score_arms.score_arms.
    if scenario == "S2X":
        run.scn = "S2"
    try:
        score = score_arms.score_run(run, harness)
    finally:
        run.scn = scenario
    row = {"bulk_goodput_mbps": score["bulk_goodput_mbps"]}
    for flow in ("call", "game"):
        values = score.get(flow) or {}
        row.update({f"{flow}_{field}": values.get(field) for field in RT_FIELDS})
    if scenario in ("S2", "S2X"):
        step = score.get("capacity_step") or {}
        row.update({key: step.get(key) for key in STEP_FIELDS})
        telemetry_end = step.get("telemetry_end_rel_s", -1)
        if step.get("t_adapt_note", "").startswith("never") or (
            step.get("rate_source") and analyze.fnum(step.get("pre_median_ms")) is not None
            and step.get("t_adapt_s") is None and telemetry_end >= 0
        ):
            row["t_adapt_s"] = "never"
        if step.get("recovery_note") and telemetry_end >= analyze.RECOVERY_MAX:
            row["recovery_s"] = "never"
        if step.get("stability_note"):
            row["changes_per_min"] = None
    elif scenario == "S3":
        tv = score["tv"]
        row["tv_jain"] = tv.get("jain")
        for name, values in tv.get("tv", {}).items():
            row[f"{name}_goodput_mbps"] = values.get("goodput_mbps")
    elif scenario == "S4":
        lease = score["intent_lease"]
        row.update({name: lease.get(key) for key, name in LEASE_FIELDS.items()})
        if row["s4_expiry_s"] is not None and row["s4_expiry_s"] <= 0:
            row["s4_expiry_s"] = None  # The harness uses a negative sentinel when expiry was missed.
        row.update(_s4_call(run, harness.get("call_pps_down"), lease))
    elif scenario == "S5":
        row["override_latency_s"] = (score.get("override") or {}).get("latency_s")
    elif scenario == "S6":
        rollback = score["rollback"]
        row.update(rollback_restore_s=rollback.get("restore_s"), rollback_detect_s=rollback.get("detect_s"),
                   watchdog_safe_s=rollback.get("safe_s"))
    elif scenario == "CPU":
        cpu = analyze.fnum((score.get("cpu") or {}).get("ctl_pct_of_core"))
        if cpu is None and run.cfg in ("C0", "C1", "C1L"):
            cpu = 0.0  # There is no controller process in these arms.
        row["cpu_pct_of_core"] = cpu
    elif scenario.startswith("EST"):
        estimation = score.get("estimation") or {}
        row.update(est_error=estimation.get("err"), est_true_mbps=estimation.get("true"),
                   est_capacity_mbps=estimation.get("c_est"))
    return {
        key: value if value == "never" or isinstance(value, bool) or value is None else analyze.fnum(value)
        for key, value in row.items()
    }


def discover(raw):
    """Inventory the raw directories, including aborted runs for the CSV and manifest."""
    for path in sorted(raw.glob("*/*/r[0-9]*")):
        rep = path.name[1:]
        if path.is_dir() and rep.isascii() and rep.isdecimal():
            yield path, path.parent.parent.name, path.parent.name, int(rep)


def harness_for(root):
    for base in (root.parent, Path(__file__).resolve().parents[1]):
        if (base / "scenarios" / "run.py").is_file():
            return analyze.parse_harness(str(base))
    return {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="S9 run directory")
    path = parser.parse_args().run
    meta = analyze.load_json(path / "meta.json")
    if not isinstance(meta, dict) or meta.get("scenario") != "S9":
        parser.error("expected S9 meta.json")
    run = score_arms.ArmRun(str(path), "S9", meta["config"], meta["rep"])
    metrics = s9_metrics(run)
    missing, failed = s9_decision(metrics)
    result = {"metrics": metrics, "missing": missing, "failed": failed}
    (path / "s9_metrics.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
