"""Tests for /v1/gateway* endpoints using FastAPI TestClient and FakeKernel (no root, no network)."""

import io
import json
from pathlib import Path
from types import SimpleNamespace
import zipfile

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from conftest import FAKE_TOKEN  # noqa: E402
from halo import api, dashboard_metrics, enforcer  # noqa: E402

AUTH = {"Authorization": "Bearer " + FAKE_TOKEN}
ADMIN_SECRET = "EXAMPLE-ADMIN-TOKEN-0000"


@pytest.fixture
def gw_env(fake_sh, state_dir, tmp_path, monkeypatch):
    ctl = tmp_path / "gw-ctl"
    ctl.mkdir()
    out = tmp_path / "gw-results"
    out.mkdir()
    ctl_out = tmp_path / "ctl-out"
    ctl_out.mkdir()
    psk = tmp_path / "wifi-passphrase-1234"
    psk.write_text("802-11-wireless-security.psk:hunter2demo\n", encoding="utf-8")

    metrics = dashboard_metrics.DashboardMetrics(Path(state_dir), ctl_out, enforcer.Enforcer())
    monkeypatch.setattr(api, "dashboard_metrics", metrics)
    monkeypatch.setattr(api, "ADMIN_TOKEN", ADMIN_SECRET)
    monkeypatch.setenv("HALO_ENVIRONMENT", "live")
    monkeypatch.setenv("HALO_GATEWAY_CTL", str(ctl))
    monkeypatch.setenv("HALO_GATEWAY_MODE_NOW", "halo")
    monkeypatch.setenv("HALO_GATEWAY_RATE_NOW", "100")
    monkeypatch.setenv("HALO_WIFI_SSID", "HALO-Walk-WiFi")
    monkeypatch.setenv("HALO_WIFI_PASSPHRASE_FILE", str(psk))
    monkeypatch.setenv("HALO_RESULTS_DIR", str(out))

    local = TestClient(api.app, base_url="http://127.0.0.1:8080", client=("127.0.0.1", 50000))
    remote = TestClient(api.app, base_url="http://10.43.0.1:8080", client=("10.43.0.25", 50000))
    return SimpleNamespace(local=local, remote=remote, ctl=ctl, out=out, psk=psk)


def test_gateway_environment_reporting(gw_env, monkeypatch):
    r = gw_env.local.get("/v1/gateway", headers=AUTH)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert r.json() == {
        "environment": "live",
        "mode": "halo",
        "rate_mbit": 100,
        "capacity_estimation": "plan_rate_only",
        "ssid": "HALO-Walk-WiFi",
        "can_operate": True,
    }
    assert gw_env.remote.get("/v1/gateway", headers=AUTH).json()["can_operate"] is False

    monkeypatch.setenv("HALO_RTT_PROBES", "on")
    assert gw_env.local.get("/v1/gateway", headers=AUTH).json()["capacity_estimation"] == "rtt_probing"
    monkeypatch.setenv("HALO_GATEWAY_MODE_NOW", "static")    # static arm: no controller, no estimator
    assert gw_env.local.get("/v1/gateway", headers=AUTH).json()["capacity_estimation"] == "plan_rate_only"
    monkeypatch.delenv("HALO_RTT_PROBES")

    monkeypatch.delenv("HALO_GATEWAY_CTL")
    monkeypatch.setenv("HALO_ENVIRONMENT", "emulated")
    emulated = gw_env.local.get("/v1/gateway", headers=AUTH).json()
    assert emulated == {
        "environment": "emulated",
        "mode": None,
        "rate_mbit": None,
        "capacity_estimation": "probing",
        "ssid": None,
        "can_operate": True,
    }

    monkeypatch.delenv("HALO_ENVIRONMENT")
    none_env = gw_env.local.get("/v1/gateway", headers=AUTH).json()
    assert none_env["environment"] == "none" and none_env["capacity_estimation"] is None


def test_gateway_auth_enforces_token_and_operator_scope(gw_env):
    for method, path, body in (
        ("get", "/v1/gateway", None),
        ("get", "/v1/gateway/wifi", None),
        ("post", "/v1/gateway/mode", {"mode": "static"}),
        ("post", "/v1/gateway/rate", {"mbit": 20}),
        ("post", "/v1/gateway/stop", None),
        ("get", "/v1/gateway/export", None),
    ):
        kw = {"json": body} if body is not None else {}
        assert getattr(gw_env.local, method)(path, **kw).status_code == 401
        if path != "/v1/gateway":
            # Remote non-admin bearer token is forbidden.
            assert getattr(gw_env.remote, method)(path, headers=AUTH, **kw).status_code == 403
            # Forwarded headers disqualify same-host shortcut.
            assert getattr(gw_env.local, method)(
                path, headers={**AUTH, "X-Forwarded-For": "10.43.0.25"}, **kw
            ).status_code == 403

    # Remote admin credential succeeds on control endpoints.
    admin_hdr = {"Authorization": "Bearer " + ADMIN_SECRET}
    assert gw_env.remote.get("/v1/gateway/wifi", headers=admin_hdr).status_code == 200
    assert gw_env.remote.post("/v1/gateway/mode", headers=admin_hdr, json={"mode": "static"}).status_code == 202


def test_gateway_mode_rate_and_stop_control_files(gw_env):
    r_mode = gw_env.local.post("/v1/gateway/mode", headers=AUTH, json={"mode": "STATIC"})
    assert r_mode.status_code == 202
    assert r_mode.json() == {"accepted": True, "restarting": True}
    assert (gw_env.ctl / "mode").read_text() == "static\n"

    r_rate = gw_env.local.post("/v1/gateway/rate", headers=AUTH, json={"mbit": 20})
    assert r_rate.status_code == 202
    assert r_rate.json() == {"accepted": True, "restarting": True}
    assert (gw_env.ctl / "rate").read_text() == "20\n"

    for bad_mode in ("off", "", "halo static"):
        assert gw_env.local.post("/v1/gateway/mode", headers=AUTH, json={"mode": bad_mode}).status_code == 422
    for bad_rate in (0, -5, 1001, 20.5, True, "20"):
        assert gw_env.local.post("/v1/gateway/rate", headers=AUTH, json={"mbit": bad_rate}).status_code == 422

    r_stop = gw_env.local.post("/v1/gateway/stop", headers=AUTH)
    assert r_stop.status_code == 202
    assert (gw_env.ctl / "stop").is_file()


def test_gateway_wifi_passphrase_and_no_store(gw_env):
    r = gw_env.local.get("/v1/gateway/wifi", headers=AUTH)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.json() == {"ssid": "HALO-Walk-WiFi", "passphrase": "hunter2demo"}

    gw_env.psk.unlink()
    assert gw_env.local.get("/v1/gateway/wifi", headers=AUTH).status_code == 404


def test_gateway_export_zip_excludes_secrets_and_includes_metrics(gw_env):
    (gw_env.out / "gateway-changes.log").write_text("2026-12-15T00:00:00Z arm mode=halo\n")
    (gw_env.out / "arm-001").mkdir()
    (gw_env.out / "arm-001/run.json").write_text('{"arm": "halo"}\n')
    for sensitive in (
        "token.txt",
        "admin-token",
        "wifi-passphrase-1234",
        "my_psk.txt",
        "client-secret.json",
        "private.key",
        "secret_dir/nested.txt",
    ):
        target = gw_env.out / sensitive
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("do-not-export\n")

    r = gw_env.local.get("/v1/gateway/export", headers=AUTH)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert "halo-gateway-results-" in r.headers["content-disposition"]
    assert r.headers["content-disposition"].endswith('.zip"')

    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        names = set(zf.namelist())
        assert "metrics.json" in names
        assert "gateway-changes.log" in names
        assert "arm-001/run.json" in names
        for word in ("token", "passphrase", "psk", "secret", "key"):
            assert not any(word in name.lower() for name in names), f"leaked {word} in {names}"
        metrics_doc = json.loads(zf.read("metrics.json"))
        assert "link" in metrics_doc and "sampled_at" in metrics_doc


def test_gateway_endpoints_fail_when_not_live(gw_env, monkeypatch):
    monkeypatch.delenv("HALO_GATEWAY_CTL")
    assert gw_env.local.get("/v1/gateway/wifi", headers=AUTH).status_code == 404
    assert gw_env.local.post("/v1/gateway/mode", headers=AUTH, json={"mode": "static"}).status_code == 409
    assert gw_env.local.post("/v1/gateway/rate", headers=AUTH, json={"mbit": 20}).status_code == 409
    assert gw_env.local.post("/v1/gateway/stop", headers=AUTH).status_code == 409
    assert gw_env.local.get("/v1/gateway/export", headers=AUTH).status_code == 409
