"""Regression coverage for W20 live path evidence and lease timing."""

from contextlib import ExitStack
import json
from pathlib import Path
import re
from types import SimpleNamespace

import numpy as np
import pytest

from analysis import coverage_evidence, score_hw
from hw import path_evidence, run as hardware, state
from hw.common import read_json


@pytest.mark.parametrize(("mode", "wan", "server", "port"), [
    ("hybrid", hardware.VETH, hardware.SERVERS[0], 5201),
    ("physical", hardware.WAN, "198.51.100.2", 443),
])
def test_w19_live_counters_install_before_controller_and_roll_back(tmp_path, mode, wan, server, port, monkeypatch):
    tables = {}
    product = path_evidence.PRODUCT_TABLE

    class FakeRunner:
        dry = False

        def call(self, *args, payload=None, stdin=None, capture=False, **_):
            marking_batch = args == ("nft", "-e", "-a", "-f", "-")
            if marking_batch or args == ("nft", "-f", "-"):
                batch = payload if marking_batch else stdin.read_text()
                if "insert rule inet halo marks" in batch:
                    raise RuntimeError("No such file or directory: inet halo marks")
                table = re.match(r"create table inet (\w+)", batch.lstrip())[1]
                marker = re.search(r"hw_owner_\w+", batch)[0]
                handle = len(tables) + 1
                tables[table] = (handle, marker)
                assert marker in (tmp_path / "owned.json").read_text()
                if marking_batch:
                    assert table == "halo" and capture
                    return f"add table inet {table} # handle {handle}\n"
                assert table == product
                assert "hook forward priority -149; policy accept;" in batch
                rules = [line for line in batch.splitlines() if line.startswith("add rule")]
                assert rules == [
                    f'add rule inet {product} forward iifname "wlo1" oifname "{wan}" '
                    f'ip saddr {hardware.PHONE} ip daddr {server} tcp dport {port} counter name w19_upload',
                    f'add rule inet {product} forward iifname "{wan}" oifname "wlo1" '
                    f'ip saddr {server} ip daddr {hardware.PHONE} tcp sport {port} counter name w19_download',
                ]
                return ""
            if args[-2:] == ("list", "tables"):
                return json.dumps({"nftables": [
                    {"table": {"family": "inet", "name": table, "handle": identity[0]}}
                    for table, identity in tables.items()
                ]})
            if args[3:6] == ("list", "table", "inet"):
                table = args[-1]
                handle, marker = tables[table]
                return json.dumps({"nftables": [
                    {"table": {"family": "inet", "name": table, "handle": handle}},
                    {"counter": {"family": "inet", "table": table, "name": marker}},
                ]})
            if args[:5] == ("nft", "delete", "table", "inet", "handle"):
                table = next(name for name, value in tables.items() if value[0] == int(args[-1]))
                del tables[table]
                return ""
            if args[:4] == ("ip", "-j", "link", "show"):
                return '[{"ifindex": 5}]'
            assert args == ("ip", "link", "add", "mon0", "type", "dummy")
            return ""

        def service(self, *_args, **_kwargs):
            assert list(tables) == ["halo", product]
            assert journal.record["marking_table"]["handle"] == tables["halo"][0]
            assert journal.record["product_path_table"]["handle"] == tables[product][0]
            # Simulate a controller launch failure after both tables are installed.
            raise RuntimeError("controller launch reached")

    run = FakeRunner()
    journal = state.Checkpoint(run, tmp_path, {"sysctls": {}})
    monkeypatch.setattr(state, "remove_monitor", lambda *_: None)
    monkeypatch.setattr(state, "restore_tc", lambda *_: None)
    with ExitStack() as processes, pytest.raises(RuntimeError, match="controller launch reached"):
        hardware.start_arm(run, tmp_path, mode, "halo", wan, journal, processes,
                           proof_flow=(hardware.PHONE, server, port))

    def attempt(operation, *args, **kwargs):
        operation(*args, **kwargs)
        return True

    state.rollback(journal, attempt)
    assert tables == {}
    assert journal.record == {}


def test_w19_live_proof_requires_counters_open_gate_and_lan_cake(tmp_path):
    table = path_evidence.PRODUCT_TABLE

    def capture(count, *, gate_open=True, lan_count=None):
        def call(*args, **_):
            if args[0] == "tc":
                sent = lan_count if args[-2] == "wlo1" and lan_count is not None else count
                return json.dumps([{"kind": "cake", "handle": "1:", "tins": [
                    {"sent_packets": sent, "sent_bytes": sent * 150}
                ]}])
            name = args[-1]
            if name == "halo":
                return json.dumps({"nftables": [{"map": {
                    "family": "inet", "table": name, "name": "gate",
                    "elem": [[2, {"jump": {"target": "marks"}}]] if gate_open else [],
                }}]})
            prefix = "w19_" if name == table else ""
            return json.dumps({"nftables": [{"counter": {
                "family": "inet", "table": name, "name": prefix + direction,
                "packets": count, "bytes": count * 150,
            }} for direction in ("upload", "download")]})

        run = SimpleNamespace(dry=False, call=call)
        return path_evidence.capture(run, tmp_path / "snapshot.json", "wlo1", "eno1", marked=True, product=True)

    before = capture(1)
    path = tmp_path / "delta.json"
    for after, error in (
        (capture(1), "counters did not advance"),
        (capture(3, gate_open=False), "closed inet halo marking gate"),
        (capture(3, lan_count=1), "CAKE tins did not advance"),
    ):
        with pytest.raises(ValueError, match=error):
            path_evidence.verify(before, after, path, shaping=True, product=True)
    path_evidence.verify(before, capture(3), path, shaping=True, product=True)
    score_hw.verified_path(path, product=True)
    assert read_json(path)["counter_table"] == f"inet {table}"


@pytest.mark.parametrize(("ttl", "effective"), [(1, 1), (2, 1), (16, 15)])
def test_api_grant_and_renew_report_requested_deadline(ttl, effective, fake_sh, state_dir, monkeypatch):
    from halo import api

    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(api, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(api, "LEASES", f"{state_dir}/leases.json")
    monkeypatch.setattr(api, "device_addrs", lambda _: ("02:00:00:00:00:02", ["10.0.0.2", "fd00::2"]))
    intent = api.Intent(device="10.0.0.2", ttl=ttl, owner="alice")
    grant = api.add_intent(intent, principal=None)
    assert grant["granted_at"] == 100.0
    assert grant["expires_at"] == 100.0 + ttl
    clock.now = 100.5
    renewal = api.renew_intent(grant["lease_id"], api.IntentRenew(owner="alice", ttl=ttl), principal=None)
    assert renewal["granted_at"] == 100.5
    assert renewal["expires_at"] == 100.5 + ttl
    assert read_json(Path(api.LEASES))[0]["expires_at"] == renewal["expires_at"]
    batches = [batch for batch in fake_sh.inputs() if "add element inet halo intent_mac" in batch]
    assert len(batches) == 2
    for batch in batches:
        assert re.findall(r"timeout (\d+)s", batch) == [str(effective)] * 3


@pytest.mark.parametrize(("scenario", "device"), [("S4", "10.0.0.10"), ("S4V6", "fd00::10")])
def test_held_out_expiry_preserves_m7_window_and_requires_post_kill_empty_sets(
        scenario, device, tmp_path, monkeypatch):
    monkeypatch.setattr(coverage_evidence, "_traffic", lambda *_: (device, None))
    monkeypatch.setattr(coverage_evidence.analyze, "rt_metrics", lambda *_: {})
    names = ("intent_mac", "intent_v6" if scenario.endswith("V6") else "intent_v4")
    mac = "02:00:00:00:00:02"
    receipt = {"lease_id": mac, "device": device, "ips": [device], "admitted": True, "enforcing": True,
               "granted_at": 108.0, "expires_at": 124.0}   # accepted contract: granted_at + ttl (kernel: ttl - 1)
    lease = {"t": 108.04, "ttl": 16, "resp": json.dumps(receipt)}
    expired = {"t": 122.96, "after_grant_s": 14.92, "ttl": 16}
    events = {"start": {"t": 100}, "lease_call_start": {"t": 110}, "controller_killed": {"t": 117},
              "lease_granted": lease, "lease_expired_in_kernel": expired}
    bulk = {"ts": np.array([110., 123.]), "te": np.array([111., 124.]), "mbps": np.array([2., 0.5])}
    run = SimpleNamespace(scn=scenario, cfg="C3", ev=events, meta={"down": 20},
                          t=lambda name: events[name]["t"], rt=lambda _: {"side": {"t0": 110.2}},
                          iperf=lambda name: bulk if name == "bulk" else None, telemetry=lambda: None)
    plan = {"lease": {"call_launch_s": 10, "max_launch_lateness_s": 1, "call_window_s": [1, 6]}}
    for name, value in zip(names, (mac, device)):
        (tmp_path / f"{name}_before_call.txt").write_text(f"elements = {{ {value} }}")
        (tmp_path / f"{name}_expired.txt").write_text("set is empty")

    def score():
        return coverage_evidence._lease(run, tmp_path, plan, {})

    row = score()
    assert row["admitted"] and row["expired"]
    assert row["bulk_floor_ok"] is False
    assert row["min_bulk_mbps"] == 0.5
    lease["resp"] = json.dumps({**receipt, "expires_at": 123.0})   # a deadline off the published contract is rejected
    assert score()["expired"] is False
    lease["resp"] = json.dumps(receipt)
    events["controller_killed"]["t"] = 122.98
    assert score()["expired"] is False
    events["controller_killed"]["t"] = 117
    expired["t"], expired["after_grant_s"] = 125.06, 17.02
    assert score()["expired"] is False
    expired["t"], expired["after_grant_s"] = 122.96, 14.92
    (tmp_path / f"{names[1]}_expired.txt").write_text(f"elements = {{ {device} }}")
    assert score()["expired"] is False
