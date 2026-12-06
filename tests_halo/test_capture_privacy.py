"""Exercise the real kernel socket filter on local datagram sockets."""

import socket
import struct

import pytest

from halo.capture import attach_mirror_filter, open_mirror
from halo.controller import flow_sample


def ipv4(ihl=5, protocol=17, offset=0, length=120):
    return (b"\0" * 12 + b"\x08\x00"
            + struct.pack("!BBHHHBBH4s4s", 0x40 | ihl, 0, length, 0, offset, 63, protocol, 0,
                          socket.inet_aton("10.0.0.10"), socket.inet_aton("10.9.0.2"))
            + bytes(max(0, ihl - 5) * 4) + struct.pack("!HH", 20000, 3478))


def ipv6(protocol=6, length=80):
    return (b"\0" * 12 + b"\x86\xdd"
            + struct.pack("!IHBB", 6 << 28, length, protocol, 62)
            + socket.inet_pton(socket.AF_INET6, "fd00::10")
            + socket.inet_pton(socket.AF_INET6, "fd01::2") + struct.pack("!HH", 20000, 3478))


@pytest.fixture
def filtered_pair():
    sender, receiver = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with sender, receiver:
        attach_mirror_filter(receiver)
        receiver.setblocking(False)
        yield sender, receiver


@pytest.mark.parametrize("header,family,size,ttl,protocol", [
    (ipv4(), socket.AF_INET, 120, 63, "udp"),
    (ipv4(ihl=15, protocol=6), socket.AF_INET, 120, 63, "tcp"),
    (ipv6(), socket.AF_INET6, 120, 62, "tcp"),
    (ipv6(protocol=17), socket.AF_INET6, 120, 62, "udp"),
])
def test_kernel_copies_only_through_ports(filtered_pair, header, family, size, ttl, protocol):
    sender, receiver = filtered_pair
    sender.send(header + b"\xaa" * 80)
    received = receiver.recv(4096)
    assert received == header
    key, observed_size, observed_ttl = flow_sample(received[14:], family)
    assert (key[0], key[2], key[4], observed_size, observed_ttl) == (protocol, 20000, 3478, size, ttl)


@pytest.mark.parametrize("frame", [
    b"short", ipv4(ihl=4), ipv4(offset=1), ipv4(length=23),
    ipv4(protocol=1), ipv4()[:-1], ipv6()[:-1], ipv6(length=3),
    ipv6(protocol=44), ipv6(protocol=58),
])
def test_kernel_drops_frames_without_supported_port_headers(filtered_pair, frame):
    sender, receiver = filtered_pair
    sender.send(frame)
    with pytest.raises(BlockingIOError):
        receiver.recv(4096)


def test_open_mirror_closes_without_binding_if_filter_attachment_fails(monkeypatch):
    from unittest.mock import Mock

    sock = Mock()
    factory = Mock(return_value=sock)
    monkeypatch.setattr("halo.capture.socket.socket", factory)
    sock.setsockopt.side_effect = OSError("filter unavailable")
    with pytest.raises(OSError, match="filter unavailable"):
        open_mirror("mon0")
    factory.assert_called_once_with(socket.AF_PACKET, socket.SOCK_RAW, 0)
    sock.bind.assert_not_called()
    sock.close.assert_called_once()
