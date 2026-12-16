"""Router build (halo/router): doctor, snapshot/restore, service control files and the web routes, against a
simulated OpenWrt (fake uci / ubus / tc / nft / sysctl). Real-router behaviour is checked in the OpenWrt VM."""
import json, os, re

import pytest

from halo.router import netstate, platform


class FakeRouter:
    """just enough OpenWrt state for the commands halo/router issues"""

    def __init__(self, offload="1", offload_hw=None, sqm=("eth1",), acct="0"):
        self.uci = {"firewall.@defaults[0].flow_offloading": offload, "network.wan.device": "eth1"}
        if offload_hw is not None:
            self.uci["firewall.@defaults[0].flow_offloading_hw"] = offload_hw
        for s in sqm:
            self.uci["sqm.%s.enabled" % s] = "1"
        self.sysctl = {netstate.ACCT: acct}
        self.nft_halo = False
        self.qdisc = {"br-lan": "noqueue", "eth1": "fq_codel"}
        self.clsact = set()
        self.mon0 = False
        self.calls = []

    def sh(self, cmd, payload=None, check=False):
        self.calls.append(cmd)
        c = list(cmd)
        if c[:2] == ["uci", "-q"] and c[2] == "get":
            v = self.uci.get(c[3])
            return (0, v + "\n") if v is not None else (1, "")
        if c[:2] == ["uci", "-q"] and c[2] == "show":
            pre = c[3] + "."
            return 0, "".join("%s='%s'\n" % (k, v) for k, v in self.uci.items() if k.startswith(pre))
        if c[:2] == ["uci", "-q"] and c[2] == "delete":
            self.uci.pop(c[3], None)
            return 0, ""
        if c[:2] == ["uci", "set"]:
            k, _, v = c[2].partition("=")
            self.uci[k] = v
            return 0, ""
        if c[:2] == ["uci", "commit"] or c[0].startswith("/etc/init.d/"):
            return 0, ""
        if c[0] == "sysctl" and c[1] == "-n":
            return 0, self.sysctl.get(c[2], "") + "\n"
        if c[0] == "sysctl" and c[1] == "-qw":
            k, _, v = c[2].partition("=")
            self.sysctl[k] = v
            return 0, ""
        if c[:4] == ["nft", "delete", "table", "inet"]:
            ok = self.nft_halo
            self.nft_halo = False
            return (0 if ok else 1), ""
        if c[:4] == ["nft", "list", "table", "inet"]:
            return (0 if self.nft_halo else 1), ""
        if c[0] == "tc" and c[1:3] == ["qdisc", "del"]:
            dev, what = c[4], c[5]
            if what == "root":
                self.qdisc[dev] = "fq_codel" if dev == "eth1" else "noqueue"
            else:
                self.clsact.discard(dev)
            return 0, ""
        if c[0] == "tc" and c[1:3] == ["qdisc", "show"]:
            dev = c[4]
            return 0, "qdisc %s 0: root\n%s" % (self.qdisc[dev], "qdisc clsact ffff: parent ffff:fff1\n" if dev in self.clsact else "")
        if c[:3] == ["ip", "link", "del"]:
            self.mon0 = False
            return 0, ""
        if c[:3] == ["ip", "link", "show"]:
            return (0 if self.mon0 else 1), ""
        return 0, ""

    def install_halo(self):
        self.nft_halo, self.mon0 = True, True
        self.qdisc.update({"br-lan": "cake", "eth1": "cake"})
        self.clsact |= {"br-lan", "eth1"}


@pytest.fixture
def router(monkeypatch, tmp_path):
    fr = FakeRouter()
    monkeypatch.setattr(platform, "sh", fr.sh)
    monkeypatch.setattr(netstate, "sh", fr.sh)
    monkeypatch.setattr(netstate, "SNAPSHOT", str(tmp_path / "etc/halo/snapshot.json"))
    return fr


def test_snapshot_apply_restore_round_trip(router):
    snap = netstate.snapshot("br-lan", "eth1")
    assert snap["offload"] == {"flow_offloading": "1", "flow_offloading_hw": None}
    assert snap["sqm"] == ["eth1"] and snap["acct"] == "0"
    changes = netstate.plan(snap)
    assert any("flow offloading" in c for c in changes) and any("SQM" in c for c in changes)
    netstate.apply_conflicts(snap)
    assert router.uci["firewall.@defaults[0].flow_offloading"] == "0"
    assert router.uci["sqm.eth1.enabled"] == "0"
    router.sysctl[netstate.ACCT] = "1"
    router.install_halo()
    assert netstate.restore() == []
    assert router.uci["firewall.@defaults[0].flow_offloading"] == "1"
    assert "firewall.@defaults[0].flow_offloading_hw" not in router.uci
    assert router.uci["sqm.eth1.enabled"] == "1" and router.sysctl[netstate.ACCT] == "0"
    assert not router.nft_halo and not router.mon0 and not router.clsact
    assert netstate.load_snapshot() is None


def test_existing_snapshot_is_kept_so_a_crash_restores_the_original(router):
    netstate.snapshot("br-lan", "eth1")
    netstate.apply_conflicts(netstate.load_snapshot())
    again = netstate.snapshot("br-lan", "eth1")          # second enable after a crash: offload already 0 now
    assert again["offload"]["flow_offloading"] == "1"


def test_restore_keeps_snapshot_when_something_is_left(router, monkeypatch):
    netstate.snapshot("br-lan", "eth1")
    router.install_halo()
    real = router.sh

    def stuck(cmd, payload=None, check=False):
        if cmd[:4] == ["nft", "delete", "table", "inet"]:
            return 1, ""                                   # refuses to delete
        return real(cmd, payload, check)
    monkeypatch.setattr(netstate, "sh", stuck)
    problems = netstate.restore()
    assert any("nft table inet halo" in p for p in problems)
    assert netstate.load_snapshot() is not None


def test_restore_without_snapshot_is_a_no_op(router):
    assert netstate.restore() == [] and router.calls == []


def test_doctor_flags_offload_and_sqm_as_handled_warnings(router, monkeypatch):
    monkeypatch.setattr(platform, "release", lambda: {"DISTRIB_ID": "OpenWrt", "DISTRIB_RELEASE": "25.12.6"})
    monkeypatch.setattr(platform, "_kernel_modules", lambda: set(platform.REQUIRED_MODULES))
    monkeypatch.setattr(platform, "_mem_available_kb", lambda: 150 * 1024)
    monkeypatch.setattr(platform.shutil, "which", lambda t: "/usr/bin/" + t)
    monkeypatch.setattr(platform, "root_password_set", lambda: True)
    monkeypatch.setattr(platform, "iface_status", lambda n: {"up": True, "l3_device": "eth1" if n == "wan" else "br-lan",
                                                             "ipv4-address": [{"address": "192.168.1.1", "mask": 24}]})
    doc = platform.doctor()
    by = {c["id"]: c for c in doc["checks"]}
    assert doc["verdict"] == "READY"
    assert by["offload"]["severity"] == "warning" and not by["offload"]["ok"]
    assert by["sqm"]["detail"] == "SQM enabled on eth1"
    monkeypatch.setattr(platform, "_mem_available_kb", lambda: 20 * 1024)
    assert platform.doctor()["verdict"] == "NOT_READY"


def test_interface_names_are_validated(monkeypatch):
    monkeypatch.setattr(platform, "iface_status", lambda n: {"l3_device": "eth1; rm -rf /"})
    monkeypatch.setattr(platform, "uci_get", lambda k, d=None: None)
    assert platform.wan_device() is None


# ------------------------------------------------------------------ service control files
def test_dashboard_rate_mode_stop_files_update_uci(router, monkeypatch, tmp_path):
    from halo.router import service
    monkeypatch.setattr(service, "sh", router.sh)
    monkeypatch.setattr(service, "uci_get", lambda k, d=None: router.uci.get(k, d))
    monkeypatch.setattr(service, "CTL", str(tmp_path))
    router.uci.update({"halo.main.plan_dl": "100", "halo.main.plan_ul": "20", "halo.main.enabled": "1"})
    svc = service.Service.__new__(service.Service)
    (tmp_path / "rate").write_text("50\n")
    (tmp_path / "mode").write_text("static\n")
    assert svc.read_ctl(service.config())
    assert router.uci["halo.main.plan_dl"] == "50" and router.uci["halo.main.plan_ul"] == "10"
    assert router.uci["halo.main.mode"] == "static"
    (tmp_path / "rate").write_text("abc\n")
    assert not svc.read_ctl(service.config()) and not (tmp_path / "rate").exists()
    (tmp_path / "stop").touch()
    assert svc.read_ctl(service.config()) and router.uci["halo.main.enabled"] == "0"


# ------------------------------------------------------------------ web routes
@pytest.fixture
def web(router, monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from halo.router import service, web
    monkeypatch.setattr(service, "sh", router.sh)
    monkeypatch.setattr(service, "uci_get", lambda k, d=None: router.uci.get(k, d))
    monkeypatch.setattr(service, "STATUS", str(tmp_path / "status.json"))
    monkeypatch.setattr(service, "TOKEN_FILE", str(tmp_path / "token"))
    monkeypatch.setattr(netstate, "ETC", str(tmp_path))
    monkeypatch.setattr(web, "check_router_password", lambda pw: pw == "right-pass")
    monkeypatch.setattr(web, "_attempts", [])
    monkeypatch.setattr(web, "_sessions", {})
    monkeypatch.setattr(web, "SESSIONS_FILE", str(tmp_path / "run/sessions.json"))
    app = FastAPI()

    class FakeApi:
        _SITE_HEADERS = {}

        @staticmethod
        def _site_file(rel):
            return None

    @app.get("/v1/session")
    def laptop_session():
        return {"token": "laptop"}
    web.install(app, FakeApi)
    return TestClient(app), router


def test_login_sets_httponly_cookie_and_session_hands_out_router_token(web):
    client, _ = web
    assert client.get("/v1/session").status_code == 401
    assert client.get("/v1/session").json()["login"] == "/login"
    bad = client.post("/v1/router/login", json={"password": "nope"})
    assert bad.status_code == 401
    ok = client.post("/v1/router/login", json={"password": "right-pass"})
    cookie = ok.headers["set-cookie"]
    assert ok.status_code == 200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    sid = re.search(r"halo_sid=([^;]+)", cookie).group(1)
    tok = client.get("/v1/session", headers={"cookie": "halo_sid=" + sid}).json()["token"]
    assert len(tok) >= 32 and tok != "laptop"
    assert client.get("/v1/session", headers={"cookie": "halo_sid=forged"}).status_code == 401


def test_login_is_rate_limited(web):
    client, _ = web
    codes = [client.post("/v1/router/login", json={"password": "x%d" % i}).status_code for i in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]


def test_enable_needs_session_json_and_approval(web):
    client, router = web
    sid = re.search(r"halo_sid=([^;]+)", client.post("/v1/router/login", json={"password": "right-pass"}).headers["set-cookie"]).group(1)
    h = {"cookie": "halo_sid=" + sid}
    if hasattr(client, "cookies"):
        client.cookies.clear()                             # starlette's client keeps cookies; send them explicitly
    body = {"plan_dl": 80, "plan_ul": 15, "mode": "halo", "approve": True}
    assert client.post("/v1/router/enable", json=body).status_code == 401
    assert client.post("/v1/router/enable", content=json.dumps(body), headers={**h, "content-type": "text/plain"}).status_code == 415
    assert client.post("/v1/router/enable", json={**body, "approve": False}, headers=h).status_code == 400
    assert client.post("/v1/router/enable", json={**body, "plan_dl": 0}, headers=h).status_code == 422
    assert client.post("/v1/router/enable", json=body, headers=h).status_code == 202
    assert router.uci["halo.main.enabled"] == "1" and router.uci["halo.main.plan_dl"] == "80"
    assert client.post("/v1/router/disable", json={}, headers=h).status_code == 202
    assert router.uci["halo.main.enabled"] == "0"


def test_root_sends_strangers_to_login_and_setup_needs_session(web):
    client, _ = web
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.get("/setup", follow_redirects=False).headers["location"] == "/login"
    page = client.get("/login")
    assert page.status_code == 200 and "script-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/router-static/../web.py").status_code == 404


def test_lan_cidrs_are_networks(monkeypatch):
    monkeypatch.setattr(platform, "iface_status", lambda n: {
        "ipv4-address": [{"address": "192.168.1.1", "mask": 24}],
        "ipv6-prefix-assignment": [{"address": "fda6:2285:b450::", "mask": 60}]})
    assert platform.lan_cidrs() == ["192.168.1.0/24", "fda6:2285:b450::/60"]


def test_root_password_detection(tmp_path):
    f = tmp_path / "shadow"
    f.write_text("root:::0:99999:7:::\ndaemon:*:0:0:99999:7:::\n")
    assert not platform.root_password_set(str(f))
    f.write_text("root:$1$abc$def:20000:0:99999:7:::\n")
    assert platform.root_password_set(str(f))


def test_sessions_survive_an_api_restart(web, tmp_path):
    from halo.router import web as w
    client, _ = web
    sid = re.search(r"halo_sid=([^;]+)", client.post("/v1/router/login", json={"password": "right-pass"}).headers["set-cookie"]).group(1)
    assert oct(os.stat(w.SESSIONS_FILE).st_mode & 0o777) == "0o600"
    w._sessions.clear()                                   # the API process restarts ...
    w._sessions.update(w._load_sessions())                # ... and reloads the file at start
    assert w.valid_session("halo_sid=" + sid)
