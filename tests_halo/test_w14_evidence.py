"""Rootless coverage for S9 workload instrumentation and W14 trace rules."""

import csv
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from analysis import evidence_trace, packet_metrics, score_packet
from analysis.score_arms import ArmRun
from scenarios import matrix, run
from scripts import license_audit


REPO = Path(__file__).resolve().parents[1]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("arm", ["C1", "C3"])
def test_s9_dry_job(monkeypatch, tmp_path, arm):
    plan = matrix.load_plan(REPO / "analysis/plans/s9_thresholds.json")
    jobs = list(matrix.job_lines(plan))
    assert "".join(jobs) == (REPO / "scenarios" / "s9_guest.jobs").read_text()
    for rep, i in zip(range(601, 607), range(0, 12, 2)):
        assert set(jobs[i:i + 2]) == {f"S9 C1 {rep}\n", f"S9 C3 {rep}\n"}

    clock = SimpleNamespace(t=1000.0)
    calls = []
    rig = []
    proc = SimpleNamespace(wait=lambda timeout: 0, poll=lambda: None)
    monkeypatch.setattr(run, "time", SimpleNamespace(
        time=lambda: clock.t, monotonic=lambda: clock.t,
        sleep=lambda seconds: setattr(clock, "t", clock.t + seconds)))
    monkeypatch.setattr(sys, "argv", ["run.py", "S9", arm, "601"])
    monkeypatch.setattr(run, "ROOT", str(tmp_path))
    monkeypatch.setattr(run, "procs", [])
    monkeypatch.setattr(run, "GLOG", [None, 0])
    monkeypatch.setattr(run, "config", lambda cfg, dl, ul, *a, **kw: rig.append((cfg, dl, ul)))
    monkeypatch.setattr(run, "setup_rig", lambda dl, ul, out, env: rig.append(
        (dl, ul, env["RIG_EXTRA_LAN_HOSTS"])) or proc)
    for name in ("ensure_sentinel", "snapshot", "kill_all"):
        monkeypatch.setattr(run, name, lambda *a: None)
    monkeypatch.setattr(run, "subprocess", SimpleNamespace(
        run=lambda args, **kw: calls.append(("score", args)), TimeoutExpired=run.subprocess.TimeoutExpired))

    def fake_ns(host, command, *a, **kw):
        calls.append((host, command))
        run.procs.append(proc)
        return proc

    monkeypatch.setattr(run, "ns", fake_ns)
    run.main()
    assert rig == [(50, 10, "1"), (arm, 50, 10)]
    assert len(calls) == 9
    assert len({host for host, _ in calls[:-1]}) == 8
    commands = dict(calls[:-1])
    assert "--dport 3479 --pps_up 50 --pps_down 50 --size_up 160 --size_down 160 --dur 70" in commands["phone"]
    assert "--cls call" in commands["laptop"] and "--cls gaming" in commands["gamer"]
    assert all("tv_client" in commands[tv] and "--dur 60" in commands[tv] for tv in ("tv1", "tv2"))
    assert "update_client" in commands["tv3"] and "--bursts 3 --interval 20 --bytes 8388608" in commands["tv3"]
    assert "-p 5202" in commands["backup"] and "-R" not in commands["backup"]
    assert "-p 5201 -R" in commands["pc"]
    assert calls[-1][1][1:3] == ["-m", "analysis.packet_metrics"]


def s9_run(results, rep, *, arm="C3", added=4, lose_voice=True, stalled=False):
    path = results / "raw/S9" / arm / f"r{rep}"
    start = 1000.0
    load = start + 10
    lo, hi = load + 5, load + 55
    names = ("voice", "call", "game", "tv1", "tv2", "update", "backup", "download")
    meta = {"scenario": "S9", "config": arm, "rep": rep, "seed": rep, "down": 50, "up": 10, "emulated": True,
            "events": [{"name": name, "t": t} for name, t in zip(("start", "load_on", "end"), (start, load, load + 63))],
            "s9": {"hosts": {name: name for name in names}}}
    write_json(path / "meta.json", meta)
    (path / "rt_up").mkdir()
    for flow, rates in packet_metrics.S9_RT.items():
        for pps, direction in zip(rates, ("up", "down")):
            file = path / f"{flow}.csv" if direction == "down" else path / "rt_up" / f"{flow}_up.csv"
            count = pps * 70
            rows = []
            for i in range(count):
                send_t = start + i / pps
                if lose_voice and flow == "voice" and direction == "down" and lo <= send_t < hi and i % 200 == 0:
                    continue
                owd = 10 + (added if lo <= send_t < hi else 0)
                rows.append((f"{send_t + owd / 1000:.6f}", i, owd))
            with file.open("w", newline="") as stream:
                writer = csv.writer(stream)
                if direction == "down":
                    writer.writerow(("t", "seq", "owd_ms"))
                writer.writerows(rows)
        write_json(path / f"{flow}.csv.json", {"sent_up": rates[0] * 70, "sent_down": rates[1] * 70})

    for tv in ("tv1", "tv2"):
        rows = [(load + 2 * i, 3, 750000, 2.5 if i == 1 and stalled else 0.25, int(i == 1 and stalled))
                for i in range(30)]
        with (path / f"{tv}.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("t", "rung_mbps", "bytes", "dl_s", "stall"))
            writer.writerows(rows)
    for name, reverse, rate in (("download", 1, 12), ("backup", 0, 3)):
        write_json(path / f"{name}.json", {
            "start": {"timestamp": {"timesecs": load}, "test_start": {"reverse": reverse, "protocol": "TCP"}},
            "intervals": [{"sum": {"end": 60}}], "end": {"sum_received": {"bits_per_second": rate * 1e6}},
        })
    write_json(path / "update.json", {"release_t": load, "bursts": [
        {"start_t": load + i * 20, "end_t": load + i * 20 + 2, "bytes": 8 << 20} for i in range(3)
    ]})
    return path


def test_s9_metrics_and_score_packet(tmp_path, monkeypatch):
    path = s9_run(tmp_path, 601, stalled=True)
    scored = ArmRun(str(path), "S9", "C3", 601)
    row = packet_metrics.extract(scored, {})
    assert row["voice_down_p99_ms"] == 14
    assert row["voice_down_added_p99_ms"] == 4 and row["call_up_added_p99_ms"] == 4
    assert row["game_down_added_p99_ms"] == 4
    assert row["voice_down_loss_load"] == pytest.approx(13 / 2500, abs=1 / 2500)
    assert row["voice_up_loss_total"] == 0
    assert row["update_completion_s"] == 42 and row["update_bursts_completed"] == 3
    assert row["tv1_stall_s"] == 0.5 and row["tv1_stalls"] == 1 and row["tv1_bitrate_mbps"] == 3
    assert row["backup_goodput_mbps"] == 3 and row["download_goodput_mbps"] == 12
    monkeypatch.setattr(sys, "argv", ["packet_metrics.py", str(path)])
    packet_metrics.main()
    saved = json.loads((path / "s9_metrics.json").read_text())
    assert saved["missing"] == [] and "tv1_stall_s" in saved["failed"]

    report = score_packet.score_packet(tmp_path, tmp_path / "score")
    assert report["scenarios"]["S9"]["complete_runs"] == {"C3": 1}
    assert report["scenarios"]["S9"]["comparisons"] == {}
    with (tmp_path / "score/per_run.csv").open() as stream:
        record, = csv.DictReader(stream)
        assert record["voice_down_added_p99_ms"] == "4.0"

    (path / "rt_up/call_up.csv").unlink()
    assert packet_metrics.s9_metrics(scored)["call_up_added_p99_ms"] is None
    write_json(path / "update.json", {"release_t": 1010, "bursts": []})
    assert packet_metrics.s9_metrics(scored)["update_bursts_completed"] == 0


def test_s9_trace_requires_all_classes_in_all_c3_reps(tmp_path):
    requirements = tmp_path / "requirements.json"
    ids = ["CS3-BG-01", *(f"CS3-BG-01.{i}" for i in range(1, 8)), "CS3-CN-06.2"]
    write_json(requirements, {"requirements": [
        {"id": key, "origin": "OFFICIAL_PS", "pdf_modality": "mandatory", "source": {}, "quote": ""}
        for key in ids
    ]})
    report = {"confirmatory": {"runs": [], "acceptance": [], "scenarios": {}, "status": "pending"},
              "m4_diagnostics": {"runs": []}, "exploratory": {"cohorts": [], "archived_inputs": []}}
    runs = tmp_path / "vmlab"
    results = runs / "w14/cb/results"

    def trace():
        return evidence_trace.trace(requirements, REPO, runs, report)

    absent = trace()
    assert absent["records"][0]["status"] == evidence_trace.NOT_MET
    assert absent["records"][-1]["status"] == evidence_trace.DOCUMENTED
    for rep in range(601, 607):
        s9_run(results, rep)
    s9_run(results, 601, arm="C1", stalled=True)
    complete = trace()
    assert all(row["status"] == evidence_trace.VERIFIED for row in complete["records"][:-1])
    day = complete["day_01"]
    assert day["status"] == evidence_trace.PARTIAL
    assert day["household_workload"]["status"] == evidence_trace.VERIFIED

    path = results / "raw/S9/C3/r606"
    (path / "backup.json").unlink()
    assert trace()["records"][0]["status"] == evidence_trace.PARTIAL
    write_json(path / "update.json", {"release_t": 1010, "bursts": []})
    failed = trace()
    assert all(row["status"] == evidence_trace.NOT_MET for row in failed["records"][:-1])
    assert "update_bursts_completed" in failed["records"][0]["justification"]


def test_s6_requires_observed_api_event_and_verified_recovery(tmp_path):
    path = tmp_path / "confirm2-c1/cb/results/raw/S6/C3/r401"
    req = {"rate_dl": 2}
    write_json(path / "meta.json", {"events": [{"name": "bad_policy", "t": 10, "req": req},
                                              {"name": "kill9", "t": 20}, {"name": "end", "t": 30}]})
    events = [{"kind": "start", "t": 1, "mode": {"health_s": 5, "safe_dl": 8, "safe_ul": 1.6}},
              {"kind": "txn_prepare", "t": 10.1, "req": req, "shadow_check": "ok", "lkg": "known-good"},
              {"kind": "txn_applied", "t": 10.2, "readback_mismatch": []},
              {"kind": "rollback", "t": 12, "lkg": "known-good", "verdict": "REGRESSED", "ok": True,
               "detect_s": 1.7, "rollback_s": 0.1}]
    log = path / "ctl/events.jsonl"
    log.parent.mkdir()
    log.write_text("".join(json.dumps(event) + "\n" for event in events))
    write_json(path / "safe.json", {"verified": True, "shapers_ok": True, "gate_closed": True, "epoch": "current",
                                  "rate_dl": 8, "rate_ul": 1.6, "t": 21, "errors": []})
    trip = {"verified": True, "fenced": True, "t_detect": 20.5, "t_safe": 21.1, "errors": []}
    write_json(path / "watchdog_trip.json", trip)
    (path / "nft_after_safe.txt").write_text("map gate { type mark : verdict; }")
    for name, rate in (("lan0_after_safe", 8), ("wan0_after_safe", 1.6),
                       ("lan0_after_rollback", 19), ("wan0_after_rollback", 3.8)):
        write_json(path / f"tc_{name}.json", [{"root": True, "kind": "cake", "options": {"bandwidth": rate * 1e6 / 8}}])

    status, refs, reason = evidence_trace.remediation_evidence(tmp_path)
    assert status == evidence_trace.PARTIAL and len(refs) == 1
    assert "/v1/metrics" in reason
    write_json(path / "dashboard_metrics.json", {"events": [{"kind": "rollback", "t": 12}]})
    assert evidence_trace.remediation_evidence(tmp_path)[0] == evidence_trace.VERIFIED
    write_json(path / "watchdog_trip.json", dict(trip, t_safe=24))
    status, _, reason = evidence_trace.remediation_evidence(tmp_path)
    assert status == evidence_trace.PARTIAL and "deadline" in reason


def test_license_audit_validates_pins_and_reads_venv_metadata(tmp_path):
    report = license_audit.generate(REPO)
    assert "| scipy |" in report and "GPL-2.0" in report and "OFL-1.1" in report
    (tmp_path / "requirements-halo.txt").write_text("Sample_Pkg==1\n")
    notices = tmp_path / "THIRD_PARTY_LICENSES.md"
    notices.write_text("| Sample-pkg-extra | MIT |\n")
    with pytest.raises(ValueError, match="sample-pkg"):
        license_audit.pin_notices(tmp_path)
    notices.write_text("| Sample-pkg | MIT |\n")
    assert license_audit.pin_notices(tmp_path) == [("sample-pkg", "1", "MIT")]
    metadata = tmp_path / "lib/python3.12/site-packages/sample_pkg-1.dist-info/METADATA"
    metadata.parent.mkdir(parents=True)
    metadata.write_text("Name: sample-pkg\nVersion: 1\nLicense-Expression: MIT\n")
    assert license_audit.installed_licenses(tmp_path) == {"sample-pkg": ("1", "MIT")}


def test_license_audit_rejects_unregistered_tracked_image(tmp_path):
    from shutil import copyfile
    import subprocess

    for entry in (f"{license_audit.VENDOR}/VENDORED_FROM.txt", f"{license_audit.VENDOR}/LICENCE.md",
                  f"{license_audit.VENDOR}/cake-autorate.sh", "halo/model.pkl"):
        path = tmp_path / entry
        path.parent.mkdir(parents=True, exist_ok=True)
        copyfile(REPO / entry, path)
    image = tmp_path / "docs/images/unregistered.svg"
    image.parent.mkdir(parents=True)
    copyfile(REPO / "docs/images/readme-v4-architecture.svg", image)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    with pytest.raises(ValueError, match="Media provenance needs review for docs/images/unregistered.svg"):
        license_audit.tracked_assets(tmp_path)
