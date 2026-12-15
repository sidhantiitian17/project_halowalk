"""Unit tests for halo_gateway doctor and CLI subcommands without root or real subprocesses."""

import json
from types import SimpleNamespace

import pytest

from halo_gateway import cli, doctor


def _fake_doctor_kwargs(tmp_path, *, ubuntu=True, missing_mods=(), missing_cmds=(), nm=True,
                        ssid="VenueWiFi", routed=("wlo1",), radio_ok=True, ethernet=True,
                        missing_pkgs=(), sentinel=True, vm=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    os_release = tmp_path / "os-release"
    if ubuntu:
        os_release.write_text('ID=ubuntu\nVERSION_ID="24.04"\nPRETTY_NAME="Ubuntu 24.04 LTS"\n')
    else:
        os_release.write_text('ID=debian\nVERSION_ID="12"\nPRETTY_NAME="Debian GNU/Linux 12"\n')

    sysfs = tmp_path / "sys_net"
    (sysfs / "lo").mkdir(parents=True)
    wifi_dir = sysfs / "wlo1"
    wifi_dir.mkdir()
    (wifi_dir / "wireless").mkdir()
    if ethernet:
        eth_dir = sysfs / "enp3s0"
        eth_dir.mkdir()
        (eth_dir / "device").mkdir()

    repo = tmp_path / "repo"
    (repo / "halo").mkdir(parents=True)
    if sentinel:
        (repo / "halo/libhalo_sentinel.so").write_bytes(b"ELF")

    def radio_check():
        if not radio_ok:
            raise RuntimeError("the wlo1 radio does not advertise a simultaneous managed interface and AP")

    link_text = (
        f"Connected to aa:bb:cc:dd:ee:ff (on wlo1)\n\tSSID: {ssid}\n\tfreq: 5805\n"
        if ssid else "Not connected.\n"
    )
    return {
        "environ": {},
        "os_release_path": os_release,
        "sysfs_net": sysfs,
        "repo_root": repo,
        "module_exists": lambda mod: mod not in set(missing_mods),
        "which": lambda cmd: None if cmd in set(missing_cmds) else f"/usr/bin/{cmd}",
        "nm_running": lambda: nm,
        "route_lookup": lambda: list(routed),
        "link_lookup": lambda _iface: link_text,
        "radio_check": radio_check,
        "import_check": lambda pkg: pkg not in set(missing_pkgs),
        "vm_detect": lambda: vm,
    }


def test_doctor_live_capable_and_recommended_warnings(tmp_path):
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path))
    assert report["verdict"] == "LIVE_CAPABLE"
    assert report["exit_code"] == 0
    assert [c["id"] for c in report["checks"]] == [
        "os", "kernel_modules", "commands", "network_manager",
        "uplink", "radio_ap", "ethernet", "python_runtime", "virtualization",
    ]
    assert all(c["ok"] for c in report["checks"])

    # Non-Ubuntu OS, absent Ethernet, and missing recommended Python deps warn but remain LIVE_CAPABLE.
    warn_report = doctor.run_doctor(**_fake_doctor_kwargs(
        tmp_path / "warn", ubuntu=False, ethernet=False, missing_pkgs=("fastapi",), sentinel=False,
    ))
    assert warn_report["verdict"] == "LIVE_CAPABLE"
    assert warn_report["exit_code"] == 0
    by_id = {c["id"]: c for c in warn_report["checks"]}
    assert not by_id["os"]["ok"] and by_id["os"]["severity"] == "recommended"
    assert not by_id["ethernet"]["ok"] and by_id["ethernet"]["severity"] == "recommended"
    assert not by_id["python_runtime"]["ok"] and by_id["python_runtime"]["severity"] == "recommended"


@pytest.mark.parametrize(
    "overrides",
    [
        {"radio_ok": False},
        {"ssid": ""},
        {"routed": ()},
    ],
)
def test_doctor_demo_only_when_uplink_or_radio_fails(tmp_path, overrides):
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path, **overrides))
    assert report["verdict"] == "DEMO_ONLY"
    assert report["exit_code"] == 10


@pytest.mark.parametrize(
    ("overrides", "failed_id"),
    [
        ({"missing_mods": ("sch_cake",)}, "kernel_modules"),
        ({"missing_cmds": ("systemd-run",)}, "commands"),
        ({"nm": False}, "network_manager"),
    ],
)
def test_doctor_not_ready_when_required_tooling_or_modules_fail(tmp_path, overrides, failed_id):
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path, **overrides))
    assert report["verdict"] == "NOT_READY"
    assert report["exit_code"] == 20
    by_id = {c["id"]: c for c in report["checks"]}
    assert not by_id[failed_id]["ok"]
    if failed_id == "kernel_modules":
        assert "linux-modules-extra-$(uname -r)" in by_id[failed_id]["fix_hint"]


def test_doctor_cli_json_shape_and_exit_codes(capsys, tmp_path):
    for overrides, expected_code, expected_verdict in (
        ({}, 0, "LIVE_CAPABLE"),
        ({"radio_ok": False}, 10, "DEMO_ONLY"),
        ({"missing_mods": ("veth",)}, 20, "NOT_READY"),
    ):
        sub = tmp_path / expected_verdict
        code = cli.main(["doctor", "--json"], doctor_fn=lambda kw=_fake_doctor_kwargs(sub, **overrides): doctor.run_doctor(**kw))
        assert code == expected_code
        payload = json.loads(capsys.readouterr().out)
        assert set(payload) == {"verdict", "exit_code", "demo_hint", "checks"}
        assert payload["verdict"] == expected_verdict
        assert payload["exit_code"] == expected_code
        for item in payload["checks"]:
            assert set(item) == {"id", "ok", "severity", "detail", "fix_hint"}


def test_build_systemd_run_cmd_exact_argv(tmp_path):
    cmd = cli.build_systemd_run_cmd(
        tmp_path, "/opt/venv/bin/python",
        rate=20, mode="static",
        environ={"HALO_WIFI_IF": "wlp2s0", "HALO_VENUE_SSID": "Cafe: 5G", "OTHER": "ignored"},
    )
    assert cmd == [
        "systemd-run",
        "--unit=halo-gateway",
        "--collect",
        f"--working-directory={tmp_path}",
        "--property=KillSignal=SIGTERM",
        "--property=TimeoutStopSec=90",
        "--setenv=HALO_PYTHON=/opt/venv/bin/python",
        "--setenv=HALO_GATEWAY_RATE=20",
        "--setenv=HALO_GATEWAY_MODE=static",
        "--setenv=HALO_WIFI_IF=wlp2s0",
        "--setenv=HALO_VENUE_SSID=Cafe: 5G",
        "/opt/venv/bin/python",
        "-B",
        "-m",
        "hw.gateway",
    ]


def test_start_refuses_when_not_live_capable(capsys, tmp_path):
    called = []
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path, radio_ok=False))
    code = cli.main(
        ["start", "--yes"],
        doctor_fn=lambda: report,
        root_check=lambda: None,
        run_cmd=lambda *a, **kw: called.append(a),
    )
    assert code == 1
    assert not called
    assert "DEMO_ONLY" in capsys.readouterr().err


def test_start_refuses_when_already_active(capsys, tmp_path):
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path))
    seen = []

    def fake_run(cmd, **_kw):
        seen.append(cmd)
        if cmd[:2] == ["systemctl", "is-active"]:
            return SimpleNamespace(returncode=0, stdout="active\n", stderr="")
        pytest.fail(f"unexpected command: {cmd}")

    code = cli.main(
        ["start", "--yes"],
        doctor_fn=lambda: report,
        root_check=lambda: None,
        run_cmd=fake_run,
    )
    assert code == 1
    assert seen == [["systemctl", "is-active", "halo-gateway"]]
    assert "already active" in capsys.readouterr().err


def test_start_confirmation_and_ready_poll(capsys, tmp_path):
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path))
    commands = []

    def fake_run(cmd, **_kw):
        commands.append(cmd)
        if cmd[:2] == ["systemctl", "is-active"]:
            return SimpleNamespace(returncode=3, stdout="inactive\n", stderr="")
        if cmd[0] == "systemd-run":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if cmd[0] == "journalctl":
            return SimpleNamespace(
                returncode=0,
                stdout="starting...\nGATEWAY READY: http://10.43.0.1:8080/ui/  wifi: HALO-Walk-WiFi\n",
                stderr="",
            )
        pytest.fail(f"unexpected command: {cmd}")

    # Typed anything other than 'yes' aborts without running systemd-run.
    code = cli.main(
        ["start"],
        doctor_fn=lambda: report,
        root_check=lambda: None,
        run_cmd=fake_run,
        input_fn=lambda _: "n",
    )
    assert code == 1
    assert not any(c[0] == "systemd-run" for c in commands)
    out = capsys.readouterr().out
    assert "halo_ap" in out and "halo_wifi_nat" in out and "CAKE" in out

    # Typed 'yes' launches systemd-run and waits for GATEWAY READY.
    commands.clear()
    code = cli.main(
        ["start", "--rate", "20", "--mode", "static"],
        doctor_fn=lambda: report,
        root_check=lambda: None,
        run_cmd=fake_run,
        repo_root=tmp_path,
        python_exe="/opt/py",
        environ={},
        input_fn=lambda _: "yes",
        sleep=lambda _: None,
    )
    assert code == 0
    assert any(c[0] == "systemd-run" and "--setenv=HALO_GATEWAY_RATE=20" in c for c in commands)
    out = capsys.readouterr().out
    assert "GATEWAY READY: http://10.43.0.1:8080/ui/" in out
    assert "Dashboard: http://10.43.0.1:8080/ui/" in out


def test_start_prints_last_30_journal_lines_on_unit_failure(capsys, tmp_path):
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path))
    polls = {"active": 0}

    def fake_run(cmd, **_kw):
        if cmd[:2] == ["systemctl", "is-active"]:
            polls["active"] += 1
            return SimpleNamespace(returncode=3, stdout="inactive\n" if polls["active"] == 1 else "failed\n", stderr="")
        if cmd[0] == "systemd-run":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if cmd[0] == "journalctl":
            logs = "\n".join(f"line-{i}" for i in range(40))
            return SimpleNamespace(returncode=0, stdout=logs + "\n", stderr="")
        pytest.fail(f"unexpected command: {cmd}")

    code = cli.main(
        ["start", "--yes"],
        doctor_fn=lambda: report,
        root_check=lambda: None,
        run_cmd=fake_run,
        sleep=lambda _: None,
    )
    assert code == 1
    err = capsys.readouterr().err
    assert "line-10" in err and "line-39" in err and "line-9\n" not in err


def test_start_dry_run_skips_root_and_runs_gateway_dry_run(capsys, tmp_path):
    seen = []

    def fake_run(cmd, **kw):
        seen.append((cmd, kw.get("env")))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    code = cli.main(
        ["start", "--dry-run", "--rate", "50"],
        root_check=lambda: pytest.fail("root_check must not run on --dry-run"),
        run_cmd=fake_run,
        repo_root=tmp_path,
        python_exe="/opt/py",
        environ={},
    )
    assert code == 0
    assert seen == [(["/opt/py", "-B", "-m", "hw.gateway", "--dry-run"], {"HALO_GATEWAY_RATE": "50"})]
    assert "systemd-run --unit=halo-gateway" in capsys.readouterr().out


def test_start_journal_is_scoped_with_since(capsys, tmp_path):
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path))
    journal_cmds = []

    def fake_run(cmd, **_kw):
        if cmd[:2] == ["systemctl", "is-active"]:
            return SimpleNamespace(returncode=3, stdout="inactive\n", stderr="")
        if cmd[0] == "systemd-run":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if cmd[0] == "journalctl":
            journal_cmds.append(cmd)
            if "--since" in cmd and cmd[cmd.index("--since") + 1] == "@1700000000.250000":
                return SimpleNamespace(
                    returncode=0,
                    stdout="GATEWAY READY: http://10.43.0.1:8080/ui/  fresh\n",
                    stderr="",
                )
            return SimpleNamespace(
                returncode=0,
                stdout="GATEWAY READY: http://10.43.0.1:8080/ui/  stale-previous-run\n",
                stderr="",
            )
        pytest.fail(f"unexpected command: {cmd}")

    code = cli.main(
        ["start", "--yes"],
        doctor_fn=lambda: report,
        root_check=lambda: None,
        run_cmd=fake_run,
        wall_now=lambda: 1700000000.25,
        sleep=lambda _: None,
    )
    assert code == 0
    assert journal_cmds == [
        ["journalctl", "-u", "halo-gateway", "-o", "cat", "--no-pager", "--since", "@1700000000.250000"]
    ]
    out = capsys.readouterr().out
    assert "fresh" in out and "stale-previous-run" not in out


def test_stop_writes_control_file_and_prints_restore_lines(tmp_path, capsys):
    states = iter(["active", "deactivating", "inactive"])
    journal_cmds = []

    def fake_run(cmd, **_kw):
        if cmd[:2] == ["systemctl", "is-active"]:
            state = next(states, "inactive")
            return SimpleNamespace(returncode=0 if state == "active" else 3, stdout=state + "\n", stderr="")
        if cmd[0] == "journalctl":
            journal_cmds.append(cmd)
            return SimpleNamespace(
                returncode=0,
                stdout="unrelated\nHost configuration restored and verified against host/before.\n",
                stderr="",
            )
        pytest.fail(f"unexpected command: {cmd}")

    code = cli.main(
        ["stop"],
        root_check=lambda: None,
        ctl_dir=tmp_path,
        run_cmd=fake_run,
        wall_now=lambda: 1700000100.5,
        sleep=lambda _: None,
    )
    assert code == 0
    assert (tmp_path / "stop").is_file()
    assert journal_cmds == [
        ["journalctl", "-u", "halo-gateway", "-o", "cat", "--no-pager", "--since", "@1700000100.500000"]
    ]
    out = capsys.readouterr().out
    assert "restored and verified" in out
    assert "unrelated" not in out


def test_status_reads_unit_state_and_control_files(tmp_path, capsys):
    (tmp_path / "rate").write_text("20\n")
    (tmp_path / "mode").write_text("static\n")

    code = cli.main(
        ["status"],
        ctl_dir=tmp_path,
        run_cmd=lambda _cmd, **_kw: SimpleNamespace(returncode=0, stdout="active\n", stderr=""),
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Unit: halo-gateway (active)" in out
    assert "Plan rate: 20 Mbit/s" in out
    assert "Mode: static" in out
    assert "Dashboard: http://10.43.0.1:8080/ui/" in out

    (tmp_path / "rate").unlink()
    (tmp_path / "mode").unlink()
    code = cli.main(
        ["status"],
        ctl_dir=tmp_path,
        run_cmd=lambda _cmd, **_kw: SimpleNamespace(returncode=3, stdout="inactive\n", stderr=""),
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Unit: halo-gateway (inactive)" in out
    assert "Dashboard:" not in out


def test_demo_wrapper_passes_args_and_gates_root(tmp_path):
    import sys

    execs = []
    roots = []

    code = cli.main(
        ["demo", "--dry-run", "--stages", "S1:C3"],
        root_check=lambda: roots.append(True),
        repo_root=tmp_path,
        environ={"PATH": "/usr/bin"},
        exec_fn=lambda path, argv, env: execs.append((path, argv, env)),
    )
    assert code == 0
    assert not roots
    assert execs == [(
        str(tmp_path / "scripts/demo.sh"),
        [str(tmp_path / "scripts/demo.sh"), "--dry-run", "--stages", "S1:C3"],
        {"PATH": "/usr/bin", "PYTHON": sys.executable},
    )]

    execs.clear()
    code = cli.main(
        ["demo", "--help"],
        root_check=lambda: roots.append(True),
        repo_root=tmp_path,
        environ={"PATH": "/usr/bin"},
        exec_fn=lambda path, argv, env: execs.append((path, argv, env)),
    )
    assert code == 0
    assert not roots
    assert execs == [(
        str(tmp_path / "scripts/demo.sh"),
        [str(tmp_path / "scripts/demo.sh"), "--help"],
        {"PATH": "/usr/bin", "PYTHON": sys.executable},
    )]

    execs.clear()
    code = cli.main(
        ["demo", "--stages", "S1:C3"],
        root_check=lambda: roots.append(True),
        repo_root=tmp_path,
        environ={"PATH": "/usr/bin", "PYTHON": "/custom/bin/python"},
        vm_detect=lambda: "kvm",
        exec_fn=lambda path, argv, env: execs.append((path, argv, env)),
    )
    assert code == 0
    assert roots == [True]
    assert execs == [(
        str(tmp_path / "scripts/demo.sh"),
        [str(tmp_path / "scripts/demo.sh"), "--stages", "S1:C3"],
        {"PATH": "/usr/bin", "PYTHON": "/custom/bin/python"},
    )]


def test_doctor_ethernet_uplink_live_and_demo_verdicts(tmp_path):
    kwargs = _fake_doctor_kwargs(tmp_path / "eth_ok", ssid="", routed=("enp3s0",))
    ((tmp_path / "eth_ok") / "sys_net/enp3s0/carrier").write_text("1\n")
    seen_radio = []

    def radio_check(*, need_concurrency=True):
        seen_radio.append(need_concurrency)

    kwargs["radio_check"] = radio_check
    kwargs["dns_lookup"] = lambda dev: "192.0.2.53" if dev == "enp3s0" else ""

    report = doctor.run_doctor(**kwargs)
    assert report["verdict"] == "LIVE_CAPABLE"
    assert report["exit_code"] == 0
    assert seen_radio == [False]
    by_id = {c["id"]: c for c in report["checks"]}
    assert "kind=ethernet" in by_id["uplink"]["detail"]
    assert "if=enp3s0" in by_id["uplink"]["detail"]
    assert "AP mode supported" in by_id["radio_ap"]["detail"]

    # Missing carrier or missing DNS drops ethernet host to DEMO_ONLY.
    ((tmp_path / "eth_ok") / "sys_net/enp3s0/carrier").write_text("0\n")
    assert doctor.run_doctor(**kwargs)["verdict"] == "DEMO_ONLY"
    ((tmp_path / "eth_ok") / "sys_net/enp3s0/carrier").write_text("1\n")
    kwargs["dns_lookup"] = lambda _dev: ""
    assert doctor.run_doctor(**kwargs)["verdict"] == "DEMO_ONLY"


def test_start_uplink_flag_and_change_list_for_ethernet(tmp_path):
    from halo_gateway import launcher

    cmd = cli.build_systemd_run_cmd(
        tmp_path, "/opt/py", rate=100, mode="halo", uplink="ethernet", environ={},
    )
    assert "--setenv=HALO_UPLINK=ethernet" in cmd

    kwargs = _fake_doctor_kwargs(tmp_path / "cl_eth", ssid="", routed=("enp3s0",))
    ((tmp_path / "cl_eth") / "sys_net/enp3s0/carrier").write_text("1\n")
    kwargs["dns_lookup"] = lambda _dev: "192.0.2.53"
    eth_report = doctor.run_doctor(**kwargs)
    eth_changes = launcher.change_list(eth_report, environ={"HALO_AP_CHANNEL": "36"})
    assert any("Ethernet uplink enp3s0" in line for line in eth_changes)
    assert any("channel 36 (5180 MHz)" in line for line in eth_changes)

    wifi_report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path / "cl_wifi"))
    wifi_changes = launcher.change_list(wifi_report)
    assert any("Wi-Fi uplink wlo1" in line for line in wifi_changes)


def test_doctor_virtualization_check_and_demo_hint(tmp_path):
    physical = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path / "phys"))
    vm_check = next(c for c in physical["checks"] if c["id"] == "virtualization")
    assert vm_check["ok"] and vm_check["severity"] == "recommended"
    assert vm_check["detail"] == "physical machine"
    assert physical["verdict"] == "LIVE_CAPABLE"
    assert "also available inside an Ubuntu 24.04 VM" in physical["demo_hint"]
    assert "docs/setup/DEMO_MODE.md" in physical["demo_hint"]

    demo_only = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path / "demo", radio_ok=False))
    assert demo_only["verdict"] == "DEMO_ONLY"
    assert demo_only["demo_hint"].startswith("Live mode is not possible on this laptop.")

    guest = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path / "vm", radio_ok=False, vm="kvm"))
    assert next(c for c in guest["checks"] if c["id"] == "virtualization")["detail"] == "virtual machine: kvm"
    assert "This is a virtual machine" in guest["demo_hint"]
    assert "sudo halo-gateway demo" in guest["demo_hint"]

    text = doctor.format_report(demo_only)
    assert text.splitlines()[-1] == demo_only["demo_hint"]
    assert "Verdict: DEMO_ONLY" in text


def test_doctor_virtualization_probe_failure_counts_as_physical(tmp_path):
    kwargs = _fake_doctor_kwargs(tmp_path)
    kwargs["vm_detect"] = lambda: (_ for _ in ()).throw(OSError("no systemd-detect-virt"))
    report = doctor.run_doctor(**kwargs)
    assert next(c for c in report["checks"] if c["id"] == "virtualization")["detail"] == "physical machine"


def test_demo_refuses_on_physical_machine_before_root(tmp_path, capsys):
    roots, execs = [], []
    common = dict(root_check=lambda: roots.append(True), repo_root=tmp_path, environ={"PATH": "/usr/bin"},
                  exec_fn=lambda path, argv, env: execs.append((path, argv, env)), vm_detect=lambda: None)

    assert cli.main(["demo", "--stages", "S1:C3"], **common) == 2
    assert "must run inside a virtual machine" in capsys.readouterr().err
    assert not roots and not execs

    assert cli.main(["demo", "--i-know", "--stages", "S1:C3"], **common) == 0
    assert roots == [True]
    assert execs[-1][1][1:] == ["--i-know", "--stages", "S1:C3"]

    roots.clear()
    assert cli.main(["demo", "--dry-run"], **common) == 0
    assert not roots


def test_demo_full_run_line_only_without_stages(tmp_path, capsys):
    common = dict(root_check=lambda: None, repo_root=tmp_path, environ={"PATH": "/usr/bin"},
                  exec_fn=lambda path, argv, env: None, vm_detect=lambda: "kvm")
    cli.main(["demo"], **common)
    assert "Running the full Demo Mode" in capsys.readouterr().out
    cli.main(["demo", "--stages", "S1:C3"], **common)
    assert "Running the full Demo Mode" not in capsys.readouterr().out


def test_systemd_unit_receives_ipv6_and_probe_settings_and_approval_lists_ipv6(tmp_path):
    """systemd-run starts the unit with a clean environment: options must be forwarded (live e2e found HALO_IPV6 lost)"""
    from halo_gateway import launcher

    env = {"HALO_IPV6": "on", "HALO_RTT_REFLECTORS": "1.1.1.1 9.9.9.9", "HALO_GATEWAY_MAX_S": "600"}
    cmd = cli.build_systemd_run_cmd(tmp_path, "/opt/py", environ=env)
    for key, value in env.items():
        assert f"--setenv={key}={value}" in cmd
    report = doctor.run_doctor(**_fake_doctor_kwargs(tmp_path / "v6"))
    assert any("net.ipv6.conf.all.forwarding=1" in line for line in launcher.change_list(report, environ=env))
    assert not any("IPv6" in line for line in launcher.change_list(report, environ={}))
