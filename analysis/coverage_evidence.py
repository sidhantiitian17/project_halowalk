"""Score the held-out W17 guest panel independently of archived campaigns."""

from collections import defaultdict
from hashlib import sha256
import ipaddress
import json
import re
from statistics import median

from scenarios.matrix import load_plan

from . import analyze, packet_metrics, score_arms


DEFAULT_RIG = {"nat": True, "xtraffic_mbit": 0.0, "isp_jitter_ms": 0.0}
PARSE_ERRORS = (AttributeError, IndexError, KeyError, OSError, TypeError, ValueError, ArithmeticError)
# The harness polls every 100 ms and rounds its time since grant to milliseconds.
# Allow one poll interval of slack at the earliest expected observation.
LEASE_SAMPLE_TOL_S = 0.1
LEASE_CHECKS = ("admitted", "kernel_timeout_ok", "expired", "bulk_floor_ok")
NFT_DURATION = re.compile(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?")


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _response(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _traffic(run, path):
    addresses = run.meta.get("control_addresses")
    v6 = run.scn.endswith("V6")
    expected = ("fd00::1", "fd00::10", "fd00:9::2") if v6 else ("10.0.0.1", "10.0.0.10", "10.9.0.2")
    if addresses != dict(zip(("api", "device", "wan"), expected)):
        raise ValueError("missing configured control addresses")
    _, device, dst = expected
    bulk = _json(path / "bulk.json")
    sockets = bulk["start"]["connected"]
    labels = [json.loads(line) for line in (path / "traffic_labels.jsonl").read_text().splitlines()]
    calls = [label for label in labels if label.get("sid") == "call" and label.get("proto") == "udp"
             and label.get("lan_ip") == device and label.get("wan_ip") == dst and label.get("wan_port") == 443]
    if not (len(calls) == 1 and sockets and all(ipaddress.ip_address(s["remote_host"]) == ipaddress.ip_address(dst)
                                               for s in sockets)):
        raise ValueError("call and bulk traffic do not match the registered IP family")
    return device, ["udp", device, calls[0]["lan_port"], dst, 443]


def _installed_timeout(snapshot, key):
    elements = re.search(r"\belements\s*=\s*\{([^}]*)\}", snapshot)
    if not elements:
        return None
    for element in elements[1].split(","):
        fields = element.split()
        if len(fields) >= 3 and fields[:2] == [key, "timeout"]:
            duration = NFT_DURATION.fullmatch(fields[2])
            if duration and any(duration.groups()):
                return sum(int(value or 0) * unit
                           for value, unit in zip(duration.groups(), (86400, 3600, 60, 1)))
    return None


def _lease(run, path, plan, harness):
    device, _ = _traffic(run, path)
    sets = ("intent_mac", "intent_v6" if ":" in device else "intent_v4")
    active = [(path / f"{name}_before_call.txt").read_text() for name in sets]
    rt = run.rt("call")
    start = analyze.fnum((rt or {}).get("side", {}).get("t0"))
    launch, kill = run.t("lease_call_start"), run.t("controller_killed")
    registered = plan["lease"]
    launch_at = run.t("start") + registered["call_launch_s"]
    lo, hi = registered["call_window_s"]
    if (None in (start, launch, kill)
            or not launch_at <= launch <= start <= launch_at + registered["max_launch_lateness_s"]
            or start + hi > kill):
        raise ValueError("lease comparison window falls outside the observed pre-kill call")
    metrics = analyze.rt_metrics(rt, None, (start + lo, start + hi), harness.get("call_pps_down"))
    row = {"call_p99_ms": metrics.get("p99_ms"), "call_loss": metrics.get("loss_load")}
    if run.scn == "S4N":
        row["control_empty"] = (_response(run.meta.get("lease_control_resp")) == {"kernel": [], "registry": []}
                                and all("elements" not in body for body in active))
        return row

    lease = run.ev["lease_granted"]
    receipt = _response(lease.get("resp")) or {}
    granted = analyze.fnum(receipt.get("granted_at"))
    expires = analyze.fnum(receipt.get("expires_at"))
    ttl = analyze.fnum(lease.get("ttl"))
    lease_id = receipt.get("lease_id")
    deadline_ok = (granted is not None and ttl is not None and ttl >= 1 and expires == granted + ttl)
    row["admitted"] = (receipt.get("admitted") is True and receipt.get("enforcing") is True
                       and receipt.get("device") == device and device in receipt.get("ips", [])
                       and bool(lease_id) and lease_id in active[0]
                       and device in active[1] and deadline_ok and start + hi < expires)
    kernel_timeout = max(1, ttl - 1) if deadline_ok else None
    row["kernel_timeout_ok"] = kernel_timeout is not None and all(
        _installed_timeout(snapshot, key) == kernel_timeout
        for snapshot, key in zip(active, (lease_id, device))
    )
    sample = analyze.s4_metrics(run)
    expired = run.ev.get("lease_expired_in_kernel", {})
    # The harness marks expiry after collecting the empty-set snapshots. Use
    # its first empty poll relative to the grant receipt for the timing check.
    after_grant = analyze.fnum(expired.get("after_grant_s"))
    grant_mark = analyze.fnum(lease.get("t"))
    expiry_mark = analyze.fnum(expired.get("t"))
    observed = grant_mark + after_grant if grant_mark is not None and after_grant is not None else None
    row["expired"] = (deadline_ok and observed is not None and expiry_mark is not None and 0 < after_grant <= ttl
                      and kill < min(observed, expiry_mark, expires) and observed <= expiry_mark + 0.001
                      and granted + kernel_timeout - LEASE_SAMPLE_TOL_S <= observed <= expires
                      and all((path / f"{name}_expired.txt").is_file()
                              and "elements" not in (path / f"{name}_expired.txt").read_text() for name in sets))
    row["bulk_floor_ok"] = sample.get("goodput_ok")
    row["min_bulk_mbps"] = sample.get("min_1s_mbps")
    row["bulk_floor_mbps"] = sample.get("thr")
    return row


def _kernel_override(path, device):
    name = "dev6" if ":" in device else "dev4"
    for entry in _json(path / "override_map.json")["nftables"]:
        mapping = entry.get("map", {})
        if mapping.get("family") != "inet" or mapping.get("table") != "halo" or mapping.get("name") != name:
            continue
        for key, value in mapping.get("elem", []):
            if isinstance(key, dict):
                key = key.get("elem", {}).get("val")
            if key is None or ipaddress.ip_address(key) != ipaddress.ip_address(device):
                continue
            return value == 4 or isinstance(value, str) and int(value, 0) == 4
    return False


def _override(run, path):
    device, call_key = _traffic(run, path)
    posted, returned = (analyze.fnum(run.t(name)) for name in ("override_post", "override_returned"))
    receipt = _response(run.meta.get("override_resp")) or {}
    received, write_s = (analyze.fnum(receipt.get(name)) for name in ("t_rx", "apply_latency_s"))
    if (run.meta.get("override_client") != "netns_helper" or posted is None or returned is None
            or run.ev["override_returned"].get("http_status") != 200
            or receipt.get("applied") is not True or receipt.get("enforcing") is not True
            or receipt.get("tin") != "Voice" or received is None or write_s is None or write_s < 0
            or not posted <= received <= received + write_s <= returned + 0.001
            or not _kernel_override(path, device)):
        raise ValueError("missing synchronized override receipt or matching kernel mark")
    before = analyze.load_json(path / "flows_before_override.json") or {}
    sample = analyze.fnum(before.get("t"))
    previous = {}
    if sample is not None and run.t("load_on") <= sample <= posted:
        previous = next((flow for flow in before.get("flows", []) if flow.get("key") == call_key), {})
    s5 = analyze.Run(str(path), "S5", run.cfg, run.rep) if run.scn == "S5V6" else run
    observed = analyze.s5_metrics(s5) or {}
    return {"applied_s": received + write_s - posted, "roundtrip_s": returned - posted,
            "m10_primary_s": observed.get("latency_s"), "m10_primary_source": observed.get("source"),
            "qoe_recovered_s": observed.get("qoe_recovered_s"),
            "previous_class": previous.get("cls"), "previous_tin": previous.get("tin"),
            "previous_confidence": previous.get("p")}


def _classifier_observed(run, flow):
    events = run.ctl_events()
    mode = next((event.get("mode", {}) for event in events if event.get("kind") == "start"), {})
    wanted = {"C3": "heur", "C4": "ml"}[run.cfg]
    port = 27015 if flow == "game" else 443 if run.scn == "S5" else 3478
    return mode.get("classifier") == wanted and any(
        event.get("kind") == "classify" and event.get("stage") in (1, 2)
        and len(key := event.get("key", [])) == 5 and key[0] == "udp" and key[4] == port
        for event in events)


def _run_metrics(run, path, plan, harness):
    measurements = {}
    if run.scn in plan["adaptation"]["endpoints"]:
        measurements.update(packet_metrics.extract(run, harness))
    if run.scn.startswith("EST"):
        estimate = analyze.est_metrics(run) if analyze.est_valid(run) else None
        if estimate and estimate.get("true") == float(run.scn[3:]):
            measurements["est_error"] = estimate.get("err")
    if run.scn in (*plan["lease"]["scenarios"], "S4V6"):
        measurements.update(_lease(run, path, plan, harness))
        measurements["call_window_ok"] = all(analyze.fnum(measurements.get(key)) is not None
                                              for key in ("call_p99_ms", "call_loss"))
    if run.scn in plan["m9"]["flows"] and run.cfg in ("C3", "C4"):
        flow = plan["m9"]["flows"][run.scn]
        measurements["m9_p99_ms"] = (analyze.call_metrics(run, flow, harness) or {}).get("added_p99_ms")
        measurements["classifier_observed"] = _classifier_observed(run, flow)
    if run.scn in plan["m10"]["scenarios"]:
        try:
            measurements["override"] = _override(run, path)
        except PARSE_ERRORS as error:
            measurements["override_gap"] = str(error)
    return analyze.sanitize(measurements)


def _paired(treatment, baseline, field, reps, higher=False):
    pairs = []
    for rep in reps:
        a, b = treatment.get(rep), baseline.get(rep)
        if a is None or b is None or a["block"] != b["block"]:
            continue
        x, y = (analyze.fnum(row["metrics"].get(field)) for row in (a, b))
        if x is not None and y is not None:
            pairs.append((rep, x - y))
    result = {"status": "pending", "pairs": [rep for rep, _ in pairs]}
    if len(pairs) != len(reps):
        return result
    deltas = [value for _, value in pairs]
    lo, hi = analyze.Stats().boot_ci(deltas)
    better, worse = (lo > 0, hi < 0) if higher else (hi < 0, lo > 0)
    return dict(result, status="improved" if better else "worsened" if worse else "inconclusive",
                median_delta=median(deltas), ci95=[float(lo), float(hi)])


def _summary(values, reps, limit):
    result = {"n": len(values), "limit": limit, "status": "pending"}
    if len(values) == len(reps):
        estimate = median(values)
        result.update(status="pass" if estimate <= limit else "fail",
                      median=estimate, ci95=list(map(float, analyze.Stats().boot_ci(values))))
    return result


def score(runs, repo, return_codes):
    plan_path = repo / "analysis/plans/cov_v1.json"
    plan = load_plan(plan_path)
    reps = plan["reps"]
    export = runs / plan["export"]
    raw = export / "cb/results/raw"
    expected = {(scenario, arm, rep) for scenario, arms in plan["scenarios"].items()
                for arm in arms for rep in reps}
    paths = defaultdict(list)
    for path, scenario, arm, rep in packet_metrics.discover(raw):
        paths[scenario, arm, rep].append(path)
    harness = analyze.parse_harness(str(repo))
    rows, cells = [], defaultdict(dict)
    codes = return_codes(export)
    for scenario, arm, rep in sorted(expected):
        key = scenario, arm, rep
        attempts = paths[key]
        row = {"scenario": scenario, "arm": arm, "rep": rep, "rc": codes.get(key),
               "paths": [path.relative_to(runs).as_posix() for path in attempts],
               "status": "missing"}
        rows.append(row)
        if not attempts and not row["rc"]:
            continue
        try:
            if len(attempts) != 1 or row["rc"] not in (None, 0):
                raise ValueError("nonzero guest return code, missing output, or duplicate raw attempts")
            path = attempts[0]
            run = score_arms.ArmRun(str(path), scenario, arm, rep)
            if not run.complete or any(run.meta.get(k) != v for k, v in
                                       zip(("scenario", "config", "rep"), key)):
                raise ValueError("incomplete run or metadata identity mismatch")
            seed_scenario = "S4" if scenario in ("S4", "S4N", "S4V6") else scenario
            if (run.meta.get("emulated") is not True or run.meta.get("rig") != DEFAULT_RIG
                    or run.meta.get("delay_ms_each_way") != 10
                    or run.meta.get("modem_buffer_bytes") != 1500000
                    or run.meta.get("seed") != 1000 * rep + sum(map(ord, seed_scenario))):
                raise ValueError("unregistered guest profile or seed")
            expected_down = float(scenario[3:]) if scenario.startswith("EST") else 50 if scenario == "S9" else 20
            if (run.meta.get("down"), run.meta.get("up")) != (expected_down, expected_down / 5):
                raise ValueError("unregistered link rates")
            row["metrics"] = _run_metrics(run, path, plan, harness)
            row["block"] = {k: run.meta.get(k) for k in
                            ("seed", "rig", "delay_ms_each_way", "modem_buffer_bytes", "down", "up",
                             "plan_dl", "plan_ul", "kernel")}
        except PARSE_ERRORS as error:
            row.update(status="invalid", gap=str(error))
            continue
        row["status"] = "complete"
        cells[scenario, arm][rep] = row

    def values(scenario, arm, field, flag=None):
        return [v for row in cells[scenario, arm].values()
                if (flag is None or row["metrics"].get(flag) is True)
                and (v := analyze.fnum(row["metrics"].get(field))) is not None]

    def strict_checks(scenario, checks):
        observed = list(cells[scenario, "C3"].values())
        failed = [row["rep"] for row in observed if any(row["metrics"].get(key) is False for key in checks)]
        passed = [row["rep"] for row in observed if all(row["metrics"].get(key) is True for key in checks)]
        return {"status": "fail" if failed else "pass" if len(passed) == len(reps) else "pending",
                "failed_reps": failed, "passed_reps": passed}

    leased, no_lease = plan["lease"]["scenarios"]
    treatment, control = (cells[scenario, "C3"] for scenario in (leased, no_lease))
    lease = {
        "call_p99": _paired(treatment, control, "call_p99_ms", reps),
        "call_loss": _paired(treatment, control, "call_loss", reps),
        "leased": strict_checks(leased, LEASE_CHECKS),
        "unleased": strict_checks(no_lease, ("control_empty",)),
        "ipv6": strict_checks("S4V6", (*LEASE_CHECKS, "call_window_ok")),
    }
    m5 = {scenario: _summary(values(scenario, "C2", "est_error"), reps, analyze.EST_ERR_MAX)
          for scenario in plan["m5"]["scenarios"]}
    m9 = {}
    for scenario in plan["m9"]["flows"]:
        a, b = (values(scenario, arm, "m9_p99_ms", "classifier_observed") for arm in ("C3", "C4"))
        result = {"n_c3": len(a), "n_c4": len(b), "status": "pending"}
        c3, c4 = (cells[scenario, arm] for arm in ("C3", "C4"))
        if len(a) == len(b) == len(reps) and all(c3[r]["block"] == c4[r]["block"] for r in reps):
            delta, lo, hi = analyze.Stats().boot_diff(a, b)
            result.update(status="complete", median_c4_minus_c3_ms=float(delta), ci95=[float(lo), float(hi)])
        m9[scenario] = result
    gate = None
    if all(result["status"] == "complete" for result in m9.values()):
        better = any(result["ci95"][1] < 0 for result in m9.values())
        worse = any(result["ci95"][0] > 0 for result in m9.values())
        gate = "ML ships" if better and not worse else "deterministic heuristic ships"
    m10 = {}
    for scenario in plan["m10"]["scenarios"]:
        receipts = [row["metrics"]["override"] for row in cells[scenario, "C3"].values()
                    if "override" in row["metrics"]]
        m10[scenario] = _summary([receipt["applied_s"] for receipt in receipts], reps, analyze.OVR_MAX)
        m10[scenario]["n_observed_misclassifications"] = sum(
            receipt["previous_class"] not in (None, "call") for receipt in receipts)

    adaptations = {}
    for scenario, endpoints in plan["adaptation"]["endpoints"].items():
        treatment, control = (cells[scenario, plan["adaptation"][arm]] for arm in ("treatment", "baseline"))
        adaptations[scenario] = {
            field: {"application": application, "better": direction,
                    **_paired(treatment, control, field, reps, higher=direction == "higher")}
            for field, (application, direction) in endpoints.items()
        }
    s9 = cells["S9", plan["adaptation"]["treatment"]]
    guards = {rep: packet_metrics.s9_decision(row["metrics"]) for rep, row in s9.items()}
    source = export / "host/source_commit.txt"
    return {"registration": {"sha256": sha256(plan_path.read_bytes()).hexdigest(),
                             "path": plan_path.relative_to(repo).as_posix(), "reps": reps,
                             "source_commit": source.read_text().strip() if source.is_file() else None},
            "runs": rows, "lease": lease, "m5": m5, "m9": {"outcome": gate, "scenarios": m9},
            "m10": m10, "adaptation": {"scenarios": adaptations, "s9_guards": guards,
                                       "guardrails_pass": len(guards) == len(reps) and
                                       all(not (missing or failed) for missing, failed in guards.values())}}
