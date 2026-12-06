"""Bounded IPv4 header samples from nftables before source NAT."""
import os
import socket
import struct

IPV4_SAMPLE_GROUP = 4434
IPV4_SNAPLEN = 64  # Group ceiling. nftables selects the shorter per-packet copy length.
_HEADER = struct.Struct("=IHHII")
_ATTR = struct.Struct("=HH")
_ULOG_PACKET, _ULOG_CONFIG = 4 << 8, (4 << 8) | 1


def _configure(sock, seq, kind, value):
    # nfgenmsg followed by a config attribute. See linux/netfilter/nfnetlink_log.h.
    attr_len = _ATTR.size + len(value)
    body = struct.pack("!BBH", socket.AF_UNSPEC, 0, IPV4_SAMPLE_GROUP)
    body += _ATTR.pack(attr_len, kind) + value + b"\0" * (-attr_len % 4)
    sock.send(_HEADER.pack(_HEADER.size + len(body), _ULOG_CONFIG, 5, seq, 0) + body)
    while True:
        ack = sock.recv(65536)
        for typ, ack_seq, data in _messages(ack):
            if typ == 2 and ack_seq == seq:  # NLMSG_ERROR, including success ACKs
                err = -struct.unpack_from("=i", data)[0]
                if err:
                    raise OSError(err, "NFLOG: " + os.strerror(err))
                return


def open_ipv4_samples():
    sock = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 12)  # NETLINK_NETFILTER
    try:
        sock.bind((0, 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        sock.settimeout(2.0)
        _configure(sock, 1, 1, b"\x01")  # NFULA_CFG_CMD: NFULNL_CFG_CMD_BIND
        _configure(sock, 2, 2, struct.pack("!IBB", IPV4_SNAPLEN, 2, 0))  # NFULNL_COPY_PACKET
        sock.settimeout(None)
        return sock
    except (OSError, struct.error):
        sock.close()
        raise


def _messages(buf):
    off = 0
    while off + _HEADER.size <= len(buf):
        size, typ, _, seq, _ = _HEADER.unpack_from(buf, off)
        if size < _HEADER.size or off + size > len(buf):
            break
        yield typ, seq, buf[off + _HEADER.size:off + size]
        off += (size + 3) & ~3


def ipv4_samples(buf, received_at):
    for typ, _, data in _messages(buf):
        if typ != _ULOG_PACKET or data[:1] != bytes((socket.AF_INET,)):
            continue
        off, packet, timestamp = 4, None, received_at  # skip nfgenmsg
        while off + _ATTR.size <= len(data):
            size, kind = _ATTR.unpack_from(data, off)
            if size < _ATTR.size or off + size > len(data):
                break
            value = data[off + _ATTR.size:off + size]
            if kind == 3 and len(value) == 16:  # NFULA_TIMESTAMP
                sec, usec = struct.unpack("!QQ", value)
                timestamp = sec + usec * 1e-6
            elif kind == 9:  # NFULA_PAYLOAD starts at the IP header
                packet = value
            off += (size + 3) & ~3
        if packet is not None:
            yield packet, timestamp
