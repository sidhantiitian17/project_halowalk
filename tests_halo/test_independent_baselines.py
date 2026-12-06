"""Run the baseline harness against fake guest commands and score synthetic evidence."""

import json
import signal
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from analysis import score_arms
from scenarios import baselines, run


@pytest.fixture
def harness(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "ROOT", str(tmp_path))
    events = []

    def rig(dl, ul, *_):
        events.append(("rig", dl, ul))
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(run, "setup_rig", rig)
    monkeypatch.setattr(run, "set_rate", lambda dl, ul: events.append(("rate", dl, ul)))
    monkeypatch.setattr(run, "snapshot", lambda *a: events.append("snapshot"))
    monkeypatch.setattr(run, "kill_all", lambda: events.append("rig down"))
    monkeypatch.setattr(run, "call", Mock())
    monkeypatch.setattr(run, "bulk", Mock())
    monkeypatch.setattr(run.time, "sleep", lambda _: None)

    def launch(scenario, arm):
        monkeypatch.setattr(sys, "argv", ["run.py", scenario, arm, "1"])
        run.main()
        return tmp_path / "results" / "raw" / scenario / arm / "r01"

    return launch, events


@pytest.mark.parametrize(
    "scenario,plan,low,shaped_kbps",
    [("S2", (50, 10), (10, 2), (9500, 1900)), ("S2X", (72, 18), (17, 4.25), (16150, 4037))],
)
def test_c1l_uses_minimum_of_the_actual_schedule(monkeypatch, harness, scenario, plan, low, shaped_kbps):
    launch, events = harness
    monkeypatch.setenv("HALO_S2X_DOWN", "72")
    monkeypatch.setenv("HALO_S2X_LOW", "17")
    monkeypatch.setenv("HALO_S2X_UPRATIO", "0.25")
    command = Mock(side_effect=lambda *a, **kw: events.append("install"))
    monkeypatch.setattr(baselines, "subprocess", SimpleNamespace(run=command))

    out = launch(scenario, "C1L")

    argv = command.call_args.args[0]
    assert argv[:8] == ["ip", "netns", "exec", "gw", sys.executable, "-m", "halo.enforcer", "static"]
    assert tuple(int(float(rate) * 1000) for rate in argv[8:]) == shaped_kbps
    assert command.call_args.kwargs["check"]
    assert events == [("rig", *plan), "install", ("rate", *low), ("rate", *plan), "snapshot", "rig down"]
    meta = json.loads((out / "meta.json").read_text())
    assert (meta["min_dl"], meta["min_ul"]) == low
    assert (meta["plan_dl"], meta["plan_ul"]) == plan
    assert meta["steps"] == [[18, *low], [42, *plan]]
    assert meta["static_cake"] == dict(zip(("rate_dl_kbps", "rate_ul_kbps"), shaped_kbps))


@pytest.mark.parametrize("failure", [None, "startup", "workload"])
def test_c2u_launch_readiness_meta_and_cleanup(monkeypatch, tmp_path, harness, failure):
    launch, events = harness
    proc = Mock(pid=12345)
    proc.poll.return_value = 0 if failure == "startup" else None
    proc.terminate.side_effect = lambda: events.append("terminate")
    proc.wait.side_effect = lambda *, timeout: events.append(("wait", timeout))
    out = tmp_path / "results" / "raw" / "S1" / "C2U" / "r01"

    def guest_command(argv, **kwargs):
        assert argv[:4] == ["ip", "netns", "exec", "gw"]
        if argv[4] == "sh":
            events.append("preflight")
            assert "command -v" in argv[6]
            assert {"bash", "tc"}.issubset(argv[8:])
            return subprocess.CompletedProcess(argv, 0, stdout="ping\n")
        events.append("install")
        assert argv[4:] == [sys.executable, "-m", "halo.enforcer", "static", "19.0", "3.8"]   # starts at the 0.95 x plan ceiling, as C1
        assert kwargs["check"]

    def spawn(argv, **kwargs):
        events.append("launch")
        assert argv == ["ip", "netns", "exec", "gw", "bash",
                        str(baselines.VENDOR / "cake-autorate.sh"), str(out / baselines.CONFIG_NAME)]
        assert kwargs["start_new_session"]
        assert kwargs["env"]["CAKE_AUTORATE_SCRIPT_PREFIX"] == str(baselines.VENDOR)
        assert kwargs["env"]["CAKE_AUTORATE_CONFIG_PREFIX"] == str(out)
        if failure != "startup":
            (out / baselines.LOG_NAME).write_text("SUMMARY; parsed reply\n")
        return proc

    def no_group(pid, sig):
        assert pid == proc.pid and sig == signal.SIGKILL
        events.append("check process group")
        raise ProcessLookupError

    monkeypatch.setattr(baselines, "subprocess",
                        SimpleNamespace(run=guest_command, Popen=spawn, STDOUT=subprocess.STDOUT,
                                        TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(baselines.os, "killpg", no_group)
    if failure == "startup":
        with pytest.raises(RuntimeError, match="exited during startup"):
            launch("S1", "C2U")
        run.call.assert_not_called()
    elif failure == "workload":
        run.call.side_effect = KeyboardInterrupt
        with pytest.raises(KeyboardInterrupt):
            launch("S1", "C2U")
    else:
        launch("S1", "C2U")
        run.call.assert_called_once()

    expected = [("rig", 20, 4), "preflight", "install", "launch"]
    if failure is None:
        expected.append("snapshot")
    assert events == expected + ["terminate", ("wait", 6), "check process group", ("wait", 2), "rig down"]
    meta = json.loads((out / "meta.json").read_text())
    assert any(event["name"] == "end" for event in meta["events"]) == (failure is None)
    info = meta["cake_autorate"]
    assert (info["version"], info["commit"], info["pinger_binary"]) == ("v3.2.2", "495038f", "ping")
    config = (out / info["config_file"]).read_text()
    assert info["config"] == config
    assert set(config.splitlines()) >= {
        "dl_if=lan0", "ul_if=wan0",
        # fair-baseline config (0.95 x plan ceiling as C1; floor = ceiling / 10, below every tested capacity)
        "min_dl_shaper_rate_kbps=1900", "base_dl_shaper_rate_kbps=19000", "max_dl_shaper_rate_kbps=19000",
        "min_ul_shaper_rate_kbps=380", "base_ul_shaper_rate_kbps=3800", "max_ul_shaper_rate_kbps=3800",
        "connection_active_thr_kbps=380", "pinger_binary=ping", "no_pingers=5",
        "reflectors=(10.9.0.2 10.9.0.3 10.9.0.4 10.9.0.5 10.9.0.6)",
        "output_summary_stats=1", f"log_file_path_override={out}",
    }


def test_missing_guest_tool_stops_before_cake_install(monkeypatch):
    run_cmd = Mock(return_value=subprocess.CompletedProcess([], 1, stderr="missing required tool in gw: tc\n"))
    monkeypatch.setattr(baselines, "subprocess", SimpleNamespace(run=run_cmd))
    with pytest.raises(RuntimeError, match="C2U preflight failed: missing required tool in gw: tc"):
        baselines.start_upstream(50, 10, ".", {})
    run_cmd.assert_called_once()


def test_stop_kills_process_group_if_term_times_out(monkeypatch):
    proc = Mock(pid=12345)
    proc.wait.side_effect = [subprocess.TimeoutExpired("cake-autorate", 6), -signal.SIGKILL]
    kill_group = Mock()
    monkeypatch.setattr(baselines.os, "killpg", kill_group)
    with pytest.raises(subprocess.TimeoutExpired):
        baselines.stop_upstream(proc)
    proc.terminate.assert_called_once()
    kill_group.assert_called_once_with(proc.pid, signal.SIGKILL)
    assert proc.wait.call_args.kwargs == {"timeout": 2}


def test_scorer_uses_the_same_windows_and_upstream_rates(tmp_path):
    events = [dict(name=name, t=t, **kw) for name, t, kw in (
        ("start", 100, {}), ("rate_down", 118, {"down": 10}), ("rate_up", 142, {"down": 50}), ("end", 180, {}),
    )]
    for arm in ("C1", "C1L", "C2U"):
        out = tmp_path / "results" / "raw" / "S2" / arm / "r01"
        out.mkdir(parents=True)
        (out / "meta.json").write_text(json.dumps({
            "down": 50, "events": events, "cake_autorate": {"log_file": baselines.LOG_NAME}
        }))
        (out / "call.csv").write_text("t,seq,owd_ms\n" + "".join(f"{100 + i / 40},{i},10\n" for i in range(3120)))
        if arm == "C2U":
            (out / baselines.LOG_NAME).write_text("".join(
                f"SUMMARY; date; {t}; 0; 0; 0; 0; 0; 0; dl_high; ul_low; {dl}; 2000\n"
                for t, dl in ((99, 50000), (119, 10000), (147, 50000), (180, 50000))
            ))
    scored = score_arms.score_arms(tmp_path)["S2"]
    assert all(scored[arm][0]["call"]["added_p99_ms"] == 0 for arm in scored)
    assert scored["C1L"][0]["capacity_step"]["t_adapt_s"] is None
    step = scored["C2U"][0]["capacity_step"]
    assert step["t_adapt_s"] == pytest.approx(1.0, abs=0.11)
    assert step["recovery_s"] == 5
    assert step["rate_source"].startswith("cake-autorate SUMMARY")
