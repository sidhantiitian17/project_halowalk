import json
import os
import re
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from conftest import FAKE_TOKEN
from halo import api, policy
from test_ctl_fastpath import _flow, _heur_ctl

NEIGH = (
    "10.0.0.2 lladdr 02:00:00:00:00:02 REACHABLE\n"
    "fd00::2 lladdr 02:00:00:00:00:02 STALE\n"
    "fe80::2 lladdr 02:00:00:00:00:02 STALE\n"
    "10.0.0.3 lladdr 02:00:00:00:00:03 REACHABLE\n"
)
AUTH = {"Authorization": "Bearer " + FAKE_TOKEN}


@pytest.fixture
def client(fake_sh, state_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "LEASES", os.path.join(state_dir, "leases.json"))
    monkeypatch.setattr(api, "OVR", os.path.join(state_dir, "overrides.json"))
    monkeypatch.setattr(api, "DATA", str(tmp_path / "data"))
    fake_sh.responses[r"^ip neigh show dev lan0"] = NEIGH
    fake_sh.qdisc = {"lan0": {"mbit": 95.0, "opts": ""}, "wan0": {"mbit": 19.0, "opts": ""}}
    return TestClient(api.app)


def _call_flow(ip_last, port, ul_mbit, dl_mbit, now):
    key = ("udp", f"10.0.0.{ip_last}", port, "10.9.0.2", 3478)
    f = _flow(key, (1000, 1000), now=now)
    f["rate"] = (ul_mbit, dl_mbit)
    return key, f


def test_f1_uplink_cap_demotes_newest_excess(monkeypatch):
    k1, f1 = _call_flow(10, 40001, 2.0, 0.1, 100.0)
    c = _heur_ctl(monkeypatch, {k1: f1})
    c.est = {"dl": SimpleNamespace(rate=100.0), "ul": SimpleNamespace(rate=10.0)}
    c.classify(100.0)

    k2, f2 = _call_flow(11, 40002, 2.0, 0.1, 101.0)
    c.flows[k2] = f2
    c.flows[k1]["seen"] = 101.0
    c.classify(101.0)

    k3, f3 = _call_flow(12, 40003, 2.0, 0.1, 102.0)
    c.flows[k3] = f3
    for k in (k1, k2):
        c.flows[k]["seen"] = 102.0
    c.classify(102.0)

    t_after = 102.0 + policy.VOICE_CAP_GRACE_S + 0.5
    for k in (k1, k2, k3):
        c.flows[k]["seen"] = t_after
    c.classify(t_after)

    assert c.flows[k1]["tin"] in (3, 4)
    assert c.flows[k2]["tin"] in (3, 4)
    assert c.flows[k3]["tin"] == 2


def test_f1_uplink_cap_counts_video_flows(monkeypatch):
    k1, f1 = _call_flow(10, 40001, 7.0, 0.1, 100.0)
    c = _heur_ctl(monkeypatch, {k1: f1})
    c.est = {"dl": SimpleNamespace(rate=100.0), "ul": SimpleNamespace(rate=20.0)}
    c.classify(100.0)

    k2, f2 = _call_flow(11, 40002, 4.0, 0.1, 101.0)
    c.flows[k2] = f2
    c.flows[k1]["seen"] = 101.0
    c.classify(101.0)

    t_after = 101.0 + policy.VOICE_CAP_GRACE_S + 0.5
    for k in (k1, k2):
        c.flows[k]["seen"] = t_after
    c.classify(t_after)

    assert c.flows[k1]["tin"] in (3, 4)
    assert c.flows[k2]["tin"] == 2


def test_f2a_drain_while_only_flow_in_video_keeps_tin_3(monkeypatch):
    k, f = _call_flow(10, 40002, 12.0, 0.1, 100.0)
    c = _heur_ctl(monkeypatch, {k: f})
    c.est = {"dl": SimpleNamespace(rate=50.0), "ul": SimpleNamespace(rate=50.0)}
    c.classify(100.0)
    assert c.flows[k]["tin"] == 3

    c.voice_to_video(101.0)
    assert c.vid_on is True

    c.flows[k]["rate"] = (0.5, 0.1)
    c.flows[k]["seen"] = 102.0
    c.classify(102.0)
    assert c.flows[k]["tin"] == 3


def test_f2b_end_drain_does_not_promote_uplink_heavy_to_voice(monkeypatch):
    k, f = _call_flow(10, 40002, 12.0, 0.1, 100.0)
    c = _heur_ctl(monkeypatch, {k: f})
    c.est = {"dl": SimpleNamespace(rate=50.0), "ul": SimpleNamespace(rate=50.0)}
    c.classify(100.0)
    assert c.flows[k]["tin"] == 3

    c.voice_to_video(101.0)
    c.flows[k]["seen"] = 102.0
    c.classify(102.0)

    c.marks.clear()
    c.video_to_voice(103.0)

    assert c.vid_on is False
    assert c.flows[k]["tin"] == 3
    assert not any("0x4" in m for m in c.marks)


def test_f2c_flow_that_grew_during_a_drain_is_not_restored_to_voice(monkeypatch):
    k, f = _call_flow(10, 40002, 0.5, 0.1, 100.0)
    c = _heur_ctl(monkeypatch, {k: f})
    c.est = {"dl": SimpleNamespace(rate=50.0), "ul": SimpleNamespace(rate=50.0)}
    c.classify(100.0)
    assert c.flows[k]["tin"] == 4
    c.voice_to_video(101.0)
    c.flows[k].update(rate=(12.0, 0.1), seen=102.0)          # upload grows above the uplink Voice fit during the drain
    c.classify(102.0)
    c.marks.clear()
    c.video_to_voice(103.0)
    assert c.flows[k]["tin"] == 3 and not any("0x4" in m for m in c.marks)


def test_f3_voice_override_exempt_from_downlink_cap(monkeypatch, state_dir):
    with open(os.path.join(state_dir, "overrides.json"), "w") as fp:
        json.dump({"udp|10.0.0.10|40002|10.9.0.2|3478": {"cls": "call", "until": 1e12}}, fp)

    k1, f1 = _call_flow(11, 40003, 0.1, 2.0, 100.0)
    c = _heur_ctl(monkeypatch, {k1: f1})
    c.est = {"dl": SimpleNamespace(rate=10.0), "ul": SimpleNamespace(rate=10.0)}
    c.classify(100.0)

    ovr_k, ovr_f = _call_flow(10, 40002, 0.1, 4.0, 101.0)
    c.flows[ovr_k] = ovr_f
    c.flows[k1]["seen"] = 101.0
    c.classify(101.0)

    t_after = 101.0 + policy.VOICE_CAP_GRACE_S + 0.5
    for k in (k1, ovr_k):
        c.flows[k]["seen"] = t_after
    c.classify(t_after)
    c.classify(t_after + 0.1)                                  # the cap verdict is marked on the following pass

    assert c.flows[ovr_k]["tin"] in (3, 4)


def test_f4_create_and_renew_reject_ip_overlap_and_delete_preserves_shared_ip(client, fake_sh):
    now = time.time()
    api.save(
        api.LEASES,
        [
            {
                "lease_id": "02:00:00:00:00:99",
                "device": "10.0.0.99",
                "ips": ["10.0.0.2"],
                "cls": "call",
                "owner": "other",
                "reason": "",
                "granted_at": now - 10,
                "expires_at": now + 600,
            }
        ],
    )
    fake_sh.calls.clear()
    r = client.post("/v1/intents", json={"device": "10.0.0.2", "owner": "alice"}, headers=AUTH)
    assert r.status_code == 409
    assert not fake_sh.matching(r"^nft\b")

    api.save(
        api.LEASES,
        [
            {
                "lease_id": "02:00:00:00:00:02",
                "device": "10.0.0.2",
                "ips": ["10.0.0.2", "fd00::2"],
                "cls": "call",
                "owner": "alice",
                "reason": "",
                "granted_at": now - 10,
                "expires_at": now + 600,
            },
            {
                "lease_id": "02:00:00:00:00:03",
                "device": "10.0.0.3",
                "ips": ["10.0.0.3", "fd00::2"],
                "cls": "call",
                "owner": "bob",
                "reason": "",
                "granted_at": now - 10,
                "expires_at": now + 600,
            },
        ],
    )
    fake_sh.calls.clear()
    r = client.put("/v1/intents/02:00:00:00:00:02", json={"owner": "alice", "ttl": 600}, headers=AUTH)
    assert r.status_code == 409
    assert not fake_sh.matching(r"^nft\b")

    fake_sh.calls.clear()
    r = client.delete("/v1/intents/02:00:00:00:00:02", headers=AUTH)
    assert r.status_code == 200
    nft_cmds = fake_sh.matching(r"^nft\b")
    assert any("02:00:00:00:00:02" in cmd for cmd in nft_cmds)
    assert any("10.0.0.2" in cmd for cmd in nft_cmds)
    assert not any("fd00::2" in cmd for cmd in nft_cmds)


def test_f5_per_principal_tokens(client, monkeypatch):
    r = client.post("/v1/intents", json={"device": "10.0.0.3", "owner": "anyone"}, headers=AUTH)
    assert r.status_code == 201
    r = client.delete("/v1/intents/02:00:00:00:00:03", headers=AUTH)
    assert r.status_code == 200

    monkeypatch.setattr(api, "PRINCIPALS", {"token-alice": "alice", "token-bob": "bob"}, raising=False)
    hdr_alice = {"Authorization": "Bearer token-alice"}
    hdr_bob = {"Authorization": "Bearer token-bob"}

    r = client.post("/v1/intents", json={"device": "10.0.0.2", "owner": "alice"}, headers=hdr_bob)
    assert r.status_code == 403

    r = client.post("/v1/intents", json={"device": "10.0.0.2", "owner": "alice"}, headers=hdr_alice)
    assert r.status_code == 201

    r = client.put("/v1/intents/02:00:00:00:00:02", json={"owner": "alice", "ttl": 600}, headers=hdr_bob)
    assert r.status_code == 403

    r = client.put("/v1/intents/02:00:00:00:00:02", json={"owner": "alice", "ttl": 600}, headers=hdr_alice)
    assert r.status_code == 200

    r = client.delete("/v1/intents/02:00:00:00:00:02", headers=hdr_bob)
    assert r.status_code == 403

    r = client.delete("/v1/intents/02:00:00:00:00:02", headers=hdr_alice)
    assert r.status_code == 200


def test_f6_create_save_oserror_rolls_back_kernel(client, fake_sh, monkeypatch):
    orig_save = api.save

    def failing_save(p, o):
        if p == api.LEASES:
            raise OSError("disk full")
        return orig_save(p, o)

    monkeypatch.setattr(api, "save", failing_save)
    c = TestClient(api.app, raise_server_exceptions=False)
    r = c.post("/v1/intents", json={"device": "10.0.0.2", "owner": "alice", "ttl": 600}, headers=AUTH)
    assert r.status_code >= 500

    nft_texts = [f"{cmd}\n{inp or ''}" for cmd, inp in fake_sh.calls if cmd.startswith("nft")]
    add_idx = next(i for i, t in enumerate(nft_texts) if "add element" in t and "02:00:00:00:00:02" in t)
    later = "\n".join(nft_texts[add_idx + 1 :])
    assert re.search(r"(delete|destroy)\s+element\b.*02:00:00:00:00:02", later)
    assert re.search(r"(delete|destroy)\s+element\b.*10\.0\.0\.2", later)


def test_f6_renew_save_oserror_rolls_back_kernel_and_preserves_registry(client, fake_sh, monkeypatch):
    now = time.time()
    old_exp = now + 120.0
    api.save(
        api.LEASES,
        [
            {
                "lease_id": "02:00:00:00:00:02",
                "device": "10.0.0.2",
                "ips": ["10.0.0.2"],
                "cls": "call",
                "owner": "alice",
                "reason": "",
                "granted_at": now - 60,
                "expires_at": old_exp,
            }
        ],
    )
    orig_save = api.save

    def failing_save(p, o):
        if p == api.LEASES:
            raise OSError("disk full")
        return orig_save(p, o)

    monkeypatch.setattr(api, "save", failing_save)
    fake_sh.calls.clear()
    c = TestClient(api.app, raise_server_exceptions=False)
    r = c.put("/v1/intents/02:00:00:00:00:02", json={"owner": "alice", "ttl": 3600}, headers=AUTH)
    assert r.status_code >= 500

    leases = api.load(api.LEASES, [])
    assert len(leases) == 1 and leases[0]["expires_at"] == pytest.approx(old_exp)

    nft_texts = [f"{cmd}\n{inp or ''}" for cmd, inp in fake_sh.calls if cmd.startswith("nft")]
    renew_idx = next(i for i, t in enumerate(nft_texts) if "add element" in t and "3599s" in t)
    later = "\n".join(nft_texts[renew_idx + 1 :])
    m = re.search(r"add\s+element\b[^\n]*10\.0\.0\.2\s+timeout\s+(\d+)s", later)
    assert m is not None and 0 < int(m.group(1)) <= 120


def _drain_ctl(monkeypatch, state_dir):
    key, flow = _call_flow(10, 40002, 0.1, 2.0, 100.0)
    c = _heur_ctl(monkeypatch, {key: flow})
    c.a.safe_dl, c.a.safe_ul = 3.0, 1.0
    c.est = {
        "dl": SimpleNamespace(rate=20.0, state="DRAIN", c_est=20.0,
                              tick=lambda *_: (6.0, "bloat_fast_down")),
        "ul": SimpleNamespace(rate=10.0, state="DRAIN", c_est=10.0,
                              tick=lambda *_: (4.0, "bloat_fast_down")),
    }
    c.dev, c.last_action = {"dl": "lan0", "ul": "wan0"}, {"dl": 0, "ul": 0}
    c.fsm, c.autorate = "STEADY", True
    c.classify(100.0)
    assert flow["tin"] == 4
    return c, flow


def test_review_drain_cut_waits_for_marks_and_retries(monkeypatch, state_dir):
    c, flow = _drain_ctl(monkeypatch, state_dir)
    calls = []

    def batch(_):
        calls.append("nft")
        if len(calls) == 1:
            raise RuntimeError("nft failed")

    c.enf.nft_batch = batch
    c.enf.set_rate = lambda *_: calls.append("tc")
    c._rate_step("ul", 101.0, 0.0)
    assert not c.vid_on
    calls.clear()
    c._rate_step("dl", 102.0, 0.0)
    assert calls == ["nft"]
    assert not c.vid_on and flow["tin"] == 4 and c.est["dl"].rate == 20.0

    c.est["dl"].tick = lambda *_: (None, "hold")
    c._rate_step("dl", 103.0, 0.0)
    assert calls == ["nft", "nft", "tc"]
    assert c.vid_on and flow["tin"] == 3 and c.est["dl"].rate == 6.0


def test_review_repeated_mark_failures_enter_safe(monkeypatch, state_dir):
    from halo import controller

    c, _ = _drain_ctl(monkeypatch, state_dir)
    calls = []

    def batch(_):
        calls.append("nft")
        raise RuntimeError("nft failed")

    c.enf.nft_batch = batch
    c.enf.set_rate = lambda *_: calls.append("tc")
    monkeypatch.setattr(controller, "safe_state", lambda *_: calls.append("safe"))
    for now in (101.0, 102.0, 103.0):
        c._rate_step("dl", now, 0.0)
    assert calls == ["nft", "nft", "nft", "safe"]
    assert c.fsm == "SAFE" and not c.vid_on and c._pending_cut is None


def test_review_safe_after_tc_failure_cannot_reinstall_marks(monkeypatch, state_dir):
    from halo import controller

    c, _ = _drain_ctl(monkeypatch, state_dir)

    def fail_rate(*_):
        raise RuntimeError("tc failed")

    def safe(*_):
        assert c._tin_lock.locked()
        c.marks.clear()

    c.enf.set_rate = fail_rate
    monkeypatch.setattr(controller, "safe_state", safe)
    c._rate_step("dl", 101.0, 0.0)
    assert c.fsm == "SAFE" and not c.vid_on and not c.autorate
    c._maybe_leave_drain(101.0)
    c.video_to_voice(101.0)
    c.classify(120.0)
    assert c.marks == []


def test_review_drain_exit_waits_for_downlink_headroom(monkeypatch, state_dir):
    c, flow = _drain_ctl(monkeypatch, state_dir)
    assert c.voice_to_video(101.0)
    c.est["dl"].state = c.est["ul"].state = "STEADY"
    c.est["dl"].rate = 8.0
    c._maybe_leave_drain(102.0)
    assert c.vid_on and flow["tin"] == 3

    c.est["dl"].rate = 8.4
    c.est["ul"].state = "DRAIN"
    c._maybe_leave_drain(103.0)
    assert not c.vid_on and flow["tin"] == 4


def test_review_classification_revalidates_after_drain_and_bounds_batches(monkeypatch, state_dir):
    from halo import controller

    c, _ = _drain_ctl(monkeypatch, state_dir)
    inputs = {}
    for n in range(70):
        key, flow = _call_flow(11, 41000 + n, 0.01, 0.01, 101.0)
        inputs[key] = (flow, 4, False, False)
    original = policy.decide_tins
    batches = []
    c.enf.nft_batch = lambda lines: batches.append(lines)

    def decide(flows, ul, dl, draining, now, lim):
        if flows is inputs:
            assert not c._tin_lock.locked()
        return original(flows, ul, dl, draining, now, lim)

    def between_batches(_):
        assert not c._tin_lock.locked()
        if not c.vid_on:
            assert len(batches) == 1
            assert c.voice_to_video(101.0)

    monkeypatch.setattr(policy, "decide_tins", decide)
    monkeypatch.setattr(controller, "time", SimpleNamespace(sleep=between_batches))
    c._update_tins(101.0, inputs=inputs)
    assert c.vid_on and all(item[0]["tin"] == 3 for item in inputs.values())
    assert len(batches) >= 4
    # The drain batch itself is atomic and also moves the previously promoted call.
    assert all(len(lines) <= 64 for lines in batches[:1] + batches[2:])
    assert all(": 0x4" not in line for lines in batches[1:] for line in lines)


def test_review_explicit_video_survives_all_lease_boost_rules():
    from halo.enforcer import nft_table

    rules = nft_table().splitlines()
    boosts = [line for line in rules if "meter lease_" in line]
    assert len(boosts) == 3
    normalize = next(i for i, line in enumerate(rules) if "meta mark 0x203 meta mark set 0x3" in line)
    assert all("meta mark != 0x203" in line and rules.index(line) < normalize for line in boosts)
    assert normalize < next(i for i, line in enumerate(rules) if "ct mark set meta mark" in line)


def test_review_slow_lease_installation_anchors_create_and_renew(client, monkeypatch):
    from halo.enforcer import lease_timeout

    clock = SimpleNamespace(now=100.0, expiry=None)
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: clock.now))

    def install(_mac, _ips, ttl, **_):
        clock.now += 4.0
        clock.expiry = clock.now + lease_timeout(ttl)

    monkeypatch.setattr(api.enf, "add_lease", install)
    monkeypatch.setattr(api.enf, "renew_lease", install)
    r = client.post("/v1/intents", json={"device": "10.0.0.2", "owner": "alice", "ttl": 20}, headers=AUTH)
    assert r.status_code == 201
    assert r.json()["granted_at"] == 104.0 and r.json()["expires_at"] >= clock.expiry

    r = client.put("/v1/intents/02:00:00:00:00:02", json={"owner": "alice", "ttl": 20}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["granted_at"] == 108.0 and r.json()["expires_at"] >= clock.expiry


def test_review_slow_rollback_respects_original_absolute_expiry(monkeypatch):
    from halo.enforcer import lease_timeout

    clock = SimpleNamespace(now=100.0, expiry=None)
    deadline = 120.0
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: clock.now))

    def install(_mac, _ips, ttl, **_):
        clock.now += 4.0
        clock.expiry = clock.now + lease_timeout(ttl)

    monkeypatch.setattr(api.enf, "renew_lease", install)
    api._restore_lease({"lease_id": "02:00:00:00:00:02", "expires_at": deadline}, ["10.0.0.2"], ["10.0.0.3"])
    assert clock.now < clock.expiry <= deadline


def test_review_same_owner_repost_replaces_disjoint_addresses_and_rolls_back(client, monkeypatch):
    mac = "02:00:00:00:00:02"
    body = {"device": "10.0.0.2", "owner": "alice", "ttl": 600}
    first = client.post("/v1/intents", json=body, headers=AUTH)
    assert first.status_code == 201

    monkeypatch.setattr(api, "device_addrs", lambda ip: (mac, [ip]))
    calls = []
    monkeypatch.setattr(api.enf, "renew_lease", lambda mac, ips, ttl, old_ips: calls.append((ips, list(old_ips))))
    body["device"] = "10.0.0.22"
    r = client.post("/v1/intents", json=body, headers=AUTH)
    assert r.status_code == 201
    assert calls == [(["10.0.0.22"], ["10.0.0.2", "fd00::2"])]
    # merge (safe-state): responses carry the runtime flag "enforcing" (gate open); the stored lease record does not
    assert api._lease_registry() == [{k: v for k, v in r.json().items() if k not in ("admitted", "enforcing")}]

    def fail_save(*_):
        raise OSError("disk full")

    monkeypatch.setattr(api, "save", fail_save)
    r = client.post("/v1/intents", json=dict(body, device="10.0.0.23"), headers=AUTH)
    assert r.status_code == 503
    assert calls[1:] == [(["10.0.0.23"], ["10.0.0.22"]), (["10.0.0.22"], ["10.0.0.23"])]
    assert api._lease_registry()[0]["ips"] == ["10.0.0.22"]


def test_review_drain_entry_sets_flag_even_when_call_fits_voice(monkeypatch, state_dir):
    # round3/DESIGN2.md point 4: every download drain cut sets the drain flag and promoted flows ride in Video
    c, flow = _drain_ctl(monkeypatch, state_dir)
    c.enf.set_rate = lambda *_: None
    c.est["dl"].tick = lambda *_: (8.0, "bloat_fast_down")
    c._rate_step("dl", 101.0, 0.0)
    assert c.vid_on and flow["tin"] == 3

    c.est["dl"].tick = lambda *_: (6.0, "drain_refine")
    flow["rate"] = (2.2, 2.0)
    c.classify(102.0)
    assert flow["tin"] == 3 and c.vid_on
    c.marks.clear()
    c._rate_step("dl", 103.0, 0.0)
    assert c.vid_on and c.marks == []
