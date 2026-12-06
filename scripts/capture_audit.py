#!/usr/bin/env python3
"""Render a source audit of the active HALO-Walk packet-copy boundaries."""

import argparse
from pathlib import Path


def render(repo):
    nflog = (repo / "halo/nflog.py").read_text()
    controller = (repo / "halo/controller.py").read_text()
    enforcer = (repo / "halo/enforcer.py").read_text()
    sentinel = (repo / "halo/csrc/sentinel.c").read_text()
    capture = (repo / "halo/capture.py").read_text()
    if ("NFULNL_COPY_PACKET" not in nflog or "snaplen {4 * ihl + 4}" not in enforcer
            or "mirred" not in enforcer or "attach_mirror_filter(sock)" not in capture
            or "mon.recvmsg(MIRROR_SNAPLEN" not in controller
            or "SOCK_DGRAM" not in sentinel or "AF_NETLINK" not in sentinel or "AF_PACKET" in sentinel):
        raise ValueError("packet-copy paths changed, review the capture code")
    return """# Packet observation audit

Case Study 3, page 2 (CS3-CH-01.3) requires classification “without reading private
payloads.” The [fixed-length audit](CAPTURE_AUDIT_FIXED_LENGTH.md) records the original
W17 finding. The acceptance criterion for this fix is a kernel copy boundary at the
end of the TCP or UDP destination port, with tuple, IP length, TTL or hop limit,
and timestamp available to the existing classifier.

| Active path | Kernel copy limit |
|---|---|
| Forwarded IPv4 uploads before source NAT | nftables selects a 24–64 byte NFLOG snaplen by IPv4 IHL, in four-byte steps. Rules match TCP or UDP, zero fragment offset and sufficient IP length for the ports. |
| Mirrored egress | Classic BPF limits Ethernet IPv4 copies to 38–78 bytes according to IHL and Ethernet IPv6 copies to 58 bytes for direct TCP or UDP. |
| C calm-mode sentinel | Receives HALO's own probe replies and conntrack metadata. |

The mirror socket starts with protocol zero. It only enables reception after
the filter attaches. The filter drops unsupported EtherTypes and protocols,
IPv6 extension chains, non-initial IPv4 fragments, and frames missing port
bytes. IPv6 extension chains and VLAN-tagged frames were already outside the
flow parser's supported inputs. Conntrack counters remain a feature source.

The focused regressions exercise mirror truncation with classic BPF on local
Unix datagram sockets and check the generated NFLOG rules and pre-NAT tuple
parsing. The KVM (Linux 6.8.0-147-generic) and native (Linux 7.0.0-44-generic)
canaries both measured 24, 28 and 64 bytes delivered to userspace by IPv4 NFLOG
at IHL 5, 6 and 15, respectively. The IPv6 AF_PACKET mirror delivered 58 bytes.
Each observed copy ended at the destination port.
[KVM canary log](../../../.orchestra/runs/vmlab/w17-header-canary/out/w17-capture/canary.log) ·
[Native canary receipt](../../../.orchestra/runs/impl/w19-hwrun/native-header-canary-dea4d2d-receipt.txt)

Source reviewed in [capture.py](../halo/capture.py), [nflog.py](../halo/nflog.py),
[controller.py](../halo/controller.py), [enforcer.py](../halo/enforcer.py) and
[sentinel.c](../halo/csrc/sentinel.c).

Regenerate with `python3 scripts/capture_audit.py --out docs/CAPTURE_AUDIT.md`.
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        report = render(Path(__file__).resolve().parents[1])
        if args.out:
            args.out.write_text(report, encoding="utf-8")
        else:
            print(report, end="")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
