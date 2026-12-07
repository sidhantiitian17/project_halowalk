"""POST-HOC S8 scorer on a small synthetic fixture (no namespaces, no real measurements)."""
import json
import math
from pathlib import Path

import pytest

from analysis import s8_posthoc as s8

T_BASE = 1_000_000.0
DEV = "10.0.0.11"


def make_run(root, arm, rep, owd_fn, bulk_mbps=15.0, bulk_dip=None, leases=(), t_call=10.0):
    d = Path(root) / "raw" / arm / "C3" / ("r%d" % rep)
    (d / "ctl").mkdir(parents=True)
    events = [{"name": "start", "t": T_BASE}, {"name": "call_start", "t": T_BASE + t_call}, {"name": "end", "t": T_BASE + 45}]
    (d / "meta.json").write_text(json.dumps({"events": events, "control_addresses": {"api": "10.0.0.1", "device": DEV}}))
    t0 = T_BASE + t_call
    rows = ["t,seq,owd_ms"]
    for i in range(30 * 170):                       # 170 packets/s for 30 s
        t = t0 + i / 170.0
        rows.append("%.6f,%d,%.4f" % (t, i, owd_fn(t - t0, i)))
    (d / "call.csv").write_text("\n".join(rows) + "\n")
    (d / "call.csv.json").write_text(json.dumps({"t0": t0, "sent_down": 30 * 170, "recv_down": 30 * 170}))
    iv = []
    for s in range(40):
        mbps = bulk_dip[1] if bulk_dip and bulk_dip[0] == s else bulk_mbps
        iv.append({"sum": {"start": float(s), "end": float(s + 1), "bits_per_second": mbps * 1e6}, "streams": []})
    (d / "bulk.json").write_text(json.dumps({"intervals": iv, "start": {"test_start": {"duration": 40}},
                                              "end": {"sum_received": {"bits_per_second": bulk_mbps * 1e6}}}))
    ev = [{"kind": "intent", "event": "admit", "t": T_BASE + t_call + g, "source": src, "device": dv,
           "granted_at": T_BASE + t_call + g, "expires_at": T_BASE + 4000} for g, src, dv in leases]
    ev.append({"kind": "rate", "t": T_BASE + 5})            # non-intent noise
    (d / "ctl" / "events.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return str(d)


def flat(base, spike=None):
    def f(rel, i):
        v = base + (i % 5) * 0.2
        if spike and rel < spike[0]:
            v += spike[1] * ((i % 7) / 7.0)
        return v
    return f


def test_score_run_values_and_definitions(tmp_path):
    d = make_run(tmp_path, "S8U", 1201, flat(20.0, spike=(15.0, 100.0)), bulk_dip=(12, 5.0), leases=[(15.2, "ui", DEV)])
    r = s8.score_run(d)
    assert r["errors"] == [] and r["arm"] == "S8U" and r["rep"] == 1201
    assert r["time_to_protection_s"] == pytest.approx(15.2, abs=1e-6)
    assert r["first_lease_source"] == "ui"
    assert r["wrongful_auto_leases"] == 0
    assert r["bulk_goodput_mbps"] == pytest.approx(15.0)
    assert r["min_bulk_mbps"] == pytest.approx(5.0)
    assert r["min_bulk_share"] == pytest.approx(0.25)
    assert r["call_floor_ms"] == pytest.approx(20.0)
    assert r["first30_p99_ms"] > 100 and r["post_p99_ms"] < 22         # delay spike only before the intent at +15 s
    assert r["first30_added_p99_ms"] == pytest.approx(r["first30_p99_ms"] - 20.0)
    assert r["first30_jitter_ms"] > 0 and not math.isnan(r["whole_p99_ms"])


def test_unprotected_run_has_null_time_and_wrongful_leases_counted(tmp_path):
    d = make_run(tmp_path, "S8N", 1201, flat(20.0))
    assert s8.score_run(d)["time_to_protection_s"] is None
    d = make_run(tmp_path, "S8A", 1201, flat(20.0), leases=[(3.5, "auto", DEV), (4.0, "auto", "10.0.0.99"), (5.0, "auto", "10.0.0.98")])
    r = s8.score_run(d)
    assert r["wrongful_auto_leases"] == 2 and r["auto_leases_on_call_device"] == 1
    assert r["time_to_protection_s"] == pytest.approx(3.5)


def test_missing_call_csv_is_reported_not_filled(tmp_path):
    d = make_run(tmp_path, "S8N", 1201, flat(20.0))
    (Path(d) / "call.csv").unlink()
    assert "no call.csv" in s8.score_run(d)["errors"]


def test_paired_exact_and_cli(tmp_path, capsys):
    for rep in range(1201, 1207):
        make_run(tmp_path, "S8N", rep, flat(20.0, spike=(30.0, 80.0 + rep - 1201)))
        make_run(tmp_path, "S8U", rep, flat(20.0, spike=(10.0, 20.0)), leases=[(5.0, "ui", DEV)])
    out, md = tmp_path / "o.json", tmp_path / "o.md"
    assert s8.main([str(tmp_path / "raw"), "--out", str(out), "--md", str(md)]) == 0
    res = json.loads(out.read_text())
    assert len(res["runs"]) == 12 and res["arms"]["S8L"]["n_runs"] == 0
    c = res["paired_vs_S8N"]["S8U"]["first30_p99_ms"]
    assert c["n_pairs"] == 6 and c["median_diff"] < 0
    assert c["p_arm_lower"] == pytest.approx(1 / 64) and c["p_arm_higher"] == pytest.approx(1.0)
    assert c["p_two_sided"] == pytest.approx(2 / 64)
    assert res["paired_vs_S8N"]["S8L"]["first30_p99_ms"]["n_pairs"] == 0      # empty arm: no p-value invented
    assert res["arms"]["S8U"]["median_time_to_protection_s"] == pytest.approx(5.0)
    assert "| S8U |" in md.read_text() and "POST-HOC" in md.read_text()


def test_pairing_drops_incomplete_reps(tmp_path):
    for rep in (1201, 1202, 1203):
        make_run(tmp_path, "S8N", rep, flat(20.0, spike=(30.0, 50.0)))
    for rep in (1201, 1202):
        make_run(tmp_path, "S8A", rep, flat(20.0))
    runs = [s8.score_run(d) for d in s8.find_runs([str(tmp_path / "raw")])]
    assert s8.paired(runs, "S8A", "first30_p99_ms")["reps"] == [1201, 1202]
