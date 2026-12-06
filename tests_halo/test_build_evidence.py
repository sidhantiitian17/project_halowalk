"""Synthetic, unprivileged evidence builds using vmlab export layouts."""

from hashlib import sha256
import json

import pytest

from analysis import build_evidence
from tests_halo.test_score_packet import bulk, call_run, rt, run_dir, write_json


def input_tree(tmp_path, scenarios, reps):
    runs = tmp_path / "vmlab"
    prereg = tmp_path / "impl" / "confirm"
    prereg.mkdir(parents=True)
    files = {"PREREG.md": "Pre-registered synthetic matrix\n",
             "confirm_v2.json": json.dumps({"scenarios": scenarios, "reps": reps})}
    entry = ["Pre-registration hashes (sha256 prefixes):"]
    for name, content in files.items():
        (prereg / name).write_text(content)
        entry.append(f"{sha256(content.encode()).hexdigest()[:16]}={name}")
    log = tmp_path / "log.jsonl"
    write_json(log, {"text": " ".join(entry)})
    return runs, prereg, log


def generate(tmp_path, runs, prereg, log, name):
    out = tmp_path / name
    requirements = tmp_path / "requirements.json"
    write_json(requirements, {"requirements": [
        {"id": "CS3-UC-01.2", "origin": "OFFICIAL_PS", "pdf_modality": "illustrative",
         "quote": "Exact PDF quote | sample", "source": {"page": 3}},
        {"id": "M1", "origin": "TEAM_TARGET", "quote": "Excluded team target"},
    ]})
    build_evidence.main(["--runs", str(runs), "--out", str(out), "--prereg-dir", str(prereg),
                         "--memory-log", str(log), "--requirements", str(requirements)])
    return out, json.loads((out / "evidence.json").read_text())


def test_complete_pairs_merge_across_chunks_and_are_byte_identical(tmp_path):
    runs, prereg, log = input_tree(tmp_path, {"S1": ["C0", "C3"]}, list(range(401, 407)))
    for rep in range(401, 407):
        for arm, added in (("C0", 35), ("C3", 8)):
            chunk = "confirm2-c1" if rep <= 403 else "confirm2-c2"
            call_run(runs / chunk / "cb/results", arm, rep, added)
    # Old repetitions and copied ancillary evidence must not enter the matrix.
    call_run(runs / "confirm2-c1/cb/results", "C0", 1, 100)
    folder = runs / "confirm2-c1/cb/results/fidelity"
    folder.mkdir()
    write_json(folder / "fid_20.json", {"rate": 20, "rate_err_pct": 0, "dev_p99_us": 2, "mtu_time_us": 5})

    first, report = generate(tmp_path, runs, prereg, log, "first")
    second, _ = generate(tmp_path, runs, prereg, log, "second")
    for name in ("EVIDENCE.md", "evidence.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    assert report["registration"]["verified"]
    matrix = report["confirmatory"]
    assert matrix["status"] == "complete"
    assert (matrix["scored_runs"], matrix["planned_runs"]) == (12, 12)
    assert matrix["issues"][0]["status"] == "outside registered cells"
    assert next(r for r in matrix["acceptance"] if r["id"] == "M1")["pass"] is None
    values = matrix["scenarios"]["S1"]["comparisons"]["C3 vs C0"]["metrics"]["call_added_p99_ms"]
    assert values["decision"] == "superior"
    assert values["hl"] == "-27" and values["walsh_interval"] == ["-27", "-27"]
    assert values["p_superiority"] == "1/64" and values["n"] == 6
    assert report["primary_questions"]["Q1"][0]["decision"] == "superior"
    assert report["m4_diagnostics"]["status"] == "pending"
    record, = report["requirements"]["records"]
    assert record["quote"] == "Exact PDF quote | sample"
    assert record["status"] == "VERIFIED (emulation)"
    assert report["requirements"]["counts_by_modality"] == {"illustrative": {"VERIFIED (emulation)": 1}}
    assert "Exact PDF quote \\| sample" in (first / "EVIDENCE.md").read_text()


def test_partial_runs_record_harness_failures_and_withhold_missing_pairs(tmp_path):
    runs, prereg, log = input_tree(tmp_path, {"S1": ["C0", "C3"]}, list(range(401, 410)))
    a, b = [runs / chunk for chunk in ("confirm2-c1", "confirm2-c2")]
    for rep in range(401, 407):
        call_run(a / "cb/results", "C0", rep, 30)
        call_run(b / "cb/results", "C3", rep, 5)
    call_run(a / "cb/results", "C0", 407, 30)
    call_run(b / "cb/results", "C0", 407, 30)
    call_run(b / "cb/results", "C3", 407, 5, complete=False)
    call_run(a / "cb/results", "C0", 408, 30, complete=False)
    (b / "out").mkdir()
    (b / "out/runs.txt").write_text("S1_C3_r407 run_rc=1 guest_restore=CLEAN\n"
                                    "S1_C3_r408 run_rc=2 guest_restore=CLEAN\n")
    (prereg / "chunk4.jobs").write_text("S1 C3 409\n")
    _, report = generate(tmp_path, runs, prereg, log, "partial")
    matrix = report["confirmatory"]
    assert matrix["status"] == "pending"
    pairs = matrix["scenarios"]["S1"]["comparisons"]["C3 vs C0"]["metrics"]["call_added_p99_ms"]
    assert pairs["n"] == 6 and pairs["p_superiority"] == "1/64"
    assert pairs["decision"] == "withheld (incomplete planned blocks)"
    assert [item["rep"] for item in pairs["dropped_blocks"]] == [407, 408, 409]
    statuses = [(i["run"], i["chunk"], i["status"]) for i in matrix["issues"]]
    assert ("S1/C3/r407", "confirm2-c2", "INVALID") in statuses
    assert ("S1/C3/r408", "confirm2-c2", "INVALID") in statuses
    assert ("S1/C3/r409", "confirm2-c4", "missing") in statuses
    assert statuses.count(("S1/C0/r407", "confirm2-c1", "duplicate")) == 1
    assert statuses.count(("S1/C0/r407", "confirm2-c2", "duplicate")) == 1
    assert ("S1/C0/r408", "confirm2-c1", "incomplete") in statuses
    assert report["requirements"]["records"][0]["status"] == "PARTIAL"


def step_run(root, rep):
    path = run_dir(root, "S2", "C3", rep, [
        ("start", 100, {}), ("rate_down", 118, {"down": 10, "apply_start_t": 117.98}),
        ("rate_up", 142, {"down": 50}), ("end", 181, {}),
    ])
    rt(path, "call", 8100, lambda seq: 60 if 1800 <= seq < 2040 else 10)
    bulk(path, 9)
    ctl = path / "ctl"
    ctl.mkdir()
    (ctl / "telemetry.csv").write_text("t,r_dl,bloat_dl\n117.9,47.5,0\n118.2,47.5,1\n"
                                       "118.4,4,1\n120.7,9.5,0\n142.5,47.5,0\n180,47.5,0\n")
    events = [
        {"t": 118.39, "decision_t": 118.3, "apply_start_t": 118.35, "apply_end_t": 118.38,
         "kind": "rate", "dir": "dl", "old": 47.5, "new": 4},
        {"t": 120.7, "kind": "rate", "dir": "dl", "old": 4, "new": 9.5},
    ]
    (ctl / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    samples = [
        {"t": 118 + i / 10 - 0.015,
         "qdisc": {"m-gw": {"backlog": 450000 if i < 5 else 3000, "qlen": 3, "drops": 2}}}
        for i in range(241)
    ]
    (path / "modem_tc.jsonl").write_text("".join(json.dumps(sample) + "\n" for sample in samples))


def test_diagnostic_reports_measured_queue_and_preserves_m4_failure(tmp_path):
    runs, prereg, log = input_tree(tmp_path, {"S2": ["C3"]}, [401])
    step_run(runs / "confirm2-c1/cb/results", 401)
    step_run(runs / "m4diag1/cb/results", 501)
    host = runs / "m4diag1/host"
    host.mkdir()
    (host / "jobs_rc.txt").write_text("job=[sh HALO_S2X_DOWN=100 bash ../vmlab_guest.sh one S2X C3 511] rc=1\n")

    out, report = generate(tmp_path, runs, prereg, log, "diagnostics")
    data = report["m4_diagnostics"]
    row, = [r for r in data["runs"] if r["instrumented_campaign"]]
    assert row["profile"] == "50→10"
    assert not row["adapt_le_2s"]
    assert row["backlog_at_detection_bytes"] == 450000
    assert row["backlog_at_recovery_bytes"] == 3000
    assert row["decision_s"] == pytest.approx(0.10)
    assert row["enforcement_s"] == pytest.approx(0.08)
    assert row["physical_model_bound_s"] == pytest.approx(0.56)
    assert row["adapt_minus_model_s"] == pytest.approx(row["t_adapt_s"] - 0.56)
    assert any(i["run"] == "S2X/C3/r511" and i["status"] == "INVALID" for i in data["issues"])
    m4 = next(r for r in report["confirmatory"]["acceptance"] if r["id"] == "M4" and r["scope"] == "S2")
    assert m4["pass"] is False
    assert "M4 S2 C3 is FAIL" in (out / "EVIDENCE.md").read_text()


def test_hash_mismatch_rejects_modified_preregistration(tmp_path):
    runs, prereg, log = input_tree(tmp_path, {"S1": ["C3"]}, [401])
    (prereg / "PREREG.md").write_text("Edit made after registration")
    with pytest.raises(ValueError, match="SHA-256 disagrees"):
        build_evidence.registration(prereg, log)
