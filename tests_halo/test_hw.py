"""W18 configuration, evidence readers, and scoring without network privileges."""

import ipaddress
import json
import os
import signal
import socket
import struct
import subprocess
import sys

import pytest

from analysis import score_hw
from halo import controller, enforcer
from hw import path_evidence, phone, run as hardware, state
from hw.common import read_json, write_json


def test_interface_defaults_overrides_and_shell_safe_names(monkeypatch):
    monkeypatch.delenv("HALO_LAN", raising=False)
    monkeypatch.delenv("HALO_WAN", raising=False)
    assert enforcer.interface_names() == ("lan0", "wan0")
    monkeypatch.setenv("HALO_LAN", "wlo1")
    assert enforcer.interface_names() == ("wlo1", "wan0")
    monkeypatch.setenv("HALO_WAN", "veth-host")
    assert enforcer.interface_names() == ("wlo1", "veth-host")
    for name in ("veth;false", 'eth"0', "eno1\n", "1234567890123456", "", "wlo1", "mon0"):
        monkeypatch.setenv("HALO_WAN", name)
        with pytest.raises(ValueError, match="HALO_LAN"):
            enforcer.interface_names()


def test_product_entry_points_read_the_same_interface_pair(tmp_path):
    # Import once in a fresh interpreter, just as the controller, API and watchdog do at startup.
    script = """
from halo import api, controller, enforcer, watchdog
assert (controller.LAN, controller.WAN) == ('wlo1', 'eno1')
assert (api.LAN, api.WAN) == ('wlo1', 'eno1')
assert api.enf.rate == {'wlo1': None, 'eno1': None}
assert watchdog.enforcer._shapers(20, 4) == enforcer._shapers(20, 4)
assert [row[0] for row in watchdog.enforcer._shapers(20, 4)] == ['wlo1', 'eno1']
"""
    env = dict(os.environ, HALO_LAN="wlo1", HALO_WAN="eno1", HALO_STATE=str(tmp_path / "state"))
    subprocess.run([sys.executable, "-B", "-c", script], env=env, check=True, timeout=5)


def test_custom_pair_scopes_nft_and_reaches_both_shapers(monkeypatch, fake_sh, state_dir):
    monkeypatch.setattr(enforcer, "LAN", "wlo1")
    monkeypatch.setattr(enforcer, "WAN", "veth-host")
    ruleset = enforcer.nft_table()
    assert 'iifname "wlo1" oifname "veth-host" meta nfproto ipv4' in ruleset
    assert 'oifname "wlo1" ip6' in ruleset
    hook, pair = ruleset.split("chain halo_forward", 1)[1].split("chain pair_forward")
    assert 'iifname "wlo1" oifname "veth-host" goto pair_forward' in hook
    assert 'iifname "veth-host" oifname "wlo1" goto pair_forward' in hook
    assert "meta mark set" not in hook and "meta mark vmap @gate" in pair
    enf = enforcer.Enforcer()
    enf.install(19, 3.8, marks=False)
    assert enf.rate == {"wlo1": 19, "veth-host": 3.8}
    assert sorted(fake_sh.qdisc) == ["veth-host", "wlo1"]


def test_closed_gate_verifies_custom_pair_readback(monkeypatch):
    monkeypatch.setattr(enforcer, "LAN", "wlo1")
    monkeypatch.setattr(enforcer, "WAN", "eno1")
    table = {"family": "inet", "table": "halo"}
    base = dict(table, name="halo_forward", hook="forward", type="filter", prio=-150, policy="accept")
    objects = [{"table": {"family": "inet", "name": "halo"}}, {"chain": base},
               {"chain": dict(table, name="pair_forward")},
               {"map": dict(table, name="gate", type="mark", map="verdict")}]

    def rule(chain, expr):
        return {"rule": dict(table, chain=chain, expr=expr)}

    matches = [
        {"match": {"op": "==", "left": {"meta": {"key": key}}, "right": dev}}
        for key, dev in (("iifname", "wlo1"), ("oifname", "eno1"), ("iifname", "eno1"), ("oifname", "wlo1"))
    ]
    go = {"goto": {"target": "pair_forward"}}
    objects.extend((rule("halo_forward", [*matches[:2], go]), rule("halo_forward", [*matches[2:], go])))
    objects.extend(rule("pair_forward", expr) for expr in enforcer.BASE_RULES)
    monkeypatch.setattr(enforcer, "_nft_objects", lambda *_: objects)
    enforcer._check_closed()
    matches[1]["match"]["right"] = "wan0"
    with pytest.raises(enforcer.GateMismatch, match="pair wiring"):
        enforcer._check_closed()


def test_hotspot_packet_and_conntrack_keys_agree(monkeypatch):
    monkeypatch.setattr(controller, "LAN_CIDRS", (ipaddress.ip_network("10.42.0.0/24"),))
    client, server = "10.42.0.104", "198.18.170.2"
    uplink = struct.pack("!BBHHHBBH4s4sHH", 0x45, 0, 1068, 0, 0, 63, 17, 0,
                         socket.inet_aton(client), socket.inet_aton(server), 20000, 27015)
    downlink = uplink[:12] + uplink[16:20] + uplink[12:16] + struct.pack("!HH", 27015, 20000)
    key, counts = controller.ct_entry_t("udp", server, 27015, client, 20000, 19, 200, 17, 110)
    assert counts == (110, 200, 17, 19)
    assert controller.flow_sample(uplink, socket.AF_INET) == (key, 1068, 63)
    assert controller.flow_sample(downlink, socket.AF_INET) == (key, -1068, 63)


def snapshot(count):
    return {
        "nft": {"nftables": [{"counter": {"family": "inet", "table": "halo_hw", "name": name,
                                        "packets": count, "bytes": count * 150}}
                            for name in ("upload", "download")]},
        "tc": {"wlo1": [{"kind": "cake", "handle": "1:",
                        "tins": [{"sent_packets": count, "sent_bytes": count * 150}]}]},
    }


def test_path_requires_directional_forwarding_and_cake_tin_deltas(tmp_path):
    path = tmp_path / "delta.json"
    before, after = snapshot(1), snapshot(10)
    path_evidence.verify(before, after, path, shaping=True)
    assert read_json(path)["verified"]
    after["tc"] = before["tc"]
    with pytest.raises(ValueError, match="CAKE tins"):
        path_evidence.verify(before, after, path, shaping=True)
    assert "verified" not in read_json(path)
    path_evidence.verify(before, after, path, shaping=False)
    with pytest.raises(ValueError, match="bidirectional"):
        path_evidence.verify(before, before, path, shaping=False)


def test_fq_codel_reconstructs_handle_microseconds_and_flags():
    opts = {"limit": 10240, "target": 5021, "ecn": True, "memory_limit": 33554432,
            "ce_threshold_selector": 2, "ce_threshold_mask": 3}
    assert state.fq_codel_command("eno1", {"handle": "42:", "options": opts}) == (
        "tc", "qdisc", "replace", "dev", "eno1", "root", "handle", "42:", "fq_codel", "limit", "10240",
        "memory_limit", "33554432", "target", "5022us", "ecn", "ce_threshold_selector", "0x2/0x3",
    )
    assert state.fq_codel_command("eno1", {"handle": "0:"}) == ("tc", "qdisc", "del", "dev", "eno1", "root", "handle", "1:")
    opts["unknown"] = 7
    with pytest.raises(RuntimeError, match="unrecognized"):
        state.fq_codel_command("eno1", {"handle": "42:", "options": opts})


def test_snapshot_preflight_accepts_only_a_restorable_original_pair():
    base = {"links": [{"ifname": "wlo1"}, {"ifname": "eno1"}], "netns": {}, "ip-4-route": [{"dst": "default"}],
            "nft_tables": [{"metainfo": {}}, {"table": {"family": "ip", "name": "nm-shared-wlo1"}}],
            "sysctls": {"net.core.default_qdisc": "fq_codel"},
            "tc": {dev: {"qdisc": [{"kind": kind, "handle": "0:", "root": True, "options": {}}],
                         "class": [], "filter": {"root": [], "ingress": [], "egress": []}}
                   for dev, kind in (("wlo1", "noqueue"), ("eno1", "fq_codel"))}}
    state.check_original(base, host=True)
    base["nft_tables"].append({"table": {"family": "inet", "name": "halo"}})
    with pytest.raises(RuntimeError, match="already exists"):
        state.check_original(base, host=True)


def test_restore_diffs_unowned_changes_without_replaying_rules(monkeypatch, tmp_path):
    path = tmp_path / "host"
    before = path / "before"
    before.mkdir(parents=True)
    (before / "nft.txt").write_text("table inet existing {}\n")
    (before / "nm-active.txt").write_text("hotspot\n")
    write_json(before / "state.json", {"sysctls": {}, "modules": []})

    def collect(_run, out):
        out.mkdir()
        (out / "nft.txt").write_text("table inet existing-changed {}\n")
        (out / "nm-active.txt").write_text("hotspot\n")
        write_json(out / "state.json", {"sysctls": {}, "modules": []})

    class NoMutations:
        dry = False

        def call(self, *args, **kwargs):
            pytest.fail(f"restore tried to modify unowned state: {args}")

    monkeypatch.setattr(state, "collect", collect)
    with pytest.raises(RuntimeError, match="restore differs"):
        state.restore(NoMutations(), path)
    assert "+table inet existing-changed" in (path / "after-00/restore.diff").read_text()


@pytest.fixture
def hw_runner(monkeypatch):
    class FakeRunner:
        dry = False
        original = {"wlo1": "noqueue", "eno1": "fq_codel", "veth-host": "noqueue"}
        delete_failures = 0
        connection = "hotspot"

        def __init__(self):
            self.roots = self.original.copy()
            self.deleted = []
            self.static_handles = {}

        def call(self, *args, **kwargs):
            if args[:4] == ("tc", "-j", "-d", "qdisc"):
                dev = args[-1]
                kind = self.roots[dev]
                handle, options = self.static_handles.get(dev, ("1:" if kind == "cake" else "0:", {}))
                return json.dumps([{"kind": kind, "handle": handle, "root": True, "options": options}])
            if args[:4] == ("tc", "-j", "-d", "class"):
                if self.roots[args[-1]] == "cake":
                    return "malformed tc JSON"
                return "[]"
            if args[:3] == ("tc", "-d", "class"):
                return "class cake 1:1 parent 1:"
            if args[:4] == ("tc", "-j", "-d", "filter"):
                return "[]"
            if args in (("ip", "-j", "link", "show"), ("ip", "-j", "-d", "link", "show")):
                return json.dumps([
                    {"ifname": dev, "ifindex": idx, "qdisc": qdisc, "link_type": "ether",
                     "address": f"02:00:00:00:00:{idx:02x}", "mtu": 1500, "operstate": "UP",
                     "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"]}
                    for idx, (dev, qdisc) in enumerate(self.roots.items(), 2)
                ])
            if args[:4] == ("tc", "qdisc", "del", "dev"):
                dev = args[4]
                assert args[5:] == ("root", "handle", self.static_handles.get(dev, ("1:",))[0])
                if self.delete_failures:
                    self.delete_failures -= 1
                    raise RuntimeError(f"injected delete failure on {dev}")
                self.static_handles.pop(dev, None)
                self.deleted.append(dev)
                self.roots[dev] = self.original[dev]
                return ""
            if args == ("cat", "/proc/modules"):
                return ""
            pytest.fail(f"unexpected hardware command: {args}")

        def add_static(self, args):
            dev, handle = args[4], args[7]
            assert args[:4] == ("tc", "qdisc", "add", "dev")
            assert self.roots[dev] == self.original[dev]
            self.roots[dev] = "cake"
            options = {"bandwidth": int(args[10].removesuffix("kbit")) * 125, "diffserv": "diffserv4", "fwmark": 15}
            options.update({"flowmode": "dual-dsthost", "ingress": True} if dev == "wlo1" else
                           {"flowmode": "dual-srchost", "nat": True, "ack-filter": "enabled"})
            self.static_handles[dev] = (handle, options)

    def collect(run, dest):
        dest.mkdir(mode=0o700)
        snapshot = {"links": state.json_cmd(run, "ip", "-j", "link", "show"),
                    "tc": {dev: state.tc_state(run, dev) for dev in run.roots},
                    "modules": [], "netns": {}, "nft_tables": [], "ip-4-route": [], "sysctls": state.sysctls(run)}
        write_json(dest / "state.json", snapshot)
        (dest / "nm-active.txt").write_text(run.connection + "\n")
        (dest / "nft.txt").write_text("\n")
        return snapshot

    monkeypatch.setattr(state, "sysctls", lambda _run: {"net.core.default_qdisc": "fq_codel"})
    monkeypatch.setattr(state, "collect", collect)
    return FakeRunner()


@pytest.mark.parametrize("interrupted", [False, True])
def test_hw_mid_arm_failure_restores_owned_qdiscs(monkeypatch, tmp_path, hw_runner, interrupted):
    monkeypatch.setattr(hardware, "ARMS", ("static",))
    real_call = hw_runner.call

    def call(*args, **kwargs):
        if args[:3] == ("tc", "qdisc", "add"):
            if args[4] == "wlo1":
                hw_runner.add_static(args)
                if interrupted:
                    signal.raise_signal(signal.SIGTERM)
                return ""
            raise RuntimeError("crash after installing first shaper")
        return real_call(*args, **kwargs)

    monkeypatch.setattr(hw_runner, "call", call)
    saved = signal.signal(signal.SIGTERM, hardware.on_signal)
    try:
        with pytest.raises(SystemExit if interrupted else RuntimeError) as failure:
            hardware.live_arms(hw_runner, tmp_path, "hybrid", "198.18.170.2", "veth-host")
    finally:
        signal.signal(signal.SIGTERM, saved)

    if interrupted:
        assert failure.value.code == 128 + signal.SIGTERM
    else:
        assert "crash after installing first shaper" in str(failure.value)
    assert hw_runner.deleted == ["wlo1"]
    assert hw_runner.roots == hw_runner.original
    assert (tmp_path / "static/host/after-00/restore.diff").read_text() == ""


def test_hw_campaign_retries_pending_arm_and_restores_first_snapshot(monkeypatch, tmp_path, hw_runner, capsys):
    del hw_runner.roots["veth-host"]
    out = tmp_path / "campaign"
    out.mkdir()
    stages = []

    def stage(run, folder, mode, _args):
        assert run.roots == {"wlo1": "noqueue", "eno1": "fq_codel"}
        stages.append(mode)
        if mode != "hybrid":
            return
        arm = folder / "static"
        arm.mkdir(parents=True)
        (arm / "partial.json").write_text("{}")
        with hardware.checkpoint(run, folder / "host"), hardware.checkpoint(run, arm / "host") as (_, journal):
            journal.claim(qdiscs=["wlo1"])
            run.roots["wlo1"] = "cake"
            run.delete_failures = 2  # Both the arm cleanup and the stage's retry fail.
            raise ValueError("crash in STATIC")

    monkeypatch.setattr(hardware, "stage", stage)
    assert hardware.campaign(hw_runner, out, None) is False
    assert stages == ["native", "hybrid", "physical"]
    assert hw_runner.deleted == ["wlo1"]
    assert "crash in STATIC" in read_json(out / "hybrid/failure.json")["traceback"]
    assert (out / "hybrid/static/partial.json").read_text() == "{}"
    assert sorted(p.name for p in (out / "host").glob("after-*")) == [f"after-{i:02}" for i in range(7)]
    assert all(p.read_text() == "" for p in (out / "host").glob("after-*/restore.diff"))
    assert f"Campaign host CLEAN against {out / 'host/before'}" in capsys.readouterr().out


def test_hw_final_restore_detects_drift_from_first_snapshot(monkeypatch, tmp_path, hw_runner, capsys):
    del hw_runner.roots["veth-host"]
    out = tmp_path / "campaign"
    out.mkdir()

    def stage(run, folder, _mode, _args):
        run.connection = "changed between checkpoints"
        folder.mkdir()
        with hardware.checkpoint(run, folder / "host"):
            pass

    monkeypatch.setattr(hardware, "stage", stage)
    with pytest.raises(RuntimeError, match="restore differs"):
        hardware.campaign(hw_runner, out, None)
    assert (out / "native/host/after-00/restore.diff").read_text() == ""
    assert not (out / "hybrid").exists()
    assert not (out / "physical").exists()
    assert (out / "host/after-00/restore.diff").read_text() == ""
    assert "+changed between checkpoints" in (out / "host/after-01/restore.diff").read_text()
    assert f"Campaign host DIFF against {out / 'host/before'}" in capsys.readouterr().out


def test_hw_campaign_interrupt_survives_failed_stage_cleanup(monkeypatch, tmp_path, hw_runner, capsys):
    del hw_runner.roots["veth-host"]
    out = tmp_path / "campaign"
    out.mkdir()

    def stage(run, folder, mode, _args):
        assert mode == "native"
        folder.mkdir()
        with hardware.checkpoint(run, folder / "host") as (_, journal):
            journal.claim(qdiscs=["wlo1"])
            run.roots["wlo1"] = "cake"
            run.delete_failures = 1
            signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(hardware, "stage", stage)
    saved = signal.signal(signal.SIGTERM, hardware.on_signal)
    try:
        with pytest.raises(SystemExit) as failure:
            hardware.campaign(hw_runner, out, None)
    finally:
        signal.signal(signal.SIGTERM, saved)

    assert failure.value.code == 128 + signal.SIGTERM
    assert hw_runner.deleted == ["wlo1"]
    assert (out / "host/after-00/restore.diff").read_text() == ""
    assert f"Campaign host CLEAN against {out / 'host/before'}" in capsys.readouterr().out


def test_hw_preflight_rejects_cake_even_with_matching_stale_journal(monkeypatch, tmp_path, hw_runner):
    del hw_runner.roots["veth-host"]
    before = tmp_path / "prior-run/hybrid/static/host/before"
    before.parent.mkdir(parents=True)
    state.collect(hw_runner, before)
    journal = before.parent / "owned.json"
    owned = {"qdiscs": ["wlo1"], "clsact": True}
    write_json(journal, owned)
    hw_runner.roots["wlo1"] = "cake"
    out = tmp_path / "campaign"
    out.mkdir()

    def stage(*args):
        pytest.fail("campaign started workloads with an incompatible baseline")

    monkeypatch.setattr(hardware, "stage", stage)
    with pytest.raises(RuntimeError, match="must have a plain noqueue"):
        hardware.campaign(hw_runner, out, None)
    assert hw_runner.deleted == []
    assert read_json(journal) == owned
    assert read_json(out / "host/before/state.json")["tc"]["wlo1"]["qdisc"][0]["kind"] == "cake"


@pytest.mark.parametrize("missing_baseline", [False, True])
def test_hw_manual_restore_ignores_requested_and_unrelated_journals(tmp_path, hw_runner, missing_baseline):
    host = tmp_path / "host"
    for checkpoint in (host, tmp_path / "hybrid/static/host"):
        checkpoint.mkdir(parents=True)
        state.collect(hw_runner, checkpoint / "before")
        write_json(checkpoint / "owned.json", {"qdiscs": ["wlo1"]})
    hw_runner.roots["wlo1"] = "cake"
    if missing_baseline:
        (host / "before/nft.txt").unlink()
        with pytest.raises(FileNotFoundError):
            state.restore(hw_runner, host)
    else:
        with pytest.raises(RuntimeError, match="restore differs"):
            state.restore(hw_runner, host)
    assert hw_runner.deleted == []


@pytest.mark.parametrize("cleanup, args", [
    (state.remove_monitor, (None,)),
    (state.remove_namespace, (None,)),
    (state.delete_table, ("halo", None)),
])
def test_hw_cleanup_rejects_missing_identity(cleanup, args, hw_runner):
    with pytest.raises(RuntimeError, match="ownership unverified"):
        cleanup(hw_runner, *args)


def test_hw_cleanup_rejects_replacement_objects(monkeypatch, hw_runner):
    monkeypatch.setattr(state, "namespace_id", lambda _name: "1:3")
    monkeypatch.setattr(state, "table_handle", lambda _run, _table: 12)

    def call(*args, **kwargs):
        assert args == ("ip", "-j", "-d", "link", "show")
        return json.dumps([{"ifname": "mon0", "ifindex": 12, "linkinfo": {"info_kind": "dummy"}}])

    monkeypatch.setattr(hw_runner, "call", call)
    for cleanup, args in (
        (state.remove_monitor, (11,)),
        (state.remove_namespace, ("1:2",)),
        (state.delete_table, ("halo", 11)),
    ):
        with pytest.raises(RuntimeError, match="identity changed"):
            cleanup(hw_runner, *args)


def test_hw_namespace_cleanup_leaves_untracked_processes_alone(monkeypatch, hw_runner):
    monkeypatch.setattr(state, "namespace_id", lambda _name: "1:2")

    def call(*args, **kwargs):
        assert args == ("ip", "netns", "pids", hardware.NS)
        return "123"

    monkeypatch.setattr(hw_runner, "call", call)
    with pytest.raises(RuntimeError, match="still has processes"):
        state.remove_namespace(hw_runner, "1:2")


def test_latency_and_receiver_goodput_parsers():
    observations = [{"sent_s": t, "rtt_ms": rtt} for t, rtt in enumerate((300, 10, None, 40, 300))]
    assert score_hw.latency(observations, 1, 4) == (25.0, 38.5, 39.7, pytest.approx(100 / 3), "2/3")
    assert score_hw.latency(observations, 2, 3) == (None, None, None, 100.0, "0/1")
    with pytest.raises(ValueError, match="no probes"):
        score_hw.latency(observations, 6, 7)
    assert score_hw.iperf_load({"end": {"sum_received": {"bytes": 20, "bits_per_second": 2e6, "seconds": 10}}}) == (2.0, 10)
    with pytest.raises(ValueError, match="iperf3 error"):
        score_hw.iperf_load({"error": "no server"})


def test_physical_parser_checks_byte_budget_and_uses_payload_windows():
    endpoint = "198.51.100.1"
    curl = {"http_code": 200, "remote_ip": endpoint, "time_starttransfer": 2, "time_pretransfer": 1,
            "time_total": 8, "time_posttransfer": 1.9, "size_download": phone.DOWNLOAD_BYTES,
            "size_upload": phone.UPLOAD_BYTES}
    assert score_hw.https_load(curl, "download", endpoint) == (80, 2, 8)
    assert score_hw.https_load(curl, "upload", endpoint) == (96, 1, 1.9)
    curl["size_download"] += 1
    with pytest.raises(ValueError, match="transferred"):
        score_hw.https_load(curl, "download", endpoint)
    assert int(phone.commands("physical", "download", endpoint)[
        phone.commands("physical", "download", endpoint).index("--max-filesize") + 1]) == phone.DOWNLOAD_BYTES


def test_hw_table_claim_precedes_controller_start(monkeypatch, tmp_path, hw_runner):
    from contextlib import ExitStack

    journal = state.Checkpoint(hw_runner, tmp_path, {})
    commands = []

    def call(*args, **kwargs):
        commands.append(args)
        if args == ("nft", "-e", "-a", "-f", "-"):
            marker = journal.record["marking_table"]["marker"]
            assert kwargs["payload"].splitlines()[:2] == ["create table inet halo", f"add counter inet halo {marker}"]
            assert "destroy table" not in kwargs["payload"]
            upload = f'iifname "{hardware.LAN}" oifname "{hardware.WAN}"'
            download = f'iifname "{hardware.WAN}" oifname "{hardware.LAN}"'
            assert f"{upload} goto pair_forward" in kwargs["payload"]
            assert f"{download} goto pair_forward" in kwargs["payload"]
            samples = [line.strip() for line in kwargs["payload"].splitlines() if "log group" in line]
            assert len(samples) == 11
            assert all(line.startswith(f"{upload} meta nfproto ipv4 ") for line in samples)
            return "add table inet halo # handle 71\n"
        return ""

    def service(*args, **kwargs):
        assert args[2] == "hw.controller"
        assert read_json(tmp_path / "owned.json")["marking_table"] == {
            "marker": args[3], "handle": 71,
        }
        raise RuntimeError("controller startup failed")

    monkeypatch.setattr(hw_runner, "call", call)
    monkeypatch.setattr(hw_runner, "service", service, raising=False)
    monkeypatch.setattr(state, "json_cmd", lambda *_: [{"ifindex": 5}])
    monkeypatch.setattr(state, "marked_table_handle", lambda *_, **__: 71)
    with ExitStack() as stack, pytest.raises(RuntimeError, match="controller startup failed"):
        hardware.start_arm(hw_runner, tmp_path, "physical", "halo", hardware.WAN, journal, stack)
    state.delete_marking_table(hw_runner, **journal.record["marking_table"])
    assert commands[-1] == ("nft", "delete", "table", "inet", "handle", "71")


def test_hw_marking_identity_refuses_unmarked_table(monkeypatch, hw_runner):
    monkeypatch.setattr(state, "table_handle", lambda *_: 71)
    monkeypatch.setattr(state, "json_cmd", lambda *_: {
        "nftables": [{"table": {"family": "inet", "name": "halo", "handle": 71}}],
    })
    monkeypatch.setattr(hw_runner, "call", lambda *_: pytest.fail("unowned table was deleted"))
    with pytest.raises(RuntimeError, match="ownership unverified"):
        state.delete_marking_table(hw_runner, "hw_owner_expected", 71)


@pytest.mark.parametrize("readback", ["counter", "empty", "replaced"])
def test_hw_marking_table_echo_and_json_readback(monkeypatch, tmp_path, hw_runner, readback):
    journal = state.Checkpoint(hw_runner, tmp_path, {})
    deleted = []
    table = {"family": "inet", "name": "halo", "handle": 9}

    def call(*args, **kwargs):
        receipt = read_json(tmp_path / "owned.json")["marking_table"]
        marker = receipt["marker"]
        if args == ("nft", "-e", "-a", "-f", "-"):
            assert kwargs["capture"] is True
            assert kwargs["payload"].splitlines()[:4] == [
                "create table inet halo", f"add counter inet halo {marker}", "", "table inet halo {",
            ]
            return "create table inet halo # handle 9\nadd chain inet halo marks # handle 20\n"
        if args == ("nft", "-j", "-a", "list", "tables"):
            return json.dumps({"nftables": [{"metainfo": {"version": "1.0.9"}}, {"table": table}]})
        if args == ("nft", "-j", "-a", "list", "table", "inet", "halo"):
            assert receipt.get("echo_handle", receipt.get("handle")) == 9
            objects = [{"metainfo": {"version": "1.0.9"}}, {"table": table}]
            if readback == "counter":
                objects.append({"counter": {"family": "inet", "table": "halo", "name": marker,
                                            "handle": 10, "packets": 0, "bytes": 0}})
            return json.dumps({"nftables": objects})
        assert args == ("nft", "delete", "table", "inet", "handle", "9")
        deleted.append(args[-1])

    def attempt(fn, *args, **kwargs):
        if readback == "replaced":
            with pytest.raises(RuntimeError, match="identity changed"):
                fn(*args, **kwargs)
            return False
        fn(*args, **kwargs)
        return True

    monkeypatch.setattr(hw_runner, "call", call)
    if readback == "counter":
        marker, handle = hardware.create_marking_table(hw_runner, journal, hardware.WAN)
        assert journal.record == {"marking_table": {"marker": marker, "handle": handle}}
    else:
        with pytest.raises(RuntimeError, match="ownership unverified"):
            hardware.create_marking_table(hw_runner, journal, hardware.WAN)
        if readback == "replaced":
            table["handle"] = 11
    state.rollback(journal, attempt)
    assert deleted == ([] if readback == "replaced" else ["9"])


def test_hw_unload_orders_proc_module_holders_before_dependencies(monkeypatch, hw_runner):
    loaded = {
        "nf_nat": "nft_nat,nft_chain_nat,",
        "nf_defrag_ipv4": "nf_conntrack,",
        "nf_conntrack": "nf_nat,nft_nat,",
        "nft_chain_nat": "-",
        "nft_nat": "-",
        "nf_tables": "nft_nat,nft_chain_nat,",
        "unrelated": "-",
    }
    removed = []

    def call(*args, **kwargs):
        if args == ("cat", "/proc/modules"):
            return "\n".join(f"{mod} 123 0 {holders} Live 0x0" for mod, holders in loaded.items())
        command, mod = args
        assert command == "rmmod"
        assert not set(loaded[mod].rstrip(",").split(",")) & loaded.keys()
        removed.append(mod)
        del loaded[mod]

    monkeypatch.setattr(hw_runner, "call", call)
    state.unload(hw_runner, ["nf_tables"])
    assert set(removed[:2]) == {"nft_nat", "nft_chain_nat"}
    assert removed[2:] == ["nf_nat", "nf_conntrack", "nf_defrag_ipv4"]
    assert set(loaded) == {"nf_tables", "unrelated"}


def test_hw_preinstalled_table_must_still_be_owned_to_open_gate(monkeypatch, fake_sh, state_dir):
    from halo import enforcer

    def replaced():
        raise RuntimeError("table replaced")

    enf = enforcer.Enforcer(verify_preinstalled_table=replaced)
    with pytest.raises(RuntimeError, match="table replaced"):
        enf.install(20, 4)
    enf._ready_to_open = True
    with pytest.raises(RuntimeError, match="table replaced"):
        enf.open_gate()
    assert not enf._ready_to_open


@pytest.mark.parametrize("replacement", [False, True])
def test_hw_path_table_recovers_lost_readback(monkeypatch, tmp_path, hw_runner, replacement):
    journal = state.Checkpoint(hw_runner, tmp_path, {})
    reads = 0
    deleted = []

    def call(*args, **kwargs):
        nonlocal reads
        if args == ("nft", "-f", "-"):
            marker = read_json(tmp_path / "owned.json")["path_table"]["marker"]
            batch = kwargs["stdin"].read_text().splitlines()
            assert batch[:2] == ["create table inet halo_hw", f"add counter inet halo_hw {marker}"]
            return ""
        if args[-2:] == ("list", "tables"):
            reads += 1
            if reads == 1:
                raise RuntimeError("lost nft readback")
            return json.dumps({"nftables": [{"table": {"family": "inet", "name": "halo_hw", "handle": 98}}]})
        if args[-4:] == ("list", "table", "inet", "halo_hw"):
            marker = "foreign" if replacement else journal.record["path_table"]["marker"]
            return json.dumps({"nftables": [
                {"table": {"family": "inet", "name": "halo_hw", "handle": 98}},
                {"counter": {"family": "inet", "table": "halo_hw", "name": marker}},
            ]})
        assert args == ("nft", "delete", "table", "inet", "handle", "98")
        deleted.append(args[-1])
        return ""

    def attempt(fn, *args, **kwargs):
        if replacement:
            with pytest.raises(RuntimeError, match="ownership unverified"):
                fn(*args, **kwargs)
            return False
        fn(*args, **kwargs)
        return True

    monkeypatch.setattr(hw_runner, "call", call)
    with pytest.raises(RuntimeError, match="lost nft readback"):
        hardware.install_path_table(hw_runner, tmp_path, hardware.WAN, "198.51.100.2", 443, False, journal)
    assert set(journal.record["path_table"]) == {"marker"}
    state.rollback(journal, attempt)
    assert deleted == ([] if replacement else ["98"])


@pytest.mark.parametrize("drift", [None, "boot", "baseline", "configuration", "receipt"])
def test_hw_interrupted_static_recovers_only_matching_roots(monkeypatch, tmp_path, hw_runner, drift):
    baseline = state.collect(hw_runner, tmp_path / "before")
    for artifact in (tmp_path / "before").iterdir():
        artifact.chmod(0o600)
    journal = state.Checkpoint(hw_runner, tmp_path, baseline)
    call = hw_runner.call

    def install(*args, **kwargs):
        if args[:3] == ("tc", "qdisc", "add"):
            receipt = read_json(tmp_path / "owned.json")["static_cake"][args[4]]
            assert receipt["handle"] == args[7] and args[7] != "1:"
            assert "root" not in receipt
            hw_runner.add_static(args)
            return ""
        return call(*args, **kwargs)

    monkeypatch.setattr(hw_runner, "call", install)
    hardware.install_static(hw_runner, journal, hardware.WAN, (100, 100))
    if drift == "boot":
        monkeypatch.setattr(state, "recovery_epoch", lambda: ("another boot", 1))
    elif drift == "baseline":
        (tmp_path / "before/nft.txt").write_text("changed\n")
    elif drift == "configuration":
        hw_runner.static_handles["eno1"][1]["bandwidth"] += 10
    elif drift == "receipt":
        record = read_json(tmp_path / "owned.json")
        del record["static_cake"]["eno1"]["root"]
        write_json(tmp_path / "owned.json", record)

    (tmp_path / "owned.json").chmod(0o600)
    if drift:
        with pytest.raises(RuntimeError, match="identity or baseline changed|ownership unverified"):
            state.recover_static(hw_runner, tmp_path)
        assert hw_runner.deleted == []
    else:
        state.recover_static(hw_runner, tmp_path)
        assert set(hw_runner.deleted) == {"eno1", "wlo1"}
        assert hw_runner.roots == hw_runner.original
        state.recover_static(hw_runner, tmp_path)
        assert len(hw_runner.deleted) == 2


@pytest.mark.parametrize("replacement", [None, "handle", "config", "device", "failed-add"])
def test_hw_campaign_unwinds_static_after_lost_readback(monkeypatch, tmp_path, hw_runner, replacement):
    del hw_runner.roots["veth-host"]
    monkeypatch.setattr(hardware, "CLASSES", {"physical": "physical"})
    runner_call = hw_runner.call
    lose_readback = False

    def call(*args, **kwargs):
        nonlocal lose_readback
        if args[:3] == ("tc", "qdisc", "add"):
            hw_runner.add_static(args)
            if replacement == "failed-add":
                raise RuntimeError("exclusive add was not acknowledged")
            lose_readback = True
            return ""
        if args[:4] == ("tc", "-j", "-d", "qdisc") and lose_readback:
            lose_readback = False
            handle, config = hw_runner.static_handles["wlo1"]
            if replacement == "handle":
                hw_runner.static_handles["wlo1"] = ("8001:", config)
            elif replacement == "config":
                config["bandwidth"] += 125
            raise RuntimeError("lost STATIC readback")
        if args == ("ip", "-j", "-d", "link", "show") and replacement == "device" and hw_runner.static_handles:
            links = json.loads(runner_call(*args, **kwargs))
            links[0]["address"] = "02:00:00:00:ff:ff"
            return json.dumps(links)
        return runner_call(*args, **kwargs)

    def stage(run, folder, mode, _args):
        folder.mkdir()
        arm = folder / "static"
        arm.mkdir()
        with hardware.checkpoint(run, arm / "host") as (_, journal):
            hardware.start_arm(run, arm, mode, "static", hardware.WAN, journal, None)

    monkeypatch.setattr(hw_runner, "call", call)
    monkeypatch.setattr(hardware, "stage", stage)
    if replacement is None:
        assert hardware.campaign(hw_runner, tmp_path, None) is False
        assert hw_runner.deleted == ["wlo1"]
        assert (tmp_path / "host/after-01/restore.diff").read_text() == ""
        assert "lost STATIC readback" in read_json(tmp_path / "physical/failure.json")["error"]
    else:
        with pytest.raises(RuntimeError, match="restore differs"):
            hardware.campaign(hw_runner, tmp_path, None)
        assert hw_runner.deleted == []
        assert hw_runner.roots["wlo1"] == "cake"


def test_w19_dry_run_schedules_original_matrix_and_bounded_phone_trials():
    import re

    result = subprocess.run([sys.executable, "-B", "-m", "hw.run", "all", "--w19", "--dry-run"],
                            check=True, capture_output=True, text=True)
    cells = {"S1": ("C0", "C1", "C3"), "S2": ("C1", "C3"), "S4": ("C3",),
             "S6": ("C3",), "S7": ("C3",), "CPU": ("C1", "C3")}
    jobs = re.findall(r" -m scenarios\.run (\S+) (\S+) ([123]) --out-dir (\S+)([^\n]*)", result.stdout)
    assert len(jobs) == 30
    assert {(scenario, cfg, rep) for scenario, cfg, rep, _, _ in jobs} == {
        (scenario, cfg, str(rep)) for scenario, configs in cells.items() for cfg in configs for rep in (1, 2, 3)
    }
    assert len({folder for _, _, _, folder, _ in jobs}) == 30
    assert all(("--w19-proof" in flags) == (cfg == "C3") for _, cfg, _, _, flags in jobs)
    for mode in ("hybrid", "physical"):
        for direction in ("download", "upload"):
            assert result.stdout.count(f"python3 - {mode} {direction} ") == 9
    assert result.stdout.count("sleep 10 &&") == 9
    assert result.stdout.count("Compare exact W19 pinned baseline") == 7
    assert 3 * phone.DOWNLOAD_BYTES <= 200_000_000
    assert 3 * phone.UPLOAD_BYTES <= 200_000_000


def test_w19_product_proof_rejects_stationary_product_counters(tmp_path):
    def measured(aux, product):
        item = snapshot(aux)
        item["tc"]["eno1"] = item["tc"]["wlo1"]
        item["halo"] = {"nftables": [
            {"map": {"family": "inet", "table": "halo", "name": "gate",
                     "elem": [[2, {"jump": {"target": "marks"}}]]}},
            *({"counter": {"family": "inet", "table": "halo", "name": f"w19_{name}",
                           "packets": product, "bytes": 150 * product}} for name in ("upload", "download")),
        ]}
        return item

    path = tmp_path / "proof.json"
    with pytest.raises(ValueError, match="inet halo counters did not advance"):
        path_evidence.verify(measured(1, 1), measured(10, 1), path, shaping=True, product=True)
    assert "verified" not in read_json(path)
    path_evidence.verify(measured(1, 1), measured(10, 3), path, shaping=True, product=True)
    score_hw.verified_path(path, product=True)
    assert read_json(path)["inet_halo"]["w19_upload"] == {"packets": 2, "bytes": 300}


def test_w19_report_tracks_missing_trials_and_pinned_gates(tmp_path):
    report, complete = score_hw.w19_report(tmp_path)
    assert not complete
    assert report.count("Verified trials: 0/9.") == 2
    assert "Verified trials: 0/30." in report
    assert "Pinned baseline final missing" in report
    assert "native/CPU/C3/r03" in report
    assert "physical/halo/r03" in report
    assert "Campaign evidence: INCOMPLETE" in report


@pytest.mark.parametrize("failure", [None, "timeout", "bulk exit", "missing sidecar"])
def test_w19_s6_waits_for_both_generator_outputs(tmp_path, failure):
    from scenarios.run import finish_w19_s6

    waited = []

    class Generator:
        def __init__(self, name, files):
            self.name, self.files = name, files

        def wait(self, timeout):
            assert 0 < timeout <= 20
            waited.append(self.name)
            if failure == "timeout":
                raise subprocess.TimeoutExpired(self.name, timeout)
            if failure == "bulk exit" and self.name == "bulk":
                return 1
            for filename in self.files:
                if failure != "missing sidecar" or filename != "call.csv.json":
                    (tmp_path / filename).write_text("flushed")
            return 0

    call = Generator("call", ("call.csv", "call.csv.json"))
    bulk = Generator("bulk", ("bulk.json",))
    if failure is None:
        finish_w19_s6(tmp_path, call, bulk)
    else:
        match = {"timeout": "call generator timed out", "bulk exit": "bulk generator exited",
                 "missing sidecar": r"missing or empty: .*call\.csv\.json"}[failure]
        with pytest.raises(RuntimeError, match=match):
            finish_w19_s6(tmp_path, call, bulk)
    assert waited == (["call"] if failure == "timeout" else ["call", "bulk"])


@pytest.mark.parametrize(("cfg", "cpu", "expected"), [
    ("C1", {"ctl_pct_of_core": float("nan"), "ctl_cpu_s": float("nan"), "threads_pct": {}},
     "Controller CPU 0.00% of one core (static CAKE, no controller process)"),
    ("C1", {"ctl_pct_of_core": 0, "ctl_cpu_s": 0, "threads_pct": {}},
     "Controller CPU 0.00% of one core (static CAKE, no controller process)"),
    ("C1", {"ctl_pct_of_core": 0.2, "threads_pct": {}}, None),
    ("C1", {"ctl_pct_of_core": float("nan"), "ctl_cpu_s": 0.1, "threads_pct": {}}, None),
    ("C1", {"ctl_pct_of_core": float("nan"), "threads_pct": {"python": 0}}, None),
    ("C1", {"ctl_pct_of_core": None, "threads_pct": {}}, None),
    ("C3", {"ctl_pct_of_core": 1.8}, "Controller CPU 1.80% of one core"),
    ("C3", {"ctl_pct_of_core": float("nan")}, None),
    ("C3", {"ctl_pct_of_core": -1}, None),
    ("C3", {"ctl_pct_of_core": None}, None),
])
def test_w19_native_cpu_baseline_and_invalid_measurements(monkeypatch, tmp_path, cfg, cpu, expected):
    from types import SimpleNamespace
    from analysis import analyze

    meta = {"scenario": "CPU", "config": cfg, "rep": 1, "cpu": cpu}
    monkeypatch.setattr(analyze, "Run", lambda *_: SimpleNamespace(complete=True, meta=meta, scn="CPU"))
    monkeypatch.setattr(analyze, "parse_harness", lambda *_: None)
    monkeypatch.setattr(analyze, "call_metrics", lambda *_, **__: {"n_load": 1, "loss_load": 0})
    monkeypatch.setattr(score_hw, "verified_restore", lambda *_: None)
    monkeypatch.setattr(score_hw, "verified_path", lambda *_, **__: None)
    raw = tmp_path / "scenario"
    raw.mkdir()
    write_json(raw / "bulk.json", {"end": {"sum_received": {
        "bytes": 125000, "bits_per_second": 1000000, "seconds": 1,
    }}})
    args = (tmp_path, "CPU", cfg, 1, {"arm": "static" if cfg == "C1" else "halo"})
    if expected is None:
        with pytest.raises(ValueError, match="invalid .*measurement"):
            score_hw.w19_native_rows(*args)
    else:
        rows, missing, failed = score_hw.w19_native_rows(*args)
        assert rows[0][-1] == expected
        assert not missing and not failed


def test_w19_pinned_baseline_ignores_counter_values_but_rejects_ruleset_drift(monkeypatch, tmp_path):
    from hashlib import sha256

    pinned = tmp_path / "pinned"
    pinned.mkdir()
    host = tmp_path / "host"
    host.mkdir()
    files = {
        "tc.txt": "fq_codel\nnoqueue\n",
        "nft.txt": "counter packets 1 bytes 100 accept\n",
        "netns.txt": "",
        "links.txt": "lo\n",
        "nm_active.txt": "wired\n",
        "routes.txt": "IPv4\nlocal 2001:db8::1 dev eno1 table local proto kernel metric 0 pref medium\n",
        "addr.txt": "2: eno1: <UP>\n    inet6 2001:db8::1/64 scope global temporary dynamic\n",
        "sysctl.txt": "net.ipv4.ip_forward = 1\n",
    }
    for name, content in files.items():
        (pinned / name).write_text(content)
    manifest = "".join(f"{sha256(value.encode()).hexdigest()}  {key}\n" for key, value in files.items())
    (pinned / "SHA256SUMS").write_text(manifest)
    monkeypatch.setattr(hardware, "PINNED_BASELINE", pinned)
    monkeypatch.setattr(hardware, "PINNED_MANIFEST", sha256(manifest.encode()).hexdigest())

    outputs = {
        ("tc", "qdisc", "show", "dev", hardware.WAN): "fq_codel\n",
        ("tc", "qdisc", "show", "dev", hardware.LAN): "noqueue\n",
        ("nft", "list", "ruleset"): "counter packets 5 bytes 500 accept\n",
        ("ip", "netns", "list"): "",
        ("ip", "-br", "link", "show"): "lo\n",
        ("nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show", "--active"): "wired\n",
        ("ip", "-4", "route", "show", "table", "all"): "IPv4\n",
        ("ip", "-6", "route", "show", "table", "all"):
            "local 2001:db8::2 dev eno1 table local proto kernel metric 0 pref medium\n",
        ("ip", "-6", "addr", "show", "dev", hardware.WAN):
            "2: eno1: <UP>\n    inet6 2001:db8::2/64 scope global temporary deprecated dynamic\n",
        ("sysctl", "net.ipv4.ip_forward"): files["sysctl.txt"],
    }
    runner = hardware.Runner()
    monkeypatch.setattr(runner, "call", lambda *cmd, capture: outputs[cmd])
    hardware.check_pinned_baseline(runner, host, "before-native")
    assert (host / "pinned-before-native/restore.diff").read_text() == ""
    raw = (host / "pinned-before-native/routes.raw.diff").read_text()
    assert "-local 2001:db8::1" in raw and "+local 2001:db8::2" in raw
    outputs["nft", "list", "ruleset"] = "counter packets 5 bytes 500 drop\n"
    with pytest.raises(RuntimeError, match="differs from W19 pinned baseline"):
        hardware.check_pinned_baseline(runner, host, "after-native")
    assert "+counter drop" in (host / "pinned-after-native/restore.diff").read_text()


def test_w19_stage_failure_stops_after_rollback_and_pinned_check(monkeypatch, tmp_path, hw_runner):
    from types import SimpleNamespace

    del hw_runner.roots["veth-host"]
    stages, pinned = [], []

    def stage(run, folder, mode, _args):
        stages.append(mode)
        with hardware.checkpoint(run, folder / "host") as (_, journal):
            journal.claim(qdiscs=["wlo1"])
            run.roots["wlo1"] = "cake"
            raise ValueError("native trial failed")

    out = tmp_path / "campaign"
    out.mkdir()
    # The fake checkpoint expects each stage directory to exist.
    def failing_stage(run, folder, mode, args):
        folder.mkdir()
        stage(run, folder, mode, args)

    def pinned_check(run, _folder, tag):
        assert run.roots == {"wlo1": "noqueue", "eno1": "fq_codel"}
        pinned.append(tag)

    monkeypatch.setattr(hardware, "stage", failing_stage)
    monkeypatch.setattr(hardware, "check_pinned_baseline", pinned_check)
    assert hardware.campaign(hw_runner, out, SimpleNamespace(w19=True)) is False
    assert stages == ["native"]
    assert pinned == ["before-native", "after-native", "final"]
    assert hw_runner.deleted == ["wlo1"]
    assert read_json(out / "native/failure.json")["error"] == "native trial failed"


@pytest.mark.parametrize("text_readback", [False, True])
@pytest.mark.parametrize(("rate", "end", "last_count", "error"), [
    (625_000, 250, 9, None),
    (2_500_000, 250, 9, "20 to 5"),
    (625_000, 190, 9, "during the download"),
    (625_000, 250, 6, "both sides"),
])
def test_w19_step_evidence_checks_rate_window_and_scoped_traffic(tmp_path, rate, end, last_count, error, text_readback):
    write_json(tmp_path / "step-download-window.json", {"start_ns": 100, "end_ns": end})
    write_json(tmp_path / "download-before.json", snapshot(1))
    write_json(tmp_path / "download-after.json", snapshot(last_count))
    for tag, timestamps, actual, count in (
        ("before", (150, 160), 2_500_000, 4), ("after", (180, 200), rate, 6),
    ):
        stem = tmp_path / f"step-{tag}"
        for suffix, ts in zip((".start", ".end"), timestamps):
            stem.with_suffix(suffix).write_text(str(ts))
        tc = stem.with_suffix(".tc.json")
        if text_readback:
            mbit = actual // 125_000
            tc.write_text(f"class htb 1:1 root leaf 10: prio 0 rate {mbit}Mbit ceil {mbit}Mbit "
                          "burst 15000b cburst 15000b\n")
        else:
            write_json(tc, [{"kind": "htb", "handle": "1:1", "options": {"rate": actual, "ceil": actual}}])
        write_json(stem.with_suffix(".nft.json"), snapshot(count)["nft"])
    if error:
        with pytest.raises(ValueError, match=error):
            path_evidence.verify_step(tmp_path)
    else:
        path_evidence.verify_step(tmp_path)


def test_w19_safety_distinguishes_missing_and_measured_failures(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from analysis import analyze

    run = SimpleNamespace(scn="S4", f=lambda name: tmp_path / name)
    monkeypatch.setattr(analyze, "s4_metrics", lambda _run: {
        "controller_killed_rel_grant_s": 8.0, "after_grant_s": 18.0, "expiry_ok": False,
    })
    notes, missing, failed = score_hw.w19_safety(run)
    assert missing and failed
    assert "Crash lease expiry 18.00 s (FAIL)" in notes and "Incomplete safety evidence: Bulk floor" in notes

    run.scn = "S6"
    monkeypatch.setattr(analyze, "s6_metrics", lambda _run: {
        "restore_s": 0.8, "rollback_ok": True, "safe_s": 3.2,
    })
    _, missing, failed = score_hw.w19_safety(run)
    assert missing and not failed
    for name in ("safe.json", "watchdog_trip.json"):
        write_json(tmp_path / name, {"verified": True})
    notes, missing, failed = score_hw.w19_safety(run)
    assert failed and not missing
    assert "Rollback 0.80 s (PASS)" in notes and "SAFE after kill 3.20 s (FAIL)" in notes


@pytest.mark.parametrize(("blocked", "missing", "failures", "verified", "reason"), [
    ("native", True, 0, 29, "Incomplete safety evidence: SAFE after kill"),
    ("native", False, 1, 30, "SAFE after kill 3.20 s (FAIL)"),
    ("hybrid", False, 0, 8, "no probes sent during the measured transfer"),
])
def test_w19_normal_return_rejects_bad_phase_before_next_workload(
        monkeypatch, tmp_path, hw_runner, blocked, missing, failures, verified, reason):
    from contextlib import contextmanager

    del hw_runner.roots["veth-host"]
    out = tmp_path / "campaign"
    out.mkdir()
    stages = []

    def stage(run, folder, mode, _args):
        stages.append(mode)
        folder.mkdir()
        with hardware.checkpoint(run, folder / "host"):
            cells = hardware.W19_NATIVE if mode == "native" else [(arm, "") for arm in hardware.ARMS]
            for cell, cfg in cells:
                for rep in hardware.W19_REPS:
                    trial = folder / cell / cfg / f"r{rep:02d}"
                    trial.mkdir(parents=True)
                    write_json(trial / "run.json", {
                        "class": hardware.CLASSES[mode], "rep": rep, "scenario": cell,
                        "config": cfg, "arm": cell, "step": True,
                    })

    def native(_folder, scenario, _cfg, rep, _meta):
        if blocked == "native" and (scenario, rep) == ("S6", 1):
            return [(reason,)], missing, bool(failures)
        return [], False, False

    def phone_rows(_mode, arm, folder, _meta, *, w19):
        assert w19
        if arm == "halo" and folder.name == "r01":
            score_hw.latency([], 1.0, 10.0)
        return []

    def pinned(run, folder, tag):
        assert run.roots == {"wlo1": "noqueue", "eno1": "fq_codel"}
        receipt = folder / f"pinned-{tag}"
        receipt.mkdir()
        (receipt / "restore.diff").write_text("")

    @contextmanager
    def locked(_run):
        yield out

    monkeypatch.setattr(hardware, "stage", stage)
    monkeypatch.setattr(hardware, "check_pinned_baseline", pinned)
    monkeypatch.setattr(hardware, "locked_results", locked)
    monkeypatch.setattr(hardware, "root_only", lambda: None)
    monkeypatch.setattr(hardware, "Runner", lambda _dry: hw_runner)
    monkeypatch.setattr(hardware.signal, "signal", lambda *_: None)
    monkeypatch.setattr(score_hw, "w19_native_rows", native)
    monkeypatch.setattr(score_hw, "verify_step", lambda _: None)
    monkeypatch.setattr(score_hw, "phone_rows", phone_rows)
    monkeypatch.setattr(sys, "argv", ["hw.run", "all", "--w19"])

    with pytest.raises(SystemExit, match="W19 incomplete"):
        hardware.main()
    assert stages == (["native"] if blocked == "native" else ["native", "hybrid"])
    assert read_json(out / blocked / "phase-gate.json") == {
        "passed": False, "verified_trials": verified, "required_trials": 30 if blocked == "native" else 9,
        "safety_failures": failures,
    }
    assert (out / "host" / f"pinned-after-{blocked}" / "restore.diff").read_text() == ""
    assert (out / "host/pinned-final/restore.diff").read_text() == ""
    report = (out / "HW_RUN_REPORT.md").read_text()
    assert reason in report
    assert "Phase gate: STOP" in report
    assert "Campaign evidence: INCOMPLETE" in report


def test_w19_native_dry_run_excludes_phone_workloads_and_preflight():
    result = subprocess.run([sys.executable, "-B", "-m", "hw.run", "native", "--w19", "--dry-run"],
                            check=True, capture_output=True, text=True)
    output = result.stdout
    assert output.count(" -m scenarios.run ") == 30
    assert output.count(" --w19-proof") == 18
    assert "ssh" not in output and "sleep 10 &&" not in output
    checks = [line.rsplit(": ", 1)[1] for line in output.splitlines()
              if line.startswith("# Compare exact W19 pinned baseline")]
    assert checks == ["before-native", "after-native", "final"]


def test_w19_native_report_requires_only_native_trials_and_receipts(monkeypatch, tmp_path):
    for relative in ("host/after-00", "native/host/after-00", "host/pinned-before-native",
                     "host/pinned-after-native", "host/pinned-final"):
        folder = tmp_path / relative
        folder.mkdir(parents=True)
        (folder / "restore.diff").write_text("")

    def phase_rows(_root, mode):
        assert mode == "native"
        return ["Verified trials: 30/30."], 30, 30, 0

    monkeypatch.setattr(score_hw, "w19_phase_rows", phase_rows)
    report, complete = score_hw.w19_report(tmp_path, modes=("native",))
    assert complete
    assert "Scope: native emulation only" in report
    assert "Verified trials: 30/30." in report
    assert "hybrid" not in report and "physical" not in report


@pytest.mark.parametrize("change", ["stable-add", "stable-remove", "prefix", "count", "flags", "route-fields", "device"])
def test_w19_pinned_route_normalization_rejects_unrelated_changes(change):
    def route(address, dev="eno1", metric=0):
        return f"local {address} dev {dev} table local proto kernel metric {metric} pref medium\n"

    stable = route("2001:db8::f")
    old = stable + route("2001:db8::1")
    old_addr = "2: eno1: <UP>\n    inet6 2001:db8::1/64 scope global temporary dynamic\n"
    new = stable + route("2001:db8::2")
    new_addr = old_addr.replace("::1/64", "::2/64")
    if change == "stable-add":
        new += route("2001:db8::e")
    elif change == "stable-remove":
        new = new.removeprefix(stable)
    elif change == "prefix":
        new = stable + route("2001:db8:0:1::2")
        new_addr = new_addr.replace("2001:db8::2", "2001:db8:0:1::2")
    elif change == "count":
        new += route("2001:db8::3")
        new_addr += "    inet6 2001:db8::3/64 scope global temporary dynamic\n"
    elif change == "flags":
        new_addr = new_addr.replace("temporary", "mngtmpaddr")
    elif change == "route-fields":
        new = stable + route("2001:db8::2", metric=1)
    elif change == "device":
        new = stable + route("2001:db8::2", dev="wlo1")
        new_addr = new_addr.replace("eno1", "wlo1")
    assert hardware.pinned_routes(old, old_addr) != hardware.pinned_routes(new, new_addr)


@pytest.mark.parametrize("change", ["wrong handle", "wrong unit", "duplicate", "different ceil"])
def test_w19_step_htb_text_rejects_untrusted_shape(tmp_path, change):
    path = tmp_path / "step-before.tc.json"
    line = "class htb 1:1 root leaf 10: prio 0 rate 20Mbit ceil 20Mbit burst 15000b cburst 15000b"
    if change == "different ceil":
        path.write_text(line.replace("ceil 20", "ceil 21"))
        assert path_evidence.step_htb_rates(path) == (2_500_000, 2_625_000)
        return
    invalid = {"wrong handle": line.replace("1:1", "1:2"),
               "wrong unit": line.replace("Mbit", "Kbit"), "duplicate": f"{line}\n{line}"}
    path.write_text(invalid[change])
    with pytest.raises(ValueError, match="HTB text"):
        path_evidence.step_htb_rates(path)


def test_hw_wifi_dry_run_exercises_both_topologies():
    # personal network details come from the environment (fictitious values, see .env.example)
    env = {**os.environ, "HALO_PHONE_USER": "u0_a000", "HALO_VENUE_SSID": "Example-Venue-5G"}
    result = subprocess.run(["hw/run_wifi.sh", "--dry-run"], check=True, capture_output=True, text=True, env=env)
    output = result.stdout
    pin = output.index("Pin the host snapshot")
    add = output.index("iw dev wlo1 interface add halo_ap type __ap")
    drop = output.index("iw dev halo_ap del")
    final = output.rindex("/host/after/state.json")
    assert pin < add < drop < final
    assert "nmcli connection " not in output
    assert "+ hostapd '/run/halo-wifi-<random>/hostapd.conf'" in output
    assert "channel=161\n" in output
    assert "vht_oper_centr_freq_seg0_idx=155\n" in output
    assert "ip -4 addr add 10.43.0.1/24 dev halo_ap" in output
    assert 'oifname "wlo1" ip saddr 10.43.0.0/24 masquerade' in output
    assert "--interface=halo_ap --bind-interfaces --except-interface=lo --port=0" in output
    assert "--dhcp-option=option:router,10.43.0.1 --dhcp-option=option:dns-server,192.0.2.53" in output
    stop_dns = output.index("kill -TERM '<dnsmasq-pid>'")
    stop_ap = output.index("kill -TERM '<hostapd-pid>'")
    remove_nat = output.index("nft delete table inet halo_wifi_nat")
    flush_ip = output.index("ip -4 addr flush dev halo_ap")
    assert add < stop_dns < stop_ap < remove_nat < flush_ip < drop
    assert "ssh -i '~/.ssh/halo_oppo' -p 8022 -o BatchMode=yes u0_a000@10.43.0.10" in output
    assert output.count("HALO_LAN=halo_ap HALO_WAN=veth-host") == 6
    assert output.count("HALO_LAN=halo_ap HALO_WAN=wlo1") == 6
    assert output.count("'class': 'physical (Wi-Fi uplink, real gateway, real ISP)'") == 10
    assert output.count("calibration-download.json") == 1
    assert output.count("calibration-upload.json") == 1
    assert "analysis.score_hw --wifi" in output


def test_hw_wifi_guard_on_uplink_loss_removes_ap_and_owned_cake(monkeypatch, tmp_path, hw_runner):
    from hw import wifi_ap

    del hw_runner.roots["veth-host"]
    hw_runner.original = hw_runner.roots | {"halo_ap": "noqueue"}
    services = [{"pid": 801, "start": "101"}, {"pid": 802, "start": "102"}]
    cleanup = []
    started = []
    nat = False
    forwarding = "0"
    watching = False
    uptime = 0
    ticks = []
    restored = []
    uplink = wifi_ap.Uplink("192.0.2.1", 161, 5805, "80", 5775)
    host = tmp_path / "host"
    host.mkdir()
    monkeypatch.setattr(state, "sysctls", lambda _run: {wifi_ap.FORWARD: forwarding})
    pinned = state.collect(hw_runner, host / "before")
    orig_call = hw_runner.call

    def call(*args, **kwargs):
        nonlocal nat, forwarding
        if args == ("iw", "dev", "wlo1", "link"):
            return f"Connected to aa:bb:cc:dd:ee:ff\n\tSSID: {wifi_ap.VENUE}\n\tfreq: 5805.0\n"
        if args[0] == "ping":
            assert args[-1] == uplink.gateway and args[3] == "wlo1"
            if watching and not restored:
                ticks.append(uptime)
                if uptime >= 4:
                    raise RuntimeError("gateway timeout")
            return ""
        if args[:4] == ("ip", "-j", "-4", "route"):
            return json.dumps([{"dev": "wlo1", "gateway": uplink.gateway}])
        if args == ("nmcli", "-g", "IP4.DNS", "device", "show", "wlo1"):
            return "192.0.2.53\n"
        if args[:8] == ("iw", "dev", "wlo1", "interface", "add", "halo_ap", "type", "__ap"):
            assert nat and args[8] == "addr"
            hw_runner.roots["halo_ap"] = "noqueue"
            return ""
        if args == ("iw", "dev", "halo_ap", "info"):
            return "\ttype AP\n\tchannel 161 (5805 MHz), width: 80 MHz, center1: 5775 MHz\n"
        if args == ("nmcli", "device", "set", "halo_ap", "managed", "no"):
            assert nat and forwarding == "0"
            assert "halo_ap" in hw_runner.roots and not started
            return ""
        if args == ("ip", "-4", "addr", "add", "10.43.0.1/24", "dev", "halo_ap"):
            assert started == ["hostapd"]
            return ""
        if args == ("nft", "-f", "-"):
            assert not nat
            assert forwarding == "0"
            rules = kwargs["payload"]
            assert "create table inet halo_wifi_nat" in rules
            assert rules.index("type filter hook forward") < rules.index("masquerade")
            assert 'iifname "halo_ap" oifname "wlo1" ip saddr 10.43.0.0/24' in rules
            assert 'iifname "wlo1" oifname "halo_ap" ip daddr 10.43.0.0/24 ct direction reply' in rules
            assert 'oifname { "halo_ap", "wlo1" } counter drop' in rules
            assert 'oifname "wlo1" ip saddr 10.43.0.0/24 masquerade' in rules
            nat = True
            return ""
        if args == ("nft", "-j", "list", "tables"):
            tables = [{"table": {"family": "inet", "name": "halo_wifi_nat"}}] if nat else []
            return json.dumps({"nftables": tables})
        if args == ("nft", "delete", "table", "inet", "halo_wifi_nat"):
            assert forwarding == "0"
            cleanup.append("nat")
            nat = False
            return ""
        if args == ("ip", "-4", "addr", "flush", "dev", "halo_ap"):
            cleanup.append("address")
            return ""
        if args == ("iw", "dev", "halo_ap", "del"):
            assert hw_runner.roots["halo_ap"] == "noqueue"
            assert hw_runner.roots["wlo1"] == "noqueue"
            del hw_runner.roots["halo_ap"]
            cleanup.append("interface")
            return ""
        if args == ("sysctl", "-n", wifi_ap.FORWARD):
            return forwarding
        if args[:2] == ("sysctl", "-qw"):
            key, forwarding = args[2].split("=")
            assert key == wifi_ap.FORWARD
            assert nat
            return ""
        return orig_call(*args, **kwargs)

    def start_daemon(ap, name, command):
        started.append(name)
        if name == "hostapd":
            assert command[1].stat().st_mode & 0o777 == 0o600
            assert "wpa_passphrase=fake-password" in command[1].read_text()
        else:
            assert nat
            assert f"--dhcp-leasefile={tmp_path / wifi_ap.LEASES}" in command
            assert "--dhcp-option=option:dns-server,192.0.2.53" in command
        ap.save(**{name: services[0 if name == "dnsmasq" else 1]})

    monkeypatch.setattr(hw_runner, "call", call)
    monkeypatch.setattr(wifi_ap, "RUNTIME", tmp_path)
    monkeypatch.setattr(wifi_ap, "password_file", lambda *_: (tmp_path / "secret", "fake-password"))
    monkeypatch.setattr(wifi_ap.AccessPoint, "start_daemon", start_daemon)
    monkeypatch.setattr(wifi_ap.AccessPoint, "wait_ready", lambda *_: None)
    monkeypatch.setattr(wifi_ap, "stop_daemon", lambda _run, identity: cleanup.append(identity))
    ap = wifi_ap.AccessPoint(hw_runner, tmp_path, uplink)
    ap.up()
    receipt = read_json(tmp_path / "ap.json")
    assert [receipt[name] for name in ("dnsmasq", "hostapd")] == services
    assert receipt["original_forwarding"] == "0"
    watching = True

    def wait(seconds):
        nonlocal uptime
        uptime += seconds
        assert uptime <= 16
        return False

    def on_loss(reason):
        assert reason == "gateway timeout"
        restored.append(uptime)
        state.restore(hw_runner, arm, active=True)
        wifi_ap.teardown(ap, host, pinned)

    with hardware.active_checkpoints():
        arm = tmp_path / "arm" / "host"
        arm.mkdir(parents=True)
        before = state.collect(hw_runner, arm / "before")
        journal = state.Checkpoint(hw_runner, arm, before)
        journal.claim(qdiscs=["halo_ap", "wlo1"], clsact=True)
        hw_runner.roots.update(halo_ap="cake", wlo1="cake")
        wifi_ap.monitor(hw_runner, uplink, wait, on_loss, now=lambda: uptime)

    assert ticks == [0, 2, 4, 6, 8, 10, 12, 14]
    assert restored == [14]
    assert hw_runner.deleted == ["halo_ap", "wlo1"]
    assert hw_runner.roots == {"wlo1": "noqueue", "eno1": "fq_codel"}
    assert cleanup == [*services, "nat", "address", "interface"]
    assert not os.path.exists(receipt["private"])
    assert forwarding == "0"
    assert (host / "after-00/restore.diff").read_text() == ""


def test_hw_wifi_leases_accept_current_station_only(tmp_path):
    from hw import wifi_ap

    path = tmp_path / "dnsmasq-halo_ap.leases"
    path.write_text(
        "150 aa:bb:cc:dd:ee:ff 10.42.1.12 OPPO *\n"
        "50 aa:bb:cc:dd:ee:ff 10.42.1.13 old *\n"
        "150 aa:bb:cc:dd:ee:22 10.42.1.14 other *\n"
        "150 aa:bb:cc:dd:ee:ff 10.42.2.13 elsewhere *\n"
        "garbage\n"
    )
    subnet = ipaddress.IPv4Interface("10.42.1.1/24")
    assert wifi_ap.leases(path, {"aa:bb:cc:dd:ee:ff"}, subnet.network, subnet.ip, now=100) == [
        ipaddress.IPv4Address("10.42.1.12")
    ]


def test_hw_wifi_continues_after_failed_stage_and_pins_final_restore(monkeypatch, tmp_path, hw_runner):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from hw import run_wifi, wifi_ap

    del hw_runner.roots["veth-host"]
    uplink = wifi_ap.Uplink("192.0.2.1", 161, 5805)
    network = hardware.PhoneNetwork("halo_ap", "10.42.1.12", "10.42.1.0/24", "10.42.1.1", uplink.gateway, True)
    stages = []
    monkeypatch.setattr(run_wifi, "preflight", lambda *_: uplink)
    monkeypatch.setattr(run_wifi, "wait_for_phone", lambda *_: network)
    monkeypatch.setattr(wifi_ap, "verify_uplink", lambda *_: None)
    monkeypatch.setattr(wifi_ap, "guard", lambda *_: nullcontext())

    def up(ap):
        assert (tmp_path / "host/before/state.json").is_file()
        assert "halo_ap" not in ap.run.roots
        ap.run.roots["halo_ap"] = "noqueue"

    def down(ap):
        assert ap.run.roots["halo_ap"] == "noqueue"
        del ap.run.roots["halo_ap"]

    def stage(run, folder, mode, _args, *, network):
        stages.append(mode)
        folder.mkdir()
        with hardware.checkpoint(run, folder / "host") as (_, journal):
            assert run.roots["halo_ap"] == "noqueue"
            journal.claim(qdiscs=[network.lan])
            run.roots[network.lan] = "cake"
            if mode == "hybrid":
                raise RuntimeError("injected hybrid failure")

    hw_runner.original = hw_runner.roots | {"halo_ap": "noqueue"}
    monkeypatch.setattr(wifi_ap.AccessPoint, "up", up)
    monkeypatch.setattr(wifi_ap.AccessPoint, "down", down)
    monkeypatch.setattr(hardware, "stage", stage)
    assert not run_wifi.campaign(hw_runner, tmp_path, SimpleNamespace())
    assert stages == ["hybrid", "physical"]
    assert read_json(tmp_path / "hybrid/failure.json")["error"] == "injected hybrid failure"
    assert (tmp_path / "host/after-00/restore.diff").read_text() == ""


@pytest.mark.parametrize(("groups", "supported"), [
    ("#{ managed } <= 1, #{ AP } <= 1", True),
    ("#{ managed, AP } <= 1", False),
])
def test_hw_wifi_radio_requires_concurrent_managed_and_ap(groups, supported):
    from types import SimpleNamespace

    from hw import wifi_ap

    def call(*args, **kwargs):
        if args[:2] == ("iw", "dev"):
            return "\ttype managed\n\twiphy 0\n"
        assert args == ("iw", "phy", "phy0", "info")
        return f"valid interface combinations:\n\t * {groups},\n\t   total <= 2, #channels <= 1\n"

    fake = SimpleNamespace(call=call, dry=False)
    if supported:
        wifi_ap.check_radio(fake)
    else:
        with pytest.raises(RuntimeError, match="simultaneous managed interface and AP"):
            wifi_ap.check_radio(fake)


def test_hw_inner_sibling_checkpoint_does_not_roll_back_outer_ownership(tmp_path, hw_runner):
    # Regression (hybrid 20261206T082959.527331Z): the stage checkpoint `hybrid/host` and the nested
    # `hybrid/network-host` share a parent folder. Leaving the nested one must not roll back the outer
    # checkpoint's ownership (there, modules still held by the guard table installed between the two).
    del hw_runner.roots["veth-host"]
    folder = tmp_path / "hybrid"
    folder.mkdir()
    with hardware.checkpoint(hw_runner, folder / "host") as (_, outer):
        outer.claim(qdiscs=["wlo1"])
        hw_runner.roots["wlo1"] = "cake"
        with hardware.checkpoint(hw_runner, folder / "network-host"):
            pass
        assert hw_runner.deleted == []
        assert hw_runner.roots["wlo1"] == "cake"
        assert (folder / "network-host/after-00/restore.diff").read_text() == ""
    assert hw_runner.deleted == ["wlo1"]
    assert (folder / "host/after-00/restore.diff").read_text() == ""
