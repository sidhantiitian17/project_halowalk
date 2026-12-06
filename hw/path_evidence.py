"""Read back scoped nft forwarding counters and CAKE tin counters around the load."""

import json
import re

from hw.common import read_json, write_json

TABLE = "halo_hw"
PRODUCT_TABLE = "halo_w19_path"


def rules(lan, wan, client, server, port, marked=False, *, owner=None, product=False):
    table = PRODUCT_TABLE if product else TABLE
    counter_prefix = "w19_" if product else ""
    mark = "meta mark & 0xf != 0 " if marked else ""
    ownership = f"add counter inet {table} {owner}\n" if owner else ""
    # Mangle runs at -150. These forward rules only count packets.
    return f"""create table inet {table}
{ownership}add counter inet {table} {counter_prefix}upload
add counter inet {table} {counter_prefix}download
add chain inet {table} forward {{ type filter hook forward priority -149; policy accept; }}
add rule inet {table} forward iifname "{lan}" oifname "{wan}" ip saddr {client} ip daddr {server} tcp dport {port} {mark}counter name {counter_prefix}upload
add rule inet {table} forward iifname "{wan}" oifname "{lan}" ip saddr {server} ip daddr {client} tcp sport {port} {mark}counter name {counter_prefix}download
"""


def install(run, path, lan, wan, client, server, port, *, marked=False, prefix=(), owner=None, product=False):
    contents = rules(lan, wan, client, server, port, marked, owner=owner, product=product)
    if run.dry:
        print(contents, end="")
    else:
        path.write_text(contents)
    run.call(*prefix, "nft", "-f", "-", stdin=path)


def product_rules(lan, wan):
    """Native rig counters installed inside the gateway after the marking gate opens."""
    commands = []
    for name, incoming, outgoing in (("upload", lan, wan), ("download", wan, lan)):
        counter = f"w19_{name}"
        commands.extend((
            f"add counter inet halo {counter}",
            f'insert rule inet halo marks iifname "{incoming}" oifname "{outgoing}" counter name {counter}',
        ))
    return "\n".join(commands) + "\n"


def install_product_counters(run, lan, wan, *, prefix=()):
    run.call(*prefix, "nft", "-f", "-", payload=product_rules(lan, wan))


def capture(run, path, lan, wan, *, marked=False, prefix=(), product_only=False, product=False):
    nft = (None if product_only else
           run.call(*prefix, "nft", "-j", "list", "table", "inet", TABLE, capture=True))
    halo = run.call(*prefix, "nft", "-j", "list", "table", "inet", "halo", capture=True) if marked else None
    live = run.call(*prefix, "nft", "-j", "list", "table", "inet", PRODUCT_TABLE, capture=True) if product else None
    tc = {dev: run.call(*prefix, "tc", "-s", "-j", "qdisc", "show", "dev", dev, "root", capture=True)
          for dev in (lan, wan)}
    if run.dry:
        return None
    result = {"tc": {dev: json.loads(value) for dev, value in tc.items()}}
    if nft is not None:
        result["nft"] = json.loads(nft)
    if marked:
        result["halo"] = json.loads(halo)
    if product:
        result[PRODUCT_TABLE] = json.loads(live)
    write_json(path, result)
    return result


def counters(snapshot):
    result = {}
    for obj in snapshot["nft"]["nftables"]:
        ctr = obj.get("counter")
        if ctr and ctr.get("table") == TABLE and ctr.get("family") == "inet":
            result[ctr["name"]] = tuple(ctr[key] for key in ("packets", "bytes"))
    return result


def tin_deltas(before, after):
    if len(before) != 1 or len(after) != 1:
        raise ValueError("expected one root qdisc")
    old, new = before[0], after[0]
    if (old["kind"], new["kind"]) != ("cake", "cake") or old["handle"] != new["handle"]:
        raise ValueError("expected CAKE on the same handle before and after the load")
    start, end = old["tins"], new["tins"]
    if not start or len(start) != len(end):
        raise ValueError("missing or changed CAKE tins")
    return [{key: now[key] - then[key] for key in ("sent_packets", "sent_bytes")}
            for then, now in zip(start, end)]


def product_deltas(before, after):
    # Native and archived live snapshots record the counters in inet halo.
    table = PRODUCT_TABLE if PRODUCT_TABLE in before or PRODUCT_TABLE in after else "halo"

    def read(sample):
        counters = {}
        for obj in sample.get(table, {}).get("nftables", []):
            counter = obj.get("counter", {})
            if (counter.get("family"), counter.get("table")) == ("inet", table):
                name = counter["name"]
                if name in ("w19_upload", "w19_download"):
                    counters[name] = (counter["packets"], counter["bytes"])
        gates = [gate.get("elem") for obj in sample.get("halo", {}).get("nftables", [])
                 if (gate := obj.get("map", {})).get("name") == "gate"
                 and (gate.get("family"), gate.get("table")) == ("inet", "halo")]
        if gates != [[[2, {"jump": {"target": "marks"}}]]] or len(counters) != 2:
            raise ValueError("missing W19 counters or closed inet halo marking gate")
        return counters

    old, new = read(before), read(after)
    return {name: dict(zip(("packets", "bytes"), (b - a for a, b in zip(old[name], new[name]))))
            for name in old}


def verify(before, after, path, shaping, *, product=False, product_only=False):
    if before is None:
        print(f"# Require directional nft counter increments and CAKE tin increments on shaped arms in {path}.")
        return
    nft = {}
    if not product_only:
        first, last = map(counters, (before, after))
        nft = {name: dict(zip(("packets", "bytes"), (b - a for a, b in zip(first[name], last[name]))))
               for name in ("upload", "download")}
    tc = {dev: tin_deltas(rows, after["tc"][dev]) for dev, rows in before["tc"].items()} if shaping else {}
    evidence = {"nft": nft, "cake_tins": tc}
    write_json(path, evidence)
    if product:
        if PRODUCT_TABLE in before or PRODUCT_TABLE in after:
            evidence["counter_table"] = f"inet {PRODUCT_TABLE}"
        evidence["inet_halo"] = product_deltas(before, after)
        write_json(path, evidence)
        if any(n <= 0 for values in evidence["inet_halo"].values() for n in values.values()):
            table = evidence.get("counter_table", "inet halo")
            raise ValueError(f"{table} counters did not advance in both directions. See {path}")
    if any(n <= 0 for values in nft.values() for n in values.values()):
        raise ValueError(f"no bidirectional load traffic in nft counters. See {path}")
    if any(any(value < 0 for tin in tins for value in tin.values()) or
           not any(tin["sent_packets"] > 0 and tin["sent_bytes"] > 0 for tin in tins) for tins in tc.values()):
        raise ValueError(f"CAKE tins did not advance on both interfaces. See {path}")
    if "halo" in after:
        for sample in (before, after):
            gates = [obj["map"] for obj in sample["halo"]["nftables"] if obj.get("map", {}).get("name") == "gate"]
            if len(gates) != 1 or gates[0].get("elem") != [[2, {"jump": {"target": "marks"}}]]:
                raise ValueError(f"HALO marking gate was not open. See {path}")
    write_json(path, {**evidence, "verified": True})


def step_htb_rates(path):
    raw = path.read_text()
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError:
        # Some tc builds emit a text HTB class even with -j. Accept only the
        # single root class emitted by this step, with explicit Mbit units.
        match = re.fullmatch(
            r"class htb 1:1 root leaf 10: prio 0 rate ([0-9]+)Mbit ceil ([0-9]+)Mbit "
            r"burst 15000b cburst 15000b", raw.strip(),
        )
        if match is None:
            raise ValueError("unrecognized hybrid step HTB text readback") from None
        return tuple(int(rate) * 125_000 for rate in match.groups())

    matches = [row for row in rows if row.get("kind") == "htb" and row.get("handle") == "1:1"]
    if len(matches) != 1:
        raise ValueError("hybrid step HTB class missing or ambiguous")
    options = matches[0]["options"]
    return options["rate"], options["ceil"]


def verify_step(folder):
    """Require an HTB change bracketed by advancing counters for this download."""
    def sample(tag):
        stem = folder / f"step-{tag}"
        rates = step_htb_rates(stem.with_suffix(".tc.json"))
        return (int(stem.with_suffix(".start").read_text()), int(stem.with_suffix(".end").read_text()),
                rates,
                counters({"nft": read_json(stem.with_suffix(".nft.json"))})["download"])

    window = read_json(folder / "step-download-window.json")
    pre_start, pre_end, pre_rate, pre_count = sample("before")
    post_start, post_end, post_rate, post_count = sample("after")
    if not window["start_ns"] < pre_start <= pre_end < post_start <= post_end < window["end_ns"]:
        raise ValueError("hybrid step readbacks do not bracket a change during the download")
    # Both readback formats are normalized to bytes per second.
    if pre_rate != (2_500_000, 2_500_000) or post_rate != (625_000, 625_000):
        raise ValueError("hybrid HTB readbacks do not show a 20 to 5 Mbit/s step")
    first, last = (counters(read_json(folder / f"download-{tag}.json"))["download"]
                   for tag in ("before", "after"))
    if not all(a < b <= c < d for a, b, c, d in zip(first, pre_count, post_count, last)):
        raise ValueError("scoped download counters did not advance on both sides of the step")
