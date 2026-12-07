"""Dry-run the S3B harness and score fixture logs without namespaces or sockets."""
import csv
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from analysis import s3b_posthoc
from halo import gen
from scenarios import matrix, run


@pytest.mark.parametrize("arm", ["C0", "C1", "C3"])
def test_s3b_scenario_wiring(tmp_path, monkeypatch, arm):
    launch = Mock(return_value=SimpleNamespace(wait=lambda timeout: 0))
    ready = Mock(return_value=SimpleNamespace(poll=lambda: None))
    config = Mock(return_value=None)
    monkeypatch.setattr(sys, "argv", ["run.py", "S3B", arm, "980", "--out-dir", str(tmp_path / "out")])
    monkeypatch.setattr(run, "ensure_sentinel", Mock())
    monkeypatch.setattr(run, "setup_rig", ready)
    monkeypatch.setattr(run, "config", config)
    monkeypatch.setattr(run, "gen", launch)
    monkeypatch.setattr(run, "ns", launch)
    monkeypatch.setattr(run, "kill_all", Mock())
    monkeypatch.setattr(run, "snapshot", Mock())
    monkeypatch.setattr(run, "GLOG", [None, 0])
    monkeypatch.setattr(run, "os", SimpleNamespace(**vars(run.os)))
    monkeypatch.setattr(run.os, "path", SimpleNamespace(**vars(run.os.path)))
    monkeypatch.setattr(run.os.path, "exists", lambda path: False)
    monkeypatch.setattr(run.os.path, "isdir", lambda path: False)
    monkeypatch.setattr(run, "time", SimpleNamespace(**{**vars(run.time), "sleep": lambda _: None}))

    run.main()

    assert ready.call_args.args[:2] == (20, 4)
    assert config.call_args.args[:3] == (arm, 20, 4)
    commands = [call.args for call in launch.call_args_list]
    assert [cmd[0] for cmd in commands] == ["gamer", "tv1", "tv2", "tv3", "pc", "laptop"]
    assert "--cls gaming" in commands[0][1] and "--dur 68" in commands[0][1]
    assert all("--workload-timing" in cmd for _, cmd in commands[:4])
    assert all("tv_client" in cmd and "--ladder 1.5 3 5 8" in cmd and "--buffer-s 8" in cmd
               and "--dur 60" in cmd for _, cmd in commands[1:4])
    assert all("timed_iperf" in cmd and "-R -P 1 -t 60 -i 1 -J" in cmd for _, cmd, _ in commands[4:])
    assert "-p 5201" in commands[4][1] and "-p 5202" in commands[5][1]
    meta = json.loads((tmp_path / "out" / "meta.json").read_text())
    assert meta["post_hoc"] is True
    assert [event["name"] for event in meta["events"]] == ["start", "load_on", "load_done", "end"]


def test_matrix_and_jobs(tmp_path):
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps({"scenarios": {"S3B": ["C0", "C1", "C3"]}, "reps": [980]}))
    assert set(matrix.job_lines(matrix.load_plan(plan_path))) == {f"S3B {arm} 980\n" for arm in ("C0", "C1", "C3")}
    plan_path.write_text(json.dumps({"scenarios": {"S3B": ["C4"]}, "reps": [980]}))
    with pytest.raises(ValueError, match="S3B supports"):
        matrix.load_plan(plan_path)
    jobs = Path(__file__).resolve().parents[1] / "experiments/w32/s3b.jobs"
    rows = [line.split() for line in jobs.read_text().splitlines() if line.startswith("S3B ")]
    assert [int(rep) for _, _, rep in rows] == list(range(980, 998))
    assert sorted(arm for _, arm, _ in rows) == ["C0"] * 6 + ["C1"] * 6 + ["C3"] * 6


def test_bulk_timing_uses_native_stream_clock(tmp_path, monkeypatch):
    api = Mock()
    api.iperf_new_test.return_value = 1
    api.iperf_defaults.return_value = api.iperf_parse_arguments.return_value = 0
    payload = {"intervals": [{"sum": {"end": 60.015, "bytes": 123, "sender": False}}]}
    api.iperf_get_test_json_output_string.return_value = json.dumps(payload).encode()
    wall = [100.0]

    def run_client(test):
        wall[0] = 108.0  # after connection and stream setup
        api.iperf_set_on_test_start_callback.call_args.args[1](test)
        wall[0] = 169.0  # result exchange finished
        return 0

    api.iperf_run_client.side_effect = run_client
    monkeypatch.setattr(gen.ct, "CDLL", lambda name: api)
    monkeypatch.setattr(gen, "time", SimpleNamespace(time=lambda: wall[0]))
    out = tmp_path / "bulk.json"
    gen.timed_iperf(SimpleNamespace(out=out, iperf_args=["-c", "unused", "-R", "-J"]))
    data = json.loads(out.read_text())
    assert data["intervals"] == payload["intervals"]
    assert data["workload"] == {"start_t": 108, "end_t": 168.015}
    api.iperf_free_test.assert_called_once_with(1)


def test_game_timing_excludes_receiver_shutdown(tmp_path, monkeypatch):
    clock = SimpleNamespace(t=100.0)

    def sleep(seconds):
        clock.t += seconds

    monkeypatch.setattr(gen, "time", SimpleNamespace(time=lambda: clock.t, sleep=sleep))
    monkeypatch.setattr(gen.socket, "socket", Mock())
    monkeypatch.setattr(gen, "threading", SimpleNamespace(Thread=Mock()))
    monkeypatch.setattr(gen, "label", Mock())
    out = tmp_path / "game.csv"
    gen.rt_client(SimpleNamespace(dst="unused", dport=27015, sport=0, cls="gaming", sid="game",
                                  pps_up=2, size_up=90, pps_down=2, size_down=90, dur=1, seed=1,
                                  out=str(out), workload_timing=True))
    stats = json.loads(out.with_suffix(".csv.json").read_text())
    assert stats["workload"] == {"start_t": 100, "end_t": 101}
    assert clock.t == 101.6


def test_buffered_playback_tracks_stalls_and_partial_bytes(tmp_path, monkeypatch):
    a = SimpleNamespace(dur=8, seg=2, buffer_s=4, ladder=[1.5, 3], dst="unused", dport=443,
                        sport=0, sid="tv1", out=str(tmp_path / "tv1.csv"), workload_timing=True)
    clock = SimpleNamespace(t=0.0)

    def advance(seconds):
        clock.t += seconds

    durations = iter((0.25, 4, 10))

    def fetch(sock, n, deadline, on_bytes):
        dt = next(durations)
        if dt > deadline - clock.t:
            on_bytes(100_000)
            clock.t = deadline
            raise TimeoutError
        advance(dt)
        on_bytes(n)

    fake_socket = Mock()
    fake_socket.__enter__ = Mock(return_value=fake_socket)
    fake_socket.__exit__ = Mock()
    monkeypatch.setattr(gen, "tcp_connect", lambda *args, **kw: fake_socket)
    monkeypatch.setattr(gen, "label", Mock())
    monkeypatch.setattr(gen, "time", SimpleNamespace(monotonic=lambda: clock.t, time=lambda: 100 + clock.t, sleep=advance))
    monkeypatch.setattr(gen, "fetch", fetch)
    gen.buffered_tv(a)

    with open(a.out, newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [float(row["rung_mbps"]) for row in rows][:2] == [1.5, 3.0]
    assert [row["complete"] for row in rows] == ["1", "1", "0"]
    tv = s3b_posthoc.score_tv(Path(a.out), 8)
    assert tv["completed_segments"] == 2
    assert tv["startup_s"] == 0.25
    assert tv["stall_count"] == 2  # completed slow fetch and terminal partial fetch
    assert tv["stall_s"] == pytest.approx(3.75)
    assert tv["mean_bitrate_mbps"] == 2.25
    assert tv["goodput_mbps"] == pytest.approx(1.225)
    assert tv["min_window_goodput_mbps"] == pytest.approx(1.96)
    timing = json.loads(Path(a.out + ".json").read_text())
    assert timing["workload"] == {"start_t": 100, "end_t": 108}
    assert timing["receives"] == [[0.25, 375000], [4.25, 750000], [4.25, 100000]]


@pytest.fixture
def s3b_logs(tmp_path):
    (tmp_path / "meta.json").write_text(json.dumps({
        "scenario": "S3B", "config": "C3", "rep": 982, "post_hoc": True,
        "s3b": {"tv_ids": ["tv1", "tv2"], "bulk_ids": ["bulk1", "bulk2"], "load_s": 60},
        "events": [{"name": name, "t": t} for name, t in [("load_on", 10), ("load_done", 72), ("end", 73)]],
    }))
    (tmp_path / "game.csv").write_text("t,seq,owd_ms\n11,1,1000\n12,2,10\n61,3,30\n62,4,1000\n")
    (tmp_path / "game.csv.json").write_text(json.dumps({"workload": {"start_t": 4, "end_t": 62}}))
    header = "start_s,end_s,rung_mbps,bytes,complete,stall_s,buffer_s\n"
    for name, rate, stall in [("tv1", 2, 3), ("tv2", 1, 0)]:
        count = rate * 125000
        receives = [(i + 0.5, count) for i in range(60)]
        (tmp_path / f"{name}.csv").write_text(
            header + f"0,1,9,{count},1,0,2\n1,4,2,{3*count},1,{stall},2\n4,60,9,{56*count},1,0,2\n")
        (tmp_path / f"{name}.csv.json").write_text(json.dumps({
            "workload": {"start_t": 10, "end_t": 70}, "window_s": 5,
            "received_bytes": [5 * count] * 12, "receives": receives,
        }))
    for name, start, rates in [
        ("bulk1", 10, [999999] * 2 + [125000] * 50 + [999999] * 8),
        ("bulk2", 12, [0] * 3 + [125000] * 47 + [999999] * 10),
    ]:
        (tmp_path / f"{name}.json").write_text(json.dumps({
            "workload": {"start_t": start, "end_t": start + 60},
            "start": {"test_start": {"protocol": "TCP", "reverse": 1, "num_streams": 1}},
            "intervals": [{"sum": {"start": i, "end": i + 1, "bytes": count, "sender": False}}
                          for i, count in enumerate(rates)],
            "end": {"sum_received": {"bits_per_second": sum(rates) * 8 / 60}},
        }))
    return tmp_path


def test_score_posthoc_fixture(s3b_logs, monkeypatch):
    out = s3b_logs / "score.json"
    monkeypatch.setattr(sys, "argv", ["s3b_posthoc.py", str(s3b_logs), "--out", str(out)])
    s3b_posthoc.main()
    results = json.loads(out.read_text())
    assert results["label"] == "post-hoc"
    row, = results["runs"]
    assert (row["overlap_start_t"], row["overlap_end_t"], row["overlap_duration_s"]) == (12, 62, 50)
    assert row["game_down_owd_p95_ms"] == 29
    assert row["game_down_owd_p99_ms"] == pytest.approx(29.8)
    assert row["tv_jain"] == 0.9
    assert row["tv_min_goodput_mbps"] == 1
    assert row["tv_min_window_goodput_mbps"] == 1
    assert row["abr_mean_bitrate_mbps"] == 2
    assert row["abr_stall_count"] == 1 and row["abr_stall_s"] == 2
    assert row["bulk_goodput_mbps"] == pytest.approx(1.94)
    assert row["bulk_min_progress_mbps"] == 0
    assert row["bulk_starvation"] is True
    assert row["bulk"]["bulk1"]["starved"] is False


def test_score_rejects_incomplete_fixture(s3b_logs):
    (s3b_logs / "bulk2.json").write_text('{"error":"connection dropped"}')
    with pytest.raises(ValueError, match="bulk2.json failed"):
        s3b_posthoc.score(s3b_logs)


def test_score_rejects_short_actual_overlap(s3b_logs):
    path = s3b_logs / "bulk2.json"
    data = json.loads(path.read_text())
    data["workload"] = {"start_t": 17.01, "end_t": 77.01}
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="44.990 s overlap; requires at least 45"):
        s3b_posthoc.score(s3b_logs)
    data["workload"] = {"start_t": 17, "end_t": 77}
    path.write_text(json.dumps(data))
    assert s3b_posthoc.score(s3b_logs)["overlap_duration_s"] == 45
