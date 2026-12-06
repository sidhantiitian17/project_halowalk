"""Kernel-side header limits for the Ethernet mirror socket."""

import ctypes
import socket
import struct

SO_ATTACH_FILTER = 26
MIRROR_SNAPLEN = 14 + 60 + 4


def mirror_filter():
    """Return classic BPF instructions with forward jumps resolved by label."""
    # A is the accumulator, X is the index register. A return value of zero
    # drops the packet. A positive value limits the kernel's copy to userspace.
    program = [
        (0x28, 12),                      # load EtherType
        (0x15, 0x0800, "ipv4", None),
        (0x15, 0x86DD, "ipv6", "drop"),
        "ipv4",
        (0x30, 14),                      # version and IHL
        (0x54, 0xF0),
        (0x15, 0x40, None, "drop"),
        (0x28, 20),                      # fragment flags and offset
        (0x45, 0x1FFF, "drop", None),
        (0x30, 23),                      # IPv4 protocol
        (0x15, 6, "ihl", None),
        (0x15, 17, None, "drop"),
        "ihl",
        (0xB1, 14),                      # X = 4 * IHL
        (0x87, 0),                       # A = X
        (0x35, 20, None, "drop"),
        (0x04, 4),                       # include TCP/UDP source and destination ports
        (0x07, 0),                       # X = A
        (0x28, 16),                      # IPv4 total length
        (0x3D, 0, None, "drop"),          # A >= X
        (0x50, 13),                      # require the last port byte at X + 13
        (0x87, 0),
        (0x04, 14),                      # include Ethernet
        (0x16, 0),                       # return A
        "ipv6",
        (0x30, 14),
        (0x54, 0xF0),
        (0x15, 0x60, None, "drop"),
        (0x28, 18),                      # IPv6 payload length
        (0x35, 4, None, "drop"),
        (0x30, 20),                      # base next header (extensions are unsupported)
        (0x15, 6, "ipv6_ports", None),
        (0x15, 17, None, "drop"),
        "ipv6_ports",
        (0x30, 57),                      # require the last port byte
        (0x06, 14 + 40 + 4),
        "drop",
        (0x06, 0),
    ]
    labels = {}
    instructions = []
    for entry in program:
        if isinstance(entry, str):
            labels[entry] = len(instructions)
        else:
            instructions.append(entry)
    resolved = []
    for i, (code, value, *targets) in enumerate(instructions):
        yes, no = targets or (None, None)
        jump_true = labels[yes] - i - 1 if yes else 0
        jump_false = labels[no] - i - 1 if no else 0
        resolved.append((code, jump_true, jump_false, value))
    return resolved


def attach_mirror_filter(sock):
    # sock_fprog contains a pointer. Keep the backing buffer alive through setsockopt.
    filters = mirror_filter()
    instructions = ctypes.create_string_buffer(b"".join(struct.pack("=HBBI", *row) for row in filters))

    class SockFilterProgram(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    program = SockFilterProgram(len(filters), ctypes.addressof(instructions))
    sock.setsockopt(socket.SOL_SOCKET, SO_ATTACH_FILTER, bytes(program))


def open_mirror(interface):
    # Protocol zero receives nothing until bind. Attach before enabling reception.
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0)
    try:
        attach_mirror_filter(sock)
        sock.setsockopt(socket.SOL_SOCKET, 35, 1)  # SO_TIMESTAMPNS
        sock.bind((interface, 3))  # ETH_P_ALL (Python takes host byte order here)
        return sock
    except OSError:
        sock.close()
        raise
