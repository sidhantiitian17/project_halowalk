import os
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from conftest import FAKE_TOKEN
from halo import api, enforcer, policy
from test_ctl_fastpath import _flow, _heur_ctl
from test_s4_findings import AUTH, NEIGH, _call_flow


@pytest.fixture
def client(fake_sh, state_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "LEASES", os.path.join(state_dir, "leases.json"))
    monkeypatch.setattr(api, "OVR", os.path.join(state_dir, "overrides.json"))
    monkeypatch.setattr(api, "DATA", str(tmp_path / "data"))
    fake_sh.responses[r"^ip neigh show dev lan0"] = NEIGH
    fake_sh.qdisc = {"lan0": {"mbit": 95.0, "opts": ""}, "wan0": {"mbit": 19.0, "opts": ""}}
    return TestClient(api.app)


@pytest.mark.parametrize("why", ["bloat_fast_down", "drain_refine"])
def test_f1_download_drain_cut_without_flows_sets_vid_on_and_promotes_call_to_video(monkeypatch, state_dir, why):
    c = _heur_ctl(monkeypatch, {})
    c.a.safe_dl, c.a.safe_ul = 3.0, 1.0
    c.enf = SimpleNamespace(nft_batch=lambda lines: c.marks.extend(lines), set_rate=lambda dev, val: None)
    c.est = {"dl": SimpleNamespace(rate=20.0, state="DRAIN", c_est=20.0, tick=lambda *_: (6.0, why))}
    c.dev, c.last_action = {"dl": "lan0", "ul": "wan0"}, {"dl": 0.0, "ul": 0.0}
    c.fsm, c.autorate = "STEADY", True

    c._rate_step("dl", 100.0, 15.0)
    assert getattr(c, "vid_on", False) is True

    key, flow = _call_flow(10, 40002, 0.1, 1.0, 101.0)
    c.flows[key] = flow
    c.classify(101.0)
    assert flow["tin"] == 3


def test_f2_cap_demoted_udp_flow_uses_non_be_mark_excluded_from_lease_boost(monkeypatch, state_dir):
    t0 = 100.0
    k4, f4 = _call_flow(10, 40002, 1.0, 0.5, t0)
    k6 = ("udp", "fd00::2", 40003, "2001:db8::1", 3478)
    f6 = _flow(k6, (1000, 1000), now=t0)
    f6["rate"] = (1.0, 0.5)

    c = _heur_ctl(monkeypatch, {k4: f4, k6: f6})
    c.est = {"dl": SimpleNamespace(rate=19.0), "ul": SimpleNamespace(rate=20.0)}
    c.classify(t0)
    assert f4["tin"] == 4 and f6["tin"] == 4

    c.est["ul"].rate = 1.0                      # uplink shrinks: both calls now exceed the Video share
    f4["seen"] = f6["seen"] = t0 + 1.0
    c.classify(t0 + 1.0)                        # starts the grace period
    c.marks.clear()
    t1 = t0 + 1.0 + policy.VOICE_CAP_GRACE_S + 1.0
    f4["seen"] = f6["seen"] = t1
    c.classify(t1)
    assert f4["tin"] == 2 and f6["tin"] == 2

    add4 = [l for l in c.marks if l.startswith("add element") and "10.0.0.10" in l]
    add6 = [l for l in c.marks if l.startswith("add element") and "fd00::2" in l]
    assert add4 and add6
    m4 = re.search(r":\s*(0x[0-9a-fA-F]+)\s*\}$", add4[-1])
    m6 = re.search(r":\s*(0x[0-9a-fA-F]+)\s*\}$", add6[-1])
    assert m4 and m6
    x4 = int(m4.group(1), 16)
    x6 = int(m6.group(1), 16)
    assert x4 != 0x2 and x4 == x6
    x_hex = hex(x4)

    lines = [l.strip() for l in enforcer.nft_table().splitlines()]
    lease_lines = [l for l in lines if "meter lease_" in l]
    assert len(lease_lines) == 3
    for line in lease_lines:
        assert f"meta mark != {x_hex}" in line

    last_lease_idx = max(i for i, l in enumerate(lines) if "meter lease_" in l)
    ct_idx = next(i for i, l in enumerate(lines) if l == "ct mark set meta mark")
    between = lines[last_lease_idx + 1 : ct_idx]
    assert any(re.search(rf"\bmeta mark {re.escape(x_hex)} meta mark set 0x2\b", l) for l in between)

    c.marks.clear()
    k_be = ("udp", "10.0.0.12", 40004, "10.9.0.2", 3478)
    f_be = _flow(k_be, (1000, 1000), now=t1)
    f_be.update(tin=4, mark=4, t_mark=t0)
    ok, _, _, _ = c._commit_tins(t1, {k_be: (f_be, 2, False, False)}, {k_be: (2, False, None, False)}, False, ())
    assert ok
    add_be = [l for l in c.marks if l.startswith("add element") and "10.0.0.12" in l]
    assert add_be
    m_be = re.search(r":\s*(0x[0-9a-fA-F]+)\s*\}$", add_be[-1])
    assert m_be and int(m_be.group(1), 16) == 0x2


def test_f3_aged_out_flow_not_readded_or_counted_on_drain_transition(monkeypatch, state_dir):
    key_old, flow_old = _call_flow(10, 40002, 0.1, 2.0, 100.0)
    c = _heur_ctl(monkeypatch, {key_old: flow_old})
    c.est = {"dl": SimpleNamespace(rate=10.0), "ul": SimpleNamespace(rate=10.0)}
    c.classify(100.0)
    c.classify(111.0)
    c.classify(122.0)

    key_live, flow_live = _call_flow(11, 40003, 0.1, 1.5, 131.0)
    c.flows[key_live] = flow_live
    c.classify(131.0)
    assert key_old not in c.flows

    c.marks.clear()
    assert c.voice_to_video(132.0)
    assert not [l for l in c.marks if l.startswith("add element") and "10.0.0.10" in l]
    assert c.voice_dl == pytest.approx(1.5)

    assert c.video_to_voice(133.0)
    assert c.video_to_voice(133.0 + policy.VOICE_CAP_GRACE_S + 1.0)
    assert flow_live["tin"] == 4


def test_f4_a_steady_below_headroom_stays_in_video_without_cap_demotion(monkeypatch, state_dir):
    """1.5 Mbit/s DL call at rate 5.5 (budget 1.375 < 1.05 * 1.5 = 1.575): vid_on stays True and tin stays 3."""
    key, flow = _call_flow(10, 40002, 0.1, 1.5, 100.0)
    c = _heur_ctl(monkeypatch, {key: flow})
    c.est = {"dl": SimpleNamespace(rate=10.0, state="STEADY"), "ul": SimpleNamespace(rate=10.0, state="STEADY")}
    c.autorate, c.fsm = True, "STEADY"
    c.classify(100.0)
    assert c.voice_to_video(101.0)

    c.est["dl"].rate = 5.5
    t_later = 101.0 + 10 * policy.VOICE_CAP_GRACE_S
    flow["seen"] = t_later
    c._maybe_leave_drain(t_later)
    c.classify(t_later)
    assert c.vid_on is True
    assert flow["tin"] == 3
    assert flow.get("capdem", False) is False


def test_f4_b_decide_tins_without_draining_at_5_5_demotes_after_grace():
    """With draining=False at rate_dl 5.5 (dl_cap 1.375 < 1.5), decide_tins demotes to tin 2 after VOICE_CAP_GRACE_S."""
    key, flow = _call_flow(10, 40002, 0.1, 1.5, 100.0)
    lim = policy.Limits()
    d1 = policy.decide_tins({key: (flow, 4, False, False)}, 10.0, 5.5, False, 100.0, lim)
    _, capdem1, since1, _ = d1[key]
    assert capdem1 is False and since1 == 100.0

    flow["over_since"] = since1
    d2 = policy.decide_tins({key: (flow, 4, False, False)}, 10.0, 5.5, False, 100.0 + policy.VOICE_CAP_GRACE_S, lim)
    tin2, capdem2, _, _ = d2[key]
    assert capdem2 is True and tin2 == 2


def test_f4_c_steady_at_6_5_clears_drain_and_restores_voice(monkeypatch, state_dir):
    """At rate 6.5 (budget 1.625 >= 1.05 * 1.5 = 1.575), vid_on clears and the flow returns to tin 4."""
    key, flow = _call_flow(10, 40002, 0.1, 1.5, 100.0)
    c = _heur_ctl(monkeypatch, {key: flow})
    c.est = {"dl": SimpleNamespace(rate=10.0, state="STEADY"), "ul": SimpleNamespace(rate=10.0, state="STEADY")}
    c.autorate, c.fsm = True, "STEADY"
    c.classify(100.0)
    assert c.voice_to_video(101.0)

    c.est["dl"].rate = 6.5
    c._maybe_leave_drain(102.0)
    assert c.vid_on is False
    assert flow["tin"] == 4


@pytest.mark.xfail(strict=True, reason="F5 known limit (round 5): <1 s window, fails closed; not fixed")
def test_f5_restore_lease_under_1s_reports_rollback_failed(client, fake_sh, monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: clock.now))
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
                "granted_at": 40.0,
                "expires_at": 100.5,
            }
        ],
    )
    orig_save = api.save

    def failing_save(p, o):
        if p == api.LEASES:
            raise OSError("disk full")
        return orig_save(p, o)

    monkeypatch.setattr(api, "save", failing_save)
    c = TestClient(api.app, raise_server_exceptions=False)
    r = c.put("/v1/intents/02:00:00:00:00:02", json={"owner": "alice", "ttl": 3600}, headers=AUTH)
    assert r.status_code == 503
    reasons = r.json()["reasons"]
    assert any("registry_write_failed" in x for x in reasons)
    assert any("rollback_failed" in x for x in reasons)


def test_f5_del_lease_falls_back_to_destroy_when_delete_fails(fake_sh):
    fake_sh.fail = r"^nft delete element"
    api.enf.del_lease("02:00:00:00:00:02", ["10.0.0.2"])
    assert any(c.startswith("nft delete element") for c in fake_sh.cmds())
    assert any("destroy element inet halo intent_mac" in (inp or "") for _, inp in fake_sh.calls)
