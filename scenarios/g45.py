#!/usr/bin/env python3
"""G4C / G5S (POST-HOC emulation scenarios, config C3 only): constants and pure helpers shared by scenarios/run.py and
the scorers (experiments/g4-correction/score.py, experiments/g5-starvation/score.py). No namespaces, no root here.

G4C  a 2.5 Mbit/s TCP/443 stream (receiver-paced GET on the WAN chunk_server, which already listens on TCP 443) is
     misclassified `bulk` by the elephant rule, corrected by a flow override (cls call, ttl 20), then reverts.
G5S  two abusing devices hold the whole priority budget (device overrides, ttl 60) while a victim device downloads in
     the Bulk tin; third grants and a ttl above the maximum are rejected; every override leaves the kernel maps.

  python3 scenarios/run.py G4C C3 1401        python3 scenarios/run.py G5S C3 1401   (reps 1404..1406 use IPv6)
"""
import json

G4C_SPORT, G4C_RATE_MBIT, G4C_DUR_S, G4C_TTL_S = 41443, 2.5, 110, 20
G4C_CLASSIFY_TIMEOUT_S, G4C_CORRECT_TIMEOUT_S, G4C_EXPIRE_MARGIN_S = 60.0, 10.0, 15.0
G4C_LATENCY_MAX_S = 2.0

G5S_LINK = (40, 20)            # Mbit/s down/up. The spec says 20/4; two named priority grants need a shaper rate of at
                               # least 32 (down) / 16 (up) Mbit/s (policy.priority_budget, voice_share 0.25), see report.
G5S_TTL_S, G5S_TTL_TOO_BIG, G5S_DUR_S, G5S_REJECT_AT_S, G5S_EXPIRY_MAX_S = 60, 7201, 70, 14, 2.0
G5S_PORTS = {"victim": 5201, "gamer": 5202, "tv1": 5203}
G5S_HOST_NO = {"laptop": 10, "gamer": 11, "tv1": 12, "pc": 15}      # rig/rig_up.sh: host k -> 10.0.0.k, fd00::k
G5S_TOKENS = {"abuser1": "EXAMPLE-NOT-A-SECRET-G5S1", "abuser2": "EXAMPLE-NOT-A-SECRET-G5S2",
              "carol": "EXAMPLE-NOT-A-SECRET-G5S3"}                 # fictitious named principals (HALO_API_TOKENS)


def g5s_ipv6(rep):
    """reps ...1-3 IPv4, ...4-6 IPv6 (the last two digits are used so that 1401..1406 follow the same rule)"""
    return ((rep % 100) - 1) // 3 % 2 == 1


def g5s_addr(host, v6):
    return ("fd00::%d" if v6 else "10.0.0.%d") % G5S_HOST_NO[host]


def map_elements(text):
    """addresses present in `nft -j list map inet halo devN` output (key of each element, timeout decorations removed)"""
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        return None
    out = []
    for item in doc.get("nftables", []):
        for e in (item.get("map") or {}).get("elem", []) or []:
            key = e[0] if isinstance(e, list) and e else e
            if isinstance(key, dict) and "elem" in key:
                key = key["elem"].get("val")
            if isinstance(key, str):
                out.append(key)
    return out


def flow_matches(entry, key):
    return entry.get("key") == list(key)


def find_flow(doc, key):
    for f in (doc or {}).get("flows", []):
        if flow_matches(f, key):
            return f
    return None


def find_stream(doc, wan_ip, wan_port=443, sport=G4C_SPORT):
    """the TCP flow of the G4C stream in a flows.json document, or None"""
    for f in (doc or {}).get("flows", []):
        k = f.get("key") or []
        if len(k) == 5 and k[0] == "tcp" and k[2] == sport and k[3] == wan_ip and k[4] == wan_port:
            return f
    return None
