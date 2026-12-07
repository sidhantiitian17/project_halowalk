"""halo/nflog.py: netlink framing, ACK handling and IPv4 sample parsing (no real netlink socket)."""
import errno
import socket
import struct

import pytest

from halo import nflog

HDR, ATTR = nflog._HEADER, nflog._ATTR


def msg(typ, seq, payload):
    return HDR.pack(HDR.size + len(payload), typ, 0, seq, 0) + payload


def attr(kind, value):
    size = ATTR.size + len(value)
    return ATTR.pack(size, kind) + value + b"\0" * (-size % 4)


def packet_msg(attrs, family=socket.AF_INET):
    return msg(nflog._ULOG_PACKET, 0, bytes((family, 0, 0, 0)) + attrs)


def ack(seq, err=0):
    return msg(2, seq, struct.pack("=i", -err))


class FakeSock:
    def __init__(self, replies):
        self.replies, self.sent, self.closed, self.opts, self.timeouts, self.bound = list(replies), [], False, [], [], None

    def send(self, data):
        self.sent.append(data)

    def recv(self, n):
        return self.replies.pop(0)

    def close(self):
        self.closed = True

    def bind(self, addr):
        self.bound = addr

    def setsockopt(self, *a):
        self.opts.append(a)

    def settimeout(self, t):
        self.timeouts.append(t)


def test_messages_parses_aligned_frames_and_stops_on_truncation():
    padded = msg(7, 1, b"abc") + b"\0"          # 3-byte payload is padded to 4 on the wire
    assert list(nflog._messages(padded + msg(8, 2, b""))) == [(7, 1, b"abc"), (8, 2, b"")]
    assert list(nflog._messages(msg(8, 2, b""))) == [(8, 2, b"")]
    assert list(nflog._messages(msg(8, 2, b"xyz")[:-1])) == []          # frame longer than buffer
    assert list(nflog._messages(HDR.pack(4, 1, 0, 0, 0))) == []         # size below header size
    assert list(nflog._messages(b"short")) == []


def test_configure_sends_group_and_attribute_and_returns_on_matching_ack():
    sock = FakeSock([ack(99), ack(5)])        # an unrelated ACK is ignored, the matching one ends the wait
    nflog._configure(sock, 5, 2, b"\x01\x02")
    (sent,) = sock.sent
    size, typ, flags, seq, _ = HDR.unpack_from(sent)
    assert (size, typ, flags, seq) == (len(sent), nflog._ULOG_CONFIG, 5, 5)
    body = sent[HDR.size:]
    assert struct.unpack("!BBH", body[:4]) == (socket.AF_UNSPEC, 0, nflog.IPV4_SAMPLE_GROUP)
    assert ATTR.unpack_from(body, 4) == (ATTR.size + 2, 2)
    assert body[8:10] == b"\x01\x02" and len(body) % 4 == 0
    assert sock.replies == []


def test_configure_raises_oserror_with_errno_on_nak():
    sock = FakeSock([ack(3, errno.EPERM)])
    with pytest.raises(OSError) as e:
        nflog._configure(sock, 3, 1, b"\x01")
    assert e.value.errno == errno.EPERM and "NFLOG" in str(e.value)


def test_open_ipv4_samples_binds_configures_and_returns_blocking_socket(monkeypatch):
    sock = FakeSock([ack(1), ack(2)])
    seen = {}
    monkeypatch.setattr(nflog.socket, "socket", lambda *a: seen.setdefault("args", a) and sock)
    assert nflog.open_ipv4_samples() is sock
    assert seen["args"] == (socket.AF_NETLINK, socket.SOCK_RAW, 12)
    assert sock.bound == (0, 0) and not sock.closed
    assert sock.timeouts == [2.0, None]             # bounded during setup, blocking afterwards
    assert [HDR.unpack_from(s)[3] for s in sock.sent] == [1, 2]
    # second config carries the copy-packet mode with the bounded snap length
    assert struct.unpack("!IBB", sock.sent[1][HDR.size + 8:HDR.size + 14]) == (nflog.IPV4_SNAPLEN, 2, 0)


def test_open_ipv4_samples_closes_socket_when_configuration_fails(monkeypatch):
    sock = FakeSock([ack(1, errno.EPERM)])
    monkeypatch.setattr(nflog.socket, "socket", lambda *a: sock)
    with pytest.raises(OSError):
        nflog.open_ipv4_samples()
    assert sock.closed


def test_ipv4_samples_extracts_payload_and_kernel_timestamp():
    pkt = b"\x45\x00" + b"x" * 18
    ts = struct.pack("!QQ", 100, 500000)
    out = list(nflog.ipv4_samples(packet_msg(attr(3, ts) + attr(9, pkt)), 7.0))
    assert out == [(pkt, 100.5)]


def test_ipv4_samples_uses_receive_time_without_timestamp_and_skips_foreign_data():
    pkt = b"\x45" * 20
    wrong_len_ts = attr(3, b"\0" * 8)
    out = list(nflog.ipv4_samples(packet_msg(wrong_len_ts + attr(9, pkt)), 7.0))
    assert out == [(pkt, 7.0)]
    assert list(nflog.ipv4_samples(packet_msg(attr(9, pkt), family=socket.AF_INET6), 1.0)) == []   # IPv4 only
    assert list(nflog.ipv4_samples(msg(3, 0, b"\x02\0\0\0" + attr(9, pkt)), 1.0)) == []             # not a log packet
    assert list(nflog.ipv4_samples(packet_msg(attr(3, struct.pack("!QQ", 1, 0))), 1.0)) == []      # no payload attr


def test_ipv4_samples_stops_at_malformed_attribute_but_keeps_earlier_payload():
    pkt = b"\x45" * 20
    good = attr(9, pkt)
    bad = ATTR.pack(2, 1)                       # size below attribute header: parsing must stop
    assert list(nflog.ipv4_samples(packet_msg(good + bad), 2.0)) == [(pkt, 2.0)]
    overrun = ATTR.pack(200, 1) + b"\0" * 4     # claims more bytes than present
    assert list(nflog.ipv4_samples(packet_msg(overrun + good), 2.0)) == []
