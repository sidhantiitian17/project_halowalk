"""Auto-intent state machine on a fake clock, plus one pass through the real API app (FakeKernel)."""
import json, os
from pathlib import Path
from types import SimpleNamespace

import pytest

from halo import autointent, intent_log
from halo.autointent import AutoConfig, AutoIntent

MAC = "02:00:00:00:00:02"
DEV = {"10.0.0.2": (MAC, "Rahul laptop"), "fd00::2": (MAC, "Rahul laptop")}


def flow(ip="10.0.0.2", cls="call", p=0.96, rate=1.5, abstain=False, override=None, port=5000):
    return {"key": ["udp", ip, port, "198.51.100.1", 443], "cls": cls, "p": p, "abstain": abstain, "rate_dn": rate,
            "override": override, "tin": "Voice"}


class FakeApi:
    def __init__(self):
        self.calls, self.status, self.body, self.expires = [], 201, None, 600
        self.now = 0.0

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.status not in (200, 201):
            return self.status, self.body or {"admitted": False, "reasons": ["owner_quota"]}
        return (200 if method == "PUT" else 201), {"admitted": True, "lease_id": MAC, "expires_at": self.now + body["ttl"],
                                                   **(self.body or {})}


def run(auto, api, clock, seconds, flows, step=1.0, **kw):
    for _ in range(int(seconds / step)):
        clock[0] += step
        api.now = clock[0]
        auto.tick(flows() if callable(flows) else flows, DEV, now=clock[0], **kw)


@pytest.fixture
def rig():
    clock, api, logs = [1000.0], FakeApi(), []
    auto = AutoIntent(AutoConfig(), api, log=lambda e, **kw: logs.append((e, kw)), clock=lambda: clock[0])
    return SimpleNamespace(auto=auto, api=api, clock=clock, logs=logs)


# ------------------------------------------------------------------ trigger rule
def test_below_three_seconds_no_lease_at_three_seconds_exactly_one(rig):
    run(rig.auto, rig.api, rig.clock, 2, [flow()])
    assert rig.api.calls == []
    run(rig.auto, rig.api, rig.clock, 2, [flow()])                         # 4 s of tick time since the first sighting
    posts = [c for c in rig.api.calls if c[0] == "POST"]
    assert len(posts) == 1
    body = posts[0][2]
    assert body["source"] == "auto" and body["cls"] == "call" and body["ttl"] == 600 and body["owner"] == "auto"
    assert body["device"] == "10.0.0.2"
    assert "call detected on Rahul laptop (p=0.96 for 3 s" in body["reason"] and body["reason"].endswith("-> 10 min priority")
    assert "rule: p>=0.90 for >=3 s" in body["reason"]


def test_continuous_call_one_post_then_renewals_only(rig):
    run(rig.auto, rig.api, rig.clock, 1500, [flow()])                       # 25 minutes
    methods = [c[0] for c in rig.api.calls]
    assert methods.count("POST") == 1 and methods[0] == "POST"
    assert methods.count("PUT") >= 3 and set(methods) == {"POST", "PUT"}
    assert all(c[1] == f"/v1/intents/{MAC}" for c in rig.api.calls if c[0] == "PUT")
    assert all(c[2]["source"] == "auto" and c[2]["ttl"] == 600 for c in rig.api.calls)
    assert not any(m == "DELETE" for m in methods)                           # the detector never deletes


def test_call_end_stops_renewal_and_lets_the_kernel_expire_it(rig):
    run(rig.auto, rig.api, rig.clock, 10, [flow()])
    n = len(rig.api.calls)
    run(rig.auto, rig.api, rig.clock, 2000, [])                              # call over; far past the TTL
    assert len(rig.api.calls) == n, "no renewal and no delete after the call ended"
    assert [e for e, _ in rig.logs if e == "auto_ended"] == ["auto_ended"]
    assert rig.auto.dev[MAC]["state"] == "IDLE"


def test_short_gap_does_not_end_the_call(rig):
    flows = lambda: [] if 400 < rig.clock[0] - 1000 < 403 else [flow()]
    run(rig.auto, rig.api, rig.clock, 700, flows)
    assert [e for e, _ in rig.logs if e == "auto_ended"] == []


def test_new_call_after_expiry_gets_a_new_lease(rig):
    run(rig.auto, rig.api, rig.clock, 10, [flow()])
    run(rig.auto, rig.api, rig.clock, 700, [])
    run(rig.auto, rig.api, rig.clock, 6, [flow()])
    assert [c[0] for c in rig.api.calls].count("POST") == 2


# ------------------------------------------------------------------ what never triggers
@pytest.mark.parametrize("kw", [
    {"cls": "bulk"}, {"cls": "streaming"}, {"cls": "other"}, {"cls": "gaming"},        # gaming is opt-in
    {"p": 0.89}, {"abstain": True}, {"override": "bulk"}, {"rate": 6.01}, {"rate": 40.0},
])
def test_non_triggers(rig, kw):
    run(rig.auto, rig.api, rig.clock, 60, [flow(**kw)])
    assert rig.api.calls == []


def test_rate_exactly_at_the_threshold_is_allowed(rig):
    run(rig.auto, rig.api, rig.clock, 6, [flow(rate=6.0)])
    assert len(rig.api.calls) == 1


def test_rate_above_threshold_is_explained_once(rig):
    run(rig.auto, rig.api, rig.clock, 30, [flow(rate=9.0)])
    skips = [kw for e, kw in rig.logs if e == "auto_skip"]
    assert len(skips) == 1 and "rate_above_threshold" in skips[0]["reason"]


def test_gaming_only_when_enabled():
    clock, api = [0.0], FakeApi()
    auto = AutoIntent(AutoConfig(classes=("call", "gaming")), api, clock=lambda: clock[0])
    run(auto, api, clock, 5, [flow(cls="gaming")])
    assert api.calls and api.calls[0][2]["cls"] == "gaming"


@pytest.mark.parametrize("classes", [("bulk",), ("call", "streaming"), ()])
def test_bulk_and_streaming_cannot_be_configured(classes):
    with pytest.raises(ValueError):
        AutoConfig(classes=classes)


def test_confidence_must_hold_continuously(rig):
    seq = lambda: [flow(p=0.5 if int(rig.clock[0]) % 3 == 0 else 0.96)]
    run(rig.auto, rig.api, rig.clock, 60, seq)
    assert rig.api.calls == []                                                # never 3 s in a row


def test_ipv6_flow_maps_to_the_same_device(rig):
    run(rig.auto, rig.api, rig.clock, 5, [flow(ip="fd00::2")])
    assert rig.api.calls[0][2]["device"] == "fd00::2"
    assert rig.auto.dev[MAC]["state"] == "ACTIVE"


def test_client_hint_alone_never_triggers_and_is_only_annotated(rig):
    run(rig.auto, rig.api, rig.clock, 60, [], hints={"10.0.0.2"})
    assert rig.api.calls == []
    run(rig.auto, rig.api, rig.clock, 5, [flow()], hints={"10.0.0.2"})
    assert "client hint present" in rig.api.calls[0][2]["reason"]


# ------------------------------------------------------------------ admission failure and faults
def test_refusal_is_logged_and_nothing_else_happens(rig):
    rig.api.status, rig.api.body = 409, {"admitted": False, "reasons": ["owner_quota"]}
    run(rig.auto, rig.api, rig.clock, 50, [flow()])
    assert len(rig.api.calls) == 1                                             # backoff 60 s: no retry storm
    kw = [kw for e, kw in rig.logs if e == "auto_backoff"][0]
    assert kw["reasons"] == ["owner_quota"] and "doing nothing else" in kw["reason"]
    run(rig.auto, rig.api, rig.clock, 30, [flow()])
    assert len(rig.api.calls) >= 2                                             # retries only after the backoff


@pytest.mark.parametrize("reason", ["auto_suppressed_by_user(until=1)", "auto_hourly_ceiling(1800s)"])
def test_user_cooldown_and_ceiling_back_off_for_minutes(rig, reason):
    rig.api.status, rig.api.body = 409, {"admitted": False, "reasons": [reason]}
    run(rig.auto, rig.api, rig.clock, 250, [flow()])
    assert len(rig.api.calls) == 1


def test_api_unreachable_is_a_refusal_not_a_crash(rig):
    rig.api.request = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down"))
    run(rig.auto, rig.api, rig.clock, 10, [flow()])
    assert rig.auto.faulted is None
    assert [kw["reasons"][0][:15] for e, kw in rig.logs if e == "auto_backoff"] == ["api_unreachable"]


def test_detector_crash_means_no_new_leases_and_no_further_calls(rig):
    run(rig.auto, rig.api, rig.clock, 10, [flow()])
    n = len(rig.api.calls)
    rig.auto.qualifying = lambda *a, **k: 1 / 0
    run(rig.auto, rig.api, rig.clock, 5, [flow()])
    assert rig.auto.faulted and "ZeroDivisionError" in rig.auto.faulted
    run(rig.auto, rig.api, rig.clock, 2000, [flow()])
    assert len(rig.api.calls) == n and [e for e, _ in rig.logs].count("auto_fault") == 1
    assert rig.auto.tick([flow()], DEV) == []


def test_flows_file_helpers(tmp_path):
    assert autointent.read_flows(str(tmp_path), 100.0) == []
    (tmp_path / "flows.json").write_text(json.dumps({"t": 95.0, "flows": [flow()]}))
    assert len(autointent.read_flows(str(tmp_path), 100.0)) == 1
    assert autointent.read_flows(str(tmp_path), 120.0) == []                   # stale snapshot: no call is assumed
    (tmp_path / "flows.json").write_text("{")
    assert autointent.read_flows(str(tmp_path), 100.0) == []


# ------------------------------------------------------------------ through the real API app
@pytest.fixture
def live(fake_sh, state_dir, tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from conftest import FAKE_TOKEN
    from halo import api
    out = tmp_path / "ctl"
    out.mkdir()
    clock = SimpleNamespace(t=1_800_000_000.0)
    monkeypatch.setattr(api, "LEASES", os.path.join(state_dir, "leases.json"))
    monkeypatch.setattr(api, "OVR", os.path.join(state_dir, "overrides.json"))
    monkeypatch.setattr(api, "DATA", str(tmp_path / "data"))
    monkeypatch.setattr(api, "CTL_OUT", str(out))
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: clock.t, monotonic=lambda: clock.t))
    fake_sh.responses[r"^ip neigh show dev lan0"] = f"10.0.0.2 lladdr {MAC} REACHABLE\nfd00::2 lladdr {MAC} STALE\n"
    fake_sh.qdisc = {"lan0": {"mbit": 95.0, "opts": ""}, "wan0": {"mbit": 19.0, "opts": ""}}
    client = TestClient(api.app)
    h = {"Authorization": "Bearer " + FAKE_TOKEN}

    class Adapter:
        def request(self, method, path, body=None):
            r = client.request(method, path, json=body, headers=h)
            return r.status_code, r.json()

    auto = AutoIntent(AutoConfig(), Adapter(), log=lambda e, **kw: intent_log.log_event(str(out), e, **kw),
                      clock=lambda: clock.t)
    return SimpleNamespace(auto=auto, clock=clock, client=client, headers=h, kernel=fake_sh, out=out, api=api)


def step(live, seconds, flows):
    for _ in range(int(seconds)):
        live.clock.t += 1
        live.auto.tick(flows, DEV, now=live.clock.t)


def test_real_api_one_auto_lease_with_source_reason_and_timeline(live):
    step(live, 6, [flow()])
    leases = live.client.get("/v1/intents", headers=live.headers).json()["registry"]
    assert len(leases) == 1 and leases[0]["source"] == "auto" and leases[0]["owner"] == "auto"
    assert leases[0]["expires_at"] == leases[0]["granted_at"] + 600
    step(live, 400, [flow()])                                                  # renewals keep it a single lease
    leases = live.client.get("/v1/intents", headers=live.headers).json()["registry"]
    assert len(leases) == 1
    step(live, 30, [])                                                         # the call ends
    rows = live.client.get("/v1/intent-events", headers=live.headers).json()["events"]
    kinds = [r["event"] for r in reversed(rows)]
    assert kinds[0] == "admit" and "renew" in kinds and kinds[-1] == "auto_ended"
    assert rows[-1]["summary"].startswith("Auto: call detected on Rahul laptop (p=0.96 for 3 s")
    step(live, 1000, [])
    rows = live.client.get("/v1/intent-events", headers=live.headers).json()["events"]
    assert rows[0]["event"] == "expired" and rows[0]["kernel"] is True          # kernel deadline, nobody deleted it
    assert not live.kernel.matching(r"^nft delete")


def test_real_api_user_cancel_suppresses_the_detector_visibly(live):
    step(live, 6, [flow()])
    assert live.client.delete(f"/v1/intents/{MAC}", params={"source": "ui"}, headers=live.headers).status_code == 200
    step(live, 400, [flow()])                                                  # call continues, detector must stay quiet
    registry = live.client.get("/v1/intents", headers=live.headers).json()["registry"]
    assert registry == []
    rows = live.client.get("/v1/intent-events", headers=live.headers).json()["events"]
    refused = [r for r in rows if r["event"] == "auto_backoff"]
    assert refused and "paused" in refused[0]["summary"]
    assert any(r["event"] == "suppress" for r in rows)


def test_real_api_hourly_ceiling_stops_renewal_and_the_lease_lapses(live, monkeypatch):
    monkeypatch.setattr(live.api, "AUTO_CEILING_S", 900)
    step(live, 2000, [flow()])                                                 # a 33 minute call
    ledger = json.loads((Path(live.api.STATE_DIR) / "auto_ledger.json").read_text())[MAC]
    covered = intent_log.ledger_used(ledger, live.clock.t - 0.0, window=10_000)
    assert covered <= 900 + 1
    rows = live.client.get("/v1/intent-events", headers=live.headers).json()["events"]
    assert any(r["event"] == "auto_backoff" and "limit" in r["summary"] for r in rows)
    assert live.client.get("/v1/intents", headers=live.headers).json()["registry"] == []


# ------------------------------------------------------------------ S8 sudden-call plan (dry run only, nothing is executed)
def test_s8_job_plan_dry_run(capsys):
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scenarios"))
    import s8
    lines = s8.job_lines([1201, 1202], seed=7)
    assert len(lines) == 8 and s8.validate(lines) == 8
    assert {l.split()[0] for l in lines} == {"S8N", "S8A", "S8U", "S8L"} and all(l.split()[1] == "C3" for l in lines)
    for bad in (["S8A C3 5"], ["S8A C1 1201"], ["S8A C3 1201"], ["S8A C3 1201", "S8A C3 1201"], ["S4 C3 1201"]):
        with pytest.raises(ValueError):
            s8.validate(bad)
    assert s8.main(["--dry-run", "--reps", "1201"]) == 0
    assert "4 jobs valid" in capsys.readouterr().out
    import ast
    src = (Path(__file__).resolve().parents[1] / "scenarios" / "run.py").read_text()
    ast.parse(src)
