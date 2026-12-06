#!/usr/bin/env python3
"""Fence a stale controller and maintain verified SAFE while its epoch is idle."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from halo import enforcer, owner

STATE_DIR = owner.STATE_DIR


def prepare():
    if not enforcer._fast_ok():
        return
    try:
        os.setpriority(os.PRIO_PROCESS, 0, int(os.environ.get("HALO_WATCHDOG_NICE", "-15")))
    except (OSError, ValueError):
        pass


def main():
    timeout, dl, ul = map(float, sys.argv[1:4])
    prepare()
    epoch, trip, due, last_beat = None, None, 0, None
    while True:
        time.sleep(0.1)
        rec = owner.read()
        if rec is None:
            continue
        if rec["epoch"] != epoch:
            epoch, trip, due, last_beat = rec["epoch"], None, 0, None
        now = time.monotonic()
        if now < due:
            continue
        age = owner.heartbeat_age(rec)
        wall = time.time()
        if age is not None:
            last_beat = wall - age
        if age is None and last_beat is not None:
            age = wall - last_beat
        try:
            fd = owner.acquire(create=False)
        except OSError:
            fd = None
        if fd is not None:
            try:
                if owner.read() != rec:
                    continue
                if trip and trip["t_safe"] is not None:
                    check = enforcer.check_safe(dl, ul)
                    if check["verified"]:
                        due = time.monotonic() + 2
                        continue
                    trip["t_safe"] = None
                    trip.update(verified=False, errors=check["errors"])
                    owner.write_json("watchdog_trip.json", trip)
            finally:
                os.close(fd)
        else:
            if trip and trip["t_safe"] is not None:
                continue
            if ((age is not None and age < timeout) or
                    (age is None and wall - rec["started"] < 60)):
                continue
        if trip is None:
            trip = dict(t_detect=time.time(), t_safe=None, verified=False, fenced=False,
                        attempts=0, errors=[], hb_age=age)
            owner.write_json("watchdog_trip.json", trip)
        result = enforcer.enforce_safe(dl, ul, expected=rec, timeout=timeout)
        if owner.read() != rec:
            continue
        trip.update(verified=result["verified"], fenced=result["fenced"], errors=result["errors"],
                    attempts=trip["attempts"] + 1)
        if trip["verified"] and trip["fenced"]:
            trip["t_safe"] = time.time()
            delay = 2
        else:
            delay = (0, 0.2, 0.5, 1)[min(trip["attempts"] - 1, 3)]
        owner.write_json("watchdog_trip.json", trip)
        due = time.monotonic() + delay


if __name__ == "__main__":
    main()
