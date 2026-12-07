"""halo/watchdog.py control loop on scripted owner/enforcer fakes and a fake clock (no kernel, no root)."""
import os
import runpy
import sys
from types import SimpleNamespace

import pytest

from halo import watchdog


class Stop(Exception):
    pass


class World:
    """Scripted stand-ins for halo.owner / halo.enforcer plus a fake clock; one loop iteration per sleep."""

    def __init__(self, monkeypatch, recs, ages, locked=None, timeout=2.0):
        self.recs, self.ages, self.locked = recs, ages, locked or []
        self.i, self.now, self.wall = -1, 100.0, 1_000_000.0
        self.enforce_calls, self.check_calls, self.writes, self.closed = [], [], [], []
        self.check_result = {"verified": True, "errors": []}
        self.enforce_result = {"verified": True, "fenced": True, "errors": []}
        self.reread = None            # record owner.read() returns on its second call within an iteration
        self.acquire_error = False
        self.reads = 0
        self.deadline = None
        monkeypatch.setattr(watchdog, "time", SimpleNamespace(
            sleep=self._sleep, monotonic=lambda: self.now, time=lambda: self.wall))
        monkeypatch.setattr(watchdog, "owner", SimpleNamespace(
            read=self._read, heartbeat_age=lambda rec: self.ages[self.i], acquire=self._acquire,
            write_json=lambda name, obj: self.writes.append((name, dict(obj)))))
        monkeypatch.setattr(watchdog, "enforcer", SimpleNamespace(
            _fast_ok=lambda: False, check_safe=self._check, enforce_safe=self._enforce))
        monkeypatch.setattr(os, "close", lambda fd: self.closed.append(fd))
        monkeypatch.setattr(sys, "argv", ["watchdog.py", str(timeout), "8", "1.6"])

    def _sleep(self, dt):
        assert dt == pytest.approx(0.1)
        self.i += 1
        self.reads = 0
        if self.i >= len(self.recs):
            raise Stop
        self.now += 1.0
        self.wall += 1.0

    def _read(self):
        self.reads += 1
        rec = self.recs[self.i]
        if self.reads > 1 and self.reread is not None and self.reread[0] == self.i:
            return self.reread[1]
        return rec

    def _acquire(self, create=True):
        assert create is False                       # the watchdog must never create the lock
        if self.acquire_error:
            raise OSError("lock busy")
        return None if self.locked[self.i] else 40 + self.i

    def _check(self, dl, ul):
        self.check_calls.append((dl, ul))
        return self.check_result

    def _enforce(self, dl, ul, *, expected, timeout):
        self.enforce_calls.append((dl, ul, expected, timeout))
        return self.enforce_result

    def run(self):
        with pytest.raises(Stop):
            watchdog.main()


REC = {"epoch": 1, "started": 1_000_000.0 - 500}


def test_prepare_skips_priority_when_fast_path_unavailable(monkeypatch):
    called = []
    monkeypatch.setattr(os, "setpriority", lambda *a: called.append(a))
    monkeypatch.setattr(watchdog.enforcer, "_fast_ok", lambda: False)
    watchdog.prepare()
    assert called == []


def test_prepare_raises_priority_from_env_and_swallows_errors(monkeypatch):
    called = []
    monkeypatch.setattr(watchdog.enforcer, "_fast_ok", lambda: True)
    monkeypatch.setattr(os, "setpriority", lambda *a: called.append(a))
    monkeypatch.delenv("HALO_WATCHDOG_NICE", raising=False)
    watchdog.prepare()
    monkeypatch.setenv("HALO_WATCHDOG_NICE", "-3")
    watchdog.prepare()
    assert called == [(os.PRIO_PROCESS, 0, -15), (os.PRIO_PROCESS, 0, -3)]

    def deny(*a):
        raise PermissionError("not root")
    monkeypatch.setattr(os, "setpriority", deny)
    watchdog.prepare()                                   # unprivileged: runs at normal priority
    monkeypatch.setenv("HALO_WATCHDOG_NICE", "garbage")
    watchdog.prepare()                                   # bad value is ignored, not fatal


def test_no_owner_record_means_no_action(monkeypatch):
    w = World(monkeypatch, [None, None], [None, None], [True, True])
    w.run()
    assert w.enforce_calls == [] and w.writes == []


def test_heartbeat_age_survives_missing_heartbeat_file_and_trips_after_timeout(monkeypatch):
    # fresh beat observed once (age 0.5), then the file disappears: age is extrapolated from the last beat
    w = World(monkeypatch, [REC] * 4, [0.5, None, None, None], [True] * 4, timeout=2.0)
    w.run()
    assert len(w.enforce_calls) == 1
    assert w.enforce_calls[0][2] == REC and w.enforce_calls[0][3] == 2.0
    assert w.enforce_calls[0][:2] == (8.0, 1.6)
    name, trip = w.writes[0]
    assert name == "watchdog_trip.json" and trip["hb_age"] is not None and trip["hb_age"] >= 2.0


def test_fresh_heartbeat_with_held_lock_never_trips(monkeypatch):
    w = World(monkeypatch, [REC] * 3, [0.1, 0.2, 0.3], [True] * 3, timeout=2.0)
    w.run()
    assert w.enforce_calls == [] and w.writes == []


def test_unreadable_lock_is_treated_as_held_and_stale_age_trips(monkeypatch):
    w = World(monkeypatch, [REC], [30.0], [False], timeout=2.0)
    w.acquire_error = True
    w.run()
    assert len(w.enforce_calls) == 1 and w.closed == []


def test_free_lock_trips_immediately_and_records_verified_fenced_trip(monkeypatch):
    w = World(monkeypatch, [REC, REC], [0.1, 0.1], [False, False])
    w.run()
    assert len(w.enforce_calls) == 1                     # second iteration is inside the 2 s re-check delay
    final = w.writes[-1][1]
    assert final["verified"] and final["fenced"] and final["attempts"] == 1 and final["t_safe"] is not None
    assert w.closed == [40]                              # the probe lock is always released


def test_record_change_while_probing_aborts_the_iteration(monkeypatch):
    other = {"epoch": 1, "started": 5}
    w = World(monkeypatch, [REC], [30.0], [False])
    w.reread = (0, other)
    w.run()
    assert w.enforce_calls == [] and w.writes == [] and w.closed == [40]


def test_ownership_change_during_enforcement_discards_result(monkeypatch):
    other = {"epoch": 1, "started": 5}
    w = World(monkeypatch, [REC], [30.0], [True])        # lock held and stale -> enforce path, no probe fd
    w.reread = (0, other)                                # owner.read() after enforce_safe differs
    w.run()
    assert len(w.enforce_calls) == 1
    assert [x[1]["attempts"] for x in w.writes] == [0]   # only the initial trip record; result not applied


def test_failed_enforcement_retries_with_backoff_and_does_not_mark_safe(monkeypatch):
    w = World(monkeypatch, [REC] * 6, [30.0] * 6, [True] * 6)
    w.enforce_result = {"verified": False, "fenced": True, "errors": ["tc: boom"]}
    w.run()
    # delays after failures are 0, 0.2 (-> next 1 s tick), ...: every iteration re-attempts here
    assert len(w.enforce_calls) >= 3
    last = w.writes[-1][1]
    assert last["t_safe"] is None and last["verified"] is False and last["errors"] == ["tc: boom"]
    assert last["attempts"] == len(w.enforce_calls)


def test_safe_state_is_reverified_while_lock_is_free_and_stays_quiet_when_ok(monkeypatch):
    w = World(monkeypatch, [REC] * 4, [30.0, 30.0, 30.0, 30.0], [True, False, False, False])
    w.run()
    assert len(w.enforce_calls) == 1
    assert w.check_calls == [(8.0, 1.6)]                 # later iterations are inside the 2 s verification interval


def test_safe_state_drift_is_detected_and_reenforced(monkeypatch):
    w = World(monkeypatch, [REC] * 3, [30.0] * 3, [True, False, False])
    w.check_result = {"verified": False, "errors": ["cake rate changed"]}
    w.run()
    drift = [t for _, t in w.writes if t["errors"] == ["cake rate changed"]]
    assert drift and drift[0]["verified"] is False and drift[0]["t_safe"] is None
    assert len(w.enforce_calls) == 2                     # re-enforced after the drift was recorded


def test_safe_trip_with_lock_held_does_not_enforce_again(monkeypatch):
    w = World(monkeypatch, [REC] * 4, [30.0] * 4, [True] * 4)
    w.run()
    assert len(w.enforce_calls) == 1                     # later iterations wait out the 2 s delay or hit the held-lock guard
    assert w.check_calls == []


def test_new_epoch_resets_trip_state(monkeypatch):
    rec2 = {"epoch": 2, "started": 1_000_000.0 - 400}
    w = World(monkeypatch, [REC, REC, rec2, rec2], [30.0] * 4, [True] * 4)
    w.run()
    assert [c[2]["epoch"] for c in w.enforce_calls][0] == 1
    assert 2 in [c[2]["epoch"] for c in w.enforce_calls]  # new epoch is judged afresh, not suppressed by the old trip


def test_startup_grace_for_epoch_without_heartbeat(monkeypatch):
    young = {"epoch": 3, "started": 1_000_000.0 - 5}
    w = World(monkeypatch, [young], [None], [True])
    w.run()
    assert w.enforce_calls == []


def test_module_entry_point_runs_main(monkeypatch):
    class Boom(Exception):
        pass

    def stop(_):
        raise Boom
    monkeypatch.setattr(sys, "argv", ["watchdog.py", "2", "8", "1.6"])
    monkeypatch.setattr(os, "setpriority", lambda *a: None)
    import time as real_time
    monkeypatch.setattr(real_time, "sleep", stop)
    with pytest.raises(Boom):
        runpy.run_module("halo.watchdog", run_name="__main__")
