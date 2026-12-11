"""Evidence contract for the dashboard's supported comparison arms."""
import csv
import json
import math
from pathlib import Path

EVIDENCE_FAILURE = 75
CLIENTS = {"S1": ("call", "bulk"), "S2X": ("call", "bulk"),
           "S3B": ("game", "tv1", "tv2", "tv3", "bulk1", "bulk2")}


class EvidenceError(RuntimeError):
    pass


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise EvidenceError(f"{path.name}: {error}") from error


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def positive(value):
    try:
        return type(value) in (float, int) and math.isfinite(value) and value > 0
    except OverflowError:
        return False


def csv_rows(path, columns):
    try:
        with path.open(newline="") as stream:
            rows = csv.DictReader(stream, strict=True)
            require(set(columns).issubset(rows.fieldnames or ()), f"{path.name}: missing expected columns")
            count = 0
            for row in rows:
                require(None not in row and all(math.isfinite(float(row[field])) for field in columns),
                        f"{path.name}: invalid sample")
                count += 1
            require(count > 0, f"{path.name}: no samples")
            return count
    except (OSError, ValueError, TypeError, csv.Error) as error:
        raise EvidenceError(f"{path.name}: {error}") from error


def validate_arm(out, scenario, config, rep, meta=None):
    """Validate the recorded process exits and actual files before reporting an arm."""
    out = Path(out)
    if meta is None:
        meta = read_json(out / "meta.json")
    require(isinstance(meta, dict), "meta.json: expected a run record")
    if meta.get("evidence_failure"):
        raise EvidenceError(meta["evidence_failure"])
    require((meta.get("scenario"), meta.get("config"), meta.get("rep"), meta.get("emulated"))
            == (scenario, config, rep, True), "meta.json: unexpected scenario, arm, replicate or environment")
    clients = meta.get("client_exit_codes")
    require(isinstance(clients, dict), "meta.json: missing client exit codes")
    for name in CLIENTS[scenario]:
        code = clients.get(name)
        require(type(code) is int and code == 0, f"{name} client did not exit successfully (status {code})")

    timeline = meta.get("events")
    require(isinstance(timeline, list), "meta.json: missing event timeline")
    events = {event["name"]: event.get("t") for event in timeline
              if isinstance(event, dict) and isinstance(event.get("name"), str)}
    names = {"start", "end", "rate_down", "rate_up"} if scenario == "S2X" else {"start", "end", "load_on"}
    if scenario == "S3B":
        names.add("load_done")
    require(all(positive(events.get(name)) for name in names), "meta.json: missing or invalid workload events")
    require(events["end"] > events["start"], "meta.json: invalid workload interval")
    for dev in ("lan0", "wan0"):
        path = out / f"tc_{dev}_end.json"
        qdiscs = read_json(path)
        require(isinstance(qdiscs, list) and any(isinstance(q, dict) and q.get("kind") == "cake" for q in qdiscs),
                f"{path.name}: no CAKE qdisc")

    rt = "game" if scenario == "S3B" else "call"
    count = csv_rows(out / f"{rt}.csv", ("t", "seq", "owd_ms"))
    stats_path = out / f"{rt}.csv.json"
    stats = read_json(stats_path)
    require(isinstance(stats, dict) and positive(stats.get("sent_down")) and stats.get("recv_down") == count,
            f"{stats_path.name}: invalid packet counts")

    for name in ("bulk1", "bulk2") if scenario == "S3B" else ("bulk",):
        path = out / f"{name}.json"
        bulk = read_json(path)
        try:
            goodput = bulk["end"]["sum_received"]["bits_per_second"]
        except (KeyError, TypeError) as error:
            raise EvidenceError(f"{path.name}: missing receiver goodput") from error
        require(not bulk.get("error") and positive(goodput), f"{path.name}: invalid receiver goodput")

    if scenario == "S3B":
        for name in ("tv1", "tv2", "tv3"):
            csv_rows(out / f"{name}.csv", ("start_s", "end_s", "rung_mbps", "bytes", "complete", "stall_s", "buffer_s"))
            path = out / f"{name}.csv.json"
            stats = read_json(path)
            require(isinstance(stats, dict) and isinstance(stats.get("received_bytes"), list)
                    and any(positive(value) for value in stats["received_bytes"]), f"{path.name}: no received segments")

    path = out / "modem_tc.jsonl"
    try:
        with path.open() as stream:
            samples = [json.loads(line) for line in stream]
    except (OSError, ValueError) as error:
        raise EvidenceError(f"{path.name}: {error}") from error
    require(any(isinstance(sample, dict) and positive(sample.get("t"))
                and events["start"] <= sample["t"] <= events["end"] and isinstance(sample.get("qdisc"), dict)
                and "m-gw" in sample["qdisc"] for sample in samples), f"{path.name}: no in-run modem samples")

    if config == "C3":
        require(meta.get("controller_ready_at_collection") is True, "meta.json: controller not ready at collection")
        flows = read_json(out / "flows.json")
        require(isinstance(flows, dict) and positive(flows.get("t")) and events["start"] <= flows["t"] <= events["end"]
                and isinstance(flows.get("flows"), list) and all(isinstance(flow, dict) for flow in flows["flows"]),
                "flows.json: invalid or stale controller snapshot")
        try:
            rules = (out / "nft_end.txt").read_text()
        except OSError as error:
            raise EvidenceError(f"nft_end.txt: {error}") from error
        require("table inet halo {" in rules, "nft_end.txt: missing HALO ruleset")
