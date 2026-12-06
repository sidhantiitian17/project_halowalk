"""Regression tests for HALO-Walk safe-state and ownership review findings."""
import argparse
import builtins
import io
from collections import deque
import json
import os
import signal
import stat
import struct
import sys
import time
import pytest

from halo import api, controller, enforcer, owner, watchdog


def _publish_epoch(state_dir, started=None):
    fd = owner.acquire()
    assert fd is not None
    owner.publish(fd, started if started is not None else time.time())
    return fd, owner.read()


def _run_watchdog_once(monkeypatch, timeout=2.0):
    class _Stop(BaseException):
        pass
    calls = [0]
    def fake_sleep(_):
        calls[0] += 1
        if calls[0] > 1:
            raise _Stop()
    monkeypatch.setattr(sys, "argv", ["watchdog.py", str(timeout), "8.0", "1.6"])
    monkeypatch.setattr(watchdog.time, "sleep", fake_sleep)
    with pytest.raises(_Stop):
        watchdog.main()


def test_f1_watchdog_trips_after_startup_deadline_without_heartbeat(monkeypatch, state_dir, fake_sh):
    fd, _ = _publish_epoch(state_dir, started=time.time() - 65)
    tripped = []
    monkeypatch.setattr(enforcer, "enforce_safe", lambda *a, **k: tripped.append(k) or {"verified": True, "fenced": True, "errors": []})
    try:
        _run_watchdog_once(monkeypatch)
    finally:
        os.close(fd)
    assert len(tripped) == 1


def test_f1_watchdog_waits_before_startup_deadline_without_heartbeat(monkeypatch, state_dir, fake_sh):
    fd, _ = _publish_epoch(state_dir, started=time.time() - 5)
    tripped = []
    monkeypatch.setattr(enforcer, "enforce_safe", lambda *a, **k: tripped.append(k) or {"verified": True, "fenced": True, "errors": []})
    try:
        _run_watchdog_once(monkeypatch)
    finally:
        os.close(fd)
    assert tripped == []


def _mock_fence_env(monkeypatch, state_dir, rec, *, ticks=None, cmdline=b"python3\0-m\0halo.controller\0", lock_pid=None):
    killed, closed = [], []
    real_open = builtins.open
    real_close = os.close
    st = os.stat(os.path.join(state_dir, "owner.lock"))
    lock_id = "%02x:%02x:%d" % (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
    lpid = rec["pid"] if lock_pid is None else lock_pid
    monkeypatch.setattr(os, "pidfd_open", lambda p: 99)
    monkeypatch.setattr(os, "close", lambda fd: closed.append(fd) if fd == 99 else real_close(fd))
    monkeypatch.setattr(signal, "pidfd_send_signal", lambda pfd, sig: killed.append((pfd, sig)))
    monkeypatch.setattr(owner, "start_ticks", lambda p: rec["start_ticks"] if ticks is None else ticks)
    def fake_open(path, mode="r", *a, **k):
        if path == "/proc/%d/cmdline" % rec["pid"]:
            return io.BytesIO(cmdline)
        if path == "/proc/locks":
            line = "1: FLOCK ADVISORY WRITE %d %s 0 EOF\n" % (lpid, lock_id) if lpid else ""
            return io.StringIO(line)
        return real_open(path, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", fake_open)
    return killed, closed


def test_f2_fence_rejects_pid_reuse_start_ticks(monkeypatch, state_dir):
    fd, rec = _publish_epoch(state_dir)
    try:
        killed, closed = _mock_fence_env(monkeypatch, state_dir, rec, ticks=rec["start_ticks"] + 1)
        with pytest.raises(RuntimeError, match="start time"):
            owner.fence(rec)
        assert killed == [] and closed == [99]
    finally:
        os.close(fd)


def test_f2_fence_rejects_missing_lock_holder(monkeypatch, state_dir):
    fd, rec = _publish_epoch(state_dir)
    try:
        killed, closed = _mock_fence_env(monkeypatch, state_dir, rec, lock_pid=0)
        with pytest.raises(RuntimeError, match="ownership"):
            owner.fence(rec)
        assert killed == [] and closed == [99]
    finally:
        os.close(fd)


def test_f2_fence_kills_pinned_pidfd_when_verified(monkeypatch, state_dir):
    fd, rec = _publish_epoch(state_dir)
    try:
        killed, closed = _mock_fence_env(monkeypatch, state_dir, rec)
        owner.fence(rec)
        assert killed == [(99, signal.SIGKILL)] and closed == [99]
    finally:
        os.close(fd)


def test_f3_enforce_safe_aborts_on_epoch_change(state_dir, fake_sh):
    fd, rec_b = _publish_epoch(state_dir)
    os.close(fd)
    rec_a = dict(rec_b, epoch="old-epoch")
    res = enforcer.enforce_safe(8.0, 1.6, expected=rec_a)
    assert res["verified"] is False and res["fenced"] is False
    assert fake_sh.calls == []


def test_f3_enforce_safe_rechecks_epoch_after_lock(monkeypatch, state_dir, fake_sh):
    fd, rec_a = _publish_epoch(state_dir)
    os.close(fd)
    rec_b = dict(rec_a, epoch="new-epoch")
    reads = iter([rec_a, rec_b, rec_b])
    monkeypatch.setattr(owner, "read", lambda: next(reads, rec_b))
    res = enforcer.enforce_safe(8.0, 1.6, expected=rec_a)
    assert res["verified"] is False
    assert fake_sh.calls == []


def test_f3_static_cli_requires_owner_lock(monkeypatch, state_dir, fake_sh):
    fd, _ = _publish_epoch(state_dir)
    monkeypatch.setattr(sys, "argv", ["enforcer.py", "static", "10", "2"])
    try:
        with pytest.raises(SystemExit) as ex:
            enforcer.main()
        assert ex.value.code == 1
        assert fake_sh.calls == []
    finally:
        os.close(fd)


def test_f4_rollback_never_touches_nft_or_gate(state_dir, fake_sh):
    enf = enforcer.Enforcer()
    enf.install(100.0, 20.0, marks=True)
    enf.open_gate()
    enf.commit({"p": 1})
    lkg_path = os.path.join(state_dir, "lkg.json")
    lkg = json.load(open(lkg_path))
    lkg["nft"] = "table inet halo { map gate { elements = { 0x2 : jump marks } } }"
    json.dump(lkg, open(lkg_path, "w"))
    fake_sh.gate = []
    enf.set_rate(enforcer.LAN, 50.0)
    before = len(fake_sh.calls)
    ok, _, _ = enf.rollback()
    assert ok is True
    assert fake_sh.gate == []
    assert not any(c.startswith("nft") for c, _ in fake_sh.calls[before:])


def test_f5_check_safe_fails_when_table_absent(state_dir, fake_sh):
    enf = enforcer.Enforcer()
    enf.install(8.0, 1.6, marks=False)
    fake_sh.gate = None
    res = enforcer.check_safe(8.0, 1.6)
    assert res["gate_closed"] is False and res["verified"] is False


def test_f5_safe_state_restores_closed_ruleset_when_table_absent(state_dir, fake_sh):
    enf = enforcer.Enforcer()
    enf.install(8.0, 1.6, marks=False)
    fake_sh.gate = None
    res = enforcer.safe_state(8.0, 1.6)
    assert res["gate_closed"] is True and res["verified"] is True
    assert fake_sh.gate == []
    assert any(inp and inp.startswith("destroy table inet halo\n") for _, inp in fake_sh.calls)


def test_f5_check_safe_rejects_broken_forward_chain(state_dir, fake_sh):
    enf = enforcer.Enforcer()
    enf.install(8.0, 1.6, marks=True)
    bad_table = json.dumps({"nftables": [
        {"table": {"family": "inet", "name": "halo"}},
        {"chain": {"family": "inet", "table": "halo", "name": "halo_forward", "hook": "forward", "type": "filter", "prio": -150, "policy": "accept"}},
        {"map": {"family": "inet", "table": "halo", "name": "gate", "type": "mark", "map": "verdict", "elem": []}},
    ]})
    fake_sh.responses[r"^nft -j list table inet halo$"] = bad_table
    res = enforcer.check_safe(8.0, 1.6)
    assert res["gate_closed"] is False and res["verified"] is False


def test_f6_repair_shapers_replaces_on_option_drift(state_dir, fake_sh):
    fake_sh.gate = []
    fake_sh.qdisc[enforcer.LAN] = {"mbit": 8.0, "opts": "diffserv4 dual-dsthost"}
    fake_sh.qdisc[enforcer.WAN] = {"mbit": 1.6, "opts": "diffserv4 dual-srchost fwmark 0x0f"}
    res = enforcer.safe_state(8.0, 1.6)
    assert res["shapers_ok"] is True
    assert fake_sh.matching(r"tc qdisc replace dev lan0 .*ingress.*fwmark 0x0f")
    assert fake_sh.matching(r"tc qdisc replace dev wan0 .*ack-filter.*fwmark 0x0f")


def test_f6_repair_shapers_attempts_both_devices_on_one_failure(state_dir, fake_sh):
    fake_sh.gate = []
    fake_sh.qdisc[enforcer.LAN] = {"mbit": 8.0, "opts": "diffserv4 dual-dsthost"}
    fake_sh.qdisc[enforcer.WAN] = {"mbit": 1.6, "opts": "diffserv4 dual-srchost"}
    fake_sh.fail = r"replace dev lan0"
    res = enforcer.safe_state(8.0, 1.6)
    assert res["shapers_ok"] is False
    assert "ack-filter" in fake_sh.qdisc[enforcer.WAN]["opts"]


def test_f7_safe_state_closes_gate_before_shaper_repair(state_dir, fake_sh):
    enf = enforcer.Enforcer()
    enf.install(100.0, 20.0, marks=True)
    enf.open_gate()
    before = len(fake_sh.calls)
    enforcer.safe_state(8.0, 1.6)
    cmds = [c for c, _ in fake_sh.calls[before:]]
    idx_nft = next(i for i, c in enumerate(cmds) if c == "nft flush map inet halo gate")
    idx_tc = next(i for i, c in enumerate(cmds) if c.startswith("tc "))
    assert idx_nft < idx_tc


def test_f7_nl_talk_enforces_absolute_deadline(monkeypatch):
    now = [0.0]
    class _Sock:
        def settimeout(self, t): pass
        def bind(self, a): pass
        def send(self, m): pass
        def close(self): pass
        def recv(self, n):
            now[0] += 0.7
            return struct.pack("IHHII", 16, 36, 0, 1, 0)
    monkeypatch.setattr(enforcer.socket, "socket", lambda *a: _Sock())
    monkeypatch.setattr(enforcer.time, "monotonic", lambda: now[0])
    with pytest.raises(TimeoutError, match="deadline"):
        enforcer._nl_talk(b"x", True)


def test_f7_safe_sh_uses_direct_argv_with_timeout_2(monkeypatch, fake_sh):
    seen = []
    def spy(cmd, check=True, inp=None, timeout=5):
        seen.append((type(cmd), timeout))
        return fake_sh(cmd, check=check, inp=inp, timeout=timeout)
    monkeypatch.setattr(enforcer, "sh", spy)
    enforcer._safe_sh(["tc", "-j", "qdisc", "show"])
    assert seen == [(list, 2)]


def test_f8_install_failure_leaves_gate_closed(state_dir, fake_sh):
    fake_sh.gate = enforcer.OPEN_GATE
    fake_sh.fail = r"tc qdisc replace dev wan0"
    enf = enforcer.Enforcer()
    with pytest.raises(RuntimeError, match="gate closure confirmed"):
        enf.install(100.0, 20.0, marks=True)
    assert fake_sh.gate == []


def test_f8_open_gate_verification_failure_closes_gate(state_dir, fake_sh):
    enf = enforcer.Enforcer()
    enf.install(100.0, 20.0, marks=True)
    fake_sh.fail = r"nft -j list map inet halo gate"
    with pytest.raises(RuntimeError, match="gate closure confirmed"):
        enf.open_gate()
    assert fake_sh.gate == []


def test_f9_rollback_exception_enters_safe_and_restores_priority(tmp_path, monkeypatch, state_dir, fake_sh):
    a = argparse.Namespace(plan_dl=100.0, plan_ul=20.0, rmin_dl=2.0, rmin_ul=0.5, safe_dl=8.0, safe_ul=1.6,
                           autorate=1, classifier="none", model=None, collect=False, promote_p=0.9,
                           voice_envelope=6.0, reflectors=[], probe_hz=20.0, tick=0.1, health_s=5.0,
                           out=str(tmp_path / "out"))
    c = controller.Ctl(a)
    c._install()
    c.enf.open_gate()
    c.ach_hist = deque(maxlen=600)
    prio_calls = []
    monkeypatch.setattr(controller, "boost_priority", lambda p: prio_calls.append(("boost", p)) or 0)
    monkeypatch.setattr(controller, "restore_priority", lambda p: prio_calls.append(("restore", p)))
    monkeypatch.setattr(c, "window", lambda *a: {})
    monkeypatch.setattr(c.enf, "rollback", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    c.txn = {"stage": "ACTIVE", "t": 0.0, "bad": True, "pre": {}, "saved": (True, 0.9)}
    c.finish_txn(2.0)
    assert c.fsm == "SAFE" and c.enf.latched is True
    assert ("restore", 0) in prio_calls
    assert fake_sh.gate == []


def test_f10_health_ignores_stale_epoch_safe_json(state_dir, fake_sh):
    fd, _ = _publish_epoch(state_dir)
    try:
        owner.write_json("safe.json", {"t": time.time(), "epoch": "stale", "rate_dl": 8.0, "rate_ul": 1.6,
                                       "gate_closed": True, "shapers_ok": True, "verified": True, "errors": []})
        assert api.health()["safe_state"] is None
    finally:
        os.close(fd)


def test_f10_install_invalidates_prior_safe_json(state_dir, fake_sh):
    owner.write_json("safe.json", {"t": time.time(), "epoch": "e1", "rate_dl": 8.0, "rate_ul": 1.6,
                                   "gate_closed": True, "shapers_ok": True, "verified": True, "errors": []})
    enforcer.Enforcer().install(100.0, 20.0, marks=True)
    assert not os.path.exists(os.path.join(state_dir, "safe.json"))


def test_f10_health_rechecks_live_gate_over_stale_verified(state_dir, fake_sh):
    fd, rec = _publish_epoch(state_dir)
    try:
        enf = enforcer.Enforcer()
        enf.install(8.0, 1.6, marks=True)
        enforcer.safe_state(8.0, 1.6)
        enf.open_gate()
        res = api.health()
        assert res["safe_state"] is not None and res["safe_state"]["verified"] is False
    finally:
        os.close(fd)


def test_sec_lock_mode(state_dir):
    lock_path = os.path.join(state_dir, "owner.lock")
    fd = owner.acquire()
    assert fd is not None
    os.close(fd)
    assert stat.S_IMODE(os.stat(lock_path).st_mode) == 0o600
    os.chmod(lock_path, 0o644)
    fd = owner.acquire()
    assert fd is not None
    os.close(fd)
    assert stat.S_IMODE(os.stat(lock_path).st_mode) == 0o600


def test_sec_health_hides_errors(state_dir, fake_sh):
    fd, rec = _publish_epoch(state_dir)
    try:
        enforcer.Enforcer().install(8.0, 1.6, marks=True)
        enforcer.safe_state(8.0, 1.6)
        res = api.health()
        assert res["safe_state"] is not None
        assert "errors" not in res["safe_state"]
    finally:
        os.close(fd)


# ---- repair 1 (supervisor): overall deadline, hung nft, health never reports a result it did not just read ---------
def test_hung_nft_gets_no_object_by_object_retries(monkeypatch, state_dir, fake_sh):
    fake_sh.gate = []

    def hung(cmd, check=True, inp=None, timeout=5):
        if (cmd if isinstance(cmd, str) else " ".join(cmd)).startswith("nft"):
            fake_sh.calls.append((" ".join(cmd), inp))
            raise enforcer.CommandTimeout("command timed out: nft")
        return fake_sh(cmd, check=check, inp=inp, timeout=timeout)

    monkeypatch.setattr(enforcer, "sh", hung)
    res = enforcer.safe_state(8.0, 1.6)
    assert res["verified"] is False and res["gate_closed"] is False
    assert len(fake_sh.matching(r"^nft")) == 2               # close the gate, read it back: nothing else


def test_one_attempt_has_an_overall_deadline(monkeypatch, state_dir, fake_sh):
    fake_sh.gate = []
    now, limits = [100.0], []
    monkeypatch.setattr(enforcer.time, "monotonic", lambda: now[0])

    def slow(cmd, check=True, inp=None, timeout=5):
        limits.append(timeout)
        now[0] += min(timeout, 1.9)                           # every command is slow but within its own limit
        return fake_sh(cmd, check=check, inp=inp, timeout=timeout)

    monkeypatch.setattr(enforcer, "sh", slow)
    res = enforcer.safe_state(8.0, 1.6)
    assert now[0] - 100.0 <= enforcer.SAFE_ATTEMPT_S + 1e-9
    assert all(0 < t <= enforcer.SAFE_CMD_S for t in limits)
    assert res["verified"] is False
    assert any("deadline" in e for e in res["errors"])
    now[0] = 500.0                                            # the next attempt gets a fresh budget
    limits.clear()
    enforcer.check_safe(8.0, 1.6)
    assert limits and limits[0] == enforcer.SAFE_CMD_S


def test_health_never_repeats_an_earlier_success(monkeypatch, state_dir, fake_sh):
    fd, _ = _publish_epoch(state_dir)
    now = [1000.0]
    monkeypatch.setattr(api.time, "monotonic", lambda: now[0])
    try:
        enf = enforcer.Enforcer()
        enf.install(8.0, 1.6, marks=True)
        enforcer.safe_state(8.0, 1.6)
        first = api.health()["safe_state"]
        assert first["verified"] is True and first["checked"] is True
        fake_sh.gate = enforcer.OPEN_GATE                     # kernel changes right after a successful check
        now[0] += 0.2
        n = len(fake_sh.calls)
        second = api.health()["safe_state"]
        assert second["checked"] is False and second["verified"] is None and second["gate_closed"] is None
        assert len(fake_sh.calls) == n                        # rate limited: no command spawned
        now[0] += 1.0
        third = api.health()["safe_state"]
        assert third["checked"] is True and third["verified"] is False
    finally:
        os.close(fd)
