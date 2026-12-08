"""Intent layer (devices panel, sources, suppression, auto budget, timeline) through the FastAPI TestClient.

Everything runs on the FakeKernel from conftest: no root, no real nft, tc or ip.
"""
import json, os, re, shutil, subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from conftest import FAKE_TOKEN  # noqa: E402
from halo import api, intent_log  # noqa: E402

NEIGH = ("10.0.0.2 lladdr 02:00:00:00:00:02 REACHABLE\n"
         "fd00::2 lladdr 02:00:00:00:00:02 STALE\n"
         "fe80::2 lladdr 02:00:00:00:00:02 STALE\n"
         "10.0.0.3 lladdr 02:00:00:00:00:03 REACHABLE\n"
         "10.0.0.9 FAILED\n")
AUTH = {"Authorization": "Bearer " + FAKE_TOKEN}
MAC2, MAC3 = "02:00:00:00:00:02", "02:00:00:00:00:03"
HTML = Path(api.__file__).parents[1] / "ui" / "src" / "lib" / "intentPure.js"   # the dashboard's pure intent helpers


@pytest.fixture
def env(fake_sh, state_dir, tmp_path, monkeypatch):
    out = tmp_path / "ctl"
    out.mkdir()
    clock = SimpleNamespace(t=1_800_000_000.0)
    monkeypatch.setattr(api, "LEASES", os.path.join(state_dir, "leases.json"))
    monkeypatch.setattr(api, "OVR", os.path.join(state_dir, "overrides.json"))
    monkeypatch.setattr(api, "DATA", str(tmp_path / "data"))
    monkeypatch.setattr(api, "CTL_OUT", str(out))
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: clock.t, monotonic=lambda: clock.t))
    fake_sh.responses[r"^ip neigh show dev lan0"] = NEIGH
    fake_sh.qdisc = {"lan0": {"mbit": 95.0, "opts": ""}, "wan0": {"mbit": 19.0, "opts": ""}}
    return SimpleNamespace(client=TestClient(api.app), kernel=fake_sh, clock=clock, out=out, state=Path(state_dir))


def post(env, **body):
    body.setdefault("device", "10.0.0.2")
    body.setdefault("owner", "alice")
    return env.client.post("/v1/intents", headers=AUTH, json=body)


def events(env):
    return intent_log.read_events(str(env.out))


# ------------------------------------------------------------------ timer validation (custom h/m/s -> seconds)
def test_timer_1h35m50s_is_ttl_5750_with_kernel_timeout_and_server_deadline(env):
    r = post(env, ttl=1 * 3600 + 35 * 60 + 50, source="ui", reason="timer")
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["expires_at"] == j["granted_at"] + 5750 and j["source"] == "ui" and j["reason"] == "timer"
    assert "intent_mac { 02:00:00:00:00:02 timeout 5749s }" in env.kernel.inputs()[-1]      # max(1, ttl - 1)


@pytest.mark.parametrize("ttl", [0, -1, -3600, 7201, 86400])
@pytest.mark.parametrize("source", ["ui", "auto", "laya"])
def test_timer_out_of_range_is_422_and_never_reaches_the_kernel(env, ttl, source):
    r = post(env, ttl=ttl, source=source)
    assert r.status_code == 422 and r.json()["reasons"] == ["ttl_invalid(1..7200)"]
    assert r.json()["reasons_plain"] and not env.kernel.matching(r"^nft")
    assert not json.loads(Path(api.LEASES).read_text()) if os.path.exists(api.LEASES) else True


@pytest.mark.parametrize("ttl", [1, 7200])
def test_timer_bounds_are_inclusive(env, ttl):
    assert post(env, ttl=ttl, source="ui").status_code == 201


def test_legacy_api_source_keeps_409_for_bad_ttl(env):
    assert post(env, ttl=0).status_code == 409


# ------------------------------------------------------------------ source parity
@pytest.mark.parametrize("request_body", [
    {"cls": "bulk", "ttl": 600},
    {"cls": "streaming", "ttl": 600},
    {"cls": "call", "ttl": 600},
])
def test_shield_decision_is_identical_for_every_source(env, request_body):
    outcomes = []
    for source in ("ui", "auto", "laya", "api"):
        shutil.rmtree(env.state, ignore_errors=True)
        env.state.mkdir()
        r = post(env, source=source, **request_body)
        body = r.json()
        outcomes.append((r.status_code, body.get("admitted"), body.get("reasons")))
    assert len(set(map(str, outcomes))) == 1, outcomes


def test_quota_and_concurrency_apply_to_auto_like_any_other_source(env):
    assert post(env, source="auto", owner="auto", ttl=600).status_code == 201
    r = post(env, source="auto", owner="auto", ttl=600, device="10.0.0.3")
    assert r.status_code == 409 and "owner_quota" in r.json()["reasons"]
    assert "owner_quota" in " ".join(r.json()["reasons_plain"]) or r.json()["reasons_plain"]
    assert post(env, source="ui", owner="bob", device="10.0.0.3").status_code == 201
    r = post(env, source="laya", owner="carol", device="10.0.0.9")
    assert r.status_code in (404, 409)


# ------------------------------------------------------------------ atomic adjust
def nft_batches(env):
    return [i for c, i in env.kernel.calls if c == "nft -f -"]


def test_adjust_is_one_atomic_nft_transaction(env):
    post(env, ttl=600, source="ui")
    before = len(nft_batches(env))
    r = env.client.patch(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "alice", "delta_s": 300, "source": "ui"})
    assert r.status_code == 200, r.text
    new = nft_batches(env)[before:]
    assert len(new) == 1, "adjust must be ONE nft invocation"
    batch = new[0]
    assert "destroy element inet halo intent_mac { 02:00:00:00:00:02 }" in batch
    assert "add element inet halo intent_mac { 02:00:00:00:00:02 timeout 899s }" in batch
    assert batch.index("destroy element") < batch.index("add element")
    assert not env.kernel.matching(r"^nft delete")                       # no delete-then-add gap
    assert r.json()["expires_at"] == r.json()["granted_at"] + 900


def test_adjust_set_remaining_and_negative_delta(env):
    post(env, ttl=600, source="ui")
    r = env.client.patch(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "alice", "remaining_s": 5750})
    assert r.status_code == 200 and r.json()["expires_at"] - r.json()["granted_at"] == 5750
    r = env.client.patch(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "alice", "delta_s": -750})
    assert r.status_code == 200 and r.json()["expires_at"] - r.json()["granted_at"] == 5000


@pytest.mark.parametrize("body", [{"remaining_s": 0}, {"remaining_s": -4}, {"remaining_s": 7201},
                                  {"delta_s": -600}, {"delta_s": 7200}, {}, {"delta_s": 1, "remaining_s": 5}])
def test_adjust_out_of_range_is_422(env, body):
    post(env, ttl=600, source="ui")
    before = len(nft_batches(env))
    r = env.client.patch(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "alice", **body})
    assert r.status_code == 422
    assert len(nft_batches(env)) == before


def test_adjust_unknown_lease_and_wrong_owner(env):
    assert env.client.patch(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "alice", "delta_s": 5}).status_code == 404
    post(env, ttl=600)
    r = env.client.patch(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "mallory", "delta_s": 5})
    assert r.status_code == 409 and r.json()["reasons"] == ["not_lease_owner"]


# ------------------------------------------------------------------ devices view and labels
def test_devices_view_uses_server_expires_at_and_server_clock(env):
    post(env, ttl=5750, source="ui", reason="why")
    d = env.client.get("/v1/devices", headers=AUTH).json()
    assert d["t"] == env.clock.t and d["limits"]["ttl_max"] == api.lim.max_lease_ttl == 7200
    by = {x["mac"]: x for x in d["devices"]}
    assert set(by) == {MAC2, MAC3}                                         # the FAILED neighbour is not a device
    leased = by[MAC2]
    assert leased["lease"]["expires_at"] == env.clock.t + 5750 and leased["lease"]["source"] == "ui"
    assert leased["ipv4"] == ["10.0.0.2"] and leased["ipv6"] == ["fd00::2"]     # link-local hidden
    assert by[MAC3]["lease"] is None


def test_countdown_javascript_is_server_deadline_minus_server_clock():
    if not shutil.which("node"):
        pytest.skip("node not installed")
    text = HTML.read_text(encoding="utf-8")
    pure = text[text.index("// BEGIN PURE"):text.index("// END PURE")]
    script = pure + """
    const out = {
      rem: remainingSeconds(1000 + 5750, 1000, 0),
      later: remainingSeconds(1000 + 5750, 1000, 50000),
      skew: remainingSeconds(500, 1000, 0),
      d1: parseDuration("1", "35", "50", 7200), d2: parseDuration("", "", "0", 7200), d3: parseDuration("0","0","1",7200),
      d4: parseDuration("2","0","1",7200), d5: parseDuration("-1","","", 7200), d6: parseDuration("1.5","","",7200),
      f: formatDuration(5750), p: plainReason("owner_quota"), q: plainReason("max_concurrent_leases(2)"),
    };
    console.log(JSON.stringify(out));"""
    result = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert result["rem"] == 5750 and result["later"] == 5700 and result["skew"] == 0
    assert result["d1"] == {"ok": True, "seconds": 5750} and result["d3"] == {"ok": True, "seconds": 1}
    assert not result["d2"]["ok"] and not result["d4"]["ok"] and not result["d5"]["ok"] and not result["d6"]["ok"]
    assert result["f"] == "1 h 35 min 50 s"
    assert "one per person" in result["p"] and "maximum" in result["q"]


def test_page_plain_word_table_covers_every_server_code():
    text = HTML.read_text(encoding="utf-8")
    js_codes = set(re.findall(r"^  (\w+): \"", text[text.index("const REASON_TEXT"):text.index("function plainReason")], re.M))
    assert js_codes == set(intent_log.PLAIN)


def test_now_running_reports_class_confidence_tin_and_abstention(env):
    flows = {"t": env.clock.t - 1, "flows": [
        {"key": ["udp", "10.0.0.2", 5000, "198.51.100.1", 443], "cls": "call", "p": 0.96, "abstain": False, "tin": "Voice", "rate_dn": 1.5},
        {"key": ["tcp", "10.0.0.2", 5001, "198.51.100.1", 443], "cls": "bulk", "p": 0.7, "abstain": False, "tin": "Best Effort", "rate_dn": 0.2},
        {"key": ["udp", "10.0.0.3", 5002, "198.51.100.1", 443], "cls": "other", "p": 0.4, "abstain": True, "tin": "Best Effort", "rate_dn": 0.3},
    ]}
    (env.state / "flows.json").write_text(json.dumps(flows))
    by = {x["mac"]: x for x in env.client.get("/v1/devices", headers=AUTH).json()["devices"]}
    assert by[MAC2]["now_running"] == {"flows": 2, "rate_mbit": 1.7, "cls": "call", "abstained": False, "p": 0.96,
                                       "tin": "Voice", "ip": "10.0.0.2"}
    assert by[MAC3]["now_running"]["abstained"] is True and by[MAC3]["now_running"]["cls"] is None
    flows["t"] = env.clock.t - 60                                          # stale snapshot -> nothing is claimed
    (env.state / "flows.json").write_text(json.dumps(flows))
    assert all(x["now_running"] is None for x in env.client.get("/v1/devices", headers=AUTH).json()["devices"])


def test_labels_are_stored_server_side_and_validated(env):
    r = env.client.put(f"/v1/devices/{MAC2}/label", headers=AUTH, json={"label": "Rahul's laptop न"})
    assert r.status_code == 200
    by = {x["mac"]: x for x in env.client.get("/v1/devices", headers=AUTH).json()["devices"]}
    assert by[MAC2]["label"] == "Rahul's laptop न" and by[MAC3]["label"] is None
    assert json.loads((Path(api.DATA) / "device_labels.json").read_text(encoding="utf-8"))[MAC2]
    assert env.client.put("/v1/devices/not-a-mac/label", headers=AUTH, json={"label": "x"}).status_code == 422
    assert env.client.put(f"/v1/devices/{MAC2}/label", headers=AUTH, json={"label": "x" * 41}).status_code == 422
    env.client.put(f"/v1/devices/{MAC2}/label", headers=AUTH, json={"label": ""})
    assert "label" not in json.dumps(json.loads((Path(api.DATA) / "device_labels.json").read_text()))


@pytest.mark.parametrize("method,path,body", [
    ("get", "/v1/devices", None), ("put", f"/v1/devices/{MAC2}/label", {"label": "x"}),
    ("patch", f"/v1/intents/{MAC2}", {"owner": "a", "delta_s": 1}), ("get", "/v1/intent-events", None),
])
def test_new_endpoints_need_the_bearer_token(env, method, path, body):
    kw = {"json": body} if body else {}
    assert getattr(env.client, method)(path, **kw).status_code == 401


# ------------------------------------------------------------------ suppression (user beats auto)
def test_user_cancel_suppresses_auto_for_that_device_and_it_is_visible(env, monkeypatch):
    assert post(env, source="auto", owner="auto", ttl=600, reason="call detected").status_code == 201
    r = env.client.delete(f"/v1/intents/{MAC2}", params={"source": "ui"}, headers=AUTH)
    assert r.status_code == 200 and r.json() == {"revoked": MAC2}
    r = post(env, source="auto", owner="auto", ttl=600)
    assert r.status_code == 409
    assert r.json()["reasons"][0].startswith("auto_suppressed_by_user(until=")
    assert "paused" in r.json()["reasons_plain"][0]
    assert post(env, source="auto", owner="auto2", ttl=600, device="10.0.0.3").status_code == 201   # other devices unaffected
    assert post(env, source="ui", owner="alice", ttl=60).status_code == 201                   # the user may still ask
    dev = {x["mac"]: x for x in env.client.get("/v1/devices", headers=AUTH).json()["devices"]}[MAC2]
    assert dev["suppressed_until"] == env.clock.t + api.AUTO_COOLDOWN_S
    kinds = [(e["event"], e.get("source")) for e in events(env)]
    assert ("cancel", "ui") in kinds and ("suppress", "ui") in kinds and ("reject", "auto") in kinds
    env.clock.t += api.AUTO_COOLDOWN_S + 1                                                   # cooldown over (default 30 min)
    env.client.delete(f"/v1/intents/{MAC2}", params={"source": "api"}, headers=AUTH)         # that one suppresses again
    env.clock.t += api.AUTO_COOLDOWN_S + 1
    assert post(env, source="auto", owner="auto", ttl=600).status_code == 201


def test_default_cooldown_is_thirty_minutes():
    assert api.AUTO_COOLDOWN_S == 1800


def test_auto_cannot_replace_a_users_lease(env):
    assert post(env, source="ui", owner="alice").status_code == 201
    r = post(env, source="auto", owner="auto", ttl=600)
    assert r.status_code == 409 and r.json()["reasons"] == ["device_already_leased"]


# ------------------------------------------------------------------ per-device hourly ceiling for auto leases
def test_auto_hourly_ceiling(env, monkeypatch):
    monkeypatch.setattr(api, "AUTO_CEILING_S", 900)
    assert post(env, source="auto", owner="auto", ttl=600).status_code == 201
    env.clock.t += 300
    r = env.client.put(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "auto", "ttl": 600})   # +300 s new coverage: 900
    assert r.status_code == 200, r.text
    env.clock.t += 300
    r = env.client.put(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "auto", "ttl": 600})   # +300 more: 1200 > 900
    assert r.status_code == 409 and r.json()["reasons"][0].startswith("auto_hourly_ceiling")
    # a renewal cannot dodge the ceiling by declaring another source: the lease is auto
    r = env.client.put(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "auto", "ttl": 600, "source": "ui"})
    assert r.status_code == 409 and r.json()["reasons"][0].startswith("auto_hourly_ceiling")


def test_auto_ceiling_window_rolls(env, monkeypatch):
    monkeypatch.setattr(api, "AUTO_CEILING_S", 600)
    assert post(env, source="auto", owner="auto", ttl=600).status_code == 201
    env.clock.t += 700
    assert post(env, source="auto", owner="auto", ttl=600).status_code == 409        # still within the hour
    env.clock.t += 3600
    assert post(env, source="auto", owner="auto", ttl=600).status_code == 201


def test_ledger_math():
    assert intent_log.ledger_used([[0, 100], [50, 200]], 200) == 200
    assert intent_log.ledger_extra([[0, 100]], 50, 150, 100) == 50
    assert intent_log.ledger_used([[0, 100]], 10_000) == 0


# ------------------------------------------------------------------ activity log and timeline
def test_every_action_is_logged_with_source_reason_and_decision(env):
    post(env, source="auto", owner="auto", ttl=600, reason="call detected on Rahul's laptop (p=0.96 for 3 s) -> 10 min priority")
    post(env, source="ui", owner="bob", device="10.0.0.3", cls="bulk")                          # refused by the shield
    env.client.put(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "auto", "ttl": 600})
    env.client.patch(f"/v1/intents/{MAC2}", headers=AUTH, json={"owner": "auto", "delta_s": 60, "source": "ui"})
    env.client.delete(f"/v1/intents/{MAC2}", params={"source": "ui"}, headers=AUTH)
    rows = env.client.get("/v1/intent-events", headers=AUTH).json()["events"]
    by_event = {r["event"]: r for r in reversed(rows)}
    assert [r["event"] for r in reversed(rows)] == ["admit", "reject", "renew", "adjust", "cancel", "suppress"]
    assert by_event["admit"]["summary"] == ("Auto: call detected on Rahul's laptop (p=0.96 for 3 s) -> 10 min priority")
    assert by_event["reject"]["reasons_plain"] == ["Only calls and gaming can be prioritised. Downloads and video cannot."]
    assert by_event["reject"]["source"] == "ui" and by_event["cancel"]["source"] == "ui"
    assert by_event["suppress"]["until"] == env.clock.t + 1800 and "paused" in by_event["suppress"]["summary"]


def test_expiry_is_derived_from_the_kernel_deadline_not_from_a_controller_action(env):
    """No controller and no timer thread exist in these tests: the lease only ends because the deadline passes."""
    r = post(env, ttl=600, source="ui")
    deadline = r.json()["expires_at"]
    assert len([c for c in env.kernel.cmds() if "delete" in c or "destroy" in c]) == 0     # nothing scheduled a delete
    assert "timeout 599s" in env.kernel.inputs()[-1]                                      # the kernel owns the deadline
    env.clock.t = deadline + 1
    assert all(x["lease"] is None for x in env.client.get("/v1/devices", headers=AUTH).json()["devices"])
    rows = env.client.get("/v1/intent-events", headers=AUTH).json()["events"]
    assert rows[0]["event"] == "expired" and rows[0]["t"] == deadline and rows[0]["kernel"] is True
    assert "kernel timeout" in rows[0]["summary"]


def test_timeline_expiry_not_emitted_after_cancel_or_while_active():
    ev = [{"kind": "intent", "event": "admit", "t": 10, "mac": "m", "expires_at": 100, "source": "ui"},
          {"kind": "intent", "event": "renew", "t": 50, "mac": "m", "expires_at": 200, "source": "ui"}]
    assert [e["event"] for e in intent_log.build_timeline(ev, 120)] == ["admit", "renew"]
    assert [e["event"] for e in intent_log.build_timeline(ev, 201)] == ["admit", "renew", "expired"]
    ev2 = ev + [{"kind": "intent", "event": "cancel", "t": 60, "mac": "m"}]
    assert "expired" not in [e["event"] for e in intent_log.build_timeline(ev2, 10_000)]


def test_event_log_survives_garbage_and_never_raises(tmp_path):
    (tmp_path / "events.jsonl").write_text('{"kind":"rate","t":1}\nnot json\n{"kind":"intent","t":2,"event":"admit"}\n{')
    assert [e["event"] for e in intent_log.read_events(str(tmp_path))] == ["admit"]
    assert intent_log.log_event(str(tmp_path / "missing" / "dir"), "admit") is False


def test_override_carries_source_and_reason_into_the_log(env):
    r = env.client.post("/v1/overrides", headers=AUTH, json={"device": "10.0.0.2", "cls": "call", "ttl": 60,
                                                              "source": "ui", "reason": "fix"})
    assert r.status_code == 200, r.text
    ev = [e for e in events(env) if e["event"] == "override"]
    assert ev and ev[0]["source"] == "ui" and ev[0]["reason"] == "fix"


def test_auto_lease_can_be_cancelled_by_a_named_user_but_not_a_users_lease_by_another(env, monkeypatch):
    monkeypatch.setattr(api, "PRINCIPALS", {"tok-auto": "auto", "tok-alice": "alice", "tok-bob": "bob"})
    h = lambda t: {"Authorization": "Bearer " + t}
    r = env.client.post("/v1/intents", headers=h("tok-auto"), json={"device": "10.0.0.2", "owner": "auto", "source": "auto", "ttl": 600})
    assert r.status_code == 201
    assert env.client.delete(f"/v1/intents/{MAC2}", params={"source": "ui"}, headers=h("tok-alice")).status_code == 200
    r = env.client.post("/v1/intents", headers=h("tok-alice"), json={"device": "10.0.0.2", "owner": "alice", "source": "ui"})
    assert r.status_code == 201
    assert env.client.delete(f"/v1/intents/{MAC2}", params={"source": "ui"}, headers=h("tok-bob")).status_code == 403


# ------------------------------------------------------------------ auto limits follow the principal, not the declared source
@pytest.fixture
def named(env, monkeypatch):
    monkeypatch.setattr(api, "PRINCIPALS", {"tok-auto": "auto", "tok-alice": "alice"})
    monkeypatch.setattr(api, "AUTO_PRINCIPALS", {"auto"})
    h = lambda t: {"Authorization": "Bearer " + t}
    return SimpleNamespace(env=env, auto=h("tok-auto"), alice=h("tok-alice"))


def test_auto_principal_declaring_ui_still_gets_auto_limits_and_is_recorded_as_auto(named, monkeypatch):
    env = named.env
    monkeypatch.setattr(api, "AUTO_CEILING_S", 500)
    r = env.client.post("/v1/intents", headers=named.auto, json={"device": "10.0.0.2", "owner": "auto", "ttl": 600, "source": "ui"})
    assert r.status_code == 409 and r.json()["reasons"][0].startswith("auto_hourly_ceiling")
    r = env.client.post("/v1/intents", headers=named.auto, json={"device": "10.0.0.2", "owner": "auto", "ttl": 400, "source": "ui"})
    assert r.status_code == 201 and r.json()["source"] == "auto"
    env.client.delete(f"/v1/intents/{MAC2}", params={"source": "ui"}, headers=named.alice)
    r = env.client.post("/v1/intents", headers=named.auto, json={"device": "10.0.0.2", "owner": "auto", "ttl": 60, "source": "laya"})
    assert r.status_code == 409 and r.json()["reasons"][0].startswith("auto_suppressed_by_user")


def test_non_auto_principal_cannot_claim_source_auto(named):
    env = named.env
    for call in (lambda: env.client.post("/v1/intents", headers=named.alice, json={"device": "10.0.0.2", "owner": "alice", "source": "auto"}),
                 lambda: env.client.put(f"/v1/intents/{MAC2}", headers=named.alice, json={"owner": "alice", "ttl": 60, "source": "auto"}),
                 lambda: env.client.patch(f"/v1/intents/{MAC2}", headers=named.alice, json={"owner": "alice", "delta_s": 1, "source": "auto"})):
        r = call()
        assert r.status_code == 403 and r.json()["detail"] == "auto_source_requires_auto_principal"
    assert not env.kernel.matching(r"^nft")


def test_renew_and_patch_cannot_change_the_stored_source(named):
    env = named.env
    r = env.client.post("/v1/intents", headers=named.alice, json={"device": "10.0.0.2", "owner": "alice", "ttl": 600, "source": "ui"})
    assert r.status_code == 201
    env.client.put(f"/v1/intents/{MAC2}", headers=named.alice, json={"owner": "alice", "ttl": 600, "source": "laya"})
    env.client.patch(f"/v1/intents/{MAC2}", headers=named.alice, json={"owner": "alice", "delta_s": 60, "source": "api"})
    lease = json.loads(Path(api.LEASES).read_text())[0]
    assert lease["source"] == "ui"
    acts = [(e["event"], e["source"]) for e in events(env)]
    assert ("renew", "laya") in acts and ("adjust", "api") in acts            # the actor is still logged
    # and an auto lease stays auto (and keeps its limits) whatever a renewal declares
    env.client.delete(f"/v1/intents/{MAC2}", params={"source": "ui"}, headers=named.alice)
    env.clock.t += 4000
    env.client.post("/v1/intents", headers=named.auto, json={"device": "10.0.0.2", "owner": "auto", "ttl": 600, "source": "auto"})
    env.client.put(f"/v1/intents/{MAC2}", headers=named.auto, json={"owner": "auto", "ttl": 600, "source": "ui"})
    assert json.loads(Path(api.LEASES).read_text())[0]["source"] == "auto"


def test_ownership_comes_from_the_authenticated_principal_not_the_body(named):
    env = named.env
    assert env.client.post("/v1/intents", headers=named.alice, json={"device": "10.0.0.2", "owner": "alice", "ttl": 600, "source": "ui"}).status_code == 201
    bob = {"Authorization": "Bearer tok-bob"}
    api.PRINCIPALS["tok-bob"] = "bob"
    before = len(nft_batches(env))
    # a body that names the real owner does not let another principal act for them
    assert env.client.put(f"/v1/intents/{MAC2}", headers=bob, json={"owner": "alice", "ttl": 60}).status_code == 403
    assert env.client.patch(f"/v1/intents/{MAC2}", headers=bob, json={"owner": "alice", "delta_s": 60}).status_code == 403
    assert env.client.post("/v1/intents", headers=bob, json={"device": "10.0.0.2", "owner": "alice"}).status_code == 403
    assert env.client.delete(f"/v1/intents/{MAC2}", headers=bob).status_code == 403
    # and the owner's own token with another name in the body is refused too
    assert env.client.patch(f"/v1/intents/{MAC2}", headers=named.alice, json={"owner": "bob", "delta_s": 60}).status_code == 403
    assert len(nft_batches(env)) == before
    assert json.loads(Path(api.LEASES).read_text())[0]["owner"] == "alice"
