import struct

import pytest

from halo import rtt_probe as rp
from hw import gateway


def _reply(ident, seq, raw=True, typ=rp.ICMP_ECHO_REPLY):
    icmp = struct.pack("!BBHHH", typ, 0, 0, ident, seq) + b"HALO-RTT"
    if not raw:
        return icmp
    return bytes([0x45]) + bytes(19) + icmp


def test_echo_checksum_verifies():
    pkt = rp.build_echo(0x1234, 7)
    assert pkt[0] == rp.ICMP_ECHO_REQUEST
    assert rp.checksum(pkt) == 0


def test_parse_reply_raw_and_dgram():
    assert rp.parse_reply(_reply(0x1234, 9), 0x1234) == 9
    assert rp.parse_reply(_reply(0x9999, 9), 0x1234) is None          # another process's ping
    assert rp.parse_reply(_reply(0x1234, 9, typ=8), 0x1234) is None   # our own request looped back
    assert rp.parse_reply(_reply(0x0042, 5, raw=False), 0x1234, raw=False) == 5   # kernel rewrote the id
    assert rp.parse_reply(b"\x45", 1) is None


@pytest.mark.parametrize("ul,dl,expect", [
    (0.9, 0.1, (80.0, 20.0)),    # upload busy: the queue is attributed to upload only
    (0.1, 0.9, (20.0, 80.0)),
    (0.9, 0.9, (80.0, 80.0)),    # both busy: conservative, both see it
    (0.1, 0.1, (20.0, 20.0)),    # HALO traffic light: not ours to act on
])
def test_attribute_rtt(ul, dl, expect):
    assert rp.attribute_rtt(80.0, 20.0, ul, dl) == expect


def test_attribute_rtt_never_reports_below_the_sample():
    assert rp.attribute_rtt(15.0, 20.0, 0.0, 0.0) == (15.0, 15.0)


def test_prober_matches_replies_and_expires_losses():
    got, lost = [], []
    p = rp.RttProber(["a", "b"], lambda i, t, r: got.append((i, round(r, 3))), lambda i, t: lost.append(i))
    p.pending = {1: (100.0, 0), 2: (100.0, 1)}
    assert not p.handle(1, _reply(p.ident, 1), True, 100.02)    # wrong socket for seq 1
    assert p.handle(0, _reply(p.ident, 1), True, 100.02)
    assert got == [(0, 20.0)]
    p.expire(102.5)
    assert lost == []
    p.expire(103.5)
    assert lost == [1] and p.pending == {}


def test_gateway_rtt_hosts_env():
    assert gateway.rtt_hosts({}) == rp.DEFAULT_HOSTS
    assert gateway.rtt_hosts({"HALO_RTT_REFLECTORS": "off"}) == ()
    assert gateway.rtt_hosts({"HALO_RTT_REFLECTORS": "1.1.1.1, 9.9.9.9"}) == ("1.1.1.1", "9.9.9.9")
    with pytest.raises(ValueError):
        gateway.rtt_hosts({"HALO_RTT_REFLECTORS": "1.1.1.1"})
    with pytest.raises(ValueError):
        gateway.rtt_hosts({"HALO_RTT_REFLECTORS": "1.1.1.1 2606:4700::1111"})
    with pytest.raises(ValueError):
        gateway.rtt_hosts({"HALO_RTT_REFLECTORS": "1.1.1.1 not-an-ip"})


def test_attributor_keeps_a_collapsed_direction_loaded():
    a = rp.Attributor(hold=10.0)
    busy, idle = (9.0, 10.0, "STEADY"), (0.1, 10.0, "STEADY")
    assert a.split(0.0, 80.0, 20.0, idle, busy) == (20.0, 80.0)
    # capacity drop: delivery falls to a fifth of the shaper rate, the queue grows; still the download's evidence
    assert a.split(3.0, 300.0, 20.0, idle, (2.0, 10.0, "STEADY")) == (20.0, 300.0)
    assert a.split(12.0, 300.0, 20.0, idle, (2.0, 10.0, "STEADY")) == (20.0, 20.0)    # hold expired, nothing ours
    assert a.split(30.0, 300.0, 20.0, idle, (2.0, 10.0, "DRAIN")) == (20.0, 300.0)    # an episode in progress


def test_jitter_calibrator_follows_idle_p99_within_bounds():
    quiet = rp.JitterCalibrator(start=35.0, every=100)
    for i in range(99):
        assert quiet.idle(i % 3) is None
    assert quiet.idle(1.0) == 15.0                       # wired-quiet path: the one-way default
    wifi = rp.JitterCalibrator(start=35.0, every=100)
    for i in range(100):
        wifi.idle(30.0 if i % 10 else 50.0)
    assert wifi.thresh == 55.0                           # p99 50 + 5
    awful = rp.JitterCalibrator(start=35.0, every=100)
    for i in range(100):
        awful.idle(200.0)
    assert awful.thresh == 60.0
