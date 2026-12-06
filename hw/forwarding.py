"""Forwarding boundaries for hardware test paths."""


def pair_rules(family, table, lan, wan, subnet, *, baseline_forwarding, service=None):
    """Accept only the test pair and leave unrelated baseline forwarding to existing hooks."""
    fwd = f"{family} {table} forward"
    upload = f'iifname "{lan}" oifname "{wan}" ip saddr {subnet}'
    download = f'iifname "{wan}" oifname "{lan}" ip daddr {subnet}'
    if service is not None:
        upload += f" ip daddr {service} ct status dnat"
        download += f" ip saddr {service} ct status dnat"
    return (
        f"add chain {fwd} {{ type filter hook forward priority -10; policy accept; }}\n"
        f"add rule {fwd} {upload} ct direction original ct state {{ new, established, related }} counter accept\n"
        f"add rule {fwd} {download} ct direction reply ct state {{ established, related }} counter accept\n"
        f'add rule {fwd} iifname {{ "{lan}", "{wan}" }} counter drop\n'
        f'add rule {fwd} oifname {{ "{lan}", "{wan}" }} counter drop\n'
        + ("" if baseline_forwarding else f"add rule {fwd} meta nfproto ipv4 counter drop\n")
    )
