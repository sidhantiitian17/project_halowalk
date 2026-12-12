"""Unprivileged checks of the live gateway hold: command plan, control parsing and guaranteed teardown."""

from contextlib import contextmanager
import os
import subprocess
import sys

import pytest

from hw import gateway


@pytest.fixture(scope="module")
def dry_plan():
    env = {key: val for key, val in os.environ.items() if not key.startswith("HALO_")}
    result = subprocess.run([sys.executable, "-B", "-m", "hw.gateway", "--dry-run"], capture_output=True,
                            text=True, check=True, env=env, timeout=120)
    return result.stdout


def test_dry_run_plan_has_ap_nat_cake_and_serves_every_client(dry_plan):
    assert "GATEWAY READY: http://10.43.0.1:8080/ui/  wifi: HALO-Walk-WiFi  passphrase: " in dry_plan
    assert "token: /run/halo-gateway/token  admin: /run/halo-gateway/admin-token" in dry_plan
    assert "hostapd" in dry_plan and "--dhcp-range=10.43.0.10,10.43.0.50" in dry_plan
    assert 'iifname "halo_ap" oifname "wlo1" ip saddr 10.43.0.0/24 masquerade' in dry_plan
    assert "tc qdisc add dev halo_ap root handle" in dry_plan and "cake bandwidth 95000kbit" in dry_plan
    assert "-m hw.controller" in dry_plan and "-m halo.api" in dry_plan
    assert "HALO_DASHBOARD_AUTOLOGIN=1 HALO_API_BIND=10.43.0.1" in dry_plan
    assert "--plan-dl 20.0" in dry_plan                                  # the 100 -> 20 plan change is planned
    assert "hostapd_cli" in dry_plan and "Restore active ownership" in dry_plan


def test_dry_run_has_no_single_client_guard_or_phone(dry_plan):
    lowered = dry_plan.lower()
    for word in ("ether saddr", "ether daddr", "oppo", "halo_phone", " ssh ", "phone-preflight"):
        assert word not in lowered
    assert "ip saddr 10.43.0.0/24" in dry_plan and "ip saddr 10.43.0.1" not in dry_plan


def test_dry_run_does_not_print_secrets(dry_plan):
    assert "dry-run-token" not in dry_plan and "dry-run-admin-token" not in dry_plan
    assert "HALO_API_TOKEN=[redacted]" in dry_plan and "HALO_API_ADMIN_TOKEN=[redacted]" in dry_plan
    assert "wpa_passphrase=<generated>" in dry_plan


@pytest.mark.parametrize("text,value", [("1", 1), ("20\n", 20), (" 100 ", 100), ("1000", 1000)])
def test_rate_accepts_integers_in_range(text, value):
    assert gateway.parse_rate(text) == value


@pytest.mark.parametrize("text", ["", "0", "1001", "-5", "20.5", "1e2", "abc", "٣٣", "20 mbit", "999999999999"])
def test_rate_rejects_everything_else(text):
    with pytest.raises(ValueError):
        gateway.parse_rate(text)


def test_mode_parsing():
    assert gateway.parse_mode("static\n") == "static" and gateway.parse_mode("HALO") == "halo"
    for bad in ("", "off", "halo static"):
        with pytest.raises(ValueError):
            gateway.parse_mode(bad)


def test_max_duration_default_and_validation():
    assert gateway.max_seconds({}) == 4 * 3600
    assert gateway.max_seconds({"HALO_GATEWAY_MAX_S": "90"}) == 90
    for bad in ("0", "-1", "x", "inf", "nan"):
        with pytest.raises(ValueError):
            gateway.max_seconds({"HALO_GATEWAY_MAX_S": bad})


def test_prepare_control_writes_separate_private_credentials(tmp_path):
    ctl = tmp_path / "ctl"
    (ctl).mkdir()
    (ctl / "stop").write_text("")
    token, admin = gateway.prepare_control(ctl)
    assert token != admin and len(token) == len(admin) == 32
    assert not (ctl / "stop").exists()
    for name, value in (("token", token), ("admin-token", admin)):
        assert (ctl / name).read_text() == value + "\n"
        assert (ctl / name).stat().st_mode & 0o777 == 0o600
    assert ctl.stat().st_mode & 0o777 == 0o700
    gateway.clear_control(ctl)
    assert not ctl.exists()


class Harness:
    """Fake session factory and clock for the serve loop."""

    def __init__(self, ctl, fail_open_on=None):
        self.ctl, self.events, self.logs, self.clock = ctl, [], [], 0.0
        self.fail_open_on, self.script = fail_open_on, {}

    @contextmanager
    def open(self, mode, rate):
        self.events.append(("open", mode, rate))
        if self.fail_open_on == (mode, rate):
            raise RuntimeError("install failed")
        try:
            yield
        finally:
            self.events.append(("restore", mode, rate))

    def now(self):
        return self.clock

    def sleep(self, seconds):
        self.clock += seconds
        step = round(self.clock / seconds)
        action = self.script.get(step)
        if action:
            action(self.ctl)

    def log(self, event, **fields):
        self.logs.append((event, fields))

    def run(self, max_s=1000, mode="halo", rate=100):
        gateway.serve(self.ctl, self.open, self.log, mode=mode, rate=rate, max_s=max_s, now=self.now,
                      sleep=self.sleep, poll=1.0)


def put(name, text):
    return lambda ctl: (ctl / name).write_text(text)


def test_serve_switches_rate_and_mode_and_restores_each_arm(tmp_path):
    h = Harness(tmp_path)
    h.script = {1: put("rate", "20"), 2: put("mode", "static"), 3: put("rate", "20"), 4: put("rate", "7x"),
                5: put("mode", "bogus"), 6: put("stop", "")}
    h.run()
    assert h.events == [("open", "halo", 100), ("restore", "halo", 100), ("open", "halo", 20),
                        ("restore", "halo", 20), ("open", "static", 20), ("restore", "static", 20)]
    kinds = [event for event, _ in h.logs]
    assert kinds.count("arm") == 3 and kinds.count("rejected") == 2 and "unchanged" in kinds
    assert kinds[-1] == "stopping"
    assert "deliberate plan-rate" in h.logs[0][1]["note"]
    assert not (tmp_path / "rate").exists() and not (tmp_path / "mode").exists()


def test_serve_tears_down_on_stop_file_and_at_max_duration(tmp_path):
    h = Harness(tmp_path)
    h.script = {2: put("stop", "")}
    h.run()
    assert h.events[-1] == ("restore", "halo", 100) and h.logs[-1] == ("stopping", {"reason": "stop file"})
    timed = Harness(tmp_path)
    (tmp_path / "stop").unlink()
    timed.run(max_s=5)
    assert timed.events == [("open", "halo", 100), ("restore", "halo", 100)]
    assert "maximum duration 5 s" in timed.logs[-1][1]["reason"]


@pytest.mark.parametrize("error", [SystemExit(143), KeyboardInterrupt(), RuntimeError("boom")])
def test_serve_restores_on_signal_or_error_in_the_loop(tmp_path, error):
    h = Harness(tmp_path)

    def raise_error(_ctl):
        raise error
    h.script = {2: raise_error}
    with pytest.raises(type(error)):
        h.run()
    assert h.events == [("open", "halo", 100), ("restore", "halo", 100)]


def test_serve_failed_switch_leaves_nothing_installed(tmp_path):
    h = Harness(tmp_path, fail_open_on=("halo", 20))
    h.script = {1: put("rate", "20")}
    with pytest.raises(RuntimeError, match="install failed"):
        h.run()
    assert h.events == [("open", "halo", 100), ("restore", "halo", 100), ("open", "halo", 20)]


def test_serve_rejects_non_regular_control_file(tmp_path):
    h = Harness(tmp_path)
    target = tmp_path / "elsewhere"
    target.write_text("20")
    h.script = {1: lambda ctl: (ctl / "rate").symlink_to(target), 2: put("stop", "")}
    h.run()
    assert ("open", "halo", 20) not in h.events and target.read_text() == "20"
    assert any(event == "rejected" for event, _ in h.logs)


def test_change_log_lines_carry_timestamps(tmp_path):
    path = tmp_path / "changes.log"
    gateway.make_log(path, echo=False)("arm", mode="halo", plan_rate_mbit=20)
    stamp, epoch, event, *rest = path.read_text().split()
    assert stamp.endswith("Z") and float(epoch) > 1e9 and event == "arm" and rest == ["mode=halo", "plan_rate_mbit=20"]
