# Packet observation audit

| Active path | Bytes delivered to userspace | Classifier inputs |
|---|---|---|
| IPv4 before source NAT | NFLOG rule and group copy range are both 64 bytes from the IP header | IP addresses, protocol, length, TTL, ports and timestamp |
| Mirrored egress frames | AF_PACKET `recvmsg` copies up to 96 bytes from the Ethernet header | IP addresses, protocol, length, TTL or hop limit, ports and timestamp |
| C calm-mode sentinel | UDP replies to HALO probes and ctnetlink messages | Probe timings, connection tuples and counters |

The active IPv4 and IPv6 flow parser reads headers and transport ports and passes a tuple,
length and TTL to the flow tracker. Packet timing and counters are also used by the classifier.
The sentinel does not copy mirrored application frames. Its UDP receive buffers are for
HALO's own probe protocol, and its netlink buffer is for conntrack metadata.

With a minimal IPv4 UDP header, payload starts after 28 bytes at L3. NFLOG can copy
36 following bytes. With Ethernet and a base IPv6 UDP header, payload
starts after 62 bytes. The mirror socket can copy 34 following bytes.
A fixed byte limit therefore allows application bytes into userspace. The parser discards
the suffix without passing it to the classifier or persisting a packet copy. A strict
header-only capture guarantee remains open for CS3-CH-01.3. No application decryption is
used in the active observation path, which addresses the source audit for CS3-CN-01.

Source reviewed in [nflog.py](../../halo/nflog.py), [controller.py](../../halo/controller.py),
[enforcer.py](../../halo/enforcer.py) and [sentinel.c](../../halo/csrc/sentinel.c).

Regenerate with `python3 scripts/capture_audit.py --out docs/CAPTURE_AUDIT.md`.
