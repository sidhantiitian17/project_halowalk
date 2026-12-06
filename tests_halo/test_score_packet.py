"""Synthetic, unprivileged checks for the evaluation packet and vmlab matrix."""

import csv
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

import pytest

from analysis import score_packet
from analysis.stats_core import __file__ as stats_file
from scenarios.matrix import job_lines, load_plan


FILES = ("report.md", "report.json", "per_run.csv", "report_digest.txt")
STATS_HASH = "5f5a2eac70099bf851ab6a5e11fcb9c0f5226b26c3eb1d2c5545f73b4277772f"


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def run_dir(root, scenario, arm, rep, events, **meta):
    path = root / "raw" / scenario / arm / f"r{rep:02d}"
    path.mkdir(parents=True)
    write_json(path / "meta.json", {
        "scenario": scenario, "config": arm, "rep": rep, "seed": rep * 1000,
        "rig": {"nat": True, "isp_jitter_ms": 0.0, "xtraffic_mbit": 0.0},
        "events": [{"name": name, "t": stamp, **extra} for name, stamp, extra in events],
        **meta,
    })
    return path


def rt(path, flow, count, delay_for, lost=()):
    dropped = set(lost)
    with (path / f"{flow}.csv").open("w", encoding="utf-8") as stream:
        stream.write("t,seq,owd_ms\n")
        for seq in range(count):
            if seq not in dropped:
                delay = delay_for(seq)
                arrival = 100 + seq / 100 + delay / 1000
                stream.write(f"{arrival:.6f},{seq},{delay}\n")
    write_json(path / f"{flow}.csv.json", {"t0": 100, "sent_down": count, "recv_down": count - len(dropped)})


def bulk(path, goodput):
    write_json(path / "bulk.json", {
        "intervals": [{"sum": {"start": i, "end": i + 1, "bits_per_second": goodput * 1_000_000}}
                      for i in range(30)],
        "end": {"sum_received": {"bits_per_second": goodput * 1_000_000}},
        "start": {"test_start": {"duration": 30}},
    })


def call_run(root, arm, rep, added, *, seed=None, complete=True):
    events = [("start", 100, {}), ("load_on", 106, {})]
    if complete:
        events.append(("end", 112, {}))
    path = run_dir(root, "S1", arm, rep, events, **({"seed": seed} if seed is not None else {}))
    rt(path, "call", 1200, lambda seq: 20 + (added if seq >= 600 else 0))
    bulk(path, 17 if arm == "C3" else 15)
    return path


def get_metric(report, comparison, metric="call_added_p99_ms", scenario="S1"):
    return report["scenarios"][scenario]["comparisons"][comparison]["metrics"][metric]


def run_cli(root, out, plan=None):
    args = ["--root", str(root), "--out", str(out)]
    if plan:
        args.extend(["--plan", str(plan)])
    score_packet.main(args)
    return json.loads((out / "report.json").read_text())


def test_exact_number_decisions_and_reproducible_artifacts(tmp_path):
    results = tmp_path / "results"
    for rep in range(1, 7):
        call_run(results, "C0", rep, 15 + rep)
        call_run(results, "C1", rep, 8)
        call_run(results, "C2U", rep, 5)
        call_run(results, "C3", rep, 8)
    plan = tmp_path / "plan.json"
    write_json(plan, {"seed": 123, "scenarios": {"S1": ["C0", "C1", "C2U", "C3"]},
                      "reps": list(range(1, 7)), "metrics": {"call_added_p99_ms": {"band": "5"}}})
    first, second = tmp_path / "first", tmp_path / "second"
    report = run_cli(results, first, plan)
    run_cli(results, second, plan)
    for name in FILES:
        assert (first / name).read_bytes() == (second / name).read_bytes()

    assert report["scenarios"]["S1"]["m"] == 3
    assert report["scenarios"]["S1"]["alpha_per_comparison"] == "1/60"
    superior = get_metric(report, "C3 vs C0")
    assert (superior["n"], superior["hl"], superior["walsh_interval"]) == (6, "-10.5", ["-13", "-8"])
    assert superior["p_superiority"] == "1/64"
    assert superior["decision"] == "superior"
    equivalent = get_metric(report, "C3 vs C1")
    assert equivalent["p_equivalence"] == "1/64"
    assert equivalent["decision"] == "equivalent"
    harmful = get_metric(report, "C3 vs C2U")
    assert harmful["p_harm"] == "1/64"
    assert harmful["harm_veto"] and harmful["harm_claim"]
    assert harmful["decision"] == "harm demonstrated"
    goodput = get_metric(report, "C3 vs C0", "bulk_goodput_mbps")
    assert goodput["hl"] == "-2" and goodput["decision"] == "superior"
    checks = {check["id"] for check in report["acceptance"]}
    assert checks == {f"M{i}" for i in range(1, 13)}
    c0 = report["scenarios"]["S1"]["primary_summaries"]["C0"]
    assert c0 == {"n": 6, "median": 18.5, "ci95": [16.0, 21.0]}
    assert "C3 wins against C0" in (first / "report.md").read_text()
    with (first / "per_run.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 24
    assert rows[0]["run_path"] == "raw/S1/C0/r01"
    assert rows[0]["call_added_p50_ms"] == "16.0"
    assert rows[0]["call_loss_load"] == "0.0"
    assert json.loads(rows[0]["rig_mode"])["nat"] is True

    digest, payload = (first / "report_digest.txt").read_bytes().split(b"\n", 1)
    assert digest.split()[0].decode() == sha256(payload).hexdigest()
    for name in FILES[:3]:
        assert f"{sha256((first / name).read_bytes()).hexdigest()}  {name}" in payload.decode()
    assert f"{STATS_HASH}  analysis/stats_core.py" in payload.decode()
    raw_lines = [line for line in payload.decode().splitlines() if "  raw/" in line]
    assert len(raw_lines) == len(rows)
    for line, row in zip(raw_lines, rows):
        rel = row["run_path"]
        assert line == f"{sha256((results / rel / 'meta.json').read_bytes()).hexdigest()}  {rel}"


def test_pairing_drops_missing_seed_aborted_and_unplanned_runs(tmp_path):
    results = tmp_path / "results"
    for rep in range(1, 7):
        call_run(results, "C0", rep, 20)
    for rep in (1, 2, 3, 4, 5, 7):
        call_run(results, "C3", rep, 10, seed=1 if rep == 4 else None, complete=rep != 5)
    report = run_cli(results, tmp_path / "report")
    observed = get_metric(report, "C3 vs C0")
    assert observed["n"] == 3
    assert [block["rep"] for block in observed["blocks"]] == [1, 2, 3]
    assert [block["rep"] for block in observed["dropped_blocks"]] == [4, 5, 6, 7]
    assert observed["dropped_blocks"][0]["reason"] == "missing or mismatched seed"
    assert observed["decision"] == "descriptive only (N<6)"
    assert observed["p_superiority"] is None

    for rep in (8, 9, 10):
        call_run(results, "C0", rep, 20)
        call_run(results, "C3", rep, 10)
    plan = tmp_path / "plan.json"
    write_json(plan, {"scenarios": {"S1": ["C0", "C1", "C3"]}, "reps": [1, 2, 3, 4, 8, 9, 10]})
    report = run_cli(results, tmp_path / "planned", plan)
    observed = get_metric(report, "C3 vs C0")
    assert report["scenarios"]["S1"]["m"] == 2
    assert observed["n"] == 6 and observed["n_frozen"] == 7
    assert observed["p_superiority"] == "1/64"
    assert observed["decision"] == "withheld (incomplete planned blocks)"
    assert observed["harm_claim"] is None and observed["superiority"] is None
    assert get_metric(report, "C3 vs C1")["n"] == 0


def test_s4_windows_use_observed_expiry_and_count_tail_loss(tmp_path):
    results = tmp_path / "results"
    events = [("start", 100, {}), ("lease_granted", 103, {"ttl": 6}),
              ("lease_expired_in_kernel", 109.005, {"after_grant_s": 6.005, "ttl": 6}),
              ("end", 113, {})]
    path = run_dir(results, "S4", "C3", 1, events, down=20)
    rt(path, "call", 1200, lambda seq: 20 if seq < 900 else 40, lost=[1199])
    bulk(path, goodput=1)
    no_expiry = list(events)
    no_expiry[2] = ("lease_expired_in_kernel", 110, {"after_grant_s": -103, "ttl": 6})
    path = run_dir(results, "S4", "C3", 2, no_expiry, down=20)
    rt(path, "call", 1200, lambda seq: 20)
    bulk(path, goodput=1)
    out = tmp_path / "report"
    report = run_cli(results, out)
    with (out / "per_run.csv").open(newline="") as stream:
        run, failed = csv.DictReader(stream)
    assert float(run["s4_whole_p99_ms"]) == 40
    assert float(run["s4_after_expiry_p99_ms"]) == 40
    assert Fraction(float(run["s4_whole_loss"])).limit_denominator(1200) == Fraction(1, 1200)
    assert Fraction(float(run["s4_after_expiry_loss"])).limit_denominator(1200) == Fraction(1, 299)
    assert failed["s4_after_expiry_p99_ms"] == failed["s4_after_expiry_loss"] == ""
    assert failed["s4_expiry_s"] == "" and failed["s4_expiry_ok"] == "False"
    lease = next(check for check in report["acceptance"] if check["id"] == "M7")
    assert lease["pass"] is False
    assert lease["detail"] == {"runs_checked": 2, "runs_failed": 1, "runs_passed": 1}


def test_s2x_s3_estimator_and_cpu_metrics_reach_acceptance(tmp_path):
    results = tmp_path / "results"
    events = [("start", 100, {}), ("rate_down", 109, {"down": 10}),
              ("rate_up", 114, {"down": 50}), ("end", 125, {})]
    step = run_dir(results, "S2X", "C3", 1, events)
    rt(step, "call", 2400, lambda seq: 20 if seq < 300 else 25)
    bulk(step, goodput=25)
    (step / "ctl").mkdir()
    (step / "ctl" / "telemetry.csv").write_text("t,r_dl\n100,47.5\n109.35,9.5\n116,47.5\n125,47.5\n")

    events = [("start", 100, {}), ("load_on", 106, {}), ("end", 120, {})]
    game = run_dir(results, "S3", "C3", 1, events, down=20)
    rt(game, "game", 2000, lambda seq: 20 if seq < 600 else 30)
    for i in range(1, 4):
        (game / f"tv{i}.csv").write_text(
            "t,rung_mbps,bytes,dl_s,stall\n110,3,500000,1,0\n112,3,500000,1,0\n114,3,500000,1,0\n"
        )

    events = [("start", 100, {}), ("end", 125, {})]
    est = run_dir(results, "EST20", "C3", 1, events, down=20, plan_dl=26)
    (est / "ctl").mkdir()
    (est / "ctl" / "telemetry.csv").write_text("t,c_dl\n100,40\n114,19\n124,19\n")
    run_dir(results, "CPU", "C1", 1, events)
    run_dir(results, "CPU", "C3", 1, events, cpu={"ctl_pct_of_core": 2.01})

    out = tmp_path / "report"
    report = run_cli(results, out)
    with (out / "per_run.csv").open(newline="") as stream:
        rows = {(row["scenario"], row["config"]): row for row in csv.DictReader(stream)}
    step = rows["S2X", "C3"]
    assert float(step["t_adapt_s"]) == pytest.approx(.4)
    assert float(step["recovery_s"]) == 2
    assert float(step["changes_per_min"]) == pytest.approx(60 / 35)
    assert float(step["low_phase_added_p99_ms"]) == 5
    assert float(rows["S3", "C3"]["game_added_p99_ms"]) == 10
    assert float(rows["S3", "C3"]["tv_jain"]) == pytest.approx(1)
    assert float(rows["EST20", "C3"]["est_error"]) == .05
    assert float(rows["CPU", "C1"]["cpu_pct_of_core"]) == 0
    verdicts = {(check["id"], check["scope"], check["arm"]): check["pass"] for check in report["acceptance"]}
    assert verdicts["M4", "S2X", "C3"] is True
    assert verdicts["M5", "EST20", "C3"] is True
    assert verdicts["M5", "10, 20, 50 and 100 Mbit/s", "C3"] is None
    assert verdicts["M6", "S3", "C3"] is True
    assert verdicts["M12", "CPU", "C3"] is False


def test_each_run_is_quantized_before_pairing_and_reviewed_stats_are_unchanged():
    key = "call_added_p99_ms"
    a = {1: {"seed": 1, key: 1.0005}}
    b = {1: {"seed": 1, key: 1.0015}}
    rule = {"margin": "-5", "band": None}
    scored = score_packet.paired_metric(a, b, [1], key, rule, 1, False)
    assert scored["blocks"] == [{"rep": 1, "seed": 1, "difference": "-0.002"}]
    assert sha256(Path(stats_file).read_bytes()).hexdigest() == STATS_HASH


def test_confirmation_matrix_is_reproducible_and_keeps_blocks_together():
    example = Path(__file__).resolve().parents[1] / "analysis" / "plans" / "confirm_v1.json"
    plan = load_plan(example)
    jobs = list(job_lines(plan))
    assert jobs == list(job_lines(plan))
    expected = {(scenario, arm, rep) for scenario, arms in plan["scenarios"].items()
                for arm in arms for rep in range(1, 13)}
    actual = [(scenario, arm, int(rep)) for scenario, arm, rep in (line.split() for line in jobs)]
    assert len(actual) == len(expected) == 444
    assert set(actual) == expected
    assert [(scn, rep) for scn, _, rep in actual] == sorted((scn, rep) for scn, _, rep in actual)
    s1_orders = [tuple(arm for scn, arm, rep in actual if scn == "S1" and rep == i) for i in range(1, 13)]
    assert len(set(s1_orders)) > 1
    assert plan["scenarios"]["S4"] == ["C3"]
