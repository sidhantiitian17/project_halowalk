"""HALO v2 dashboard tests using fixed clocks, state files and a fake kernel."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import FAKE_TOKEN
from halo import dashboard_metrics, enforcer

AUTH = {"Authorization": "Bearer " + FAKE_TOKEN}
MALICIOUS_CLASS = "<img src=x onerror=alert(1)>"
NOW = 1_800_000_000


def write_json(path, contents):
    path.write_text(json.dumps(contents), encoding="utf-8")


@pytest.fixture
def sources(fake_sh, state_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard_metrics.owner, "holds_lock", lambda record: record is not None)
    state = Path(state_dir)
    out = tmp_path / "ctl"
    out.mkdir()
    clock = SimpleNamespace(wall=NOW, monotonic=100.0)
    monkeypatch.setattr(dashboard_metrics, "time", SimpleNamespace(
        time=lambda: clock.wall, monotonic=lambda: clock.monotonic,
    ))
    metrics = dashboard_metrics.DashboardMetrics(state, out, enforcer.Enforcer())
    return SimpleNamespace(state=state, out=out, clock=clock, metrics=metrics, kernel=fake_sh)


@pytest.fixture
def client(sources, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from halo import api

    monkeypatch.setattr(api, "dashboard_metrics", sources.metrics)
    return TestClient(api.app)


def write_cake(kernel, sent, packets):
    tin = {"sent_bytes": sent, "sent_packets": packets, "drops": 7, "backlog_bytes": 25000,
           "peak_delay_us": 2500, "avg_delay_us": 1250}
    qdisc = {"kind": "cake", "handle": "1:", "options": {"bandwidth": 2_500_000, "diffserv": "diffserv4"},
             "tins": [tin, {}, {}, {}]}
    kernel.responses[r"^tc -s -j qdisc show dev lan0 root$"] = json.dumps([qdisc])


def flow(ip, rate, label="call"):
    return {"key": ["udp", ip, 12345, "10.9.0.3", 443], "cls": label, "rate_dn": rate}


def write_heartbeat(state, stamp, label="STEADY", *, mtime=None):
    beat = state / "heartbeat"
    beat.write_text(f"{stamp} {label}")
    modified = stamp if mtime is None else mtime
    os.utime(beat, (modified, modified))
    write_json(state / "owner.lock", {"epoch": "current", "pid": 1, "start_ticks": 1, "started": NOW - 30})


def test_metrics_from_controller_files_and_kernel(client, sources):
    write_heartbeat(sources.state, NOW - 1, "ADAPTING")
    rows = [
        "t,r_dl,r_ul,c_dl,c_ul,st_dl,st_ul,ach_dl,ach_ul,d_dl,d_ul,bloat_dl,bloat_ul,fsm",
        f"{NOW - 61},20,4,30,5,STEADY,STEADY,8,2,777,777,0,0,STEADY",
        f"{NOW - 60},20,4,30,5,STEADY,STEADY,8,2,1,2,0,0,STEADY",
        f"{NOW - 1},20,4,25,4.5,DRAIN,STEADY,8,2,3,4,0,0,ADAPTING",
        f"{NOW},20,4,999,999,DRAIN,STEADY,8,2,999,999,0,0,ADAPTING",  # incomplete write
    ]
    (sources.out / "telemetry.csv").write_text("\n".join(rows))
    write_json(sources.state / "flows.json", {"t": NOW - 1, "flows": [
        flow("2001:db8::2", 7, MALICIOUS_CLASS), flow("2001:db8::2", 2),
        flow("192.0.2.2", 3), flow("192.0.2.3", 0),
    ]})
    write_json(sources.state / "leases.json", [
        {"expires_at": NOW + 60, "lease_id": "02:00:00:00:00:01", "owner": "alice",
         "device": "192.0.2.2", "cls": "call"},
        {"expires_at": NOW - 1, "lease_id": "02:00:00:00:00:02"},
    ])
    events = [{"kind": "start", "t": NOW - 2}, {"kind": "voice_to_video", "t": NOW - 1, "n": 1},
              {"kind": "rate", "t": NOW - 1, "dir": "dl", "old": 24, "new": 20, "why": "bloat"}]
    (sources.out / "events.jsonl").write_text("".join(json.dumps(event) + "\n" for event in events) + "{")
    write_cake(sources.kernel, 2_000_000, 3000)
    sources.kernel.gate = enforcer.OPEN_GATE

    assert client.get("/v1/metrics").status_code == 401
    assert not sources.kernel.calls
    response = client.get("/v1/metrics", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    data = response.json()
    assert data["link"] == {
        "fsm": "ADAPTING", "heartbeat_status": "fresh", "heartbeat_age_s": 1.0, "enforcing": True,
        "dl": {"shaper_mbit": 20.0, "capacity_mbit": 25.0, "estimator_state": "DRAIN"},
        "ul": {"shaper_mbit": None, "capacity_mbit": 4.5, "estimator_state": "STEADY"},
    }
    assert data["latency"]["dl"] == {
        "excess_owd_p50_ms": 1.0, "excess_owd_p95_ms": 3.0,
        "owd_p50_ms": None, "owd_p95_ms": None, "jitter_ms": None,
    }
    assert data["latency"]["rtt_p95_ms"] is None
    assert data["latency"]["loss_pct"] is None
    assert data["tins"]["dl"][0] == {
        "tin": "Bulk", "sent_bytes": 2_000_000, "sent_packets": 3000, "drops": 7,
        "throughput_mbit": None, "backlog_bytes": 25000, "backlog_ms": 10.0,
        "peak_delay_ms": 2.5, "avg_delay_ms": 1.25,
    }
    assert data["tins"]["dl"][1]["drops"] is None
    assert data["tins"]["ul"] is None
    assert [row["download_mbit"] for row in data["devices"]] == [9, 3]
    assert data["devices"][0]["top_flow_class"] == MALICIOUS_CLASS
    assert data["devices"][0]["download_bytes"] is None
    assert data["fairness"] == {"jain_index": 0.8, "active_hosts": 2}
    assert data["leases"] == [{"expires_in_s": 60, "lease_id": "02:00:00:00:00:01", "owner": "alice",
                               "device": "192.0.2.2", "cls": "call", "enforcing": True}]
    assert [event["kind"] for event in data["events"]] == ["rate", "voice_to_video"]
    assert data["events"][0]["new_rate_mbit"] == 20

    read_calls = len(sources.kernel.calls)
    sources.clock.monotonic += 0.9
    assert client.get("/v1/metrics", headers=AUTH).json() == data
    assert len(sources.kernel.calls) == read_calls

    sources.clock.monotonic += 1.1
    sources.clock.wall += 2
    write_cake(sources.kernel, 2_500_000, 3200)
    second = client.get("/v1/metrics", headers=AUTH).json()
    assert second["tins"]["dl"][0]["throughput_mbit"] == 2
    assert second["leases"][0]["expires_in_s"] == 58

    sources.clock.monotonic += 2
    sources.clock.wall += 2
    write_cake(sources.kernel, 9, 1)
    third = client.get("/v1/metrics", headers=AUTH).json()
    assert third["tins"]["dl"][0]["throughput_mbit"] is None


def test_missing_data_and_failed_reads(sources):
    (sources.state / "heartbeat").write_text("torn")
    (sources.state / "flows.json").write_text('{"t":')
    sources.kernel.responses[r"^tc -s -j qdisc"] = "invalid json"
    data = sources.metrics.snapshot()
    assert data["link"]["enforcing"] is None
    assert data["link"]["fsm"] is None
    assert data["link"]["dl"]["shaper_mbit"] is None
    assert data["link"]["ul"]["capacity_mbit"] is None
    assert data["latency"]["ul"]["excess_owd_p95_ms"] is None
    assert data["fairness"] == {"jain_index": None, "active_hosts": None}
    assert data["devices"] is None
    assert data["events"] is None
    assert data["leases"] == []


def test_intent_write_and_revoke_reflected_in_metrics(client, sources, monkeypatch):
    from halo import api

    monkeypatch.setattr(api, "STATE_DIR", str(sources.state))
    monkeypatch.setattr(api, "LEASES", str(sources.state / "leases.json"))
    monkeypatch.setattr(api, "PRINCIPALS", {FAKE_TOKEN: "alice"})
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: sources.clock.wall))
    mac = "02:00:00:00:00:01"
    sources.kernel.responses[r"^ip neigh show dev lan0$"] = f"192.0.2.2 lladdr {mac} REACHABLE\n"
    sources.kernel.gate = enforcer.OPEN_GATE
    request = {"device": "192.0.2.2", "cls": "gaming", "ttl": 60, "owner": "alice"}

    assert client.post("/v1/intents", json=request).status_code == 401
    grant = client.post("/v1/intents", json=request, headers=AUTH)
    assert grant.status_code == 201
    assert grant.json()["lease_id"] == mac
    leases = client.get("/v1/metrics", headers=AUTH).json()["leases"]
    assert leases == [{"lease_id": mac, "device": "192.0.2.2", "owner": "alice", "cls": "gaming",
                       "expires_in_s": 60, "enforcing": True}]
    assert client.delete(f"/v1/intents/{mac}", headers=AUTH).json() == {"revoked": mac}
    sources.clock.monotonic += 1
    assert client.get("/v1/metrics", headers=AUTH).json()["leases"] == []


def test_watchdog_safe_overrides_stale_heartbeat(sources):
    write_heartbeat(sources.state, NOW - 20)
    write_json(sources.state / "safe.json", {"epoch": "old", "t": NOW - 5, "verified": True})
    sources.kernel.gate = []
    assert sources.metrics.snapshot()["link"]["fsm"] is None
    write_json(sources.state / "safe.json", {"epoch": "current", "t": NOW - 5, "verified": True})
    sources.clock.monotonic += 1
    link = sources.metrics.snapshot()["link"]
    assert link["fsm"] == "SAFE" and link["heartbeat_status"] == "stale"


def test_concurrent_refresh_and_output_bounds(sources):
    flows = [flow(f"192.0.2.{i}", i) for i in range(1, 31)]
    write_json(sources.state / "flows.json", {"t": NOW, "flows": flows})
    (sources.out / "events.jsonl").write_text(
        "old line " * 10000 + "\n" + "".join('{"kind":"safe_state","t":%d}\n' % t for t in range(NOW - 100, NOW))
    )
    with ThreadPoolExecutor(max_workers=6) as pool:
        snapshots = list(pool.map(lambda _: sources.metrics.snapshot(), range(24)))
    assert all(snapshot == snapshots[0] for snapshot in snapshots)
    assert len(sources.kernel.matching(r"^tc -s -j qdisc show")) == 2
    data = snapshots[0]
    assert len(data["devices"]) == dashboard_metrics.TOP_DEVICES
    assert data["devices"][0]["download_mbit"] == 30
    assert data["fairness"]["active_hosts"] == 30
    assert data["fairness"]["jain_index"] == pytest.approx(sum(range(1, 31))**2 / (30 * sum(i*i for i in range(1, 31))))
    assert [event["t"] for event in data["events"]] == list(range(NOW - 1, NOW - 21, -1))


@pytest.mark.parametrize("rates,index", [([], None), ([0, 0], None), ([8, 8], 1), ([9, 3], 0.8), ([0, 0, 5], 1/3)])
def test_jain_index(rates, index):
    assert dashboard_metrics.jain_index(rates) == index


def _built_ui(tmp_path, monkeypatch):
    """A minimal stand-in for the built bundle (ui/ is built with npm; the API only serves files)."""
    from halo import api
    ui = tmp_path / "ui_dist"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text('<!doctype html><html><head><script type="module" src="./assets/app.js"></script>'
                                   '<link rel="stylesheet" href="./assets/app.css"></head><body><div id="root"></div></body></html>')
    (ui / "assets" / "app.js").write_text("console.log(1)")
    (ui / "assets" / "app.css").write_text("body{}")
    (tmp_path / "secret.txt").write_text("not served")
    monkeypatch.setattr(api, "UI_DIR", ui.resolve())
    return ui


def test_ui_is_served_with_a_strict_csp_and_no_inline_or_foreign_code(client, sources, tmp_path, monkeypatch):
    _built_ui(tmp_path, monkeypatch)
    assert client.get("/ui", follow_redirects=False).status_code == 308
    page = client.get("/ui/")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    csp = page.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src 'self'" in csp and "connect-src 'self'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp and "frame-ancestors 'none'" in csp
    assert page.headers["x-content-type-options"] == "nosniff"
    assert client.get("/ui/assets/app.js").headers["content-type"].startswith("text/javascript")
    assert client.get("/ui/intents").text == page.text                       # hash-routed app: any page path -> index.html

    class PageParser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            for name, value in attrs:
                if name in ("src", "href"):
                    assert value.startswith("./"), value                        # same-origin, relative only

        def handle_data(self, data):
            assert not data.strip(), "no inline script or style in the page"

    PageParser().feed(page.text)


@pytest.mark.parametrize("path", ["/ui/../secret.txt", "/ui/%2e%2e/secret.txt", "/ui/.env", "/ui/assets/../../secret.txt"])
def test_ui_never_serves_files_outside_the_bundle(client, sources, tmp_path, monkeypatch, path):
    _built_ui(tmp_path, monkeypatch)
    r = client.get(path)
    assert "not served" not in r.text


def test_api_works_without_a_built_ui(client, sources, tmp_path, monkeypatch):
    from halo import api
    monkeypatch.setattr(api, "UI_DIR", (tmp_path / "missing").resolve())
    r = client.get("/ui/")
    assert r.status_code == 503 and "default-src 'none'" in r.headers["content-security-policy"]
    assert client.get("/v1/metrics", headers=AUTH).status_code == 200


def test_ui_source_renders_labels_as_text_only():
    """Flow labels come from the network (JSON); the UI may only put them in React text nodes."""
    src = Path(__file__).resolve().parents[1] / "ui" / "src"
    if not src.exists():
        pytest.skip("ui/ source not present")
    text = "".join(p.read_text(encoding="utf-8") for p in src.rglob("*") if p.suffix in (".ts", ".tsx", ".js"))
    assert not any(sink in text for sink in ("dangerouslySetInnerHTML", "innerHTML", "outerHTML", "insertAdjacentHTML",
                                             "document.write", "eval(", "new Function("))
    assert "localStorage" not in text and "sessionStorage" not in text and "document.cookie" not in text   # token in memory only


@pytest.mark.parametrize(("offset", "text", "status", "age"), [
    (None, None, "missing", None),
    (-1, "invalid", "missing", None),
    (-1, str(NOW + 1), "missing", None),
    (-4, None, "stale", 4),
    (-1, None, "fresh", 1),
])
def test_heartbeat_status_matches_recovery_admission(sources, client, monkeypatch, offset, text, status, age):
    from halo import api
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: NOW))
    monkeypatch.setattr(api, "ADMIN_TOKEN", "recovery-admin")
    if offset is not None:
        write_heartbeat(sources.state, text or NOW + offset, mtime=NOW + offset)
    metrics = client.get("/v1/metrics", headers=AUTH).json()["link"]
    state = client.get("/v1/state", headers=AUTH).json()
    assert (metrics["heartbeat_status"], metrics["heartbeat_age_s"]) == (status, age)
    assert (state["heartbeat_status"], state["heartbeat_age_s"]) == (status, age)
    recovery = client.post("/v1/safe-reset", headers={"Authorization": "Bearer recovery-admin"})
    assert recovery.status_code == (202 if status == "fresh" else 409)


@pytest.mark.parametrize(("age", "available"), [(4, True), (5, True), (5.01, False)])
def test_estimator_expiry_is_independent_of_heartbeat(client, sources, age, available):
    write_heartbeat(sources.state, NOW - 4)
    (sources.out / "telemetry.csv").write_text(
        "t,c_dl,c_ul,st_dl,st_ul\n"
        f"{NOW - age},20,4,DRAIN,STEADY\n"
    )
    link = client.get("/v1/metrics", headers=AUTH).json()["link"]
    assert link["heartbeat_status"] == "stale"
    assert link["dl"]["capacity_mbit"] == (20 if available else None)
    assert link["dl"]["estimator_state"] == ("DRAIN" if available else None)
    assert link["ul"]["capacity_mbit"] == (4 if available else None)
    assert link["ul"]["estimator_state"] == ("STEADY" if available else None)


def test_watchdog_safe_refuses_rollback_with_fresh_residual_beat(client, sources, monkeypatch):
    from halo import api

    # Simulate the watchdog taking over after the recorded controller released its flock.
    monkeypatch.setattr(api.owner, "holds_lock", lambda record: False)
    monkeypatch.setattr(api, "ADMIN_TOKEN", "recovery-admin")
    write_heartbeat(sources.state, NOW - .25)
    write_json(sources.state / "safe.json", {"epoch": "current", "t": NOW - .1, "verified": True})
    write_json(sources.state / "lkg.json", {"hash": "checkpoint"})
    pending = sources.state / "txn_request.json"
    pending.write_text('{"rate_dl":20}')
    sources.kernel.gate = []
    before = client.get("/v1/state", headers=AUTH).json()
    assert before["fsm"] == "SAFE" and before["heartbeat_age_s"] == .25
    assert before["heartbeat_status"] != "fresh"
    assert client.get("/v1/metrics", headers=AUTH).json()["link"]["fsm"] == "SAFE"
    admin = {"Authorization": "Bearer recovery-admin"}
    refusal = client.post("/v1/rollback", headers=admin)
    assert refusal.status_code == 409 and refusal.json()["detail"] == "controller_safe_restart_required"
    assert pending.read_text() == '{"rate_dl":20}'
    assert not (sources.state / "recovery_request.json").exists()

    # With no SAFE record the residual heartbeat still cannot authorize changes.
    (sources.state / "safe.json").unlink()
    refusal = client.post("/v1/rollback", headers=admin)
    assert refusal.status_code == 409 and refusal.json()["detail"] == "controller_unavailable"
