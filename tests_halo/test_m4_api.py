"""M4 intent / override / policy API (halo/api.py) via FastAPI TestClient.

All nft/tc/ip calls go to the FakeKernel (conftest); state files go to a per-test STATE_DIR;
override training labels go to a tmp DATA dir (never into the repo).
"""
import json, os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from conftest import FAKE_TOKEN  # noqa: E402
from halo import api  # noqa: E402

NEIGH = ("10.0.0.2 lladdr 02:00:00:00:00:02 REACHABLE\n"
         "fd00::2 lladdr 02:00:00:00:00:02 STALE\n"
         "fe80::2 lladdr 02:00:00:00:00:02 STALE\n"
         "10.0.0.3 lladdr 02:00:00:00:00:03 REACHABLE\n")
AUTH = {"Authorization": "Bearer " + FAKE_TOKEN}


@pytest.fixture
def client(fake_sh, state_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "LEASES", os.path.join(state_dir, "leases.json"))
    monkeypatch.setattr(api, "OVR", os.path.join(state_dir, "overrides.json"))
    monkeypatch.setattr(api, "DATA", str(tmp_path / "data"))
    fake_sh.responses[r"^ip neigh show dev lan0"] = NEIGH
    fake_sh.qdisc = {"lan0": {"mbit": 95.0, "opts": ""}, "wan0": {"mbit": 19.0, "opts": ""}}
    return TestClient(api.app)


def test_token_comes_from_env_and_is_fictitious():
    assert api.TOKEN == FAKE_TOKEN and "EXAMPLE" in api.TOKEN


# --------------------------------------------------------------------------- auth
@pytest.mark.parametrize("method,path,body", [
    ("post", "/v1/intents", {"device": "10.0.0.2"}),
    ("get", "/v1/intents", None),
    ("delete", "/v1/intents/02:00:00:00:00:02", None),
    ("post", "/v1/overrides", {"device": "10.0.0.2", "cls": "bulk"}),
    ("get", "/v1/flows", None),
    ("post", "/v1/policy", {"rate_dl": 50}),
    ("get", "/v1/state", None),
])
@pytest.mark.parametrize("hdr", [None, {"Authorization": "Bearer wrong"}, {"Authorization": FAKE_TOKEN},
                                 {"Authorization": "Basic " + FAKE_TOKEN}])
def test_auth_required(client, fake_sh, method, path, body, hdr):
    kw = {"headers": hdr} if hdr else {}
    if body is not None:
        kw["json"] = body
    r = getattr(client, method)(path, **kw)
    assert r.status_code == 401
    assert not any(c.startswith("nft") for c in fake_sh.cmds())       # nothing reached the data plane


def test_auth_fails_closed_without_configured_token(client, monkeypatch):
    monkeypatch.setattr(api, "TOKEN", "")
    assert client.get("/v1/flows", headers={"Authorization": "Bearer "}).status_code == 401


def test_health_is_public(client):
    r = client.get("/v1/health")
    assert r.status_code == 200 and set(r.json()) == {"controller_heartbeat_age_s", "safe_state"}


# --------------------------------------------------------------------------- intents
def test_intent_admitted_writes_kernel_lease(client, fake_sh, state_dir):
    r = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2", "cls": "call", "ttl": 600, "owner": "alice"})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["admitted"] and j["lease_id"] == "02:00:00:00:00:02"
    assert j["ips"] == ["10.0.0.2", "fd00::2"]                         # link-local excluded
    batch = [i for c, i in fake_sh.calls if c == "nft -f -"][-1]
    assert "add element inet halo intent_mac { 02:00:00:00:00:02 timeout 599s }" in batch
    assert "intent_v4 { 10.0.0.2 timeout 599s }" in batch and "intent_v6 { fd00::2 timeout 599s }" in batch
    assert json.load(open(api.LEASES))[0]["owner"] == "alice"


@pytest.mark.parametrize("ttl", [0, -5, 7201, 86400])
def test_intent_ttl_cap(client, fake_sh, ttl):
    r = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2", "ttl": ttl})
    assert r.status_code == 409
    assert any(x.startswith("ttl_out_of_bounds") for x in r.json()["reasons"])
    assert not fake_sh.matching(r"^nft")


def test_intent_ttl_at_cap_ok(client):
    assert client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2", "ttl": 7200}).status_code == 201


@pytest.mark.parametrize("body", [{}, {"device": "10.0.0.2", "ttl": "forever"}, {"device": ["x"]},
                                  {"device": "10.0.0.2", "ttl": 1.5}])
def test_intent_input_validation(client, body):
    assert client.post("/v1/intents", headers=AUTH, json=body).status_code == 422


def test_intent_non_interactive_class_rejected(client):
    r = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2", "cls": "bulk"})
    assert r.status_code == 409 and "only_interactive_boost" in r.json()["reasons"]


def test_intent_unknown_device_404(client):
    r = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.99"})
    assert r.status_code == 404


def test_intent_one_per_owner_and_max_leases(client):
    assert client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2", "owner": "a"}).status_code == 201
    r = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.3", "owner": "a"})
    assert r.status_code == 409 and "owner_quota" in r.json()["reasons"]
    assert client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.3", "owner": "b"}).status_code == 201
    r = client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.3", "owner": "c"})
    assert r.status_code == 409 and "max_concurrent_leases(2)" in r.json()["reasons"]


def test_intent_list_and_revoke(client, fake_sh):
    client.post("/v1/intents", headers=AUTH, json={"device": "10.0.0.2"})
    j = client.get("/v1/intents", headers=AUTH).json()
    assert j["kernel"] and len(j["registry"]) == 1
    r = client.delete("/v1/intents/02:00:00:00:00:02", headers=AUTH)
    assert r.status_code == 200
    assert "nft delete element inet halo intent_mac { 02:00:00:00:00:02 }" in fake_sh.cmds()
    assert "nft delete element inet halo intent_v4 { 10.0.0.2 }" in fake_sh.cmds()
    assert json.load(open(api.LEASES)) == []


# --------------------------------------------------------------------------- overrides
def test_override_flow(client, fake_sh, tmp_path):
    r = client.post("/v1/overrides", headers=AUTH,
                    json={"flow": ["udp", "10.0.0.2", 5000, "198.51.100.1", 443], "cls": "bulk", "ttl": 120})
    assert r.status_code == 200, r.text
    assert r.json()["tin"] == "Bulk" and r.json()["applied"]
    assert "destroy element inet halo flow4 { udp . 10.0.0.2 . 5000 . 198.51.100.1 . 443 }" in fake_sh.inputs()[-1]   # one atomic replace
    assert "flow4 { udp . 10.0.0.2 . 5000 . 198.51.100.1 . 443 timeout 120s : 0x1 }" in fake_sh.inputs()[-1]
    ov = json.load(open(api.OVR))
    assert ov["udp|10.0.0.2|5000|198.51.100.1|443"]["cls"] == "bulk"
    labels = (tmp_path / "data" / "override_labels.jsonl").read_text().splitlines()
    assert json.loads(labels[-1])["cls"] == "bulk"                     # kept as a training label


def test_override_device(client, fake_sh):
    r = client.post("/v1/overrides", headers=AUTH, json={"device": "10.0.0.2", "cls": "call", "ttl": 60})
    assert r.status_code == 200 and r.json()["tin"] == "Voice"
    assert "dev4 { 10.0.0.2 timeout 60s : 0x4 }" in fake_sh.inputs()[-1]


@pytest.mark.parametrize("body", [{"device": "10.0.0.2", "cls": "vip"}, {"cls": "bulk"}, {"device": "10.0.0.2"}])
def test_override_validation(client, fake_sh, body):
    assert client.post("/v1/overrides", headers=AUTH, json=body).status_code == 422
    assert not fake_sh.matching(r"^nft")


@pytest.fixture
def scoped_client(client, fake_sh, monkeypatch):
    names = ("alice", "bob", "charlie", "operator")
    monkeypatch.setattr(api, "PRINCIPALS", {f"test-{name}": name for name in names})
    monkeypatch.setattr(api, "ADMINS", {"operator"})
    monkeypatch.setattr(api, "_override_renewals", {})
    fake_sh.responses[r"^ip neigh show dev lan0"] = (
        NEIGH + "fd00::22 lladdr 02:00:00:00:00:02 STALE\n"
    )
    return client


def _headers(principal):
    return {"Authorization": f"Bearer test-{principal}"}


def _override(client, principal, **request):
    return client.post("/v1/overrides", headers=_headers(principal), json=request)


def _intent(client, principal, device):
    return client.post("/v1/intents", headers=_headers(principal), json={"device": device, "owner": principal})


@pytest.mark.parametrize("ttl", [-1, 0, api.lim.max_lease_ttl + 1])
def test_override_ttl_out_of_bounds(client, fake_sh, ttl):
    result = client.post("/v1/overrides", headers=AUTH, json={"device": "10.0.0.2", "cls": "call", "ttl": ttl})
    assert result.status_code == 422
    assert not fake_sh.matching(r"^nft")


def test_override_renewal_resets_deadline_and_shares_rate_limit(scoped_client, monkeypatch):
    clock = SimpleNamespace(wall=1000.0, mono=100.0)
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: clock.wall, monotonic=lambda: clock.mono))
    ttl = api.lim.max_lease_ttl
    # Use two independently authorized operators to exercise the quota-neutral
    # renewal throttle even though named non-admin overrides now require a lease.
    monkeypatch.setattr(api, "ADMINS", {"alice", "bob"})
    req = {"device": "10.0.0.2", "cls": "call", "ttl": ttl}
    assert _override(scoped_client, "alice", **{**req, "ttl": 1}).json()["expires_at"] == clock.wall + 1
    flow = {"flow": ["udp", "10.0.0.2", 5000, "198.51.100.1", 443], "cls": "other", "ttl": 10}
    assert _override(scoped_client, "alice", **flow).status_code == 200
    clock.wall += 0.25
    clock.mono += 0.25
    renewed = _override(scoped_client, "alice", **req)
    assert renewed.status_code == 200
    assert renewed.json()["expires_at"] == clock.wall + ttl
    assert _override(scoped_client, "alice", **flow).status_code == 429
    assert _override(scoped_client, "alice", **req).status_code == 429
    other = {"device": "10.0.0.3", "cls": "other", "ttl": 10}
    assert _override(scoped_client, "bob", **other).status_code == 200
    assert _override(scoped_client, "bob", **other).status_code == 200
    clock.wall += api.lim.min_action_gap
    clock.mono += api.lim.min_action_gap
    assert _override(scoped_client, "alice", **flow).status_code == 200


def test_priority_quota_and_concurrency_shared_in_both_directions(scoped_client, monkeypatch):
    monkeypatch.setattr(api, "ADMINS", {"alice", "bob", "charlie"})
    assert _intent(scoped_client, "alice", "10.0.0.2").status_code == 201
    request = {"device": "10.0.0.3", "cls": "call"}
    result = _override(scoped_client, "alice", **request)
    assert result.status_code == 409 and "owner_quota" in result.json()["reasons"]
    assert _override(scoped_client, "bob", **request).status_code == 200

    flow = {"flow": ["udp", "10.0.0.99", 5000, "198.51.100.1", 443], "cls": "streaming"}
    result = _override(scoped_client, "charlie", **flow)
    assert result.status_code == 409 and "max_concurrent_leases(2)" in result.json()["reasons"]
    result = _intent(scoped_client, "charlie", "10.0.0.2")
    assert result.status_code == 409 and "max_concurrent_leases(2)" in result.json()["reasons"]
    assert scoped_client.delete("/v1/intents/02:00:00:00:00:02", headers=_headers("alice")).status_code == 200
    result = _intent(scoped_client, "bob", "10.0.0.3")
    assert result.status_code == 409 and "owner_quota" in result.json()["reasons"]
    assert _intent(scoped_client, "charlie", "10.0.0.2").status_code == 201


@pytest.mark.parametrize("direction,interface,boundary", [("ul", "wan0", 16), ("dl", "lan0", 32)])
def test_named_override_cannot_reserve_above_directional_budget(scoped_client, fake_sh, direction, interface, boundary):
    assert _intent(scoped_client, "alice", "10.0.0.2").status_code == 201
    fake_sh.qdisc[interface]["mbit"] = boundary - 0.1
    fake_sh.calls.clear()
    request = {"device": "10.0.0.3", "cls": "gaming"}
    result = _override(scoped_client, "operator", **request)
    assert result.status_code == 409 and result.json()["reasons"] == [f"priority_budget_{direction}"]
    assert not fake_sh.matching(r"^nft")
    fake_sh.qdisc[interface]["mbit"] = boundary
    assert _override(scoped_client, "operator", **request).status_code == 200


@pytest.mark.parametrize("target", [
    {"device": "10.0.0.2"},
    {"device": "fd00:0::22"},
    {"flow": ["udp", "fd00:0::2", 5000, "2001:db8::1", 443]},
])
def test_override_rejects_foreign_lease_including_address_aliases(scoped_client, fake_sh, target):
    assert _intent(scoped_client, "alice", "10.0.0.2").status_code == 201
    fake_sh.calls.clear()
    result = _override(scoped_client, "bob", **target, cls="bulk")
    assert result.status_code == 409 and result.json()["detail"] == "device_already_leased"
    assert not fake_sh.matching(r"^nft")
    assert _override(scoped_client, "alice", **target, cls="bulk").status_code == 200
    assert _override(scoped_client, "operator", **target, cls="bulk").status_code == 409


@pytest.mark.parametrize("target", [
    {"device": "10.0.0.3"},
    {"flow": ["udp", "10.0.0.3", 5000, "198.51.100.1", 443]},
])
def test_named_bulk_override_needs_ownership_or_admin(scoped_client, fake_sh, target):
    result = _override(scoped_client, "alice", **target, cls="bulk")
    assert result.status_code == 403 and result.json()["detail"] == "admin_required"
    assert not fake_sh.matching(r"^nft")
    assert _override(scoped_client, "operator", **target, cls="bulk").status_code == 200


@pytest.mark.parametrize("cls", api.policy.CLASSES)
@pytest.mark.parametrize("target", [
    {"device": "fe80:0::2"},
    {"flow": ["udp", "fd00:0::2", 5000, "2001:db8::1", 443]},
])
def test_unleased_override_cannot_block_future_lease(scoped_client, fake_sh, target, cls):
    assert _override(scoped_client, "alice", **target, cls=cls).status_code == 403
    assert not fake_sh.matching(r"^nft")
    assert not os.path.exists(api.OVR)
    assert _intent(scoped_client, "bob", "10.0.0.2").status_code == 201


@pytest.mark.parametrize("first,second", [
    ("fd00::22", "udp|fd00::2|5000|2001:db8::1|443"),
    ("02:00:00:00:00:02", "udp|fd00::2|5000|2001:db8::1|443"),
    ("udp|fd00::2|5000|2001:db8::1|443", "10.0.0.2"),
])
def test_foreign_intersecting_override_scopes(scoped_client, fake_sh, first, second):
    # Existing registry keys may include a MAC or a different IP of the device.
    assert _intent(scoped_client, "alice", "10.0.0.2").status_code == 201
    fake_sh.calls.clear()
    clock = api.time.time()
    api.save(api.OVR, {first: {"owner": "bob", "cls": "other", "until": clock + 50}})
    target = {"flow": second.split("|")} if "|" in second else {"device": second}
    result = _override(scoped_client, "alice", **target, cls="other")
    assert result.status_code == 409
    assert result.json()["detail"] == "override_owned_by_another_principal"
    assert not fake_sh.matching(r"^nft")
    api.save(api.OVR, {first: {"owner": "bob", "cls": "other", "until": clock}})
    assert _override(scoped_client, "alice", **target, cls="other").status_code == 200


def test_concurrent_intersecting_overrides_admit_only_one(scoped_client, fake_sh, monkeypatch):
    monkeypatch.setattr(api, "ADMINS", {"alice", "bob"})
    ready = Barrier(2)

    def request(principal, target):
        ready.wait(timeout=5)
        return _override(scoped_client, principal, **target, cls="other")

    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(request, "alice", {"device": "10.0.0.2"})
        b = pool.submit(request, "bob", {"flow": ["udp", "10.0.0.2", 5000, "198.51.100.1", 443]})
        assert sorted((a.result().status_code, b.result().status_code)) == [200, 409]
    assert len(api.load(api.OVR, {})) == 1
    assert len(fake_sh.inputs()) == 1


@pytest.mark.parametrize("action", ["expire", "revoke", "shorten", "repost"])
def test_override_follows_authorizing_lease(scoped_client, monkeypatch, fake_sh, action):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(api.time, "time", lambda: clock.now)
    request = {"device": "10.0.0.2", "owner": "alice", "ttl": 60}
    lease = scoped_client.post("/v1/intents", headers=_headers("alice"), json=request).json()
    target = f"/v1/intents/{lease['lease_id']}"
    clock.now += 10
    flow = ["udp", "fd00::2", 5000, "2001:db8::1", 443]
    for scope in ({"device": "fd00::2"}, {"flow": flow}):
        result = _override(scoped_client, "alice", **scope, cls="other", ttl=7200)
        assert result.status_code == 200, result.text
        assert result.json()["expires_at"] == lease["expires_at"]
        assert "timeout 50000ms" in fake_sh.inputs()[-1]
    assert all(record["lease_id"] == lease["lease_id"] for record in api.load(api.OVR, {}).values())
    if action == "expire":
        clock.now = lease["expires_at"]
        assert not api._active_overrides(clock.now)
        assert _intent(scoped_client, "bob", "10.0.0.2").status_code == 201
        return
    fake_sh.responses[r"^nft -j -nn list map inet halo flow_dev6"] = json.dumps({"nftables": [
        {"map": {"elem": [
            [{"elem": {"val": {"concat": [17, "fd00::2", 5000, "2001:db8::1", 443]}, "timeout": 5}}, 515],
            [{"elem": {"val": {"concat": [17, "fd00::3", 5000, "2001:db8::1", 443]}, "timeout": 5}}, 515],
        ]}},
    ]})
    if action == "revoke":
        assert scoped_client.delete(target, headers=_headers("alice")).status_code == 200
    elif action == "shorten":
        assert scoped_client.put(target, headers=_headers("alice"), json={"owner": "alice", "ttl": 5}).status_code == 200
    else:
        assert scoped_client.post("/v1/intents", headers=_headers("alice"), json={**request, "ttl": 5}).status_code == 201
    assert api.load(api.OVR, {}) == {}
    assert "destroy element inet halo dev6 { fd00::2 }" in fake_sh.inputs()[-1]
    assert "destroy element inet halo flow6 { udp . fd00::2 . 5000 . 2001:db8::1 . 443 }" in fake_sh.inputs()[-1]
    assert "destroy element inet halo flow_dev6 { 17 . fd00::2 . 5000 . 2001:db8::1 . 443 }" in fake_sh.inputs()[-1]
    assert "fd00::3" not in fake_sh.inputs()[-1]
    if action == "revoke":
        assert _intent(scoped_client, "bob", "10.0.0.2").status_code == 201


@pytest.mark.parametrize("override_owner, expected", [("bob", 409), ("alice", 200)])
def test_renew_lease_checks_override_on_new_alias(scoped_client, fake_sh, override_owner, expected):
    flow = ["udp", "fd00::42", 5000, "2001:db8::1", 443]
    # Simulate a pre-W34 registry entry, with the IPv6 neighbor learned later.
    api.save(api.OVR, {"|".join(map(str, flow)): {"cls": "other", "owner": override_owner,
                                               "until": api.time.time() + 60}})
    grant = _intent(scoped_client, "alice", "10.0.0.2").json()
    assert grant["admitted"] and "fd00::42" not in grant["ips"]
    fake_sh.responses[r"^ip neigh show dev lan0"] += "fd00::42 lladdr 02:00:00:00:00:02 STALE\n"
    fake_sh.calls.clear()
    result = scoped_client.put(f"/v1/intents/{grant['lease_id']}", headers=_headers("alice"),
                               json={"owner": "alice", "ttl": 600})
    assert result.status_code == expected, result.text
    if expected == 409:
        assert result.json()["reasons"] == ["override_owned_by_another_principal"]
        assert not fake_sh.matching(r"^nft")
        assert "fd00::42" not in api.load(api.LEASES, [])[0]["ips"]
    else:
        assert "fd00::42" in result.json()["ips"]
    assert next(iter(api.load(api.OVR, {}).values()))["owner"] == override_owner


def test_named_override_requires_neighbour_lookup_when_leases_exist(scoped_client, fake_sh):
    assert _intent(scoped_client, "alice", "10.0.0.2").status_code == 201
    fake_sh.calls.clear()
    fake_sh.fail = r"^ip neigh show"
    result = _override(scoped_client, "bob", device="fd00::22", cls="other")
    assert result.status_code == 503 and result.json()["detail"] == "device_ownership_unavailable"
    assert not fake_sh.matching(r"^nft")


def test_named_flow_override_preserves_owner_across_protocol_aliases(scoped_client, monkeypatch):
    monkeypatch.setattr(api, "ADMINS", {"alice", "bob"})
    key = ["udp", "10.0.0.3", 5000, "198.51.100.1", 443]
    assert _override(scoped_client, "alice", flow=key, cls="other").status_code == 200
    replacement = ["17", *key[1:]]
    assert _override(scoped_client, "bob", flow=replacement, cls="other").status_code == 409


def test_override_registry_failure_rolls_back_new_mark(scoped_client, monkeypatch, fake_sh):
    def fail_save(*_):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(api, "save", fail_save)
    result = _override(scoped_client, "operator", device="10.0.0.2", cls="call")
    assert result.status_code == 503
    assert result.json()["detail"] == "override_registry_write_failed"
    assert fake_sh.inputs()[-1] == "destroy element inet halo dev4 { 10.0.0.2 }\n"
    assert not os.path.exists(api.OVR)


# --------------------------------------------------------------------------- policy push / state / metrics
def test_only_admin_can_push_policy_with_multiple_principals(scoped_client, state_dir):
    path = os.path.join(state_dir, "txn_request.json")
    request = {"rate_dl": 50.0}
    assert scoped_client.post("/v1/policy", headers=_headers("alice"), json=request).status_code == 403
    assert not os.path.exists(path)
    assert scoped_client.post("/v1/policy", headers=_headers("operator"), json=request).status_code == 202
    with open(path) as f:
        assert json.load(f) == request


def test_sole_named_policy_principal_still_needs_admin(scoped_client, monkeypatch):
    monkeypatch.setattr(api, "PRINCIPALS", {"test-alice": "alice"})
    headers = _headers("alice")
    assert scoped_client.post("/v1/policy", headers=headers, json={"rate_dl": 50}).status_code == 403
    monkeypatch.setattr(api, "ADMINS", {"alice"})
    assert scoped_client.post("/v1/policy", headers=headers, json={"rate_dl": 50}).status_code == 202


def test_policy_valid_queues_transaction(client, state_dir):
    r = client.post("/v1/policy", headers=AUTH, json={"rate_dl": 50.0, "promote_p": 0.95})
    assert r.status_code == 202
    assert json.load(open(os.path.join(state_dir, "txn_request.json"))) == {"rate_dl": 50.0, "promote_p": 0.95}


@pytest.mark.parametrize("body,reason", [({"rate_dl": 500}, "rate_dl_out_of_bounds"),
                                         ({"tin_mode": "besteffort"}, "tin_mode_must_be_diffserv4"),
                                         ({"promote_p": 0.1}, "promote_p_out_of_bounds")])
def test_policy_shield_rejects(client, state_dir, body, reason):
    r = client.post("/v1/policy", headers=AUTH, json=body)
    assert r.status_code == 409 and any(x.startswith(reason) for x in r.json()["reasons"])
    assert not os.path.exists(os.path.join(state_dir, "txn_request.json"))


def test_policy_unknown_fields_never_reach_transaction(client, state_dir):
    client.post("/v1/policy", headers=AUTH, json={"rate_dl": 50.0, "max_up_step": 9})
    req = json.load(open(os.path.join(state_dir, "txn_request.json")))
    assert "max_up_step" not in req


def test_state_and_metrics(client):
    s = client.get("/v1/state", headers=AUTH).json()
    assert s["rate_dl"] == pytest.approx(95.0) and s["rate_ul"] == pytest.approx(19.0)
    m = client.get("/metrics").text
    assert 'halo_shaper_rate_mbit{dir="download"} 95.000' in m
    assert 'halo_tin_drops{dir="upload",tin="voice"} 3' in m
