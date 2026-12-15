"""Unit tests for halo_gateway.wizard and halo_gateway.launcher (no root, no real subprocess)."""

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from halo_gateway import cli, launcher, wizard  # noqa: E402

TOKEN = "test-setup-token-12345"
HDR = {"X-Halo-Setup-Token": TOKEN}


def _fake_report(verdict="LIVE_CAPABLE", *, ethernet=True, ssid="VenueWiFi"):
    exit_codes = {"LIVE_CAPABLE": 0, "DEMO_ONLY": 10, "NOT_READY": 20}
    uplink_ok = bool(ssid) and verdict == "LIVE_CAPABLE"
    radio_ok = verdict == "LIVE_CAPABLE"
    mods_ok = verdict != "NOT_READY"
    return {
        "verdict": verdict,
        "exit_code": exit_codes[verdict],
        "checks": [
            {"id": "os", "ok": True, "severity": "recommended", "detail": "Ubuntu 24.04 LTS", "fix_hint": ""},
            {
                "id": "kernel_modules",
                "ok": mods_ok,
                "severity": "required",
                "detail": "all 11 modules available" if mods_ok else "missing: sch_cake",
                "fix_hint": "" if mods_ok else "sudo apt install linux-modules-extra-$(uname -r)",
            },
            {"id": "commands", "ok": True, "severity": "required", "detail": "all 11 commands found", "fix_hint": ""},
            {"id": "network_manager", "ok": True, "severity": "required", "detail": "NetworkManager is running", "fix_hint": ""},
            {
                "id": "uplink",
                "ok": uplink_ok,
                "severity": "required",
                "detail": f"if=wlo1, ssid={ssid or '<none>'}, default_route={'yes' if uplink_ok else 'no'}",
                "fix_hint": "" if uplink_ok else "Connect Wi-Fi",
            },
            {
                "id": "radio_ap",
                "ok": radio_ok,
                "severity": "required",
                "detail": "simultaneous managed + AP supported" if radio_ok else "no AP+STA concurrency",
                "fix_hint": "" if radio_ok else "No AP concurrency",
            },
            {
                "id": "ethernet",
                "ok": ethernet,
                "severity": "recommended",
                "detail": "present: enp3s0" if ethernet else "no physical non-wireless interface found",
                "fix_hint": "",
            },
            {"id": "python_runtime", "ok": True, "severity": "recommended", "detail": "python deps importable", "fix_hint": ""},
        ],
    }


def _client(report=None, launch_fn=None, start_thread=None, session=None):
    rep = _fake_report() if report is None else report
    app = wizard.create_app(
        token=TOKEN,
        doctor_fn=lambda: rep,
        launch_fn=launch_fn,
        session=session,
        start_thread=start_thread,
    )
    return TestClient(app, base_url="http://127.0.0.1:8090")


def test_every_route_requires_token_and_rejects_bad_token():
    client = _client()
    static_routes = ["/", "/wizard.js", "/wizard.css"]
    api_get_routes = ["/api/doctor", "/api/plan", "/api/progress"]

    for path in static_routes:
        assert client.get(path).status_code in (401, 403)
        assert client.get(f"{path}?t=wrong").status_code in (401, 403)
        assert client.get(f"{path}?t={TOKEN}").status_code == 200

    for path in api_get_routes:
        assert client.get(path).status_code in (401, 403)
        assert client.get(f"{path}?t={TOKEN}").status_code in (401, 403)
        assert client.get(path, headers={"X-Halo-Setup-Token": "wrong"}).status_code in (401, 403)
        assert client.get(path, headers=HDR).status_code == 200

    assert client.post("/api/start", json={"rate": 100, "mode": "halo", "approve": True}).status_code in (401, 403)
    assert client.post(
        "/api/start",
        headers={"X-Halo-Setup-Token": "wrong"},
        json={"rate": 100, "mode": "halo", "approve": True},
    ).status_code in (401, 403)


def test_host_rebinding_guard_post_content_type_and_security_headers():
    client = _client()
    for bad_host in ("evil.com:8090", "127.0.0.1:8080", "127.0.0.1", "localhost"):
        r = client.get(f"/?t={TOKEN}", headers={"Host": bad_host})
        assert r.status_code == 403
        assert r.headers["cache-control"] == "no-store"

    ok_localhost = client.get(f"/?t={TOKEN}", headers={"Host": "localhost:8090"})
    assert ok_localhost.status_code == 200

    # POST requires Content-Type: application/json.
    bad_ctype = client.post(
        "/api/start",
        headers={**HDR, "Content-Type": "text/plain"},
        content='{"rate":100,"mode":"halo","approve":true}',
    )
    assert bad_ctype.status_code == 415

    # Security headers and no CORS headers on static + API routes.
    page = client.get(f"/?t={TOKEN}")
    assert page.status_code == 200
    assert f"/wizard.js?t={TOKEN}" in page.text
    assert f"/wizard.css?t={TOKEN}" in page.text
    assert "<style" not in page.text.lower()
    for resp in (page, client.get(f"/wizard.js?t={TOKEN}"), client.get("/api/doctor", headers=HDR)):
        assert resp.headers["cache-control"] == "no-store"
        csp = resp.headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert "style-src 'self'" in csp
        assert not any(k.lower().startswith("access-control-") for k in resp.headers)


def test_plan_endpoint_extracts_uplink_ethernet_changes_and_defaults():
    client = _client(_fake_report("LIVE_CAPABLE", ethernet=True, ssid="Cafe: Guest 5G"))
    resp = client.get("/api/plan", headers=HDR)
    assert resp.status_code == 200
    data = resp.json()
    assert data["verdict"] == "LIVE_CAPABLE"
    assert data["uplink"]["interface"] == "wlo1"
    assert data["uplink"]["ssid"] == "Cafe: Guest 5G"
    assert data["uplink"]["has_default_route"] is True
    assert data["ethernet"]["present"] is True
    assert data["ethernet"]["supported"] is False
    assert data["defaults"] == {"rate": 100, "mode": "halo"}
    assert len(data["changes"]) == 5


def test_start_refuses_without_approve_non_live_or_invalid_inputs():
    called = []
    client = _client(launch_fn=lambda rate, mode: called.append((rate, mode)))

    no_approve = client.post("/api/start", headers=HDR, json={"rate": 100, "mode": "halo", "approve": False})
    assert no_approve.status_code == 400
    missing_approve = client.post("/api/start", headers=HDR, json={"rate": 100, "mode": "halo"})
    assert missing_approve.status_code == 400

    for bad_payload in (
        {"rate": 0, "mode": "halo", "approve": True},
        {"rate": 1001, "mode": "halo", "approve": True},
        {"rate": True, "mode": "halo", "approve": True},
        {"rate": "100", "mode": "halo", "approve": True},
        {"rate": 100, "mode": "invalid", "approve": True},
    ):
        assert client.post("/api/start", headers=HDR, json=bad_payload).status_code == 422

    for verdict in ("DEMO_ONLY", "NOT_READY"):
        non_live = _client(_fake_report(verdict), launch_fn=lambda rate, mode: called.append((rate, mode)))
        assert non_live.post("/api/start", headers=HDR, json={"rate": 100, "mode": "halo", "approve": True}).status_code == 409

    assert not called


def test_start_runs_once_and_progress_transitions_ready_and_failed():
    pending_workers = []
    launch_calls = []

    def fake_launch(rate, mode):
        launch_calls.append((rate, mode))
        return launcher.LaunchResult(
            ok=True,
            ready_line="GATEWAY READY: http://10.43.0.1:8080/ui/  wifi: HALO-Walk-WiFi",
            dashboard_url="http://10.43.0.1:8080/ui/",
        )

    client = _client(
        launch_fn=fake_launch,
        start_thread=lambda fn: pending_workers.append(fn),
    )
    assert client.get("/api/progress", headers=HDR).json() == {"state": "idle"}

    first = client.post("/api/start", headers=HDR, json={"rate": 50, "mode": "static", "approve": True})
    assert first.status_code == 202
    assert first.json() == {"state": "starting"}
    assert client.get("/api/progress", headers=HDR).json() == {"state": "starting"}

    # Second start in the same session is refused with 409.
    second = client.post("/api/start", headers=HDR, json={"rate": 50, "mode": "static", "approve": True})
    assert second.status_code == 409

    assert len(pending_workers) == 1
    pending_workers[0]()
    assert launch_calls == [(50, "static")]
    assert client.get("/api/progress", headers=HDR).json() == {
        "state": "ready",
        "ready_line": "GATEWAY READY: http://10.43.0.1:8080/ui/  wifi: HALO-Walk-WiFi",
        "dashboard_url": "http://10.43.0.1:8080/ui/",
    }

    # Failure path preserves journal_tail and error.
    fail_workers = []
    fail_client = _client(
        launch_fn=lambda _r, _m: launcher.LaunchResult(
            ok=False,
            journal_tail=("line-1", "line-2"),
            error="halo-gateway failed to start (state: failed).",
        ),
        start_thread=lambda fn: fail_workers.append(fn),
    )
    assert fail_client.post("/api/start", headers=HDR, json={"rate": 100, "mode": "halo", "approve": True}).status_code == 202
    fail_workers[0]()
    assert fail_client.get("/api/progress", headers=HDR).json() == {
        "state": "failed",
        "journal_tail": ["line-1", "line-2"],
        "error": "halo-gateway failed to start (state: failed).",
    }


def test_bind_is_restricted_to_loopback_8090_and_browser_open_never_runs_as_root():
    for host, port in (("0.0.0.0", 8090), ("::1", 8090), ("127.0.0.1", 8080)):
        with pytest.raises(ValueError, match="127.0.0.1:8090"):
            wizard.validate_bind(host, port)
        with pytest.raises(ValueError, match="127.0.0.1:8090"):
            wizard.serve_wizard(host=host, port=port, root_check=lambda: None)

    seen_popens = []

    def fake_popen(cmd, **kw):
        seen_popens.append((cmd, kw.get("env")))
        return SimpleNamespace()

    # No SUDO_USER or SUDO_USER=root: never opens a browser.
    assert wizard.open_desktop_browser("http://127.0.0.1:8090/?t=abc", environ={}, popen=fake_popen) is False
    assert wizard.open_desktop_browser("http://127.0.0.1:8090/?t=abc", environ={"SUDO_USER": "root"}, popen=fake_popen) is False
    assert not seen_popens

    # Non-root SUDO_USER invokes runuser with display env vars forwarded.
    ok = wizard.open_desktop_browser(
        "http://127.0.0.1:8090/?t=abc",
        environ={
            "SUDO_USER": "alice",
            "DISPLAY": ":0",
            "WAYLAND_DISPLAY": "wayland-0",
            "XDG_RUNTIME_DIR": "/run/user/1000",
        },
        popen=fake_popen,
    )
    assert ok is True
    assert seen_popens == [(
        ["runuser", "-u", "alice", "--", "xdg-open", "http://127.0.0.1:8090/?t=abc"],
        {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000"},
    )]

    # Failures opening browser are ignored.
    assert wizard.open_desktop_browser(
        "http://127.0.0.1:8090/?t=abc",
        environ={"SUDO_USER": "alice"},
        popen=lambda *_a, **_kw: (_ for _ in ()).throw(OSError("no xdg-open")),
    ) is False


def test_serve_wizard_cli_dispatch_and_server_bind(capsys):
    bound = []
    printed = []

    class FakeServer:
        def __init__(self):
            self.should_exit = False

        def run(self):
            assert self.should_exit is False

    code = cli.main(
        ["setup"],
        root_check=lambda: None,
        doctor_fn=lambda: _fake_report(),
        environ={},
        open_browser=lambda *_a, **_kw: False,
        server_factory=lambda app, host, port: bound.append((app, host, port)) or FakeServer(),
        print_fn=lambda msg, **_kw: printed.append(msg),
    )
    assert code == 0
    assert len(bound) == 1
    assert bound[0][1:] == ("127.0.0.1", 8090)
    assert len(printed) == 1 and printed[0].startswith("Open this address in your browser: http://127.0.0.1:8090/?t=")


def test_wizard_session_auto_exit_timings():
    clock = {"t": 100.0}
    session = wizard.WizardSession(now=lambda: clock["t"])
    assert session.idle_timeout_s == 1200.0
    assert session.terminal_exit_delay_s == 60.0
    assert session.should_exit() is False

    clock["t"] = 1299.9
    assert session.should_exit() is False
    clock["t"] = 1300.0
    assert session.should_exit() is True

    # After reaching ready or failed, exit after 60 s regardless of idle window.
    clock["t"] = 500.0
    session2 = wizard.WizardSession(now=lambda: clock["t"])
    assert session2.begin_start() is True
    session2.finish(launcher.LaunchResult(ok=True, ready_line="GATEWAY READY: http://10.43.0.1:8080/ui/"))
    clock["t"] = 559.0
    assert session2.should_exit() is False
    clock["t"] = 560.0
    assert session2.should_exit() is True


def test_launcher_change_list_matches_cmd_start_output(capsys):
    report = _fake_report("LIVE_CAPABLE", ssid="HomeNet")
    expected_items = launcher.change_list(report)
    assert len(expected_items) == 5

    code = cli.main(
        ["start"],
        doctor_fn=lambda: report,
        root_check=lambda: None,
        run_cmd=lambda *_a, **_kw: SimpleNamespace(returncode=3, stdout="inactive\n", stderr=""),
        input_fn=lambda _prompt: "no",
    )
    assert code == 1
    out = capsys.readouterr().out
    for item in expected_items:
        assert f"  - {item}" in out


def test_create_server_disables_lifespan_and_binds_loopback():
    pytest.importorskip("uvicorn")
    app = wizard.create_app(token=TOKEN, doctor_fn=lambda: _fake_report())
    server = wizard.create_server(app)
    assert server.config.host == "127.0.0.1"
    assert server.config.port == 8090
    assert server.config.lifespan == "off"


def test_wizard_ethernet_plan_and_uplink_validation():
    eth_report = _fake_report("LIVE_CAPABLE", ethernet=True, ssid="")
    for check in eth_report["checks"]:
        if check["id"] == "uplink":
            check["ok"] = True
            check["detail"] = "kind=ethernet, if=enp3s0, carrier=yes, default_route=yes, dns=yes, sta_associated=no"

    seen = []
    workers = []

    def fake_launch(rate, mode, *, uplink="auto"):
        seen.append((rate, mode, uplink))
        return launcher.LaunchResult(ok=True, ready_line="GATEWAY READY: http://10.43.0.1:8080/ui/")

    client = _client(eth_report, launch_fn=fake_launch, start_thread=lambda fn: workers.append(fn))
    plan = client.get("/api/plan", headers=HDR).json()
    assert plan["uplink"]["kind"] == "ethernet"
    assert plan["uplink"]["interface"] == "enp3s0"
    assert plan["ethernet"]["supported"] is True

    bad = client.post("/api/start", headers=HDR, json={"rate": 100, "mode": "halo", "uplink": "usb", "approve": True})
    assert bad.status_code == 422

    ok = client.post("/api/start", headers=HDR, json={"rate": 100, "mode": "halo", "uplink": "ethernet", "approve": True})
    assert ok.status_code == 202
    workers[0]()
    assert seen == [(100, "halo", "ethernet")]
