"""halo/controller.py: observation plumbing, safe-state upkeep, calm-mode sentinel replay, rate steps, run loop and CLI.

Everything runs against FakeKernel / scripted fakes: no root, no tc/nft/ip/conntrack process, no network socket.
"""
import argparse
import json
import math
import os
import socket
import struct
import sys
import threading
import time
import types
from collections import deque

import pytest

from halo import controller as C
from halo import sentinel as S
from halo.enforcer import LAN, WAN


def mk(tmp_path, fake_sh, state_dir, **kw):
    a = argparse.Namespace(plan_dl=100.0, plan_ul=20.0, rmin_dl=2.0, rmin_ul=0.5, safe_dl=8.0, safe_ul=1.6,
                           autorate=1, classifier="none", model=None, collect=False, promote_p=0.9,
                           voice_envelope=6.0, reflectors=[], probe_hz=20.0, tick=0.1, health_s=5.0,
                           out=str(tmp_path / "out"))
    vars(a).update(kw)
    c = C.Ctl(a)
    c._install()
    c.ach_hist = deque(maxlen=600)
    return c


def events(c, kind=None):
    c.ev.flush()
    out = [json.loads(l) for l in open(c.ev.name)]
    return [e for e in out if kind is None or e["kind"] == kind]


@pytest.fixture
def ctl(tmp_path, fake_sh, state_dir):
    c = mk(tmp_path, fake_sh, state_dir)
    yield c
    c.stop = True
    c.close()


# ------------------------------------------------------------------ ctnetlink dump over a fake socket
def nla(t, data, nested=False):
    n = 4 + len(data)
    return struct.pack("HH", n, t | (0x8000 if nested else 0)) + data + b"\0" * (-n % 4)


def ct_msg(src, dst, sp, dp, proto, orig, reply):
    ip = nla(1, nla(1, socket.inet_aton(src)) + nla(2, socket.inet_aton(dst)), True)
    pr = nla(2, nla(1, bytes([proto])) + nla(2, struct.pack("!H", sp)) + nla(3, struct.pack("!H", dp)), True)
    ctr = lambda t, pk, by: nla(t, nla(1, struct.pack("!Q", pk)) + nla(2, struct.pack("!Q", by)), True)
    body = struct.pack("BBH", 2, 0, 0) + nla(1, ip + pr, True) + ctr(9, *orig) + ctr(10, *reply)
    return struct.pack("IHHII", 16 + len(body), 0x100, 2, 1, 0) + body


DONE = struct.pack("IHHII", 20, 3, 2, 1, 0) + b"\0\0\0\0"


class FakeNetlink:
    def __init__(self, chunks):
        self.chunks, self.sent, self.closed, self.opts, self.timeout = list(chunks), [], False, [], None

    def settimeout(self, t):
        self.timeout = t

    def setsockopt(self, *a):
        self.opts.append(a)

    def send(self, b):
        self.sent.append(b)

    def recv(self, n):
        return self.chunks.pop(0)

    def close(self):
        self.closed = True


def test_ct_dump_netlink_collects_entries_across_chunks_until_done(monkeypatch):
    first = ct_msg("10.0.0.2", "198.51.100.1", 50000, 443, 6, (10, 1000), (20, 30000))
    second = ct_msg("10.0.0.3", "198.51.100.2", 4000, 5000, 17, (1, 100), (2, 200)) + DONE
    sock = FakeNetlink([first, second])
    monkeypatch.setattr(C.socket, "socket", lambda *a: sock)
    out = C.ct_dump_netlink()
    assert out == {("tcp", "10.0.0.2", 50000, "198.51.100.1", 443): (1000, 30000, 10, 20),
                   ("udp", "10.0.0.3", 4000, "198.51.100.2", 5000): (100, 200, 1, 2)}
    assert sock.sent == [C.ct_request()] and sock.closed and sock.chunks == []


def test_ct_dump_netlink_stops_on_error_message_and_on_empty_read(monkeypatch):
    err = struct.pack("IHHII", 20, 2, 0, 1, 0) + struct.pack("i", -1)
    s1 = FakeNetlink([err])
    monkeypatch.setattr(C.socket, "socket", lambda *a: s1)
    assert C.ct_dump_netlink() == {} and s1.closed
    s2 = FakeNetlink([b""])
    monkeypatch.setattr(C.socket, "socket", lambda *a: s2)
    assert C.ct_dump_netlink() == {} and s2.closed


def test_ct_dump_netlink_closes_socket_when_recv_fails(monkeypatch):
    class Dead(FakeNetlink):
        def recv(self, n):
            raise socket.timeout("no reply")
    s = Dead([])
    monkeypatch.setattr(C.socket, "socket", lambda *a: s)
    with pytest.raises(socket.timeout):
        C.ct_dump_netlink()
    assert s.closed


# ------------------------------------------------------------------ thread/priority helpers
def test_priority_helpers_degrade_quietly_without_privilege(monkeypatch):
    calls = []
    monkeypatch.setattr(C.os, "getpriority", lambda *a: 3)

    def setp(which, who, n):
        calls.append(n)
        raise PermissionError
    monkeypatch.setattr(C.os, "setpriority", setp)
    assert C.boost_priority(-10) is None            # not permitted: reported as None, never raised
    C.restore_priority(5)
    C.rate_loop_thread()
    assert calls == [-10, 5, C.RATE_LOOP_NICE]
    monkeypatch.setattr(C.os, "setpriority", lambda *a: calls.append(a[2]))
    assert C.boost_priority(-4) == 3
    C.restore_priority(None)                         # nothing to restore


def test_background_thread_ignores_scheduler_errors(monkeypatch):
    def deny(*a):
        raise PermissionError
    monkeypatch.setattr(C.os, "sched_setscheduler", deny)
    C.background_thread()
    C.name_thread("halo-test")                       # best effort, must never raise


# ------------------------------------------------------------------ flow bookkeeping
def test_record_sample_orders_caps_and_wakes_on_new_flow(ctl):
    key = ("udp", "10.0.0.2", 5000, "198.51.100.1", 3478)
    C.Ctl.record_sample(ctl, 10.0, None)                     # undecodable frame: ignored
    assert ctl.flows == {} and not ctl.wake.is_set()
    ctl.record_sample(10.0, (key, 100, 64))
    assert ctl.wake.is_set()
    ctl.wake.clear()
    ctl.record_sample(9.5, (key, 90, 64))                    # out of order sample from the other socket
    assert [p[0] for p in ctl.flows[key]["pkts"]] == [9.5, 10.0] and not ctl.wake.is_set()
    for i in range(3 * C.N1):
        ctl.record_sample(11.0 + i, (key, 60, 64))
    assert len(ctl.flows[key]["pkts"]) == 2 * C.N1           # bounded
    assert ctl.flows[key]["cls"] == "other" and ctl.flows[key]["abstain"] is True


def test_record_window_caps_bins_tracks_transfer_windows_and_rates(ctl):
    ctl.a.classifier = "heur"
    f = {"proto": "tcp", "bins": [], "seen": 0.0}
    for i in range(10):
        ctl.record_window(f, (1.0, 125_000 * (i + 1), 250_000, 10, 20), now=float(i))
    assert len(f["bins"]) == 8
    assert f["rate"] == (pytest.approx(10.0), pytest.approx(2.0)) and f["win_n"] == 10 and f["seen"] == 9.0
    assert len(f["transfer_windows"]) == C.TRANSFER_WINDOWS
    idle = {"proto": "udp", "bins": [], "seen": 5.0}
    ctl.record_window(idle, (2.0, 0, 0, 0, 0), now=99.0)
    assert idle["seen"] == 5.0 and "transfer_windows" not in idle     # no traffic: not refreshed


def test_poll_conntrack_uses_c_dump_then_marks_it_broken_on_error(ctl, monkeypatch):
    key = ("tcp", "10.0.0.2", 50000, "198.51.100.1", 443)
    ctl.flows[key] = {"key": key, "ct": None, "bins": [], "tot": (0, 0), "seen": 0.0}
    dumps = iter([{key: (1000, 30000, 10, 20)}, OSError("no ctnetlink")])

    def ct_dump(keys):
        assert keys == [key]
        r = next(dumps)
        if isinstance(r, Exception):
            raise r
        return r
    ctl.sent = types.SimpleNamespace(ct_dump=ct_dump)
    fake = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout=""))
    monkeypatch.setattr(C, "subprocess", fake)
    monkeypatch.setattr(C, "_REAL_SUBPROCESS", fake)
    monkeypatch.setattr(C._enf_mod, "_fast_ok", lambda: True)
    monkeypatch.setattr(C, "ct_dump_netlink", lambda: {})
    ctl.poll_conntrack(0)
    assert ctl.flows[key]["tot"] == (1000, 30000) and not getattr(ctl, "_ct_c_broken", False)
    ctl.poll_conntrack(0)
    assert ctl._ct_c_broken is True
    assert "Python parser" in events(ctl, "sentinel")[-1]["msg"]
    ctl.poll_conntrack(0)                                    # broken: not retried
    assert ctl.sent is not None and ctl.host_rate == {}


def test_poll_conntrack_accumulates_per_host_rate_from_window_deltas(ctl, monkeypatch):
    k1 = ("tcp", "10.0.0.2", 1, "198.51.100.1", 443)
    k2 = ("tcp", "10.0.0.2", 2, "198.51.100.1", 443)
    for k in (k1, k2):
        ctl.flows[k] = {"key": k, "proto": "tcp", "ct": (0.0, (0, 0, 0, 0)), "bins": [], "tot": (0, 0), "seen": 0.0}
    monkeypatch.setattr(C, "subprocess", types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout="")))
    monkeypatch.setattr(C, "_REAL_SUBPROCESS", object())     # force the exec (text) path
    line = lambda sp, b: ("ipv4     2 tcp      6 431999 ESTABLISHED src=10.0.0.2 dst=198.51.100.1 sport=%d dport=443 "
                          "packets=10 bytes=1000 src=198.51.100.1 dst=10.0.0.2 sport=443 dport=%d packets=20 bytes=%d "
                          "[ASSURED] mark=2 use=1" % (sp, sp, b))
    monkeypatch.setattr(C, "subprocess", types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(
        stdout=line(1, 125_000) + "\n" + line(2, 250_000) + "\nnot a conntrack line\n")))
    monkeypatch.setattr(C, "_REAL_SUBPROCESS", C.subprocess)
    monkeypatch.setattr(C._enf_mod, "_fast_ok", lambda: False)
    monkeypatch.setattr(C.time, "time", lambda: 1.0)
    ctl.poll_conntrack(1.0)
    assert ctl.host_rate["10.0.0.2"] == pytest.approx(1.0 + 2.0)       # 1 Mbit/s + 2 Mbit/s downstream


# ------------------------------------------------------------------ slow-loop cadence
def flow(key, **kw):
    f = {"key": key, "proto": key[0], "bins": [], "t0": 0.0, "seen": 0.0, "ovr": None, "tin": 2}
    f.update(kw)
    return f


UDP = ("udp", "10.0.0.2", 40000, "198.51.100.1", 41000)


def test_has_rt_candidate_rules(ctl):
    assert ctl._has_rt_candidate(100.0) is False
    ctl.flows[UDP] = flow(UDP, t0=95.0, seen=99.0)
    assert ctl._has_rt_candidate(100.0) is True                        # young unknown UDP flow
    ctl.flows[UDP] = flow(UDP, t0=0.0, seen=99.0)
    assert ctl._has_rt_candidate(100.0) is False                       # old and settled
    ctl.flows[UDP]["rt"] = {"qual": True}
    assert ctl._has_rt_candidate(100.0) is True                        # evidence accumulating toward promotion
    ctl.flows[UDP]["rt_on"] = True
    assert ctl._has_rt_candidate(100.0) is False
    ctl.flows[UDP]["rt"] = {"hi": 2}
    assert ctl._has_rt_candidate(100.0) is True                        # promoted flow with demotion evidence
    ctl.flows[UDP]["ovr"] = "bulk"
    assert ctl._has_rt_candidate(100.0) is False                       # user override wins
    ctl.flows[UDP]["ovr"] = None
    ctl.flows[UDP]["seen"] = 0.0
    assert ctl._has_rt_candidate(100.0) is False                       # idle > 5 s
    call = ("udp", "10.0.0.2", 40000, "198.51.100.1", sorted(C.CALL_PORTS)[0])
    ctl.flows = {call: flow(call, t0=99.0, seen=99.0)}
    assert ctl._has_rt_candidate(100.0) is False                       # well-known call port is handled by port rules
    tcp = ("tcp", "10.0.0.2", 1, "198.51.100.1", 443)
    ctl.flows = {tcp: flow(tcp, t0=99.0, seen=99.0)}
    assert ctl._has_rt_candidate(100.0) is False


def test_slow_period_follows_flow_age_classifier_and_override_expiry(ctl):
    assert ctl.slow_period(100.0, 99.0, woken=True) == 1.0
    assert ctl.slow_period(100.0, 99.0, woken=False) == C.GUARD_POLL_S       # settled table: event driven
    ctl.flows[UDP] = flow(UDP, t0=99.0, seen=99.0)
    assert ctl.slow_period(100.0, 99.0, woken=False) == 1.0                  # flow younger than 3 s
    ctl.flows[UDP] = flow(UDP, t0=0.0, seen=0.0)
    ctl.a.classifier = "ml"
    ctl.flows[UDP]["seen"] = 98.0
    assert ctl.slow_period(100.0, 99.0, woken=False) == 1.0                  # ML bins still being collected
    ctl.flows[UDP]["bins"] = [0] * C.NEED_BINS
    ctl.a.classifier = "heur"
    ctl.flows[UDP]["seen"] = 99.0
    ctl.flows[UDP]["t0"] = 95.0
    assert ctl.slow_period(100.0, 99.0, woken=False) == 1.0                  # heur UDP candidate
    ctl.flows[UDP]["t0"] = 0.0
    ctl.flows[UDP]["seen"] = 0.0
    ctl._ovr_cache = ("sig", {"x": {"until": 101.0}, "old": {"until": 50.0}, "junk": 7})
    assert ctl.slow_period(100.0, 99.0, woken=False) == pytest.approx(1.05)  # revert right after the override expires
    ctl.raw = object()
    assert ctl.slow_period(100.0, 99.0, woken=False) == 1.0                  # collection runs at 1 Hz


def test_poll_due_collector_and_guard(ctl):
    ctl.a.classifier = "heur"
    ctl.flows[UDP] = flow(UDP, t0=0.0, seen=99.0)
    assert ctl.poll_due(100.0, 99.5) is False
    assert ctl.poll_due(100.0, 94.0) is True                                 # guard poll
    ctl.raw = object()
    assert ctl.poll_due(100.0, 99.5) is True                                 # collector wants bins
    ctl.flows[UDP]["bins"] = [0] * C.NEED_BINS
    assert ctl.poll_due(100.0, 99.5) is False


def test_slow_loop_polls_classifies_and_survives_errors(ctl, monkeypatch):
    log = []
    ctl.debug_no_ctpoll = False
    monkeypatch.setattr(ctl, "poll_due", lambda t0, last: True)
    monkeypatch.setattr(ctl, "poll_conntrack", lambda now: log.append("poll"))
    runs = {"n": 0}

    def classify(now):
        runs["n"] += 1
        if runs["n"] == 1:
            raise ValueError("classifier bug")
        log.append("classify")
    monkeypatch.setattr(ctl, "classify", classify)

    def wait(timeout):
        if runs["n"] >= 2:
            ctl.stop = True
        return False
    monkeypatch.setattr(ctl.wake, "wait", wait)
    ctl.slow_loop()
    assert log == ["poll", "poll", "classify"]
    err = events(ctl, "slow_loop_error")
    assert len(err) == 1 and "classifier bug" in err[0]["err"]
    assert ctl.n_slow == 1 and ctl.n_slow_poll == 2


def test_slow_loop_skips_conntrack_when_debug_flag_set(ctl, monkeypatch):
    ctl.debug_no_ctpoll = True
    monkeypatch.setattr(ctl, "poll_conntrack", lambda now: pytest.fail("polled"))
    monkeypatch.setattr(ctl, "classify", lambda now: setattr(ctl, "stop", True))
    monkeypatch.setattr(ctl.wake, "wait", lambda t: False)
    ctl.slow_loop()
    assert ctl.n_slow == 1


# ------------------------------------------------------------------ safe state upkeep
def test_enter_safe_latches_and_records_verification(ctl, monkeypatch):
    got = []
    monkeypatch.setattr(C, "safe_state", lambda dl, ul: got.append((dl, ul)) or {"verified": True})
    ctl._promoted, ctl.voice_dl, ctl.vid_on = {"k": 1}, 3.0, True
    ctl.enter_safe("unit")
    assert got == [(8.0, 1.6)]
    assert (ctl.fsm, ctl.autorate, ctl.txn, ctl.vid_on) == ("SAFE", False, None, False)
    assert ctl.enf.latched is True and ctl._promoted == {} and ctl.voice_dl == 0.0
    ev = events(ctl, "safe_state")[-1]
    assert ev["why"] == "unit" and ev["verified"] is True


def test_maintain_safe_repairs_only_when_due_and_unverified(ctl, monkeypatch):
    calls = {"safe": 0, "check": 0}
    results = {"check": True, "safe": False}
    monkeypatch.setattr(C, "safe_state", lambda dl, ul: calls.__setitem__("safe", calls["safe"] + 1) or {"verified": results["safe"]})
    monkeypatch.setattr(C._enf_mod, "check_safe", lambda dl, ul: calls.__setitem__("check", calls["check"] + 1) or {"verified": results["check"]})
    ctl._safe_verified, ctl._safe_check_at = True, time.monotonic() + 100
    ctl.maintain_safe()
    assert calls == {"safe": 0, "check": 0}                      # not due yet
    ctl._safe_check_at = 0
    ctl.maintain_safe()
    assert calls == {"safe": 0, "check": 1} and ctl._safe_check_at > time.monotonic()
    results["check"] = False                                      # drift: the repair runs and its result is recorded
    ctl._safe_check_at = 0
    ctl.maintain_safe()
    assert calls["safe"] == 1 and ctl._safe_verified is False
    last = events(ctl, "safe_state")[-1]
    assert last["why"] == "repair" and last["verified"] is False
    ctl._safe_check_at = 0
    results["safe"] = True
    ctl.maintain_safe()                                           # unverified -> repair without consulting check_safe
    assert calls["check"] == 2 and calls["safe"] == 2 and ctl._safe_verified is True


def test_failed_drain_marks_three_times_forces_safe(ctl, monkeypatch):
    seen = []
    monkeypatch.setattr(ctl, "_set_drain", lambda now, d, b=None: False)
    monkeypatch.setattr(ctl, "enter_safe", lambda why: seen.append(why))
    assert ctl._try_drain(1.0, True) is False and ctl._try_drain(2.0, True) is False and seen == []
    assert ctl._try_drain(3.0, True) is False
    assert seen == ["drain_marks_failed"]
    monkeypatch.setattr(ctl, "_set_drain", lambda now, d, b=None: True)
    assert ctl._try_drain(4.0, False) is True and ctl._drain_failures == 0


def test_maybe_leave_drain_by_autorate_state(ctl, monkeypatch):
    tried = []
    monkeypatch.setattr(ctl, "_try_drain", lambda now, d, voice_budget=None: tried.append((d, voice_budget)))
    ctl.vid_on, ctl.fsm = False, "STEADY"
    ctl._maybe_leave_drain(1.0)
    assert tried == []                                            # nothing to leave
    ctl.vid_on = True
    ctl.fsm = "SAFE"
    ctl._maybe_leave_drain(1.0)
    assert tried == []
    ctl.fsm = "STEADY"
    ctl.autorate = False
    ctl._maybe_leave_drain(1.0)
    assert tried == [(False, None)]                               # autorate off: video back to voice unconditionally
    ctl.autorate = True
    ctl.est["dl"].state = "DRAIN"
    ctl._maybe_leave_drain(2.0)
    assert len(tried) == 1                                        # still draining
    ctl.est["dl"].state = "STEADY"
    ctl.voice_dl = 1e9
    ctl._maybe_leave_drain(3.0)
    assert len(tried) == 1                                        # voice would not fit the budget
    ctl.voice_dl = 0.0
    ctl._maybe_leave_drain(4.0)
    assert tried[-1][0] is False and tried[-1][1] == pytest.approx(ctl.est["dl"].rate * ctl.lim.voice_share)


# ------------------------------------------------------------------ in-process C sentinel: replay of its observations
class FakeSent:
    def __init__(self, events=(), alert=0, state=None, tel=""):
        self._events, self._alert, self._tel = list(events), alert, tel
        self._state = state or types.SimpleNamespace(ach=(11.0, 2.0), peak=(12.0, 3.0), rx=7, tx=9, t_counters=123.0)
        self.stopped, self.fast, self.armed_with, self.bumps = False, [], None, 0
        self.efd = None

    def ack_alert(self):
        if isinstance(self._alert, list):                 # scripted: one value per call, the last one repeats
            return self._alert.pop(0) if len(self._alert) > 1 else self._alert[0]
        return self._alert

    def drain(self):
        ev, self._events = self._events, []
        return ev

    def state(self):
        return self._state

    def telemetry(self):
        return self._tel

    def stop(self):
        self.stopped = True

    def set_fast(self, *a):
        self.fast.append(a)

    def arm(self, p):
        self.armed_with = p

    def bump(self):
        self.bumps += 1


def test_sent_collect_replays_every_event_kind_into_estimators_and_governor(ctl):
    probe_calls, timeouts = [], []
    ctl._probe_reply = lambda ri, t, a, b, rtt: probe_calls.append((ri, t, a, b, rtt))
    ctl.probe_metrics = types.SimpleNamespace(timeout=lambda t: timeouts.append(t))
    ctl.est["dl"].last_delta, ctl.est["ul"].last_delta = 9.0, 1.0
    late = []
    ctl.est["dl"].on_late = lambda t, ms: late.append(("dl", t, ms))
    ctl.est["ul"].on_late = lambda t, ms: late.append(("ul", t, ms))
    evs = [(S.EV_PROBE, 5.0, 3.0, 4.0, 1), (S.EV_LOST, 6.0, 2000.0, 0, 0), (S.EV_ACH, 7.0, 10.0, 2.0, 0),
           (S.EV_LATE, 8.0, 450.0, 0, 0), (S.EV_BURST, 9.0, 0, 0, 0), (S.EV_FAST, 10.0, 0, 0, 0)]
    ctl.sent = FakeSent(evs, alert=0)
    ach, peak = {"dl": 0.0, "ul": 0.0}, {"dl": 0.0, "ul": 0.0}
    alert, rxtx, tc = ctl.sent_collect(20.0, ach, peak, calm=False)
    assert (alert, rxtx, tc) == (0, None, None)
    assert probe_calls == [(1, 5.0, 3.0, 4.0, 7.0)]
    assert timeouts == [pytest.approx(6.0 - 2.0)]
    assert math.isnan(ctl.probes[-1][1]) and ctl.probes[-1][3] == 1
    assert ctl.est["dl"].ach_hist[-1] == (7.0, 10.0) and ctl.est["ul"].ach_hist[-1] == (7.0, 2.0)
    assert ctl.ach_hist[-1] == (7.0, 10.0)
    assert late == [("dl", 8.0, 450.0)]                              # the direction with the larger queue gets the blame
    assert ctl.gov.n_burst == 1 and ctl.gov.n_fast == 1 and ctl.gov.is_fast(10.5)


def test_sent_collect_calm_mode_returns_counters_writes_telemetry_and_counts_alerts(ctl):
    ctl.sent = FakeSent(alert=S.AL_COLLAPSE, tel="1.0,2.0\n")
    ctl.tel = types.SimpleNamespace(write=lambda t: written.append(t))
    written = []
    ach, peak = {"dl": 0.0, "ul": 0.0}, {"dl": 0.0, "ul": 0.0}
    ctl.gov = C.ProbeGovernor(20.0, 2.0, 0.1, 0.25, t0=-1000.0)
    alert, rxtx, tc = ctl.sent_collect(1000.0, ach, peak)
    assert alert == S.AL_COLLAPSE and rxtx == (7, 9) and tc == 123.0
    assert ach == {"dl": 11.0, "ul": 2.0} and peak == {"dl": 12.0, "ul": 3.0}
    assert written == ["1.0,2.0\n"]
    assert ctl.n_sent_alerts == {"collapse": 1}
    assert ctl.gov.is_fast(1000.5)                                   # collapse alert: back to the full-rate control path
    ev = events(ctl, "sent_alert")[-1]
    assert ev["why"] == "collapse" and ev["ach_dl"] == 11.0


def test_sent_collect_non_escalating_alert_does_not_force_full_rate(ctl):
    ctl.sent = FakeSent(alert=S.AL_LATE)
    ctl.gov = C.ProbeGovernor(20.0, 2.0, 0.1, 0.25, t0=-1000.0)
    ctl.sent_collect(1000.0, {"dl": 0, "ul": 0}, {"dl": 0, "ul": 0})
    assert ctl.n_sent_alerts == {"late": 1} and not ctl.gov.is_fast(1000.0)


def test_sent_failed_stops_c_thread_and_starts_python_prober(ctl, monkeypatch):
    started = []

    class FakeThread:
        def __init__(self, target, daemon):
            self.target, self.daemon = target, daemon

        def start(self):
            started.append((self.target, self.daemon))
    monkeypatch.setattr(C.threading, "Thread", FakeThread)
    sent = FakeSent()
    ctl.sent = sent
    ctl.sent_failed("boom")
    assert sent.stopped and ctl.sent is None
    assert started == [(ctl.prober, True)]
    assert "pure-Python calm path" in events(ctl, "sentinel")[-1]["msg"]
    ctl.sent = types.SimpleNamespace(stop=lambda: (_ for _ in ()).throw(OSError("gone")))
    ctl.sent_failed("again")                                          # a failing stop() must not escape
    assert ctl.sent is None


def test_sent_params_mirror_estimator_and_governor_state(ctl):
    ctl.est["dl"].base = {0: 1.5, 99: 7.0}
    ctl.est["ul"].base = {1: 2.5}
    ctl._rr = 3
    ach, peak = {"dl": 40.0, "ul": 5.0}, {"dl": 45.0, "ul": 6.0}
    p = ctl.sent_params(10.0, ach, peak)
    assert p.tick_s == ctl.gov.quiet_tick and p.probe_s == pytest.approx(1.0 / ctl.gov.quiet_hz)
    assert p.rr == 3 and p.sat_frac == C.SAT_FRAC
    assert p.rate[0] == ctl.est["dl"].rate and p.rate[1] == ctl.est["ul"].rate
    assert p.ach[0] == 40.0 and p.peak[1] == 6.0
    assert p.has_base_dl[0] == 1 and p.base_dl[0] == 1.5 and p.has_base_dl[1] == 0     # reflector index 99 is out of range
    assert p.has_base_ul[1] == 1 and p.base_ul[1] == 2.5
    assert bytes(p.fsm).rstrip(b"\0") == b"STEADY"


# ------------------------------------------------------------------ governor
def hot_ctl(ctl):
    ctl.gov = C.ProbeGovernor(20.0, 2.0, 0.1, 0.25, t0=-1000.0)        # adaptive probing on, calm since long ago
    for d in ("dl", "ul"):
        ctl.est[d].state = "STEADY"
        ctl.est[d].rate = 0.5 * ctl.est[d].p.r_max
        ctl.est[d].t_hold_until = 1e12
        ctl.last_action[d] = -100.0
    ctl.nudged = []
    ctl.nudge_prober = lambda: ctl.nudged.append(1)
    return {"dl": 0.0, "ul": 0.0}, {"dl": 0.0, "ul": 0.0}


def test_govern_stays_calm_when_nothing_is_happening(ctl):
    ach, peak = hot_ctl(ctl)
    ctl.govern(1000.0, ach, peak, 0.25)
    assert not ctl.gov.is_fast(1000.0) and ctl.nudged == []


@pytest.mark.parametrize("why", ["state", "recent_action", "txn", "verifying", "saturated", "probing_up", "collapse"])
def test_govern_forces_full_rate_on_any_reason_to_look_closely(ctl, monkeypatch, why):
    ach, peak = hot_ctl(ctl)
    e = ctl.est["dl"]
    if why == "state":
        e.state = "DEGRADED"
    elif why == "recent_action":
        ctl.last_action["ul"] = 999.0
    elif why == "txn":
        ctl.txn = {"stage": "SHADOW"}
    elif why == "verifying":
        ctl.fsm = "VERIFYING"
    elif why == "saturated":
        ach["dl"] = 0.95 * e.rate
    elif why == "probing_up":
        monkeypatch.setattr(C, "SAT_FRAC", 0)                          # isolate the probe-up rule from saturation
        e.t_hold_until = 0.0
        ach["dl"] = 0.95 * e.p.load_thresh * e.rate
    elif why == "collapse":
        monkeypatch.setattr(C, "SAT_FRAC", 0)
        peak["dl"] = 80.0                                              # arrival rate fell far below its recent peak
    ctl.govern(1000.0, ach, peak, 1e-9)
    assert ctl.gov.is_fast(1000.1)
    assert ctl.nudged == [1]                                           # leaving calm wakes the prober


def test_nudge_prober_is_a_noop_when_c_thread_owns_probing(ctl):
    ctl.sent = FakeSent()
    ctl._burst = False
    ctl.nudge_prober()
    assert ctl._burst is False
    ctl.sent = None
    ctl.nudge_prober()
    assert ctl._burst is True and ctl._pwake[0].recv(8) == b"x"


def test_usr1_wakes_slow_loop_and_main_loop(ctl):
    ctl._on_usr1()
    assert ctl.wake.is_set() and ctl._mwake[0].recv(8) == b"x"
    ctl._mwake[1].close()                                              # a dead pipe must not raise inside a signal handler
    ctl._on_usr1()


# ------------------------------------------------------------------ one rate step (estimator verdict -> shield -> kernel)
def script_tick(ctl, d, new, why):
    ctl.est[d].tick = lambda now, ach: (new, why)


def test_rate_step_applies_a_shielded_change_and_logs_it(ctl, fake_sh):
    e = ctl.est["ul"]
    old = e.rate
    script_tick(ctl, "ul", old * 0.9, "bloat_slow_down")
    ctl._rate_step("ul", 50.0, 3.0)
    assert e.rate == pytest.approx(old * 0.9, rel=1e-3) and ctl.enf.rate[WAN] == e.rate
    assert ctl.last_action["ul"] == 50.0 and ctl.fsm == "STEADY"
    ev = events(ctl, "rate")[-1]
    assert ev["dir"] == "ul" and ev["why"] == "bloat_slow_down" and ev["old"] == round(old, 3)
    assert fake_sh.matching(r"cake bandwidth %dkbit" % round(e.rate * 1000))


@pytest.mark.parametrize("why", ["bloat_unconfirmed", "burst_at_capacity"])
def test_rate_step_ignores_unconfirmed_signals(ctl, why):
    script_tick(ctl, "ul", 1.0, why)
    rate = ctl.est["ul"].rate
    ctl._rate_step("ul", 50.0, 3.0)
    assert ctl.enf.rate[WAN] == rate and events(ctl, "rate") == []


def test_rate_step_without_a_new_rate_or_in_safe_state_does_nothing(ctl):
    script_tick(ctl, "ul", None, "hold")
    ctl._rate_step("ul", 50.0, 3.0)
    assert events(ctl, "rate") == []
    script_tick(ctl, "ul", 1.0, "bloat_slow_down")
    ctl.fsm = "SAFE"
    ctl._rate_step("ul", 50.0, 3.0)
    assert events(ctl, "rate") == [] and ctl.enf.rate[WAN] == pytest.approx(19.0)


def test_rate_step_reports_degraded_estimator_but_keeps_rate(ctl):
    script_tick(ctl, "ul", None, "reflectors_lost_hold_rate")
    ctl._rate_step("ul", 50.0, 3.0)
    assert events(ctl, "estimator_degraded")[-1]["dir"] == "ul" and events(ctl, "rate") == []


def test_rate_step_action_rate_limit_restores_estimator_rate(ctl):
    e = ctl.est["ul"]
    old = e.rate
    ctl.last_action["ul"] = 49.99                         # an action just happened: a non-emergency change is refused
    script_tick(ctl, "ul", old * 1.4, "slow_up")
    ctl._rate_step("ul", 50.0, 3.0)
    assert e.rate == old and ctl.enf.rate[WAN] == pytest.approx(19.0) and events(ctl, "rate") == []


def test_rate_step_kernel_failure_enters_safe_state(ctl, fake_sh, monkeypatch):
    monkeypatch.setattr(C, "safe_state", lambda dl, ul: {"verified": True})
    script_tick(ctl, "ul", ctl.est["ul"].rate * 0.9, "bloat_slow_down")
    ctl.enf.set_rate = lambda dev, v: (_ for _ in ()).throw(RuntimeError("tc exploded " + "x" * 300))
    ctl._rate_step("ul", 50.0, 3.0)
    assert ctl.fsm == "SAFE" and ctl.autorate is False
    err = events(ctl, "tc_error")[-1]["err"]
    assert err.startswith("tc exploded") and len(err) == 200
    assert events(ctl, "safe_state")[-1]["why"] == "tc_failed"


def test_download_bloat_cut_first_drains_voice_marks_then_cuts(ctl, monkeypatch):
    order = []
    e = ctl.est["dl"]
    new = e.rate * 0.7
    script_tick(ctl, "dl", new, "bloat_fast_down")
    monkeypatch.setattr(ctl, "_try_drain", lambda now, draining, voice_budget=None: order.append(("drain", draining)) or True)
    ctl.enf.set_rate = lambda dev, v: order.append(("rate", dev, v)) or None
    ctl._rate_step("dl", 50.0, 90.0)
    assert order[0] == ("drain", True) and order[1][0] == "rate" and order[1][1] == LAN
    assert ctl._pending_cut is None and e.rate == order[1][2]
    ev = events(ctl, "rate")[-1]
    assert ev["why"] == "bloat_fast_down" and ev["dir"] == "dl"


def test_download_cut_is_held_when_drain_cannot_be_committed_then_resumed(ctl, monkeypatch):
    e = ctl.est["dl"]
    old = e.rate
    script_tick(ctl, "dl", old * 0.7, "bloat_fast_down")
    results = iter([False, True])
    monkeypatch.setattr(ctl, "_try_drain", lambda now, draining, voice_budget=None: next(results))
    sets = []
    ctl.enf.set_rate = lambda dev, v: sets.append(v) or None
    ctl._rate_step("dl", 50.0, 90.0)
    assert ctl._pending_cut is not None and sets == [] and e.rate == old       # cut remembered, nothing applied yet
    pending_value = ctl._pending_cut[0].value
    ctl._rate_step("dl", 50.1, 90.0)                                          # next tick resumes the pending cut
    assert sets == [pending_value] and ctl._pending_cut is None and e.rate == pending_value


def test_voice_floor_limits_bloat_cut_when_calls_hold_download_share(ctl, monkeypatch):
    e = ctl.est["dl"]
    ctl.vid_on, ctl.voice_dl = True, 5.0
    script_tick(ctl, "dl", ctl.lim.r_min_dl, "bloat_fast_down")
    floors = []
    monkeypatch.setattr(C.policy, "voice_floor", lambda lo, v, c, lim, vs: floors.append((lo, v)) or 30.0)
    ctl.enf.set_rate = lambda dev, v: None
    ctl._rate_step("dl", 50.0, 90.0)
    assert floors == [(ctl.lim.r_min_dl, 5.0)] and e.rate >= 30.0


# ------------------------------------------------------------------ many-flows ceiling
def test_many_flows_cap_lowers_and_restores_download_ceiling_with_hysteresis(ctl):
    e = ctl.est["dl"]
    base = 0.95 * ctl.a.plan_dl
    e.rate = base
    ctl.n_bulk = C.MANY_FLOWS_N
    ctl.many_flows_cap(10.0)
    lowered = base * C.MANY_FLOWS_MARGIN
    assert ctl.many_on and e.p.r_max == pytest.approx(lowered)
    assert e.rate <= lowered * 1.001 + 1e-6 and ctl.enf.rate[LAN] == pytest.approx(e.rate)
    assert events(ctl, "many_flows")[-1]["on"] is True
    assert events(ctl, "rate")[-1]["why"] == "many_flows"
    ctl.n_bulk = int(C.MANY_FLOWS_N * 0.75) - 1
    ctl.many_flows_cap(11.0)                                  # fewer flows, but within the 4 s hold-down
    assert ctl.many_on is True
    ctl.many_flows_cap(20.0)
    assert ctl.many_on is False and e.p.r_max == pytest.approx(base)
    assert events(ctl, "many_flows")[-1]["on"] is False


def test_many_flows_cap_defers_during_drain_and_survives_kernel_error(ctl, monkeypatch):
    e = ctl.est["dl"]
    ctl.n_bulk = C.MANY_FLOWS_N
    e.state = "DRAIN"
    ctl.many_flows_cap(10.0)
    assert not getattr(ctl, "many_on", False) and events(ctl, "many_flows") == []
    e.state = "STEADY"
    e.rate = 0.95 * ctl.a.plan_dl
    monkeypatch.setattr(C, "safe_state", lambda dl, ul: {"verified": True})
    ctl.enf.set_rate = lambda dev, v: (_ for _ in ()).throw(OSError("rtnl"))
    ctl.many_flows_cap(11.0)
    assert ctl.fsm == "SAFE" and events(ctl, "tc_error")


# ------------------------------------------------------------------ explicit transaction plumbing
def test_start_txn_rejects_out_of_policy_requests(ctl):
    ctl.start_txn({"rate_dl": 1e6}, 1.0)
    rej = events(ctl, "txn_rejected")
    assert rej and ctl.txn is None and ctl.fsm == "STEADY"


def test_start_txn_shadow_runs_in_scratch_namespace_and_reports_result(ctl, monkeypatch):
    seen = {}

    class Proc:
        pid, returncode = 4242, 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def communicate(self, timeout):
            seen["timeout"] = timeout
            return '[{"kind": "cake"}]', ""
    fake = types.SimpleNamespace(PIPE=-1, TimeoutExpired=C.subprocess.TimeoutExpired,
                                 Popen=lambda argv, **kw: seen.update(argv=argv, kw=kw) or Proc())
    monkeypatch.setattr(C, "subprocess", fake)

    class Inline:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(C.threading, "Thread", Inline)
    ctl.start_txn({"rate_dl": 40.0}, 1.0)
    assert ctl.fsm == "VERIFYING" and ctl.txn["stage"] == "SHADOW"
    assert ctl.txn["res"] == (True, "")
    assert seen["argv"][:3] == ["unshare", "-n", "sh"] and "bandwidth 40000kbit" in seen["argv"][-1]
    assert seen["kw"]["start_new_session"] is True and seen["timeout"] > 0


def test_start_txn_shadow_timeout_kills_process_group_and_oserror_is_reported(ctl, monkeypatch):
    killed = []
    TE = C.subprocess.TimeoutExpired

    class Slow:
        pid = 777

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def communicate(self, timeout):
            raise TE("sh", timeout)
    fake = types.SimpleNamespace(PIPE=-1, TimeoutExpired=TE, Popen=lambda *a, **k: Slow())
    monkeypatch.setattr(C, "subprocess", fake)
    monkeypatch.setattr(C.os, "killpg", lambda pid, sig: killed.append((pid, sig)))

    class Inline:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(C.threading, "Thread", Inline)
    ctl.start_txn({"rate_dl": 40.0}, 1.0)
    assert ctl.txn["res"] == (None, "") and killed == [(777, C.signal.SIGKILL)]
    monkeypatch.setattr(C, "subprocess", types.SimpleNamespace(
        PIPE=-1, TimeoutExpired=TE, Popen=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("unshare"))))
    ctl.start_txn({"rate_dl": 41.0}, 2.0)
    assert ctl.txn["res"][0] is False and "unshare" in ctl.txn["res"][1]


def test_start_txn_thread_start_failure_discards_without_touching_the_link(ctl, monkeypatch):
    class NoThreads:
        def __init__(self, *a, **k):
            pass

        def start(self):
            raise RuntimeError("can't start new thread")
    monkeypatch.setattr(C.threading, "Thread", NoThreads)
    before = dict(ctl.enf.rate)
    ctl.start_txn({"rate_dl": 40.0}, 1.0)
    assert ctl.txn is None and ctl.fsm == "STEADY" and ctl.enf.rate == before
    rb = events(ctl, "rollback")[-1]
    assert rb["why"] == "shadow_error" and rb["rolled_back"] is False and rb["verdict"] == "INSUFFICIENT_EVIDENCE"


def test_finish_txn_shadow_stage_waits_then_times_out_or_discards(ctl):
    ctl.txn = {"stage": "SHADOW", "req": {}, "cand": {}, "res": None, "deadline": time.monotonic() + 100}
    ctl.fsm = "VERIFYING"
    ctl.finish_txn(1.0)
    assert ctl.txn is not None                                        # still waiting for the scratch check
    ctl.txn["deadline"] = time.monotonic() - 1
    ctl.finish_txn(2.0)
    assert ctl.txn is None and events(ctl, "rollback")[-1]["why"] == "shadow_timeout"
    ctl.txn = {"stage": "SHADOW", "req": {}, "cand": {}, "res": (False, "RTNETLINK: denied"), "deadline": 0}
    ctl.finish_txn(3.0)
    last = events(ctl, "rollback")[-1]
    assert ctl.txn is None and last["why"] == "shadow_error" and last["err"] == "RTNETLINK: denied"


def test_apply_txn_discards_when_the_verifier_window_cannot_be_read(ctl, monkeypatch):
    ctl.txn = {"stage": "SHADOW", "req": {"rate_dl": 40.0}, "cand": {LAN: 40.0, WAN: 19.0}}
    monkeypatch.setattr(ctl, "window", lambda *a: (_ for _ in ()).throw(ValueError("bad window")))
    ctl.apply_txn(5.0)
    assert ctl.txn is None and events(ctl, "rollback")[-1]["why"] == "verifier_error"
    assert ctl.enf.rate[LAN] == pytest.approx(95.0)                   # the live link was never touched


def test_txn_health_degrades_to_insufficient_evidence(ctl, monkeypatch):
    txn = {"t": 10.0, "pre": {}}
    monkeypatch.setattr(ctl, "window", lambda *a: (_ for _ in ()).throw(RuntimeError("no window")))
    v, info = ctl.txn_health(txn, 20.0)
    assert v == "INSUFFICIENT_EVIDENCE" and info["reason"] == "verifier_error"
    monkeypatch.setattr(ctl, "window", lambda *a: {})
    monkeypatch.setattr(C.verifier, "verdict", lambda pre, post: ("NEUTRAL", {"reason": "too_few_samples"}))
    assert ctl.txn_health(txn, 20.0)[0] == "INSUFFICIENT_EVIDENCE"      # sparse samples never commit an explicit transaction
    monkeypatch.setattr(C.verifier, "verdict", lambda pre, post: ("IMPROVED", {"reason": "ok"}))
    assert ctl.txn_health(txn, 20.0) == ("IMPROVED", {"reason": "ok"})


# ------------------------------------------------------------------ run / main loop / shutdown / CLI
def test_run_publishes_ownership_clears_stale_heartbeat_and_runs_the_loop(ctl, state_dir, monkeypatch):
    hb = os.path.join(state_dir, "heartbeat")
    open(hb, "w").write("stale")
    ran = []
    monkeypatch.setattr(ctl, "_run", lambda: ran.append(os.path.exists(hb)))
    ctl.run()
    assert ran == [False]                                       # heartbeat of the previous epoch removed before the loop starts
    assert ctl._owner_fd is not None
    rec = C.owner.read()
    assert rec is not None and rec["epoch"]


def test_run_refuses_to_start_when_the_owner_lock_stays_busy(ctl, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(C.owner, "acquire", lambda *a, **k: None)
    monkeypatch.setattr(C.time, "monotonic", lambda: clock.__setitem__(0, clock[0] + 1.0) or clock[0])
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="owner.lock"):
        ctl.run()
    assert ctl._owner_fd is None


def test_close_stops_c_thread_flushes_telemetry_and_releases_ownership(ctl, state_dir):
    fd = C.owner.acquire()
    ctl._owner_fd = fd
    sent = FakeSent()
    ctl.sent = sent
    ctl.close()
    assert ctl.stop and sent.stopped and ctl.sent is None
    assert ctl._owner_fd is None and ctl.enf.latched is True
    with pytest.raises(OSError):
        os.fstat(fd)                                              # descriptor released
    ctl.close()                                                   # idempotent


def test_close_tolerates_failing_sentinel_and_telemetry(ctl):
    ctl.sent = types.SimpleNamespace(stop=lambda: (_ for _ in ()).throw(OSError("x")))
    ctl.tel = types.SimpleNamespace(flush=lambda: (_ for _ in ()).throw(ValueError("closed")))
    ctl.close()
    assert ctl.sent is None and ctl.stop


@pytest.fixture
def loop_env(tmp_path, fake_sh, state_dir, monkeypatch):
    """a Ctl whose _run() executes a few real ticks on the loopback counters (read-only /sys files)"""
    monkeypatch.setattr(C, "WAN", "lo")
    monkeypatch.setattr(C.signal, "signal", lambda *a: None)
    c = mk(tmp_path, fake_sh, state_dir)
    c.enf.open_gate = lambda: None
    ticks = {"n": 0}

    def wait(timeout):
        ticks["n"] += 1
        if ticks["n"] >= 7:
            c.stop = True
        return False
    monkeypatch.setattr(c.kick, "wait", wait)
    yield c, ticks
    c.stop = True
    c.close()


def test_run_loop_writes_heartbeat_pid_telemetry_and_events(loop_env, state_dir, monkeypatch):
    c, ticks = loop_env
    monkeypatch.setattr(c, "many_flows_cap", lambda now: None)
    steps = []
    monkeypatch.setattr(c, "_rate_step", lambda d, now, ach: steps.append(d))
    c.gov = C.ProbeGovernor(20.0, 20.0, 0.1, 0.1, t0=0.0)       # adaptive probing disabled: the plain 10 Hz path
    c._run()
    assert ticks["n"] == 7 and c.n_tick == 7
    assert open(os.path.join(state_dir, "ctl.pid")).read() == str(os.getpid())
    hb = open(os.path.join(state_dir, "heartbeat")).read()
    assert hb.endswith("STEADY") and float(hb.split()[0]) > 0
    assert steps == ["dl", "ul"] * 7
    assert events(c, "sentinel")[-1]["msg"].startswith("disabled: no active probe reflectors")
    c.tel.flush()
    rows = open(c.tel.name).read().splitlines()
    assert rows[0].startswith("t,r_dl") and len(rows) == 1 + 7
    assert rows[1].split(",")[-1] == "STEADY"


def test_run_loop_hands_a_pending_transaction_request_to_start_txn_and_finish_txn(loop_env, state_dir, monkeypatch):
    c, ticks = loop_env
    req = os.path.join(state_dir, "txn_request.json")
    json.dump({"rate_dl": 40.0}, open(req, "w"))
    got = []

    def start(r, now):
        got.append(r)
        c.txn = {"stage": "SHADOW"}
    monkeypatch.setattr(c, "start_txn", start)
    monkeypatch.setattr(c, "finish_txn", lambda now: (got.append("finish"), setattr(c, "txn", None)))
    monkeypatch.setattr(c, "many_flows_cap", lambda now: None)
    monkeypatch.setattr(c, "_rate_step", lambda d, now, ach: None)
    c._run()
    assert got[:2] == [{"rate_dl": 40.0}, "finish"] and not os.path.exists(req)     # consumed exactly once


def test_run_loop_in_safe_state_maintains_safe_instead_of_stepping_rates(loop_env, monkeypatch):
    c, _ = loop_env
    c.fsm = "SAFE"
    upkeep = []
    monkeypatch.setattr(c, "maintain_safe", lambda: upkeep.append(1))
    monkeypatch.setattr(c, "_rate_step", lambda *a: pytest.fail("rate step in SAFE"))
    c._run()
    assert len(upkeep) == 7


def test_run_loop_with_autorate_off_only_leaves_drain(loop_env, monkeypatch):
    c, _ = loop_env
    c.autorate = False
    c._pending_cut = ("stale",)
    drains = []
    monkeypatch.setattr(c, "_maybe_leave_drain", lambda now: drains.append(now))
    monkeypatch.setattr(c, "_rate_step", lambda *a: pytest.fail("autorate off"))
    c._run()
    assert len(drains) == 7 and c._pending_cut is None


def test_run_loop_calm_tick_sends_a_low_rate_probe_and_emits_periodic_gov_event(loop_env, monkeypatch):
    c, _ = loop_env
    monkeypatch.setattr(c, "many_flows_cap", lambda now: None)
    monkeypatch.setattr(c, "_rate_step", lambda *a: None)
    c.gov = C.ProbeGovernor(20.0, 2.0, 0.1, 0.25, t0=-1000.0)
    probes = []
    c.socks = [object(), object()]
    monkeypatch.setattr(c, "send_probe", lambda i: probes.append(i))
    c.govern = lambda *a: None
    real_time = time.time
    base = real_time()
    seq = iter(base + 11.0 * i for i in range(1, 200))        # the wall clock jumps 11 s per read: gov event + calm probes
    monkeypatch.setattr(C.time, "time", lambda: next(seq))
    c._run()
    assert probes and set(probes) <= {0, 1}
    g = events(c, "gov")
    assert g and g[0]["ticks"] >= 1 and g[0]["sentinel"] is False


def test_run_loop_uses_c_sentinel_for_calm_mode_and_falls_back_on_error(loop_env, monkeypatch, tmp_path):
    c, ticks = loop_env
    c.a.reflectors = ["192.0.2.1"]
    c.a.sentinel = 1
    c.gov = C.ProbeGovernor(20.0, 2.0, 0.1, 0.25, t0=-1000.0)
    sent = FakeSent(alert=[0, S.AL_ERROR])
    sent.efd = c._mwake[0]
    monkeypatch.setattr(S.Sentinel, "load", classmethod(lambda cls, refl, wan, hb, path=None, log=None: sent))
    monkeypatch.setattr(c, "many_flows_cap", lambda now: None)
    monkeypatch.setattr(c, "_rate_step", lambda *a: None)
    monkeypatch.setattr(c, "govern", lambda *a: None)
    spawned = []
    monkeypatch.setattr(C.threading, "Thread", lambda target, daemon=None, args=(): types.SimpleNamespace(
        start=lambda: spawned.append(target)))
    monkeypatch.setattr(C.select, "select", lambda r, w, x, t: (list(r), [], []))
    c._run()
    assert sent.armed_with is not None and sent.bumps >= 1       # calm: probing handed to the C thread
    assert sent.fast and sent.fast[0][:2] == (pytest.approx(1.0 / c.gov.fast_hz), 0.4)
    assert sent.stopped and c.sent is None                       # AL_ERROR: C thread dropped, Python prober takes over
    assert c.prober in spawned
    msgs = [e["msg"] for e in events(c, "sentinel")]
    assert any("C calm-mode thread loaded" in m for m in msgs)
    assert any("pure-Python calm path from now on" in m for m in msgs)


def test_run_loop_sentinel_disabled_by_flag_logs_reason(loop_env, monkeypatch):
    c, _ = loop_env
    c.a.reflectors = ["192.0.2.1"]
    c.a.sentinel = 0
    threads = []
    monkeypatch.setattr(C.threading, "Thread", lambda target, daemon=None, args=(): types.SimpleNamespace(
        start=lambda: threads.append(target)))
    monkeypatch.setattr(c, "many_flows_cap", lambda now: None)
    monkeypatch.setattr(c, "_rate_step", lambda *a: None)
    c._run()
    assert any("disabled (--sentinel 0" in e["msg"] for e in events(c, "sentinel"))
    assert c.prober in threads and c.sent is None


def test_run_loop_with_classifier_starts_sniffer_and_slow_loop(loop_env, monkeypatch):
    c, _ = loop_env
    c.a.classifier = "heur"
    opened, started = [], []
    monkeypatch.setattr(C, "open_ipv4_samples", lambda: opened.append("nflog") or "NFLOG")
    monkeypatch.setattr(C, "open_mirror", lambda dev: opened.append(dev) or "MON")
    monkeypatch.setattr(C.threading, "Thread", lambda target, args=(), daemon=None: types.SimpleNamespace(
        start=lambda: started.append((target, args))))
    monkeypatch.setattr(c, "many_flows_cap", lambda now: None)
    monkeypatch.setattr(c, "_rate_step", lambda *a: None)
    c._run()
    assert opened == ["nflog", C.MON]
    assert (c.sniffer, ("NFLOG", "MON")) in started and (c.slow_loop, ()) in started


def test_run_loop_closes_nflog_when_mirror_cannot_be_opened(loop_env, monkeypatch):
    c, _ = loop_env
    c.a.classifier = "heur"
    closed = []
    monkeypatch.setattr(C, "open_ipv4_samples", lambda: types.SimpleNamespace(close=lambda: closed.append(1)))
    monkeypatch.setattr(C, "open_mirror", lambda dev: (_ for _ in ()).throw(OSError("no such device")))
    with pytest.raises(OSError):
        c._run()
    assert closed == [1]


# ------------------------------------------------------------------ sniffer
class Readable:
    """context-manager socket stand-in: one datagram per read"""
    def __init__(self, data=None, anc=(), fail=False):
        self.data, self.anc, self.fail = data, anc, fail
        self.entered = self.exited = False

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, *a):
        self.exited = True

    def recv(self, n):
        if self.fail:
            raise OSError("ENOBUFS")
        return self.data

    def recvmsg(self, n, a):
        if self.fail:
            raise OSError("ENOBUFS")
        return self.data, list(self.anc), 0, None


def test_sniffer_decodes_nflog_and_mirrored_frames_and_survives_socket_errors(ctl, monkeypatch):
    recorded = []
    monkeypatch.setattr(ctl, "record_sample", lambda t, s: recorded.append((t, s)))
    monkeypatch.setattr(C, "ipv4_samples", lambda buf, now: [(b"PKT4", 5.0), (b"PKT4B", 6.0)])
    monkeypatch.setattr(C, "flow_sample", lambda pkt, fam: (fam, bytes(pkt)))
    nflog = Readable(b"netlink")
    ts = struct.pack("ll", 12, 500_000_000)
    frame = b"\xaa" * 12 + b"\x86\xdd" + b"IPV6DATA"
    mon = Readable(frame, anc=[(socket.SOL_SOCKET, 35, ts), (socket.SOL_IP, 1, b"x" * 16)])
    rounds = iter([[nflog], [mon], [nflog, mon]])

    def fake_select(r, w, x, t):
        try:
            return (next(rounds), [], [])
        except StopIteration:
            ctl.stop = True
            return ([], [], [])
    monkeypatch.setattr(C.select, "select", fake_select)
    ctl.sniffer(nflog, mon)
    assert nflog.entered and nflog.exited and mon.exited
    assert recorded[:2] == [(5.0, (socket.AF_INET, b"PKT4")), (6.0, (socket.AF_INET, b"PKT4B"))]
    assert recorded[2] == (pytest.approx(12.5), (socket.AF_INET6, b"IPV6DATA"))       # kernel RX timestamp, IPv6 by ethertype
    ctl.stop = False
    broken = Readable(fail=True)
    rounds = iter([[broken]])
    recorded.clear()
    ctl.sniffer(broken, Readable(b""))
    assert recorded == []                                                              # OSError: skipped, loop continues


def test_sniffer_unknown_ethertype_yields_no_family(ctl, monkeypatch):
    got = []
    monkeypatch.setattr(ctl, "record_sample", lambda t, s: got.append(s))
    monkeypatch.setattr(C, "flow_sample", lambda pkt, fam: fam)
    mon = Readable(b"\0" * 12 + b"\x08\x06" + b"ARP")
    rounds = iter([[mon]])

    def fake_select(r, w, x, t):
        try:
            return (next(rounds), [], [])
        except StopIteration:
            ctl.stop = True
            return ([], [], [])
    monkeypatch.setattr(C.select, "select", fake_select)
    ctl.sniffer(Readable(b""), mon)
    assert got == [None]


# ------------------------------------------------------------------ CLI entry point
def run_main(monkeypatch, tmp_path, argv, ctl_cls):
    monkeypatch.setattr(sys, "argv", ["controller.py"] + argv)
    monkeypatch.setattr(C, "Ctl", ctl_cls)
    monkeypatch.setattr(C.os, "nice", lambda n: nice.append(n))
    return C.main()


nice = []


def test_main_parses_arguments_runs_controller_and_always_closes(monkeypatch, tmp_path):
    nice.clear()
    seen = {}

    class FakeCtl:
        def __init__(self, a, enforcer_factory=None):
            seen["a"], seen["factory"] = a, enforcer_factory

        def run(self):
            seen["ran"] = True
            raise KeyboardInterrupt                      # SIGTERM path: a clean stop, not a crash

        def close(self):
            seen["closed"] = True
    run_main(monkeypatch, tmp_path, ["--plan-dl", "50", "--classifier", "heur", "--reflectors", "--out", str(tmp_path)], FakeCtl)
    a = seen["a"]
    assert (a.plan_dl, a.plan_ul, a.classifier, a.reflectors, a.nice) == (50.0, 20.0, "heur", [], 10)
    assert seen["ran"] and seen["closed"] and nice == [10]
    assert a.shadow_timeout_s == C.SHADOW_TIMEOUT_S and a.sentinel == 1


def test_main_closes_even_when_run_crashes_and_skips_nice_zero(monkeypatch, tmp_path):
    nice.clear()
    closed = []

    class Crashy:
        def __init__(self, a, enforcer_factory=None):
            pass

        def run(self):
            raise RuntimeError("fatal")

        def close(self):
            closed.append(1)
    with pytest.raises(RuntimeError):
        run_main(monkeypatch, tmp_path, ["--nice", "0"], Crashy)
    assert closed == [1] and nice == []


@pytest.mark.parametrize("bad", ["0", "-1", "nan", "inf"])
def test_main_rejects_non_positive_or_non_finite_shadow_timeout(monkeypatch, tmp_path, bad, capsys):
    made = []
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, tmp_path, ["--shadow-timeout-s", bad], lambda *a, **k: made.append(1))
    assert e.value.code == 2 and made == []
    assert "shadow-timeout-s" in capsys.readouterr().err


@pytest.mark.parametrize("with_later_policy", [False, True])
def test_run_loop_recovery_supersedes_the_prior_policy(loop_env, state_dir, monkeypatch, with_later_policy, fake_sh):
    from halo import api

    c, _ = loop_env
    monkeypatch.setattr(api, "ADMINS", {"operator"})
    monkeypatch.setattr(api.owner, "holds_lock", lambda record: record is not None)
    monkeypatch.setattr(api, "poke_controller", lambda: None)
    from test_dashboard_live_actions import publish_test_heartbeat

    publish_test_heartbeat(state_dir)
    fake_sh.gate = C._enf_mod.OPEN_GATE
    checkpoint = {"hash": "checkpoint", "params": {"autorate": False, "promote_p": 0.9}}
    c.enf.lkg = checkpoint
    c.enf.rate = {C.LAN: 20, C.WAN: 10}
    observed = []

    def rollback():
        observed.append("rollback")
        return True, 0, checkpoint

    monkeypatch.setattr(c.enf, "rollback", rollback)
    monkeypatch.setattr(c, "start_txn", lambda req, _: observed.append(req))
    c.gov = C.ProbeGovernor(20.0, 20.0, 0.1, 0.1, t0=0.0)
    api.save(os.path.join(state_dir, "lkg.json"), checkpoint)
    api.push_policy(api.Policy(rate_dl=40), "operator")
    assert api.manual_rollback("operator")["accepted"]
    assert os.path.exists(os.path.join(state_dir, "txn_request.json"))
    if with_later_policy:
        api.push_policy(api.Policy(rate_dl=50), "operator")
    c._run()
    assert observed == (["rollback", {"rate_dl": 50.0}] if with_later_policy else ["rollback"])


def test_kernel_safe_ignores_contended_grants_and_heartbeat_errors(loop_env, state_dir, monkeypatch, fake_sh):
    from pathlib import Path
    from halo import owner

    c, _ = loop_env
    hb = Path(state_dir, "heartbeat")
    hb.write_text("last heartbeat")
    c._hb_fd = os.open(hb, os.O_WRONLY)
    owner_fd = owner.acquire()
    owner.publish(owner_fd, time.time() - 1)
    live_write = os.pwrite
    kernel_done = threading.Event()
    errors = []

    def fail_heartbeat(fd, data, offset):
        assert fake_sh.gate == [] and fake_sh.qdisc[LAN]["mbit"] == c.a.safe_dl
        kernel_done.set()
        raise OSError("heartbeat disk failure")

    def apply_safe():
        try:
            c.enter_safe("test contention")
        except Exception as ex:
            errors.append(ex)

    th = threading.Thread(target=apply_safe)
    try:
        fake_sh.gate = C._enf_mod.OPEN_GATE
        with C.grant_lock(state_dir), c._tin_lock, monkeypatch.context() as fault:
            fault.setattr(C.os, "pwrite", fail_heartbeat)
            th.start()
            assert kernel_done.wait(2), "kernel SAFE waited for grants.lock"
            th.join(2)
            assert not th.is_alive() and not errors
            assert c.enf.latched and c.fsm == "SAFE"
            assert hb.read_text() == "last heartbeat"
            assert events(c, "heartbeat_error")
        assert os.pwrite is live_write
        assert c._publish_heartbeat(time.time())
        assert hb.read_text().endswith(" SAFE")
    finally:
        if th.ident:
            th.join(3)
        os.close(owner_fd)


def test_combined_fsm_change_and_fast_promotion_collects_and_bursts(loop_env, state_dir, monkeypatch):
    c, _ = loop_env
    c.a.reflectors = ["192.0.2.1"]
    c.a.sentinel = 1
    c.gov = C.ProbeGovernor(20.0, 2.0, .1, .25, t0=0)
    c.autorate = False
    sent = FakeSent()
    sent.efd = c._mwake[0]
    monkeypatch.setattr(S.Sentinel, "load", classmethod(lambda cls, *args, **kw: sent))
    stages = []

    def wait(readable, *args):
        stages.append(("was armed", c._calm_fsm))
        sent._tel = "final_calm_sample\n"
        c.fsm = "VERIFYING"
        c.gov.force(time.time())
        c.stop = True
        return ([c._mwake[0]], [], [])

    monkeypatch.setattr(C.select, "select", wait)
    monkeypatch.setattr(c, "govern", lambda *args: None)
    original_collect = c.sent_collect

    def collect(*args, **kw):
        stages.append(("collect", kw.get("calm", True), sent.fast[-1]))
        return original_collect(*args, **kw)

    monkeypatch.setattr(c, "sent_collect", collect)
    c._run()
    assert ("was armed", "STEADY") in stages
    assert sent.fast[-1] == (.05, .4, True)
    assert stages[-1] == ("collect", True, (.05, .4, True))
    c.tel.flush()
    assert "final_calm_sample" in open(c.tel.name).read()
    assert open(os.path.join(state_dir, "heartbeat")).read().endswith(" VERIFYING")
