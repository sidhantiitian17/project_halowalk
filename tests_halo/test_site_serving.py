"""The gateway also serves the explainer site at / when it has been built (HALO_SITE_DIR)."""
import importlib

import pytest
from fastapi.testclient import TestClient


def make(monkeypatch, tmp_path, built=True):
    site = tmp_path / "site"
    if built:
        (site / "media").mkdir(parents=True)
        (site / "index.html").write_text("<!doctype html><title>explainer</title>")
        (site / "media" / "a.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
        (site / ".secret").write_text("x")
        (tmp_path / "outside.html").write_text("no")
    monkeypatch.setenv("HALO_SITE_DIR", str(site))
    monkeypatch.setenv("HALO_API_TOKEN", "EXAMPLE-NOT-A-SECRET-0000")
    monkeypatch.setenv("HALO_STATE", str(tmp_path / "state"))
    import halo.api as mod
    return TestClient(importlib.reload(mod).app)


def test_root_serves_explainer_with_its_policy(monkeypatch, tmp_path):
    c = make(monkeypatch, tmp_path)
    r = c.get("/")
    assert r.status_code == 200 and "explainer" in r.text
    csp = r.headers["content-security-policy"]
    assert "media-src 'self'" in csp and "'unsafe-eval'" not in csp.replace("'wasm-unsafe-eval'", "")
    assert "frame-ancestors 'none'" in csp
    v = c.get("/media/a.mp4")
    assert v.status_code == 200 and v.headers["content-type"] == "video/mp4"


def test_root_redirects_to_dashboard_when_not_built(monkeypatch, tmp_path):
    c = make(monkeypatch, tmp_path, built=False)
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/ui/"


@pytest.mark.parametrize("path", ["/.secret", "/../outside.html", "/%2e%2e/outside.html", "/media/../../outside.html", "/missing.js"])
def test_no_traversal_hidden_or_missing_files(monkeypatch, tmp_path, path):
    c = make(monkeypatch, tmp_path)
    assert c.get(path).status_code == 404


def test_api_and_dashboard_routes_still_take_precedence(monkeypatch, tmp_path):
    c = make(monkeypatch, tmp_path)
    assert c.post("/v1/intents/parse", json={"text": "boost my call"}).status_code == 401
    assert c.get("/v1/health").headers["content-type"].startswith("application/json")
    assert "default-src 'none'; script-src 'self';" in c.get("/ui/").headers["content-security-policy"]
