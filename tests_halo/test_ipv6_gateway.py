"""Opt-in IPv6 on the live access point (HALO_IPV6=on): fakes only, no root."""

import json
from types import SimpleNamespace

import pytest

from hw import wifi_ap
from hw.forwarding import pair_rules


def test_pair_rules_ipv4_only_is_unchanged_by_default():
    rules = pair_rules("inet", "t", "lan0", "wan0", "10.43.0.0/24", baseline_forwarding=False)
    assert "ip6" not in rules and "nfproto ipv6" not in rules
    assert rules.endswith("add rule inet t forward meta nfproto ipv4 counter drop\n")


def test_pair_rules_admit_the_ipv6_pair_before_the_drops():
    rules = pair_rules("inet", "t", "lan0", "wan0", "10.43.0.0/24", baseline_forwarding=True,
                       subnet6="fd43:4841:4c4f::/64", baseline_forwarding6=False)
    lines = rules.splitlines()
    accept6 = next(i for i, l in enumerate(lines) if "ip6 saddr fd43:4841:4c4f::/64" in l)
    first_drop = next(i for i, l in enumerate(lines) if l.endswith("counter drop"))
    assert accept6 < first_drop
    assert 'iifname "wan0" oifname "lan0" ip6 daddr fd43:4841:4c4f::/64 ct direction reply' in rules
    assert lines[-1] == "add rule inet t forward meta nfproto ipv6 counter drop"
    assert "nfproto ipv4" not in rules                     # IPv4 forwarding was already on


def test_ipv6_enabled_env():
    assert wifi_ap.ipv6_enabled({}) is False
    assert wifi_ap.ipv6_enabled({"HALO_IPV6": "on"}) is True
    with pytest.raises(ValueError):
        wifi_ap.ipv6_enabled({"HALO_IPV6": "yes"})


@pytest.mark.parametrize("accept_ra,route,ok", [("0", "default via fe80::1 dev wlo1", True),
                                               ("2", "default via fe80::1 dev wlo1", True),
                                               ("1", "default via fe80::1 dev wlo1", False),
                                               ("0", "", False)])
def test_check_ipv6_uplink(accept_ra, route, ok):
    def call(*args, **kw):
        if args == ("sysctl", "-n", "net.ipv6.conf.wlo1.accept_ra"):
            return accept_ra + "\n"
        if args == ("ip", "-6", "route", "show", "default", "dev", "wlo1"):
            return route
        pytest.fail(f"unexpected call {args}")
    run = SimpleNamespace(dry=False, call=call)
    if ok:
        wifi_ap.check_ipv6_uplink(run, "wlo1")
    else:
        with pytest.raises(RuntimeError):
            wifi_ap.check_ipv6_uplink(run, "wlo1")


def _fake_run(calls, iw_adds, forwarding6="0"):
    def call(*args, **kwargs):
        calls.append(args)
        if args == ("nft", "-j", "list", "tables"):
            return json.dumps({"nftables": []})
        if args == ("ip", "-j", "-d", "link", "show"):
            links = [{"ifname": "wlo1", "ifindex": 2, "address": "02:11:22:33:44:55"},
                     {"ifname": "enp3s0", "ifindex": 3, "address": "02:aa:bb:cc:dd:ee"}]
            if iw_adds:
                links.append({"ifname": "halo_ap", "ifindex": 9, "address": "00:11:22:33:44:54"})
            return json.dumps(links)
        if args in (("ip", "-j", "-4", "route", "show", "default"), ("ip", "-j", "-4", "route", "get", wifi_ap.INTERNET)):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args[:2] == ("ping", "-n"):
            return ""
        if args == ("nmcli", "-g", "IP4.DNS", "device", "show", "enp3s0"):
            return "198.51.100.53\n"
        if args == ("sysctl", "-n", wifi_ap.FORWARD):
            return "0\n"
        if args == ("sysctl", "-n", wifi_ap.FORWARD6):
            return forwarding6 + "\n"
        if args == ("sysctl", "-n", "net.ipv6.conf.enp3s0.accept_ra"):
            return "0\n"
        if args == ("ip", "-6", "route", "show", "default", "dev", "enp3s0"):
            return "default via fe80::1 dev enp3s0 proto ra\n"
        if args[:5] == ("iw", "dev", "wlo1", "interface", "add"):
            iw_adds.append(args)
            return ""
        if args == ("iw", "dev", "halo_ap", "info"):
            return "\ttype AP\n\tchannel 6 (2437 MHz), width: 20 MHz, center1: 2437 MHz\n"
        return ""
    return SimpleNamespace(dry=False, call=call, log=lambda *a, **kw: None)


def _ap(monkeypatch, tmp_path, calls, iw_adds, dnsmasq, **kw):
    uplink = wifi_ap.Uplink(gateway="192.0.2.1", channel=6, frequency=2437, kind="ethernet", dev="enp3s0",
                            sta_associated=False)

    def start_daemon(self, name, command):
        if name == "dnsmasq":
            dnsmasq.append(command)
        self.save(**{name: {"pid": 100, "start": "10"}})

    monkeypatch.setattr(wifi_ap, "RUNTIME", tmp_path)
    monkeypatch.setattr(wifi_ap, "password_file", lambda *_: (tmp_path / "psk", "secret1234"))
    monkeypatch.setattr(wifi_ap, "read_carrier", lambda dev, **_kw: dev == "enp3s0")
    monkeypatch.setattr(wifi_ap.AccessPoint, "start_daemon", start_daemon)
    monkeypatch.setattr(wifi_ap.AccessPoint, "wait_ready", lambda *_: None)
    return wifi_ap.AccessPoint(_fake_run(calls, iw_adds, **kw), tmp_path, uplink)


def test_ap_up_with_ipv6(monkeypatch, tmp_path):
    monkeypatch.setenv("HALO_IPV6", "on")
    calls, iw_adds, dnsmasq = [], [], []
    ap = _ap(monkeypatch, tmp_path, calls, iw_adds, dnsmasq)
    ap.up()
    rules = next(c for c in calls if c == ("nft", "-f", "-"))
    assert rules
    assert ("ip", "-6", "addr", "add", "fd43:4841:4c4f::1/64", "dev", "halo_ap", "nodad") in calls
    assert ("sysctl", "-qw", f"{wifi_ap.FORWARD6}=1") in calls
    assert "--enable-ra" in dnsmasq[0]
    assert "--dhcp-range=fd43:4841:4c4f::,ra-stateless,64,1h" in dnsmasq[0]
    assert ap.receipt["original_forwarding6"] == "0"


def test_ap_up_without_ipv6_touches_no_ipv6(monkeypatch, tmp_path):
    monkeypatch.delenv("HALO_IPV6", raising=False)
    calls, iw_adds, dnsmasq = [], [], []
    ap = _ap(monkeypatch, tmp_path, calls, iw_adds, dnsmasq)
    ap.up()
    assert not any("ipv6" in " ".join(map(str, c)) or c[:2] == ("ip", "-6") for c in calls)
    assert "--enable-ra" not in dnsmasq[0]
    assert ap.receipt["original_forwarding6"] is None


def test_ap_down_restores_ipv6_forwarding(monkeypatch, tmp_path):
    calls, iw_adds = [], []
    run = _fake_run(calls, iw_adds, forwarding6="1")
    uplink = wifi_ap.Uplink(gateway="192.0.2.1", channel=6, frequency=2437, kind="ethernet", dev="enp3s0",
                            sta_associated=False)
    monkeypatch.setattr(wifi_ap, "nat_exists", lambda run: True)
    monkeypatch.setattr(wifi_ap, "verify_uplink", lambda *a: None)
    monkeypatch.setattr(wifi_ap.state, "current_link", lambda run, dev: None)
    ap = wifi_ap.AccessPoint(run, tmp_path, uplink, receipt={"nat": True, "nat_family": "inet",
                                                             "original_forwarding": "0", "original_forwarding6": "0"})
    ap.down()
    assert ("sysctl", "-qw", f"{wifi_ap.FORWARD6}=0") in calls
    assert calls.index(("sysctl", "-qw", f"{wifi_ap.FORWARD6}=0")) < calls.index(("nft", "delete", "table", "inet",
                                                                                  wifi_ap.NAT_TABLE))


def test_crash_restore_includes_ipv6_forwarding(monkeypatch):
    current = {wifi_ap.FORWARD: "1", wifi_ap.FORWARD6: "1", "net.ipv6.conf.wlo1.forwarding": "1"}
    writes = []
    monkeypatch.setattr(wifi_ap.state, "text_cmd", lambda run, *a: current[a[-1]])
    run = SimpleNamespace(dry=False, call=lambda *a, **kw: writes.append(a))
    wifi_ap.restore_forwarding(run, {"sysctls": {wifi_ap.FORWARD: "0", wifi_ap.FORWARD6: "0",
                                                 "net.ipv6.conf.wlo1.forwarding": "0"}})
    assert writes == [("sysctl", "-qw", f"{wifi_ap.FORWARD}=0"), ("sysctl", "-qw", f"{wifi_ap.FORWARD6}=0"),
                      ("sysctl", "-qw", "net.ipv6.conf.wlo1.forwarding=0")]
