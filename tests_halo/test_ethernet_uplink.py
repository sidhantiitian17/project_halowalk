"""Unit tests for Ethernet uplink + Wi-Fi AP support (step 6, fakes only, no root)."""

import json
from types import SimpleNamespace

import pytest

from hw import run as hardware, state, wifi_ap


def _make_eth_sysfs(tmp_path, *, carrier="1", eth_dev="enp3s0", wifi_dev="wlo1"):
    sysfs = tmp_path / "sys_net"
    (sysfs / "lo").mkdir(parents=True)
    wifi = sysfs / wifi_dev
    wifi.mkdir()
    (wifi / "wireless").mkdir()
    eth = sysfs / eth_dev
    eth.mkdir()
    (eth / "device").mkdir()
    (eth / "carrier").write_text(f"{carrier}\n")
    return sysfs


def test_discover_ethernet_uplink_unassociated_uses_ap_channel(tmp_path):
    sysfs = _make_eth_sysfs(tmp_path, carrier="1")

    def call(*args, **kwargs):
        if args == ("ip", "-j", "-4", "route", "get", wifi_ap.INTERNET):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args == ("ip", "-j", "-4", "route", "show", "default"):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args == ("iw", "dev", "wlo1", "link"):
            return "Not connected.\n"
        if args[:2] == ("ping", "-n"):
            assert args[3] == "enp3s0" and args[-1] == "192.0.2.1"
            return ""
        pytest.fail(f"unexpected command: {args}")

    run = SimpleNamespace(dry=False, call=call)
    uplink = wifi_ap.discover_uplink(run, kind="ethernet", environ={}, sysfs_net=sysfs)
    assert uplink == wifi_ap.Uplink(
        gateway="192.0.2.1",
        channel=6,
        frequency=2437,
        width="20",
        center1=None,
        center2=None,
        kind="ethernet",
        dev="enp3s0",
        sta_associated=False,
    )

    # Explicit 5 GHz channel via HALO_AP_CHANNEL.
    uplink_5g = wifi_ap.discover_uplink(run, kind="ethernet", environ={"HALO_AP_CHANNEL": "44"}, sysfs_net=sysfs)
    assert uplink_5g.channel == 44 and uplink_5g.frequency == 5220 and uplink_5g.width == "20"


def test_discover_ethernet_uplink_associated_sta_inherits_channel(tmp_path):
    sysfs = _make_eth_sysfs(tmp_path, carrier="1")

    def call(*args, **kwargs):
        if args == ("ip", "-j", "-4", "route", "get", wifi_ap.INTERNET):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args == ("ip", "-j", "-4", "route", "show", "default"):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args == ("iw", "dev", "wlo1", "link"):
            return "Connected to aa:bb:cc:dd:ee:ff (on wlo1)\n\tSSID: OtherNet\n\tfreq: 5805.0\n"
        if args == ("iw", "dev", "wlo1", "info"):
            return "\ttype managed\n\tchannel 161 (5805 MHz), width: 80 MHz, center1: 5775 MHz\n"
        if args[:2] == ("ping", "-n"):
            return ""
        pytest.fail(f"unexpected command: {args}")

    run = SimpleNamespace(dry=False, call=call)
    uplink = wifi_ap.discover_uplink(
        run, kind="ethernet", environ={"HALO_AP_CHANNEL": "6"}, sysfs_net=sysfs,
    )
    assert uplink.kind == "ethernet"
    assert uplink.dev == "enp3s0"
    assert uplink.sta_associated is True
    assert (uplink.channel, uplink.frequency, uplink.width, uplink.center1) == (161, 5805, "80", 5775)


def test_ethernet_probe_failures_raise(tmp_path):
    sysfs = _make_eth_sysfs(tmp_path, carrier="0")
    uplink = wifi_ap.Uplink(
        gateway="192.0.2.1", channel=6, frequency=2437, kind="ethernet", dev="enp3s0", sta_associated=False,
    )
    run_no_carrier = SimpleNamespace(dry=False, call=lambda *a, **kw: pytest.fail(f"unexpected call: {a}"))
    with pytest.raises(RuntimeError, match="no carrier"):
        wifi_ap.probe(run_no_carrier, uplink, sysfs_net=sysfs)

    # Restore carrier, but route points via another dev.
    (sysfs / "enp3s0" / "carrier").write_text("1\n")

    def call_wrong_route(*args, **_kw):
        if args == ("ip", "-j", "-4", "route", "show", "default"):
            return json.dumps([{"dev": "wlo1", "gateway": "192.0.2.1"}])
        if args == ("ip", "-j", "-4", "route", "get", wifi_ap.INTERNET):
            return json.dumps([{"dev": "wlo1", "gateway": "192.0.2.1"}])
        pytest.fail(f"unexpected command: {args}")

    with pytest.raises(RuntimeError, match="enp3s0 must still carry"):
        wifi_ap.probe(SimpleNamespace(dry=False, call=call_wrong_route), uplink, sysfs_net=sysfs)

    # If sta_associated was True, station leaving the AP frequency raises.
    assoc_uplink = wifi_ap.Uplink(
        gateway="192.0.2.1", channel=161, frequency=5805, width="80", center1=5775,
        kind="ethernet", dev="enp3s0", sta_associated=True,
    )

    def call_sta_changed(*args, **_kw):
        if args == ("ip", "-j", "-4", "route", "show", "default"):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args == ("ip", "-j", "-4", "route", "get", wifi_ap.INTERNET):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args == ("iw", "dev", "wlo1", "link"):
            return "Connected to aa:bb:cc:dd:ee:ff (on wlo1)\n\tSSID: Other\n\tfreq: 2437.0\n"
        pytest.fail(f"unexpected command: {args}")

    with pytest.raises(RuntimeError, match="lost association on channel 161"):
        wifi_ap.probe(SimpleNamespace(dry=False, call=call_sta_changed), assoc_uplink, sysfs_net=sysfs)


@pytest.mark.parametrize(("modes_block", "supported"), [
    ("\t\t * managed\n\t\t * AP\n", True),
    ("\t\t * managed\n\t\t * AP/VLAN\n", False),
    ("\t\t * managed\n\t\t * monitor\n", False),
])
def test_check_radio_ap_only_path(modes_block, supported):
    def call(*args, **_kw):
        if args[:2] == ("iw", "dev"):
            return "\ttype managed\n\twiphy 0\n"
        assert args == ("iw", "phy", "phy0", "info")
        return (
            "\tSupported interface modes:\n"
            f"{modes_block}"
            "\tvalid interface combinations:\n"
            "\t\t * #{ managed, AP } <= 1, total <= 2, #channels <= 1\n"
        )

    fake = SimpleNamespace(call=call, dry=False)
    if supported:
        wifi_ap.check_radio(fake, need_concurrency=False)
    else:
        with pytest.raises(RuntimeError, match="AP support"):
            wifi_ap.check_radio(fake, need_concurrency=False)
    # Concurrency path still rejects #{ managed, AP } <= 1.
    with pytest.raises(RuntimeError, match="simultaneous managed interface and AP"):
        wifi_ap.check_radio(fake, need_concurrency=True)


def test_access_point_up_uses_ethernet_dev_for_nat_and_dns(monkeypatch, tmp_path):
    uplink = wifi_ap.Uplink(
        gateway="192.0.2.1", channel=6, frequency=2437, kind="ethernet", dev="enp3s0", sta_associated=False,
    )
    nft_payloads = []
    dnsmasq_cmds = []
    iw_adds = []
    started = []

    def call(*args, **kwargs):
        if args == ("nft", "-j", "list", "tables"):
            return json.dumps({"nftables": []})
        if args == ("ip", "-j", "-d", "link", "show"):
            links = [
                {"ifname": "wlo1", "ifindex": 2, "address": "02:11:22:33:44:55"},
                {"ifname": "enp3s0", "ifindex": 3, "address": "02:aa:bb:cc:dd:ee"},
            ]
            if iw_adds:
                links.append({"ifname": "halo_ap", "ifindex": 9, "address": "00:11:22:33:44:54"})
            return json.dumps(links)
        if args == ("ip", "-j", "-4", "route", "show", "default"):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args == ("ip", "-j", "-4", "route", "get", wifi_ap.INTERNET):
            return json.dumps([{"dev": "enp3s0", "gateway": "192.0.2.1"}])
        if args[:2] == ("ping", "-n"):
            assert args[3] == "enp3s0"
            return ""
        if args == ("nmcli", "-g", "IP4.DNS", "device", "show", "enp3s0"):
            return "198.51.100.53\n"
        if args == ("sysctl", "-n", wifi_ap.FORWARD):
            return "0\n"
        if args == ("nft", "-f", "-"):
            nft_payloads.append(kwargs["payload"])
            return ""
        if args[:5] == ("iw", "dev", "wlo1", "interface", "add"):
            iw_adds.append(args)
            return ""
        if args == ("iw", "dev", "halo_ap", "info"):
            return "\ttype AP\n\tchannel 6 (2437 MHz), width: 20 MHz, center1: 2437 MHz\n"
        if args in (
            ("nmcli", "device", "set", "halo_ap", "managed", "no"),
            ("ip", "-4", "addr", "add", "10.43.0.1/24", "dev", "halo_ap"),
            ("sysctl", "-qw", f"{wifi_ap.FORWARD}=1"),
        ):
            return ""
        pytest.fail(f"unexpected call: {args}")

    def start_daemon(self, name, command):
        started.append(name)
        if name == "dnsmasq":
            dnsmasq_cmds.append(command)
        self.save(**{name: {"pid": 100, "start": "10"}})

    monkeypatch.setattr(wifi_ap, "RUNTIME", tmp_path)
    monkeypatch.setattr(wifi_ap, "password_file", lambda *_: (tmp_path / "psk", "secret1234"))
    monkeypatch.setattr(wifi_ap, "read_carrier", lambda dev, **_kw: dev == "enp3s0")
    monkeypatch.setattr(wifi_ap.AccessPoint, "start_daemon", start_daemon)
    monkeypatch.setattr(wifi_ap.AccessPoint, "wait_ready", lambda *_: None)

    ap = wifi_ap.AccessPoint(SimpleNamespace(dry=False, call=call, log=lambda *a, **kw: None), tmp_path, uplink)
    ap.up()

    assert iw_adds and iw_adds[0][:7] == ("iw", "dev", "wlo1", "interface", "add", "halo_ap", "type")
    rules = nft_payloads[0]
    assert 'iifname "halo_ap" oifname "enp3s0" ip saddr 10.43.0.0/24' in rules
    assert 'oifname "enp3s0" ip saddr 10.43.0.0/24 masquerade' in rules
    assert 'oifname "wlo1"' not in rules
    assert "--dhcp-option=option:dns-server,198.51.100.53" in dnsmasq_cmds[0]
    assert started == ["hostapd", "dnsmasq"]


@pytest.mark.parametrize("tc_state", [
    {
        "qdisc": [
            {"kind": "mq", "handle": "0:", "dev": "enp3s0", "root": True},
            {"kind": "fq_codel", "handle": "0:", "dev": "enp3s0", "parent": "0:1"},
            {"kind": "fq_codel", "handle": "0:", "dev": "enp3s0", "parent": "0:2"},
        ],
        "class": [{"kind": "mq", "handle": "0:1"}, {"kind": "mq", "handle": "0:2"}],
        "filter": {"root": [], "ingress": [], "egress": []},
    },
    {
        "qdisc": [{"kind": "fq_codel", "handle": "0:", "dev": "enp3s0", "root": True, "options": {}}],
        "class": [],
        "filter": {"root": [], "ingress": [], "egress": []},
    },
    {
        "qdisc": [{"kind": "noqueue", "handle": "0:", "dev": "enp3s0", "root": True, "options": {}}],
        "class": [],
        "filter": {"root": [], "ingress": [], "egress": []},
    },
])
def test_state_check_original_tolerates_default_roots_on_ethernet_uplink(tc_state):
    base = {
        "links": [{"ifname": "wlo1"}, {"ifname": "enp3s0"}],
        "netns": {},
        "ip-4-route": [{"dst": "default"}],
        "nft_tables": [],
        "sysctls": {"net.core.default_qdisc": "fq_codel"},
        "tc": {
            "wlo1": {"qdisc": [{"kind": "noqueue", "handle": "0:", "root": True, "options": {}}],
                     "class": [], "filter": {"root": [], "ingress": [], "egress": []}},
            "enp3s0": tc_state,
        },
    }
    state.check_original(base, lan="wlo1", wan="enp3s0", wifi=True, uplink="enp3s0")

    # Adding a filter must still fail.
    bad_tc = json.loads(json.dumps(tc_state))
    bad_tc["filter"]["root"] = [{"kind": "u32"}]
    base["tc"]["enp3s0"] = bad_tc
    with pytest.raises(RuntimeError):
        state.check_original(base, lan="wlo1", wan="enp3s0", wifi=True, uplink="enp3s0")


def test_state_static_recovery_and_dhcp_metric_tolerance_for_recorded_uplink(monkeypatch, tmp_path):
    route_base = {"dst": "default", "dev": "enp3s0", "protocol": "dhcp", "table": "main", "type": "unicast", "metric": 100}
    other_route = {"dst": "default", "dev": "wlo1", "protocol": "dhcp", "table": "main", "type": "unicast", "metric": 600}
    host = tmp_path / "host"
    before_dir = host / "before"
    before_dir.mkdir(parents=True)
    snap_before = {
        "sysctls": {"net.core.default_qdisc": "fq_codel"},
        "modules": [],
        "ip-4-route": sorted([route_base, other_route], key=lambda r: json.dumps(r, sort_keys=True)),
    }
    (before_dir / "nft.txt").write_text("\n")
    (before_dir / "nm-active.txt").write_text("wired\n")
    (before_dir / "state.json").write_text(json.dumps(snap_before, indent=2, sort_keys=True) + "\n")
    (host / "owned.json").write_text(json.dumps({"uplink": "enp3s0"}))

    # NM bumps metric by +20000 on the recorded ethernet uplink enp3s0 -> tolerated.
    bumped_eth = dict(route_base, metric=20100)
    snap_after = {
        **snap_before,
        "ip-4-route": sorted([bumped_eth, other_route], key=lambda r: json.dumps(r, sort_keys=True)),
    }

    def fake_collect(_run, dest):
        dest.mkdir()
        (dest / "nft.txt").write_text("\n")
        (dest / "nm-active.txt").write_text("wired\n")
        (dest / "state.json").write_text(json.dumps(snap_after, indent=2, sort_keys=True) + "\n")
        return snap_after

    monkeypatch.setattr(state, "collect", fake_collect)
    state.restore(SimpleNamespace(dry=False), host)
    assert (host / "after-00/restore.diff").read_text() == ""

    # Metric bump on UNRECORDED dev (wlo1 when recorded uplink is enp3s0) must NOT be ignored.
    bumped_other = dict(other_route, metric=20600)
    snap_after["ip-4-route"] = sorted([route_base, bumped_other], key=lambda r: json.dumps(r, sort_keys=True))
    with pytest.raises(RuntimeError, match="restore differs"):
        state.restore(SimpleNamespace(dry=False), host)


def test_state_static_install_and_restore_for_custom_ethernet_dev(monkeypatch, tmp_path):
    roots = {"halo_ap": "noqueue", "enp3s0": "fq_codel"}
    deleted = []
    static_handles = {}

    def call(*args, **_kw):
        if args[:4] == ("tc", "-j", "-d", "qdisc"):
            dev = args[-1]
            kind = roots[dev]
            handle, options = static_handles.get(dev, ("0:", {}))
            return json.dumps([{"kind": kind, "handle": handle, "root": True, "options": options}])
        if args[:4] == ("tc", "-j", "-d", "class"):
            return "[]" if roots[args[-1]] != "cake" else "malformed"
        if args[:3] == ("tc", "-d", "class"):
            return "class cake 1:1 parent 1:"
        if args[:4] == ("tc", "-j", "-d", "filter"):
            return "[]"
        if args in (("ip", "-j", "link", "show"), ("ip", "-j", "-d", "link", "show")):
            return json.dumps([
                {"ifname": dev, "ifindex": idx, "link_type": "ether", "address": f"02:00:00:00:00:{idx:02x}"}
                for idx, dev in enumerate(roots, 2)
            ])
        if args[:3] == ("tc", "qdisc", "add"):
            dev, handle = args[4], args[7]
            roots[dev] = "cake"
            opts = {
                "bandwidth": int(args[10].removesuffix("kbit")) * 125,
                "diffserv": "diffserv4",
                "fwmark": 15,
            }
            if dev == "halo_ap":
                opts.update({"flowmode": "dual-dsthost", "ingress": True})
            else:
                opts.update({"flowmode": "dual-srchost", "nat": True, "ack-filter": "enabled"})
            static_handles[dev] = (handle, opts)
            return ""
        if args[:4] == ("tc", "qdisc", "del", "dev"):
            dev = args[4]
            deleted.append(dev)
            static_handles.pop(dev, None)
            roots[dev] = "fq_codel" if dev == "enp3s0" else "noqueue"
            return ""
        pytest.fail(f"unexpected call: {args}")

    monkeypatch.setattr(state, "sysctls", lambda _run: {"net.core.default_qdisc": "fq_codel"})
    run = SimpleNamespace(dry=False, call=call)
    arm_host = tmp_path / "arm/host"
    arm_host.mkdir(mode=0o700, parents=True)
    arm_host.chmod(0o700)
    (arm_host / "before").mkdir(mode=0o700)
    (arm_host / "before").chmod(0o700)
    before = {
        "links": json.loads(call("ip", "-j", "link", "show")),
        "tc": {dev: state.tc_state(run, dev) for dev in roots},
        "modules": [],
        "netns": {},
        "nft_tables": [],
        "ip-4-route": [],
        "sysctls": {"net.core.default_qdisc": "fq_codel"},
    }
    (arm_host / "before/state.json").write_text(json.dumps(before, indent=2, sort_keys=True) + "\n")
    (arm_host / "before/nft.txt").write_text("\n")
    (arm_host / "before/nm-active.txt").write_text("wired\n")
    for artifact in (arm_host / "before").iterdir():
        artifact.chmod(0o600)
    journal = state.Checkpoint(run, arm_host, before)
    network = hardware.PhoneNetwork("halo_ap", "10.43.0.1", "10.43.0.0/24", "10.43.0.1", "192.0.2.1", True, "10.43.0.1")
    with hardware.active_checkpoints():
        hardware.install_static(run, journal, "enp3s0", (100.0, 100.0), network=network)
    (arm_host / "owned.json").chmod(0o600)
    state.recover_static(run, arm_host)
    assert set(deleted) == {"halo_ap", "enp3s0"}
    assert roots == {"halo_ap": "noqueue", "enp3s0": "fq_codel"}


def test_gateway_class_description_and_session_describe(monkeypatch, tmp_path):
    from contextlib import nullcontext
    from hw import gateway

    assert gateway.class_description("wifi") == gateway.CLASS
    assert gateway.class_description("ethernet") == (
        "gateway (all access-point clients, real ISP via the Ethernet uplink)"
    )

    described = []
    monkeypatch.setattr(gateway, "verify_uplink_retry", lambda *_a, **_kw: None)
    monkeypatch.setattr(gateway.hw, "mkdir", lambda *_a, **_kw: None)
    monkeypatch.setattr(gateway.hw, "describe", lambda _run, _path, _mode, **fields: described.append(fields))
    monkeypatch.setattr(gateway.hw, "checkpoint", lambda *_a, **_kw: nullcontext((None, SimpleNamespace(claim=lambda **_c: None))))
    monkeypatch.setattr(gateway.hw, "start_arm", lambda *_a, **_kw: None)
    monkeypatch.setattr(gateway.Children, "service", lambda *_a, **_kw: nullcontext(None))

    for kind, dev in (("wifi", "wlo1"), ("ethernet", "enp3s0")):
        uplink = wifi_ap.Uplink("192.0.2.1", 6, 2437, kind=kind, dev=dev, sta_associated=(kind == "wifi"))
        network = hardware.PhoneNetwork("halo_ap", "10.43.0.1", "10.43.0.0/24", "10.43.0.1", "192.0.2.1", True, "10.43.0.1")
        gw = gateway.Gateway(SimpleNamespace(dry=True), tmp_path, uplink, network, ("t", "a"))
        with gw.session("halo", 100):
            pass

    assert len(described) == 2
    assert described[0]["class"] == "gateway (all access-point clients, real ISP via the Wi-Fi uplink)"
    assert described[0]["uplink"] == "wifi"
    assert described[1]["class"] == "gateway (all access-point clients, real ISP via the Ethernet uplink)"
    assert described[1]["uplink"] == "ethernet"
    assert described[1]["wan"] == "enp3s0"
