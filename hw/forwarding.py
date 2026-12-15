"""Forwarding boundaries for hardware test paths."""


def pair_rules(family, table, lan, wan, subnet, *, baseline_forwarding, service=None, subnet6=None,
               baseline_forwarding6=True):
    """Accept only the test pair and leave unrelated baseline forwarding to existing hooks. subnet6 (optional) admits
    the same pair over IPv6; when IPv6 forwarding was off before, other IPv6 forwarding stays dropped."""
    fwd = f"{family} {table} forward"
    pairs = [("ip", subnet)] + ([("ip6", subnet6)] if subnet6 else [])
    rules = f"add chain {fwd} {{ type filter hook forward priority -10; policy accept; }}\n"
    for proto, net in pairs:
        upload = f'iifname "{lan}" oifname "{wan}" {proto} saddr {net}'
        download = f'iifname "{wan}" oifname "{lan}" {proto} daddr {net}'
        if service is not None:
            upload += f" {proto} daddr {service} ct status dnat"
            download += f" {proto} saddr {service} ct status dnat"
        rules += (f"add rule {fwd} {upload} ct direction original ct state {{ new, established, related }} counter accept\n"
                  f"add rule {fwd} {download} ct direction reply ct state {{ established, related }} counter accept\n")
    return (
        rules
        + f'add rule {fwd} iifname {{ "{lan}", "{wan}" }} counter drop\n'
        f'add rule {fwd} oifname {{ "{lan}", "{wan}" }} counter drop\n'
        + ("" if baseline_forwarding else f"add rule {fwd} meta nfproto ipv4 counter drop\n")
        + ("" if not subnet6 or baseline_forwarding6 else f"add rule {fwd} meta nfproto ipv6 counter drop\n")
    )
