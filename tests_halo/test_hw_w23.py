from contextlib import contextmanager
from copy import deepcopy
import ctypes
import ipaddress
import json
import os
import socket
import struct
import subprocess
from types import SimpleNamespace

import pytest

from analysis import score_hw
from hw import phone, run as hw, run_w23 as w23, state, wifi_ap
from hw.common import GATEWAY, INTERNET, VETH, WIFI_STA, read_json, write_json


@pytest.fixture(autouse=True)
def _venue_ssid(monkeypatch):
    """the venue SSID is a personal network detail supplied by HALO_VENUE_SSID; tests use a fictitious one"""
    monkeypatch.setattr(wifi_ap, "VENUE", "Example-Venue-5G")


@pytest.mark.parametrize("mode", ["hybrid", "physical"])
def test_hw_w23_scores_trials_when_stage_checks_fail(monkeypatch, tmp_path, mode):
    stage = tmp_path / mode
    meta = {"class": w23.CLASSES[mode], "arm": "off", "rep": 1, "lan": WIFI_STA}
    if mode == "hybrid":
        meta.update(wan=VETH, client=w23.VENUE_CLIENT, server=w23.VENUE_HOST,
                    path_server=w23.SERVERS[0], step=True)
    else:
        meta.update(wan="usb0", client="10.42.0.104", server="8.8.8.8", targets=[GATEWAY, INTERNET])
        monkeypatch.setattr(score_hw, "usb_path", lambda *_: None)
    monkeypatch.setattr(score_hw, "verify_step", lambda *_: None)
    monkeypatch.setattr(score_hw, "phone_rows", lambda *_, **__: [
        ("off", "download", "RTT", 12.0, 15.0, 16.0, 0.0, 20, 19.0),
    ])
    off = stage / "off" / "r01"
    off.mkdir(parents=True)
    write_json(off / "run.json", meta)
    static = stage / "static" / "r01"
    static.mkdir(parents=True)
    write_json(static / "run.json", meta)

    report, complete = score_hw.w23_report(tmp_path)

    assert complete is False
    assert "Stage evidence INCOMPLETE" in report
    assert f"| {mode}/off/r01 | off | download | RTT | 12.00 | 15.00 | 16.00 | 0.00 | 20 | 19.00 | stage unverified |" in report
    assert f"| {mode}/static/r01 | static |  | Incomplete. W23 trial identity mismatch |" in report
    assert "Verified trials 1/9." in report
    assert "Campaign evidence INCOMPLETE." in report


@pytest.mark.parametrize("abort", ["bypass/loop", "data budget stop"])
def test_usb_aborts_before_load_and_restores(monkeypatch, tmp_path, abort):
    usb = w23.USB("usb0", "192.0.2.2", "192.0.2.1")
    events = []
    baseline = {"links": [], "sysctls": {wifi_ap.FORWARD: "0"}}
    active = wifi_ap.VENUE
    counters = 0
    table = False
    regdoms = []

    class FakeRunner:
        dry = False

        def call(self, *args, **kwargs):
            nonlocal active, table
            if args[:3] == ("ip", "-j", "-s"):
                return json.dumps([{"ifindex": 2, "stats64": {"rx": {"bytes": counters}, "tx": {"bytes": 0}}}])
            if args == ("nft", "-f", "-"):
                rules = kwargs["payload"]
                if rules == w23.quarantine_rules(usb):
                    assert table and active == w23.HOTSPOT
                    events.append("quarantine")
                    return ""
                assert "type filter hook forward" in rules
                assert 'iifname "wlo1" oifname "usb0" ip saddr 10.42.0.0/24' in rules
                assert 'oifname { "wlo1", "usb0" } counter drop' in rules
                assert "forward meta nfproto ipv4 counter drop" in rules
                assert "quota name mobile drop" in rules
                table = True
                events.append("filter")
            elif args == ("nft", "flush", "chain", "inet", w23.TABLE, "quarantine"):
                events.append("open")
            elif args[:3] == ("nmcli", "-g", "GENERAL.CONNECTION"):
                return active
            elif args[:2] == ("nmcli", "-g"):
                return "ap\nHALO-Walk-Test\nshared\nauto\n"
            elif args[:5] == ("nmcli", "--wait", "30", "connection", "up"):
                assert table
                active = w23.HOTSPOT
                events.append("hotspot")
            elif args[:5] == ("nmcli", "--wait", "20", "connection", "down"):
                assert table and active == w23.HOTSPOT
                events.append("down")
            elif args[:5] == ("nmcli", "--wait", "45", "connection", "up"):
                assert args[6] == wifi_ap.VENUE
                active = wifi_ap.VENUE
                events.append("venue")
            elif args == ("iw", "reg", "get"):
                return "global\ncountry BR: DFS-FCC\n"
            elif args[:3] == ("iw", "reg", "set"):
                regdoms.append(args[3])
            elif args[:2] == ("getent", "ahostsv4"):
                return "1.0.0.1 STREAM"
            elif args[:4] == ("ip", "-j", "-4", "route"):
                dev = args[-1] if "oif" in args else usb.dev
                return json.dumps([{"dev": dev, "prefsrc": usb.address, "gateway": "192.168.1.1"}])
            elif args[:2] == ("bash", "-c"):
                return f"From {usb.gateway if args[-2] == '1' else '203.0.113.9'} icmp_seq=1 Time to live exceeded\n"
            else:
                pytest.fail(f"unexpected command {args}")

    @contextmanager
    def checked_checkpoint(*_):
        try:
            yield baseline, state.Checkpoint(run, tmp_path, baseline)
        finally:
            assert active == wifi_ap.VENUE and not table
            events.append("diff")

    def public_ip(_run, iface, log):
        if iface == usb.dev:
            assert table
            events.append("usb internet")
            return "198.51.100.2"
        if "restored" in log.name:
            assert not table
            events.append("venue internet")
        return "198.51.100.1"

    def scoped(_):
        calls = events.count("usb internet")
        return {"wifi_probe_in": calls if abort == "bypass/loop" else 0,
                "wifi_probe_out": 0, "usb_probe_out": calls}

    def phone_probe(*_, **__):
        nonlocal counters
        counters = w23.STOP_BYTES - w23.RESERVE_BYTES
        budget = __["budget"]
        budget.check("next transfer", reserve=w23.RESERVE_BYTES)
        pytest.fail("budget did not stop before transfer")

    def delete(*_, **__):
        nonlocal table
        assert active == wifi_ap.VENUE
        table = False
        events.append("delete filter")

    run = FakeRunner()
    monkeypatch.delenv("SUDO_USER", raising=False)
    fake_tools = {name: f"/fake/bin/{name}" for name in ("iw", "ping", "curl", "getent")}
    monkeypatch.setattr(w23, "shutil", SimpleNamespace(which=fake_tools.get))
    monkeypatch.setattr(hw, "checkpoint", checked_checkpoint)
    monkeypatch.setattr(hw, "preflight_tools", lambda *_: None)
    monkeypatch.setattr(hw, "routed_to", lambda *_, **__: None)
    monkeypatch.setattr(hw, "ssh", lambda *_, **__: None)
    monkeypatch.setattr(state, "check_original", lambda *_, **__: None)
    monkeypatch.setattr(state, "table_handle", lambda *_: 2 if table else None)
    monkeypatch.setattr(state, "marked_table_handle", lambda *_, **__: 2)
    monkeypatch.setattr(state, "delete_marking_table", delete)
    monkeypatch.setattr(wifi_ap, "channel", lambda *_: (161, 5805, "80", 5775, None))
    monkeypatch.setattr(wifi_ap, "probe", lambda *_: None)
    monkeypatch.setattr(wifi_ap, "restore_forwarding", lambda *_: events.append("forwarding restored"))
    monkeypatch.setattr(w23, "usb_link", lambda _: usb)
    monkeypatch.setattr(w23, "public_ip", public_ip)
    monkeypatch.setattr(w23, "scoped_counters", scoped)
    monkeypatch.setattr(w23, "global_address", lambda *_, **__: ipaddress.IPv4Interface(f"{GATEWAY}/24"))
    monkeypatch.setattr(w23, "hotspot_phone", lambda *_, **__: hw.PhoneNetwork(host_source=GATEWAY))
    monkeypatch.setattr(w23, "trial", phone_probe if abort == "data budget stop" else
                        lambda *_, **__: pytest.fail("no phone probe after upstream loop"))
    monkeypatch.setattr(w23, "trials", lambda *_, **__: pytest.fail("no measured traffic after abort"))

    assert not w23.campaign(run, tmp_path, "physical")
    assert read_json(tmp_path / "physical/abort.json")["result"] == abort
    transition = ["open", "quarantine"] if abort == "data budget stop" else []
    assert events == ["filter", "usb internet", "hotspot", "usb internet", *transition, "down", "venue",
                      "forwarding restored", "delete filter", "venue internet", "diff"]
    assert regdoms == [w23.REGDOM, "00"]   # pinned for the hotspot, user hint cleared with the venue
    budget = read_json(tmp_path / "physical/mobile-budget.json")
    assert budget["total_bytes"] == counters


def test_hybrid_filter_installed_before_dnat_forwarding_and_probes():
    result = subprocess.run(["hw/run_venue_hybrid.sh", "--dry-run"], capture_output=True, text=True, check=True,
                            env={**os.environ, "HALO_PHONE_IP": w23.VENUE_CLIENT})
    output = result.stdout
    forward = output.index("type filter hook forward priority -10")
    dnat = output.index("ip daddr 192.168.1.115 tcp dport 5201 counter dnat ip to 198.18.170.2")
    enable = output.index("sysctl -qw net.ipv4.conf.wlo1.forwarding=1")
    assert forward < dnat < enable
    assert 'iifname "wlo1" oifname "veth-host" ip saddr 192.168.1.120/32' in output
    assert 'oifname { "wlo1", "veth-host" } counter drop' in output
    assert "ip -j -4 route get 192.168.1.120 from 198.18.170.2 iif veth-host" in output
    assert output.count("iperf3 -4 -B 192.168.1.120 -c 192.168.1.115") == 18
    assert output.count("HALO_LAN=wlo1 HALO_WAN=veth-host") == 6
    assert output.count("1:1 htb rate 5mbit") == 9


def test_usb_dry_run_preflight_precedes_hotspot_and_test_traffic_is_bounded():
    result = subprocess.run(["hw/run_usb_physical.sh", "--dry-run"], capture_output=True, text=True, check=True)
    output = result.stdout
    assert output.index("type filter hook forward priority -10") < output.index("usb-public-before-hotspot.txt")
    assert output.index("usb-public-before-hotspot.txt") < output.index("connection up id HALO-Walk-AP")
    assert output.index("usb-ttl-2.txt") < output.index("usb-probe download")
    assert output.count("usb download") == output.count("usb upload") == 9
    assert output.count(f"__down?bytes={phone.USB_BYTES}") == 9
    assert "ready --bind-device --source 10.42.0.104" in output
    assert output.count("curl -q -4 --interface wlan0") == 19
    assert output.count("ping -n -c 1 -W 1 -I wlan0") == 38
    assert "connection modify" not in output and "wifi hotspot" not in output


def test_usb_phone_discovers_device_by_lease(monkeypatch):
    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def setsockopt(self, level, option, device):
            bindings.append((level, option, device))

    bindings = []
    ifreq_size = 40 if struct.calcsize("P") == 8 else 32

    def ioctl(sock, command, request):
        assert isinstance(sock, Socket) and command == phone.SIOCGIFCONF
        length, pointer = struct.unpack("@iP", request)
        rows = b"".join(struct.pack("@16sH2x4s", name, socket.AF_INET, socket.inet_aton(addr)).ljust(ifreq_size, b"\0")
                        for name, addr in ((b"rmnet_data0", "10.10.0.1"), (b"wlan2", "10.42.0.104")))
        assert length >= len(rows)
        ctypes.memmove(pointer, rows, len(rows))
        return struct.pack("@iP", len(rows), pointer)

    monkeypatch.setattr(phone.socket, "socket", lambda *_: Socket())
    monkeypatch.setattr(phone.fcntl, "ioctl", ioctl)
    assert phone.lease_device("10.42.0.104") == "wlan2"
    with pytest.raises(RuntimeError, match="expected one interface"):
        phone.lease_device("10.42.0.105")
    assert bindings == [(socket.SOL_SOCKET, phone.SO_BINDTODEVICE, b"wlan2\0")]


def test_usb_phone_checks_curl_source(monkeypatch):
    events = []

    class Curl:
        def __init__(self, command, **_):
            assert command[command.index("--interface") + 1] == "wlan2"
            self.returncode = 0

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def poll(self):
            return self.returncode

        def communicate(self, payload, timeout):
            return b'{"local_ip":"10.0.0.1"}', b""

    monkeypatch.setattr(phone.subprocess, "Popen", Curl)
    monkeypatch.setattr(phone, "ping_series", lambda _, proc, start, device: events.append(device))
    monkeypatch.setattr(phone.sys, "argv", ["phone.py", "usb-probe", "download", "1.1.1.1", "--source", phone.SOURCE])
    monkeypatch.setattr(phone, "lease_device", lambda source: "wlan2" if source == phone.SOURCE else pytest.fail(source))
    with pytest.raises(RuntimeError, match="curl used source '10.0.0.1'"):
        phone.main()
    assert events == ["wlan2"]


def test_usb_phone_udp_and_iperf_bind_device_and_source(monkeypatch):
    events = []

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def setsockopt(self, *args):
            events.append(args)

        def bind(self, address):
            events.append(address)

        def connect(self, address):
            events.append(address)

        def settimeout(self, _):
            pass

    class Finished:
        def poll(self):
            return 0

    monkeypatch.setattr(phone.socket, "socket", lambda *_: Socket())
    assert phone.udp_series("1.1.1.1", Finished(), 0, "wlan2") == []
    assert events == [(socket.SOL_SOCKET, phone.SO_BINDTODEVICE, b"wlan2\0"), (phone.SOURCE, 0),
                      ("1.1.1.1", phone.PROBE_PORT)]
    command = phone.commands("hybrid", "download", "1.1.1.1", source=phone.SOURCE, device="wlan2")
    assert command[2:6] == ["-B", phone.SOURCE, "--bind-dev", "wlan2"]


@pytest.mark.parametrize("drift", [None, "unscoped", "venue-address", "tether-address", "tether-kernel-route",
                                 "venue-ra", "route-attributes", "metric", "gateway", "nft", "nm"])
def test_usb_restore_normalizes_only_observed_tether_and_connectivity_churn(monkeypatch, tmp_path, drift):
    tether = "enxae0d94b410a3"
    prefix = "2001:db8:2441:3234::/64"
    base_route = {"flags": [], "scope": "global", "table": "main", "type": "unicast"}
    default = dict(base_route, dev=WIFI_STA, dst="default", gateway="192.168.1.1", metric=600,
                   prefsrc="192.168.1.115", protocol="dhcp")
    ra = dict(base_route, dev=tether, dst=prefix, metric=100, pref="medium", protocol="ra")
    ra_default = dict(ra, dst="default", gateway="fe80::6816:2eff:fe05:7680", pref="high")
    address = {"dynamic": True, "family": "inet6", "prefixlen": 64, "scope": "global",
               "preferred_life_time": "finite", "valid_life_time": "finite"}
    original = {
        "sysctls": {}, "ip-4-route": [default], "ip-6-route": [ra, ra_default],
        "ip-6-addr": [{"ifname": tether, "addr_info": [
            dict(address, local="2001:db8:2441:3234:628a:c8d1:a891:e670", temporary=True),
            dict(address, local="2001:db8:2441:3234:7962:ca98:823c:78f3", mngtmpaddr=True, noprefixroute=True),
        ]}],
    }
    restored = deepcopy(original)
    restored["ip-4-route"][0]["metric"] = 20600
    restored["ip-6-route"].clear()
    for row in restored["ip-6-addr"][0]["addr_info"]:
        row.update(deprecated=True, preferred_life_time=0)
    if drift == "venue-address":
        original["ip-6-addr"].append({"ifname": WIFI_STA, "addr_info": [dict(address, local="2001:db8::1")]})
        restored["ip-6-addr"].append({"ifname": WIFI_STA, "addr_info": [
            dict(address, local="2001:db8::1", deprecated=True, preferred_life_time=0)]})
    elif drift == "tether-address":
        restored["ip-6-addr"][0]["addr_info"][0]["prefixlen"] = 56
    elif drift == "tether-kernel-route":
        original["ip-6-route"].append(dict(ra, dst="fe80::/64", protocol="kernel"))
    elif drift == "venue-ra":
        original["ip-6-route"].append(dict(ra, dev=WIFI_STA))
    elif drift == "route-attributes":
        restored["ip-6-route"].append(dict(ra, metric=101))
    elif drift == "metric":
        restored["ip-4-route"][0]["metric"] = 20601
    elif drift == "gateway":
        restored["ip-4-route"][0]["gateway"] = "192.168.1.2"

    def snapshot(folder, doc, *, nft, nm):
        folder.mkdir()
        write_json(folder / "state.json", doc)
        (folder / "nft.txt").write_text(nft)
        (folder / "nm-active.txt").write_text(nm)

    snapshot(tmp_path / "before", original, nft="rules\n", nm="venue\n")
    if drift != "unscoped":
        write_json(tmp_path / "owned.json", {"usb_tether": tether})

    def collect(_, folder):
        snapshot(folder, restored, nft="changed\n" if drift == "nft" else "rules\n",
                 nm="changed\n" if drift == "nm" else "venue\n")

    monkeypatch.setattr(state, "collect", collect)
    run = hw.Runner(False)
    diff = tmp_path / "after-00/restore.diff"
    if drift is None:
        state.restore(run, tmp_path)
        assert diff.read_text() == ""
        assert read_json(diff.parent / "state.json") == restored
    else:
        with pytest.raises(RuntimeError, match="restore differs"):
            state.restore(run, tmp_path)
        assert diff.read_text()


def test_venue_addresses_follow_environment_not_constants(monkeypatch):
    import ipaddress as ip
    from types import SimpleNamespace
    from hw import run_w23 as mod
    live = SimpleNamespace(dry=False)
    iface = ip.IPv4Interface("192.168.1.117/24")
    monkeypatch.setenv("HALO_PHONE_IP", "192.168.1.108")
    assert mod.venue_addresses(live, iface) == ("192.168.1.108", "192.168.1.117")
    monkeypatch.setenv("HALO_PHONE_IP", "10.0.0.5")
    with pytest.raises(RuntimeError, match="venue Wi-Fi subnet"):
        mod.venue_addresses(live, iface)
    monkeypatch.setenv("HALO_PHONE_IP", "192.168.1.117")
    with pytest.raises(RuntimeError, match="another address"):
        mod.venue_addresses(live, iface)
    monkeypatch.delenv("HALO_PHONE_IP")
    with pytest.raises(RuntimeError, match="HALO_PHONE_IP is not set"):
        mod.venue_addresses(live, iface)
    assert mod.venue_addresses(SimpleNamespace(dry=True), ip.IPv4Interface("192.168.1.115/24"))[0] == mod.VENUE_CLIENT


@pytest.mark.parametrize("record_phone, trial_phone, ok", [
    ("192.168.1.108", "192.168.1.108", True),    # DHCP address recorded by the stage itself
    ("192.168.1.108", "192.168.1.109", False),   # trial disagrees with the stage record
    (None, "192.168.1.108", False),               # no stage record: fixed placeholder check applies
])
def test_hw_w23_hybrid_identity_follows_stage_route_record(monkeypatch, tmp_path, record_phone, trial_phone, ok):
    stage = tmp_path / "hybrid"
    if record_phone:
        stage.mkdir()
        write_json(stage / "phone-return-route.json", [{"dst": record_phone, "dev": WIFI_STA}])
    meta = {"class": w23.CLASSES["hybrid"], "arm": "off", "rep": 1, "lan": WIFI_STA, "wan": VETH,
            "client": trial_phone, "server": "192.168.1.117", "path_server": w23.SERVERS[0], "step": True}
    monkeypatch.setattr(score_hw, "verify_step", lambda *_: None)
    monkeypatch.setattr(score_hw, "phone_rows", lambda *_, **__: [("off", "download", "RTT", 1, 2, 3, 0, 5, 9)])
    off = stage / "off" / "r01"
    off.mkdir(parents=True)
    write_json(off / "run.json", meta)
    report, _ = score_hw.w23_report(tmp_path)
    assert ("| hybrid/off/r01 | off |  | Incomplete. W23 trial identity mismatch |" in report) is (not ok)
