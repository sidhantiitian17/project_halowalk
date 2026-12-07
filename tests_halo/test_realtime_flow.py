import json
from pathlib import Path

import pytest

from halo import classifier, enforcer


def test_realtime_promote():
    st = {}
    win = (1.0, 50_000, 50_000, 50, 50)
    assert not classifier.realtime_step(st, win, 1.0)
    assert classifier.realtime_step(st, win, 2.0)
    assert st["reason"]


def test_realtime_non_qualifying_resets():
    st = {}
    good = (1.0, 50_000, 50_000, 50, 50)
    bad = (1.0, 50_000, 50_000, 5, 50)
    assert not classifier.realtime_step(st, good, 1.0)
    assert not classifier.realtime_step(st, bad, 2.0)
    assert not classifier.realtime_step(st, good, 3.0)
    assert classifier.realtime_step(st, good, 4.0)


def test_realtime_ack_only_download_never_promotes():
    st = {}
    ack_dl = (1.0, 120_000, 2_000, 60, 30)
    for i in range(6):
        assert not classifier.realtime_step(st, ack_dl, 1.0 + i)


def test_realtime_upload_only_never_promotes():
    st = {}
    ul_only = (1.0, 50_000, 0, 50, 0)
    for i in range(6):
        assert not classifier.realtime_step(st, ul_only, 1.0 + i)


def test_realtime_demote_high_rate_and_cooldown():
    st = {}
    good = (1.0, 50_000, 50_000, 50, 50)
    high = (1.0, 600_000, 50_000, 50, 50)
    assert not classifier.realtime_step(st, good, 1.0)
    assert classifier.realtime_step(st, good, 2.0)
    assert classifier.realtime_step(st, high, 3.0)
    assert not classifier.realtime_step(st, high, 4.0)
    assert not classifier.realtime_step(st, good, 5.0)
    assert not classifier.realtime_step(st, good, 6.0)
    assert not classifier.realtime_step(st, good, 7.0)
    assert classifier.realtime_step(st, good, 8.0)


def test_realtime_demote_low_activity_and_healthy_reset():
    st = {}
    good = (1.0, 50_000, 50_000, 50, 50)
    low = (1.0, 50_000, 5_000, 5, 5)
    assert not classifier.realtime_step(st, good, 1.0)
    assert classifier.realtime_step(st, good, 2.0)
    for i in range(3):
        assert classifier.realtime_step(st, low, 3.0 + i)
    assert classifier.realtime_step(st, good, 6.0)
    for i in range(3):
        assert classifier.realtime_step(st, low, 7.0 + i)
    assert not classifier.realtime_step(st, low, 10.0)


def test_realtime_short_windows_ignored():
    st = {}
    assert not classifier.realtime_step(st, (0.4, 50_000, 50_000, 50, 50), 1.0)
    assert st == {}
    good = (1.0, 50_000, 50_000, 50, 50)
    assert not classifier.realtime_step(st, good, 2.0)
    assert classifier.realtime_step(st, good, 3.0)
    snap = dict(st)
    assert classifier.realtime_step(st, (0.2, 600_000, 50_000, 50, 50), 4.0)
    assert st == snap


def test_enforcer_nft_table():
    t = enforcer.nft_table()
    assert "meta l4proto != udp" not in t
    for name in ("lease_ul_o", "lease_dl4_o", "lease_dl6_o"):
        assert name not in t
    gate = f"ct original avgpkt >= {enforcer.LEASE_MIN_AVGPKT} ct reply avgpkt >= {enforcer.LEASE_MIN_AVGPKT}"
    assert t.count(gate) == 3
    for name in ("lease_ul_u", "lease_dl4_u", "lease_dl6_u"):
        assert f"meta l4proto udp {gate} meter {name}" in t


# ---- supervisor-added checks: controller defects and the renewal endpoint
import types

from halo import controller as C
from test_ctl_fastpath import _flow, _heur_ctl
from test_m4_api import AUTH, api, client  # noqa: F401  (fixture)

CALL = ("udp", "10.0.0.10", 40443, "10.9.0.2", 443)
WIN = (1.0, 120_000, 180_000, 120, 170)


def _tick(c, n, now, win=WIN):
    f = c.flows[CALL]
    f.update(win=win, win_n=n, seen=now, rate=(win[2] * 8e-6, win[1] * 8e-6))
    c.classify(now)
    return f


def test_controller_promotes_unrecognised_call_once_per_window(monkeypatch, state_dir):
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    assert _tick(c, 1, 100.0)["tin"] == 2
    assert _tick(c, 1, 100.5)["tin"] == 2                    # same window again: not counted twice
    f = _tick(c, 2, 101.0)
    assert f["tin"] == 4 and any("40443" in m and "0x4" in m for m in c.marks)


def test_controller_expired_override_is_cleared(monkeypatch, state_dir):
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    c.flows[CALL]["ovr"] = "call"                            # left over from an override that has expired
    c.classify(100.0)
    assert c.flows[CALL]["ovr"] is None and c.flows[CALL]["tin"] == 2


def test_behaviour_demotion_counts_fresh_samples_and_is_reversible(monkeypatch, state_dir):
    key = ("udp", "10.0.0.10", 40002, "10.9.0.2", 3478)
    c = _heur_ctl(monkeypatch, {key: _flow(key, (0, 1000))})
    f = c.flows[key]
    f.update(win_n=1, rate=(0.1, 9.0))
    for t in (100.0, 100.2, 100.4):
        c.classify(t)
    assert not f.get("demoted") and f["tin"] == 4            # one sample, however often it is looked at
    f.update(win_n=2)
    c.classify(101.0)
    assert f.get("demoted") and f["tin"] == 2
    for n, t in ((3, 102.0), (4, 103.0), (5, 104.5)):
        f.update(win_n=n, rate=(0.1, 1.0))
        c.classify(t)
    assert not f["demoted"] and f["tin"] == 4


def test_candidate_polling_is_bounded(monkeypatch, state_dir):
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    c.raw = None
    f = c.flows[CALL]
    f.update(t0=100.0, seen=101.0)
    assert c.poll_due(101.0, 100.0)                          # young candidate: 1 s cadence
    f.update(seen=130.0, win=(1.0, 100, 100, 2, 2))
    assert not c.poll_due(130.0, 129.0)                      # old, quiet: guard cadence only
    f.update(rt_on=True, t0=129.0)
    assert not c.poll_due(130.0, 129.0)                      # promoted flows do not force 1 Hz


def test_renew_endpoint(client, fake_sh):
    body = {"device": "10.0.0.2", "ttl": 20, "owner": "alice"}
    lid = client.post("/v1/intents", headers=AUTH, json=body).json()["lease_id"]
    r = client.post("/v1/intents", headers=AUTH, json=dict(body, owner="bob"))
    assert r.status_code == 409 and "device_already_leased" in r.json()["reasons"]
    r = client.put("/v1/intents/" + lid, headers=AUTH, json={"owner": "bob", "ttl": 20})
    assert r.status_code == 409 and "not_lease_owner" in r.json()["reasons"]
    r = client.put("/v1/intents/" + lid, headers=AUTH, json={"owner": "alice", "ttl": 99999})
    assert r.status_code == 409
    assert client.put("/v1/intents/nope", headers=AUTH, json={"owner": "alice", "ttl": 20}).status_code == 404
    assert client.put("/v1/intents/" + lid, json={"owner": "alice", "ttl": 20}).status_code == 401
    r = client.put("/v1/intents/" + lid, headers=AUTH, json={"owner": "alice", "ttl": 600})
    assert r.status_code == 200 and r.json()["admitted"]
    batch = [i for c, i in fake_sh.calls if c == "nft -f -"][-1].splitlines()
    assert batch[0].startswith("destroy element inet halo intent_mac")
    assert batch[1] == "add element inet halo intent_mac { %s timeout 599s }" % lid


def test_override_wins_over_behaviour_demotion_and_resets_evidence(monkeypatch, state_dir):
    import json, os
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    _tick(c, 1, 100.0), _tick(c, 2, 101.0)
    f = c.flows[CALL]
    f["demoted"] = True
    with open(os.path.join(str(state_dir), "overrides.json"), "w") as fh:
        json.dump({"|".join(map(str, CALL)): {"cls": "call", "until": C.time.time() + 100}}, fh)
    c.classify(102.0)
    assert f["tin"] == 4 and not f["rt_on"] and "rt" not in f


@pytest.mark.parametrize("scope", ["flow", "device"])
def test_override_mark_deadline_on_classify_and_drain(monkeypatch, state_dir, scope):
    wall = [100.0]
    monkeypatch.setattr(C.time, "time", lambda: wall[0])
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    name = CALL[1] if scope == "device" else "|".join(map(str, CALL))
    Path(state_dir, "overrides.json").write_text(json.dumps({name: {"cls": "call", "until": 101.5}}))
    c.classify(100.0)
    assert c.flows[CALL]["tin"] == 4
    base_map = "dev4" if scope == "device" else "flow4"
    assert any(f"add element inet halo {base_map}" in line and "timeout 1500ms : 0x4" in line
               for line in c.marks)
    wall[0] = 101.0
    c.marks.clear()
    c.voice_to_video(101.0)
    expected_map = "flow_dev4" if scope == "device" else "flow4"
    assert any(f"add element inet halo {expected_map}" in line and "timeout 500ms : 0x203" in line
               for line in c.marks)
    wall[0] = 101.5
    c.marks.clear()
    c.video_to_voice(101.0)  # A queued decision still carries the older classification time.
    assert not c.marks


def test_device_and_flow_override_precedence_filters_expired_records(monkeypatch, state_dir):
    wall = [100.0]
    monkeypatch.setattr(C.time, "time", lambda: wall[0])
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    path = Path(state_dir, "overrides.json")
    key = "|".join(map(str, CALL))
    path.write_text(json.dumps({key: {"cls": "call", "until": 105},
                                CALL[1]: {"cls": "bulk", "until": 102}}))
    c.classify(100.0)
    assert c.flows[CALL]["tin"] == 1
    assert any("add element inet halo dev4" in line for line in c.marks)
    assert all("element inet halo flow4" not in line for line in c.marks)
    wall[0] = 102.0
    c.classify(102.0)
    assert c.flows[CALL]["tin"] == 4
    assert any("timeout 3000ms : 0x4" in line for line in c.marks)
    path.write_text(json.dumps({key: {"cls": "gaming", "until": 102},
                                CALL[1]: {"cls": "other", "until": 110}}))
    c.classify(102.0)
    assert c.flows[CALL]["ovr"] == "other"
    table = enforcer.nft_table()
    for version in (4, 6):
        assert table.rfind(f"map @flow{version}") < table.index(f"map @dev{version}")
        assert f"map @dev{version} meta mark 0x4 meta mark set" in table


def test_stale_drain_cannot_restore_a_revoked_override(monkeypatch, state_dir):
    monkeypatch.setattr(C.time, "time", lambda: 100.0)
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    path = Path(state_dir, "overrides.json")
    path.write_text(json.dumps({"|".join(map(str, CALL)): {"cls": "call", "until": 160}}))
    c.classify(100.0)
    assert c.marks
    c.marks.clear()
    path.write_text("{}")
    c.voice_to_video(100.0)
    assert not c.marks


def test_one_way_stream_does_not_force_fast_polling(monkeypatch, state_dir):
    c = _heur_ctl(monkeypatch, {CALL: _flow(CALL, (0, 1000))})
    c.raw = None
    c.flows[CALL].update(t0=100.0, seen=130.0, win=(1.0, 40_000, 2_000_000, 500, 1600), rt={"qual": 0})
    assert not c.poll_due(130.0, 129.0)


def test_failed_renewal_leaves_registry_unchanged(client, monkeypatch):
    j = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2", "ttl": 20, "owner": "alice"}).json()

    def boom(*a, **kw):
        raise RuntimeError("nft refused")

    monkeypatch.setattr(api.enf, "renew_lease", boom)
    r = client.put("/v1/intents/" + j["lease_id"], headers=AUTH, json={"owner": "alice", "ttl": 600})
    assert r.status_code == 503
    assert client.get("/v1/intents", headers=AUTH).json()["registry"][0]["expires_at"] == j["expires_at"]


def test_renewal_does_not_delete_an_address_now_held_by_another_lease(client, monkeypatch):
    j = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2", "ttl": 20, "owner": "alice"}).json()
    leases = api.load(api.LEASES, [])
    leases[0]["ips"] = ["10.0.0.2", "fd00::99"]                           # old privacy address of alice's device...
    leases.append(dict(leases[0], lease_id="02:00:00:00:00:03", owner="bob", ips=["fd00::99"]))    # ...now bob's
    api.save(api.LEASES, leases)
    seen = {}
    monkeypatch.setattr(api.enf, "renew_lease", lambda mac, ips, ttl, old_ips=(): seen.update(old=list(old_ips)))
    assert client.put("/v1/intents/" + j["lease_id"], headers=AUTH, json={"owner": "alice", "ttl": 20}).status_code == 200
    assert "fd00::99" not in seen["old"]
