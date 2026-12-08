"""GET /v1/session: automatic dashboard sign-in only for a browser on the gateway machine itself."""
import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("HALO_API_TOKEN", "EXAMPLE-NOT-A-SECRET-0000")
    monkeypatch.delenv("HALO_API_TOKENS", raising=False)
    monkeypatch.setenv("HALO_DASHBOARD_AUTOLOGIN", "1")
    monkeypatch.setenv("HALO_STATE", str(tmp_path / "state"))
    import halo.api as mod
    return importlib.reload(mod)


def client(api, peer, host_header, server=("127.0.0.1", 8080)):
    c = TestClient(api.app, client=(peer, 50000))
    c.headers["host"] = host_header
    # TestClient's server address follows the base URL; pin it to the address the socket was bound to
    c.base_url = c.base_url.copy_with(host=server[0], port=server[1])
    return c


def test_loopback_browser_gets_the_token(api):
    r = client(api, "127.0.0.1", "127.0.0.1:8080").get("/v1/session")
    assert r.status_code == 200 and r.json() == {"token": "EXAMPLE-NOT-A-SECRET-0000"}
    assert r.headers["cache-control"] == "no-store"
    r = client(api, "127.0.0.1", "localhost:8080").get("/v1/session")
    assert r.status_code == 200


def test_same_lan_address_browser_gets_the_token(api):
    r = client(api, "192.0.2.10", "192.0.2.10:8080", server=("192.0.2.10", 8080)).get("/v1/session")
    assert r.status_code == 200


def test_other_lan_device_is_refused(api):
    r = client(api, "192.0.2.20", "192.0.2.10:8080", server=("192.0.2.10", 8080)).get("/v1/session")
    assert r.status_code == 403


def test_dns_rebinding_host_is_refused(api):
    r = client(api, "127.0.0.1", "evil.example:8080").get("/v1/session")
    assert r.status_code == 403


def test_named_principals_never_hand_out_tokens(monkeypatch, api):
    monkeypatch.setenv("HALO_API_TOKENS", "operator:EXAMPLE-OPERATOR-TOKEN")
    import halo.api as mod
    mod = importlib.reload(mod)
    r = client(mod, "127.0.0.1", "127.0.0.1:8080").get("/v1/session")
    assert r.status_code == 404


def test_token_still_required_on_protected_endpoints(api):
    c = client(api, "127.0.0.1", "127.0.0.1:8080")
    assert c.post("/v1/intents/parse", json={"text": "boost my call"}).status_code == 401


def test_off_by_default(monkeypatch, api):
    monkeypatch.delenv("HALO_DASHBOARD_AUTOLOGIN")
    import halo.api as mod
    mod = importlib.reload(mod)
    assert client(mod, "127.0.0.1", "127.0.0.1:8080").get("/v1/session").status_code == 404


def test_refused_behind_a_proxy(api):
    c = client(api, "127.0.0.1", "127.0.0.1:8080")
    for h in ("X-Forwarded-For", "Forwarded", "X-Real-IP"):
        assert c.get("/v1/session", headers={h: "198.51.100.7"}).status_code == 403
