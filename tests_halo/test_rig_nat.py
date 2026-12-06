"""Rig contract checks. Kernel commands are inspected or mocked."""
import json
from pathlib import Path
import socket
import struct

from halo import enforcer, nflog
from halo.controller import CT_RE, ct_entry, flow_sample
from rig import sample_modem
from scenarios import run

ROOT = Path(__file__).resolve().parents[1]


def test_rig_masquerades_only_lan_ipv4_and_routed_mode_restores_routes():
    script = (ROOT / "rig/rig_up.sh").read_text()
    assert "NAT=${RIG_NAT:-1}" in script
    _, modes = script.split('if [[ $NAT == 1 ]]; then\n', maxsplit=1)
    nat, routed = modes.split("\nelse\n", maxsplit=1)
    assert 'nx gw nft -f -' in nat and 'table ip halo_rig_nat' in nat
    assert 'type nat hook postrouting priority srcnat' in nat
    assert 'ip saddr 10.0.0.0/24 oifname "wan0" masquerade' in nat
    routes = [line.strip() for line in script.splitlines() if 'route add 10.0.0.0/24' in line]
    assert len(routes) == 2 and all(line in routed for line in routes)
    before_modes = script.split('if [[ $NAT == 1 ]]; then', maxsplit=1)[0]
    for node in ("modem", "isp"):
        assert f'ip -n {node} -6 route add fd00:0::/64' in before_modes


def test_teardown_requires_a_recorded_namespace_with_matching_identity():
    up = (ROOT / "rig/rig_up.sh").read_text()
    down = (ROOT / "rig/rig_down.sh").read_text()
    shared = (ROOT / "rig/namespaces.sh").read_text()
    assert up.index('ip netns add "$n"') < up.index('echo "$n $id" >> "$RIG_MANIFEST"')
    assert 'trap rig_down EXIT' in up
    assert 'source "$(dirname "$0")/namespaces.sh"' in down
    assert 'rig_lock\nrig_down' in down
    assert 'flock -x 9' in shared
    assert 'ip netns list' not in up + down + shared
    assert 'ifb4wan0' not in down + shared
    assert 'done < "$RIG_MANIFEST"' in shared
    gate = shared.index('[[ $(namespace_id "$name" 2>/dev/null) == "$id" ]] || continue')
    assert 'RIG_NAMESPACES[*]' in shared[shared.index('while read -r name id extra'):gate]
    assert gate < shared.index('ip netns pids "$name"') < shared.index('ip netns del "$name"')


def test_nat_mark_restore_is_after_reverse_nat_leases_and_ct_save_and_before_cake(fake_sh, state_dir):
    # Integration (S4 + W02): the lease budget decides the mark BEFORE it is saved to conntrack; the NAT restore follows.
    enf = enforcer.Enforcer()
    enf.install(20, 4)
    enf.open_gate()
    assert fake_sh.gate == [[2, {"jump": {"target": "marks"}}]]
    table = next(r for r in fake_sh.inputs() if 'table inet halo' in r)
    marks, forward = table.split('  chain halo_forward {', 1)
    base = ('hook forward priority mangle', 'meta mark set 0x2', 'meta mark vmap @gate')
    assert [forward.index(s) for s in base] == sorted(forward.index(s) for s in base)
    rules = marks.split('  chain marks {', 1)[1]
    snippets = ('ip  daddr . th dport . ip  saddr . th sport map @flow4',
                'ip6 daddr . th dport . ip6 saddr . th sport map @flow6', 'ip  daddr @intent_v4 meta mark',
                'ct mark set meta mark', 'ct direction reply ct status snat meta mark set ct mark',
                'meta mark set meta mark or 0x100')
    assert [rules.index(s) for s in snippets] == sorted(rules.index(s) for s in snippets)
    assert 'meta nfproto ipv4 oifname "lan0" ct direction reply' in rules
    upload = 'iifname "lan0" oifname "wan0" meta nfproto ipv4 ct packets < 17'
    sample_rules = [line.strip() for line in rules.splitlines() if "log group" in line]
    assert sample_rules == [
        f"{upload} ip protocol {{ tcp, udp }} ip frag-off & 0x1fff == 0 "
        f"@nh,4,4 {ihl} ip length >= {ihl * 4 + 4} "
        f"log group 4434 queue-threshold 1 snaplen {ihl * 4 + 4} accept"
        for ihl in range(5, 16)
    ]
    assert rules.index(sample_rules[-1]) < rules.index(f"{upload} accept") < rules.index(snippets[-1])
    assert fake_sh.matching(r"tc qdisc replace dev lan0 .*cake .*fwmark 0x0f")
    assert fake_sh.matching(r"tc qdisc replace dev wan0 .*cake .*dual-srchost nat .*fwmark 0x0f")


def test_closed_gate_can_only_save_and_sample_best_effort(fake_sh, state_dir):
    enf = enforcer.Enforcer()
    enf.install(20, 4)
    enf.open_gate()
    assert enforcer.safe_state(8, 1.6)["verified"]
    assert fake_sh.gate == []

    # Late writes can repopulate every kind of element while the gate stays closed.
    enf.add_lease("02:00:00:00:00:01", ["10.0.0.10", "fd00::10"], 60)
    for lan, wan in (("10.0.0.10", "10.9.0.2"), ("fd00::10", "fd00:9::2")):
        enf.override_device(lan, 4, 60)
        enf.nft_batch([enf.flow_element(("udp", lan, 20000, wan, 3478), 4)])

    assert fake_sh.gate == []
    table = fake_sh.nft_text
    assert table.count("hook forward") == 1
    assert table.count("chain ") == 2
    assert "map gate { type mark : verdict; }" in table
    forward = table.split("  chain halo_forward {", 1)[1]
    assert [line.strip() for line in forward.splitlines()
            if line.strip() and not line.lstrip().startswith("#")] == [
        "type filter hook forward priority mangle; policy accept;",
        "meta mark set 0x2",
        "meta mark vmap @gate",
        "ct mark set meta mark",
        "ct packets < 17 meta mark set meta mark or 0x100",
        "}",
        "}",
    ]


def test_nflog_upload_and_reverse_nat_download_match_conntrack_original_key():
    lan, wan = "10.0.0.10", "10.9.0.2"
    upload = struct.pack("!BBHHHBBH4s4sHH", 0x45, 0, 1068, 0, 0, 63, 17, 0,
                         socket.inet_aton(lan), socket.inet_aton(wan), 20000, 3478)
    download = upload[:12] + upload[16:20] + upload[12:16] + struct.pack("!HH", 3478, 20000)
    # nfgenmsg + NFULA_PAYLOAD. The WAN tuple uses a different source port after NAT.
    attrs = struct.pack("!BBH", socket.AF_INET, 0, nflog.IPV4_SAMPLE_GROUP)
    attrs += struct.pack("=HH", 4 + len(upload), 9) + upload
    message = struct.pack("=IHHII", 16 + len(attrs), 4 << 8, 0, 0, 0) + attrs
    line = (f"ipv4 2 udp 17 100 src={lan} dst={wan} sport=20000 dport=3478 packets=8 bytes=8544 "
            f"src={wan} dst=10.1.0.1 sport=3478 dport=50000 packets=8 bytes=8544 [ASSURED] mark=4 use=1")
    key, _ = ct_entry(CT_RE.match(line))
    [(sample, timestamp)] = nflog.ipv4_samples(message, 123.0)
    assert timestamp == 123.0
    assert flow_sample(sample, socket.AF_INET) == (key, 1068, 63)
    assert flow_sample(download, socket.AF_INET) == (key, -1068, 63)


def test_rig_settings_record_the_effective_environment(monkeypatch):
    for name in ("RIG_NAT", "RIG_XTRAFFIC", "RIG_ISPJITTER_MS"):
        monkeypatch.delenv(name, raising=False)
    _, mode = run.rig_settings()
    assert mode == {"nat": True, "xtraffic_mbit": 0.0, "isp_jitter_ms": 0.0}
    monkeypatch.setenv("RIG_NAT", "0")
    monkeypatch.setenv("RIG_XTRAFFIC", "3.5")
    monkeypatch.setenv("RIG_ISPJITTER_MS", "2")
    env, mode = run.rig_settings()
    assert mode == {"nat": False, "xtraffic_mbit": 3.5, "isp_jitter_ms": 2.0}
    assert env["RIG_NAT"] == "0" and env["RIG_XTRAFFIC"] == "3.5" and env["RIG_ISPJITTER_MS"] == "2"


def test_sampler_reads_both_modem_queues_and_classes(monkeypatch):
    def check_output(cmd, **kwargs):
        if cmd[:5] == ["tc", "-j", "-s", "class", "show"]:
            assert cmd[5] == "dev" and cmd[6] in ("m-gw", "m-isp")
            return json.dumps([{"handle": "1:1", "bytes": 1000}])
        assert cmd == ["tc", "-j", "-s", "qdisc", "show"]
        return json.dumps([{"handle": "10:", "dev": d, "drops": 1} for d in ("m-gw", "m-isp", "lo")])

    monkeypatch.setattr(sample_modem.subprocess, "check_output", check_output)
    sample = sample_modem.sample()
    assert sample["t"] > 0
    assert sample["class"]["m-gw"]["bytes"] == 1000
    assert sample["qdisc"]["m-isp"]["drops"] == 1
    assert sample["class"].keys() == sample["qdisc"].keys() == {"m-gw", "m-isp"}
