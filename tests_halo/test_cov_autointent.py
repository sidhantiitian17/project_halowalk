"""halo/autointent.py: config validation, HTTP client, state-file readers, refusal paths and the service loop."""
import io
import json
import os
import urllib.error

import pytest

from halo import autointent
from halo.autointent import AutoConfig, AutoIntent, HttpApi

MAC = "02:00:00:00:00:02"
DEV = {"10.0.0.2": (MAC, "Rahul laptop")}


def flow(ip="10.0.0.2", cls="call", p=0.96, rate=1.5):
    return {"key": ["udp", ip, 5000, "198.51.100.1", 443], "cls": cls, "p": p, "abstain": False, "rate_dn": rate,
            "override": None}


class ScriptApi:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r


OK = (201, {"admitted": True, "lease_id": MAC, "expires_at": 10_000.0})


def drive(auto, seconds, flows, start=0.0, **kw):
    out = []
    for i in range(int(seconds)):
        out += auto.tick(flows, DEV, now=start + i, **kw)
    return out


# ------------------------------------------------------------------ config
@pytest.mark.parametrize("kw", [
    {"classes": ()}, {"classes": ("bulk",)}, {"classes": ("call", "streaming")},
    {"min_conf": 0.5}, {"min_conf": 1.01},
    {"min_s": -1}, {"persist_grace_s": 0}, {"gap_s": -0.1}, {"backoff_s": -1},
    {"ttl_s": 0}, {"ttl_s": 7201},
    {"renew_frac": 0}, {"renew_frac": 1},
    {"max_rate_mbit": 0},
])
def test_invalid_config_is_rejected(kw):
    with pytest.raises(ValueError):
        AutoConfig(**kw)


def test_valid_config_normalises_classes_to_tuple():
    assert AutoConfig(classes=["call", "gaming"]).classes == ("call", "gaming")


# ------------------------------------------------------------------ HTTP client
class Resp:
    def __init__(self, status, body):
        self.status, self._b = status, body

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_http_api_sends_bearer_token_and_json_body(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen.update(url=req.full_url, method=req.get_method(), data=req.data, timeout=timeout,
                    auth=req.get_header("Authorization"), ctype=req.get_header("Content-type"))
        return Resp(201, b'{"admitted": true}')
    monkeypatch.setattr(autointent.urllib.request, "urlopen", fake_urlopen)
    api = HttpApi("http://gw:8080/", "tok", timeout=1.5)
    assert api.request("POST", "/v1/intents", {"a": 1}) == (201, {"admitted": True})
    assert seen == {"url": "http://gw:8080/v1/intents", "method": "POST", "data": b'{"a": 1}', "timeout": 1.5,
                    "auth": "Bearer tok", "ctype": "application/json"}


def test_http_api_empty_body_and_no_payload(monkeypatch):
    seen = {}
    monkeypatch.setattr(autointent.urllib.request, "urlopen",
                        lambda req, timeout: seen.setdefault("data", req.data) is None and Resp(200, b""))
    assert HttpApi("http://gw", "t").request("GET", "/v1/devices") == (200, {})


def test_http_api_returns_status_and_body_of_http_errors(monkeypatch):
    def raise_http(body):
        def f(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 409, "conflict", {}, io.BytesIO(body))
        return f
    monkeypatch.setattr(autointent.urllib.request, "urlopen", raise_http(b'{"reasons": ["owner_quota"]}'))
    assert HttpApi("http://gw", "t").request("POST", "/x", {}) == (409, {"reasons": ["owner_quota"]})
    monkeypatch.setattr(autointent.urllib.request, "urlopen", raise_http(b"<html>not json"))
    assert HttpApi("http://gw", "t").request("POST", "/x", {}) == (409, {})


def test_http_api_lets_connection_errors_propagate(monkeypatch):
    def refuse(req, timeout):
        raise urllib.error.URLError("refused")
    monkeypatch.setattr(autointent.urllib.request, "urlopen", refuse)
    with pytest.raises(urllib.error.URLError):
        HttpApi("http://gw", "t").request("GET", "/x")


# ------------------------------------------------------------------ detection edge cases
def test_addr_normalises_ipv6_and_rejects_garbage():
    assert autointent._addr("FD00:0:0:0:0:0:0:2") == "fd00::2"
    assert autointent._addr("not-an-ip") is None


@pytest.mark.parametrize("bad", [
    {"key": "udp"}, {"key": ["udp", "10.0.0.2"]}, {"key": ["udp", "bogus", 1, "x", 2]},
    {"p": "high"}, {"p": None}, {"abstain": True}, {"override": "bulk"},
])
def test_malformed_or_overridden_flows_never_qualify(bad):
    auto = AutoIntent(AutoConfig(), ScriptApi(OK))
    f = {**flow(), **bad}
    found, skipped = auto.qualifying([f], DEV)
    assert found == {} and skipped == {}


def test_best_confidence_flow_wins_per_device_and_devices_fall_back_to_ip():
    auto = AutoIntent(AutoConfig(), ScriptApi(OK))
    found, _ = auto.qualifying([flow(p=0.91), flow(p=0.99), flow(ip="10.0.0.9", p=0.95)], DEV)
    assert found[MAC]["p"] == 0.99
    assert found["10.0.0.9"]["ip"] == "10.0.0.9"
    assert auto.qualifying(None, DEV) == ({}, {})


def test_overrate_flow_is_not_reported_when_another_flow_qualifies():
    auto = AutoIntent(AutoConfig(), ScriptApi(OK))
    found, skipped = auto.qualifying([flow(rate=20.0), flow(rate=1.0)], DEV)
    assert MAC in found and skipped == {}


# ------------------------------------------------------------------ refusal and fault paths
def test_refused_request_backs_off_then_retries_after_backoff():
    api = ScriptApi((409, {"reasons": ["owner_quota"]}), OK)
    logs = []
    auto = AutoIntent(AutoConfig(min_s=0, backoff_s=60), api, log=lambda e, **k: logs.append((e, k)))
    assert drive(auto, 1, [flow()]) == [("refused", MAC)]
    assert auto.dev[MAC]["state"] == "BACKOFF"
    assert drive(auto, 30, [flow()], start=1) == [] and len(api.calls) == 1      # nothing during backoff
    acts = drive(auto, 40, [flow()], start=31)
    assert ("requested", MAC) in acts and len(api.calls) == 2
    assert logs[0][0] == "auto_backoff" and logs[0][1]["reasons"] == ["owner_quota"]


@pytest.mark.parametrize("reason", ["auto_suppressed_by_user", "auto_hourly_ceiling"])
def test_user_cooldown_and_hourly_ceiling_use_the_long_backoff(reason):
    api = ScriptApi((429, {"reasons": [reason + ": detail"]}))
    auto = AutoIntent(AutoConfig(min_s=0, backoff_s=10, long_backoff_s=300), api)
    drive(auto, 1, [flow()])
    assert auto.dev[MAC]["until"] == 300.0


def test_refusal_without_reasons_falls_back_to_http_status():
    api = ScriptApi((503, {}))
    auto = AutoIntent(AutoConfig(min_s=0), api)
    drive(auto, 1, [flow()])
    assert auto.dev[MAC]["reasons"] == ["http_503"]


def test_unreachable_api_is_treated_as_a_refusal_not_a_crash():
    api = ScriptApi(ConnectionError("down"))
    auto = AutoIntent(AutoConfig(min_s=0), api)
    assert drive(auto, 1, [flow()]) == [("refused", MAC)]
    assert "api_unreachable: down" in auto.dev[MAC]["reasons"][0]
    assert auto.requests == 1 and auto.faulted is None


def test_renewal_refusal_backs_off_but_keeps_the_existing_lease_deadline():
    api = ScriptApi((201, {"admitted": True, "lease_id": MAC, "expires_at": 100.0}), (409, {"reasons": ["voice_budget"]}))
    auto = AutoIntent(AutoConfig(min_s=0, ttl_s=100, renew_frac=0.5), api)
    acts = drive(auto, 60, [flow()])
    assert acts[0] == ("requested", MAC) and ("refused", MAC) in acts
    assert [c[0] for c in api.calls] == ["POST", "PUT"]
    assert auto.dev[MAC]["state"] == "BACKOFF" and auto.dev[MAC]["expires_at"] == 100.0


def test_renewal_extends_the_deadline_from_the_api_answer():
    api = ScriptApi((201, {"admitted": True, "lease_id": MAC, "expires_at": 100.0}),
                    (200, {"admitted": True, "expires_at": 190.0}))
    auto = AutoIntent(AutoConfig(min_s=0, ttl_s=100, renew_frac=0.5), api)
    acts = drive(auto, 60, [flow()])
    assert ("renewed", MAC) in acts and auto.dev[MAC]["expires_at"] == 190.0


def test_detector_fault_stops_all_further_requests_and_is_logged():
    api, logs = ScriptApi(OK), []
    auto = AutoIntent(AutoConfig(min_s=0), api, log=lambda e, **k: logs.append((e, k)))
    broken = [{"key": ["udp", "10.0.0.2", 1, "x", 2], "cls": "call", "p": 0.99, "rate_dn": 1.0,
               "abstain": False, "override": None}]
    auto.qualifying = lambda *a: (_ for _ in ()).throw(RuntimeError("bug"))
    assert auto.tick(broken, DEV, now=1.0) == [("fault", None)]
    assert auto.faulted and "bug" in auto.faulted and logs[0][0] == "auto_fault"
    assert auto.tick(broken, DEV, now=2.0) == [] and api.calls == []


def test_call_resuming_while_lease_is_in_kernel_returns_to_active_without_new_post():
    api = ScriptApi((201, {"admitted": True, "lease_id": MAC, "expires_at": 1000.0}))
    auto = AutoIntent(AutoConfig(min_s=0, persist_grace_s=3, ttl_s=1000), api)
    drive(auto, 2, [flow()])
    drive(auto, 10, [], start=2)
    assert auto.dev[MAC]["state"] == "ENDED"
    drive(auto, 1, [flow()], start=12)
    assert auto.dev[MAC]["state"] == "ACTIVE" and len(api.calls) == 1


def test_client_hint_is_noted_in_the_request_reason():
    api = ScriptApi(OK)
    auto = AutoIntent(AutoConfig(min_s=0), api)
    drive(auto, 1, [flow()], hints={"10.0.0.2"})
    assert "(client hint present)" in api.calls[0][2]["reason"]


def test_candidate_dropping_out_returns_to_idle_without_requesting():
    api = ScriptApi(OK)
    auto = AutoIntent(AutoConfig(min_s=5), api)
    drive(auto, 2, [flow()])
    drive(auto, 1, [], start=2)
    assert auto.dev[MAC]["state"] == "IDLE" and api.calls == []


# ------------------------------------------------------------------ state-file readers
def write(tmp_path, name, obj):
    (tmp_path / name).write_text(obj if isinstance(obj, str) else json.dumps(obj))


def test_read_flows_accepts_fresh_snapshot_only(tmp_path):
    write(tmp_path, "flows.json", {"t": 100.0, "flows": [flow()]})
    assert autointent.read_flows(str(tmp_path), 105.0) == [flow()]
    assert autointent.read_flows(str(tmp_path), 100.0 + autointent.FLOWS_MAX_AGE_S + 1) == []   # stale
    assert autointent.read_flows(str(tmp_path), 99.0) == []                                      # from the future
    write(tmp_path, "flows.json", {"t": 100.0, "flows": "nope"})
    assert autointent.read_flows(str(tmp_path), 101.0) == []
    write(tmp_path, "flows.json", "{not json")
    assert autointent.read_flows(str(tmp_path), 101.0) == []
    assert autointent.read_flows(str(tmp_path / "missing"), 101.0) == []


def test_read_hints_returns_devices_only_when_fresh_and_wellformed(tmp_path):
    write(tmp_path, "call_hints.json", {"t": 50.0, "devices": ["10.0.0.2", MAC, 7]})
    assert autointent.read_hints(str(tmp_path), 55.0) == {"10.0.0.2", MAC, "7"}
    assert autointent.read_hints(str(tmp_path), 500.0) == set()
    write(tmp_path, "call_hints.json", {"t": 50.0})
    assert autointent.read_hints(str(tmp_path), 55.0) == set()
    assert autointent.read_hints(str(tmp_path / "missing"), 55.0) == set()


def test_device_map_indexes_both_address_families_and_survives_failure():
    body = {"devices": [{"mac": MAC, "label": "Laptop", "ipv4": ["10.0.0.2"], "ipv6": ["FD00:0:0:0:0:0:0:2"]}]}

    class Api:
        def __init__(self, status, body):
            self.r = (status, body)

        def request(self, *a):
            if isinstance(self.r[1], Exception):
                raise self.r[1]
            return self.r
    assert autointent.device_map(Api(200, body)) == {"10.0.0.2": (MAC, "Laptop"), "fd00::2": (MAC, "Laptop")}
    assert autointent.device_map(Api(500, body)) == {}
    assert autointent.device_map(Api(200, RuntimeError("x"))) == {}
    assert autointent.device_map(Api(200, {"devices": [{"ipv4": ["10.0.0.3"], "ipv6": []}]})) == {}   # no mac -> skipped


# ------------------------------------------------------------------ service loop
def test_main_requires_a_token(monkeypatch):
    monkeypatch.delenv("HALO_API_TOKEN", raising=False)
    with pytest.raises(SystemExit) as e:
        autointent.main([])
    assert "HALO_API_TOKEN" in str(e.value)


def test_main_runs_ticks_until_sigterm_and_posts_through_the_api(monkeypatch, tmp_path):
    state, out = tmp_path / "state", tmp_path / "out"
    state.mkdir(), out.mkdir()
    import time as real_time
    t0 = real_time.time()
    (state / "flows.json").write_text(json.dumps({"t": t0, "flows": [flow()]}))
    monkeypatch.setenv("HALO_API_TOKEN", "tok")
    handlers = {}
    monkeypatch.setattr(autointent.signal, "signal", lambda sig, h: handlers.setdefault(sig, h))
    made = []

    class FakeHttp:
        def __init__(self, base, token):
            made.append((base, token))
            self.calls = []

        def request(self, method, path, body=None):
            self.calls.append((method, path))
            if path == "/v1/devices":
                return 200, {"devices": [{"mac": MAC, "label": "L", "ipv4": ["10.0.0.2"], "ipv6": []}]}
            return 201, {"admitted": True, "lease_id": MAC, "expires_at": real_time.time() + 600}
    monkeypatch.setattr(autointent, "HttpApi", FakeHttp)
    sleeps = []

    def fake_sleep(dt):
        sleeps.append(dt)
        if len(sleeps) == 2:
            handlers[autointent.signal.SIGTERM]()           # SIGTERM arrives after the second tick
    monkeypatch.setattr(autointent.time, "sleep", fake_sleep)
    rc = autointent.main(["--api", "http://gw:1", "--state", str(state), "--out", str(out), "--min-s", "0",
                          "--ttl", "120", "--classes", "call"])
    assert rc == 0 and made == [("http://gw:1", "tok")] and len(sleeps) == 2
    assert all(0.05 <= s <= 1.0 for s in sleeps)


def test_main_returns_nonzero_when_the_detector_faulted(monkeypatch, tmp_path):
    monkeypatch.setenv("HALO_API_TOKEN", "tok")
    monkeypatch.setattr(autointent.signal, "signal", lambda *a: None)
    monkeypatch.setattr(autointent, "HttpApi", lambda base, token: type("A", (), {"request": lambda *a: (500, {})})())
    monkeypatch.setattr(autointent.AutoIntent, "qualifying", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(autointent.time, "sleep", lambda dt: None)
    assert autointent.main(["--state", str(tmp_path), "--out", str(tmp_path)]) == 1
    events = [json.loads(l) for l in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert events[0]["event"] == "auto_fault" and "boom" in events[0]["reason"]
