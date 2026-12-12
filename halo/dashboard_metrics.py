"""Bounded read-only snapshots for the HALO v2 dashboard."""
import csv
import heapq
import json
import math
import os
import stat
import threading
import time
from pathlib import Path

from halo import enforcer, owner, policy
from halo.probe_metrics import PERCENTILES, PROBE_METRICS_FILE, PROBE_WINDOW_S

CACHE_S = 1.0
PROBE_MAX_AGE_S = 10  # native calm mode replays its probe samples every few seconds
KERNEL_TIMEOUT_S = 0.5
TOP_DEVICES = 10
MAX_EVENTS = 20
FLOW_MAX_AGE_S = 10
TIN_MAX_INTERVAL_S = 10
HEARTBEAT_MAX_AGE_S = 3
ESTIMATOR_MAX_AGE_S = 5
UINT64_MAX = 2**64 - 1


def _number(value):
    try:
        n = float(value) if not isinstance(value, bool) else math.nan
        return n if math.isfinite(n) and abs(n) <= UINT64_MAX else None
    except (TypeError, ValueError, OverflowError):
        return None


def _counter(value):
    return value if type(value) is int and 0 <= value <= UINT64_MAX else None


def _label(value):
    if isinstance(value, str) and value:
        return value[:256].encode("utf-8", "replace").decode("utf-8")
    return None


def _json_file(path, limit, *, missing=None):
    try:
        with path.open("rb") as f:
            contents = f.read(limit + 1)
        if len(contents) <= limit:
            return json.loads(contents)
    except FileNotFoundError:
        return missing
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _tail(path, limit, *, with_header=False):
    """Read recent complete records, even while the controller appends."""
    try:
        with path.open("rb") as f:
            header = f.readline(1024) if with_header else b""
            size = f.seek(0, 2)
            offset = max(len(header), size - limit)
            f.seek(offset)
            data = f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None
    rows = data.split("\n")[int(offset > len(header)):-1]
    return [header.decode("utf-8", "replace"), *rows] if with_header else rows


def controller_heartbeat(state_dir, record):
    """Use a valid, epoch-bound beat for both dashboard status and recovery admission."""
    raw = state = timestamp = age = None
    status = "missing"
    try:
        with (Path(state_dir) / "heartbeat").open("r", encoding="utf-8") as f:
            raw = f.read(128)
            info = os.fstat(f.fileno())
        now = time.time()
        value, state = raw.split()
        timestamp = _number(value)
        # Heartbeat writers round the wall clock to milliseconds.
        if (record and stat.S_ISREG(info.st_mode) and timestamp is not None
                and record["started"] <= timestamp <= now + .001 and record["started"] < info.st_mtime <= now):
            age = now - min(timestamp, info.st_mtime)
            status = "stale" if age > HEARTBEAT_MAX_AGE_S else "fresh"
    except (OSError, ValueError):
        pass
    return raw, timestamp, {
        "fsm": _label(state) if status == "fresh" else None,
        "heartbeat_status": status,
        "heartbeat_age_s": age,
    }


def recovery_status(state_dir, record):
    """Resolve watchdog and controller state against the same ownership epoch."""
    raw, _, status = controller_heartbeat(state_dir, record)
    safe = _json_file(Path(state_dir) / "safe.json", 4096)
    now = time.time()
    if record and isinstance(safe, dict) and safe.get("epoch") == record["epoch"]:
        safe_time = _number(safe.get("t"))
        if (safe_time is not None and record["started"] <= safe_time <= now
                and (safe.get("verified") is True or safe.get("gate_closed") is True)):
            status["fsm"] = "SAFE"
    active = status["heartbeat_status"] == "fresh" and owner.holds_lock(record)
    if active and owner.safe_latched(state_dir):
        status["fsm"] = "SAFE"
    if status["heartbeat_status"] == "fresh" and not active:
        status["heartbeat_status"] = "missing"
        if status["fsm"] != "SAFE":
            status["fsm"] = None
    return raw, status, active


def _heartbeat(state_dir, gate):
    _, status, _ = recovery_status(state_dir, owner.read())
    return {**status, "enforcing": gate}


def _probe_latency(path, now):
    snapshot = _json_file(path, 4096)
    timestamp = _number(snapshot.get("t")) if isinstance(snapshot, dict) else None
    if timestamp is None or not 0 <= now - timestamp <= PROBE_MAX_AGE_S:
        return None
    latency = snapshot.get("latency")
    if not isinstance(latency, dict):
        return None

    def fields(values, prefixes, *keys):
        values = values if isinstance(values, dict) else {}
        keys += tuple(f"{prefix}_p{p}_ms" for prefix in prefixes for p in PERCENTILES)
        return {key: _number(values.get(key)) for key in keys}

    result = fields(latency, ("rtt", "excess_rtt"), "rtt_jitter_ms", "loss_pct", "loss_timeout_s")
    if result["loss_pct"] is not None and not 0 <= result["loss_pct"] <= 100:
        result["loss_pct"] = None
    result.update(window_s=PROBE_WINDOW_S, source="reflector_probes")
    for direction in ("dl", "ul"):
        result[direction] = fields(latency.get(direction), ("owd", "excess_owd"), "jitter_ms")
    return result


def _telemetry(path, now, *, legacy_latency=True):
    lines = _tail(path, 256 * 1024, with_header=True) or []
    rows = []
    for row in csv.DictReader(line for line in lines if len(line) <= 1024):
        timestamp = _number(row.get("t"))
        if timestamp is not None and now - PROBE_WINDOW_S <= timestamp <= now:
            rows.append((timestamp, row))
    latest_time, latest = max(rows, key=lambda pair: pair[0], default=(0.0, {}))
    if now - latest_time > ESTIMATOR_MAX_AGE_S:
        latest = {}
    latency, link = {}, {}
    for direction in ("dl", "ul"):
        capacity = _number(latest.get(f"c_{direction}"))
        link[direction] = {
            "capacity_mbit": capacity if capacity is not None and capacity > 0 else None,
            "estimator_state": _label(latest.get(f"st_{direction}")),
        }
        if legacy_latency:
            samples = sorted(value for _, row in rows if (value := _number(row.get(f"d_{direction}"))) is not None)
            latency[direction] = {
                "excess_owd_p50_ms": samples[math.ceil(0.50 * len(samples)) - 1] if samples else None,
                "excess_owd_p95_ms": samples[math.ceil(0.95 * len(samples)) - 1] if samples else None,
                "owd_p50_ms": None,
                "owd_p95_ms": None,
                "jitter_ms": None,
            }
    latency.update(window_s=PROBE_WINDOW_S, rtt_p50_ms=None, rtt_p95_ms=None, rtt_jitter_ms=None, loss_pct=None)
    return link, latency


def jain_index(rates):
    """Jain index for the supplied nonnegative rates. No traffic means no index."""
    squared = math.fsum(rate ** 2 for rate in rates)
    return math.fsum(rates) ** 2 / (len(rates) * squared) if squared else None


def _devices(path, now):
    snapshot = _json_file(path, 512 * 1024)
    timestamp = _number(snapshot.get("t")) if isinstance(snapshot, dict) else None
    flows = snapshot.get("flows") if isinstance(snapshot, dict) else None
    if timestamp is None or not 0 <= now - timestamp <= FLOW_MAX_AGE_S or not isinstance(flows, list):
        return None, {"jain_index": None, "active_hosts": None}

    totals, bytes_by_device = {}, {}
    for flow in flows:
        if not isinstance(flow, dict):
            continue
        key = flow.get("key")
        device = _label(key[1]) if isinstance(key, list) and len(key) == 5 else None
        if device is None:
            continue
        counters = bytes_by_device.setdefault(device, {"download_bytes": 0, "upload_bytes": 0})
        for total_key, flow_key in (("download_bytes", "bytes_dn"), ("upload_bytes", "bytes_up")):
            value = _counter(flow.get(flow_key))
            total = counters[total_key]
            counters[total_key] = total + value if total is not None and value is not None else None
        rate = _number(flow.get("rate_dn"))
        if rate is None or rate <= 0:
            continue
        row = totals.setdefault(device, {"device": device, "download_mbit": 0.0,
                                        "top_flow_class": None, "top_rate": 0.0})
        row["download_mbit"] += rate
        if rate > row["top_rate"]:
            row.update(top_flow_class=_label(flow.get("cls")), top_rate=rate)

    top = heapq.nlargest(TOP_DEVICES, totals.values(), key=lambda row: row["download_mbit"])
    for row in top:
        del row["top_rate"]
        row.update(bytes_by_device[row["device"]])
    return top, {
        "jain_index": jain_index([row["download_mbit"] for row in totals.values()]),
        "active_hosts": len(totals),
    }


def _leases(path, now, gate, enf):
    registry = _json_file(path, 64 * 1024, missing=[])
    if not isinstance(registry, list):
        return None
    leases = []
    for lease in registry:
        if not isinstance(lease, dict):
            continue
        expiry = _number(lease.get("expires_at"))
        lease_id = _label(lease.get("lease_id"))
        if expiry is not None and expiry > now and lease_id:
            leases.append({
                "lease_id": lease_id,
                "device": _label(lease.get("device")),
                "owner": _label(lease.get("owner")),
                "cls": _label(lease.get("cls")),
                "expires_in_s": expiry - now,
            })
    kernel_macs = set() if gate is False else None
    if leases and gate is True:
        try:
            kernel_macs = {entry["mac"] for entry in enf.leases(timeout=KERNEL_TIMEOUT_S)}
        except enforcer.KERNEL_ERRORS + (AttributeError,):
            pass
    for lease in leases:
        lease["enforcing"] = lease["lease_id"] in kernel_macs if kernel_macs is not None else None
    return leases


def _events(path, now):
    lines = _tail(path, 64 * 1024)
    if lines is None:
        return None
    events = []
    for line in reversed(lines):
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("kind")
        if kind == "start":
            break
        if kind not in ("rate", "voice_to_video", "video_to_voice", "safe_state", "rollback", "degraded",
                        "manual_rollback", "recovery_rejected"):
            continue
        timestamp = _number(event.get("t"))
        if timestamp is None or not 0 < timestamp <= now:
            continue
        row = {
            "t": timestamp, "kind": kind,
            "direction": _label(event.get("dir")), "why": _label(event.get("why")),
            "old_rate_mbit": _number(event.get("old")), "new_rate_mbit": _number(event.get("new")),
            "flows": _counter(event.get("n")),
        }
        if kind == "rollback":
            for name in ("detected_at", "restored_at", "detect_s", "rollback_s", "recovery_s"):
                row[name] = _number(event.get(name))
            for name in ("rolled_back", "verified", "checkpoint_retained"):
                value = event.get(name)
                row[name] = value if isinstance(value, bool) else None
            for name in ("restored", "verdict", "lkg"):
                row[name] = _label(event.get(name))
        elif kind in ("manual_rollback", "safe_state"):
            value = event.get("verified")
            row["verified"] = value if isinstance(value, bool) else None
        events.append(row)
        if len(events) == MAX_EVENTS:
            break
    return events


class DashboardMetrics:
    def __init__(self, state_dir, out_dir, enf):
        self.state_dir = Path(state_dir)
        self.out_dir = Path(out_dir)
        self.enf = enf
        self._lock = threading.Lock()
        self._expires = 0.0
        self._cached = None
        self._previous_tins = {}

    def snapshot(self):
        # A refresh and its counter baselines belong to the same critical section.
        with self._lock:
            if self._cached is None or time.monotonic() >= self._expires:
                self._cached = self._collect()
                self._expires = time.monotonic() + CACHE_S
            return self._cached

    def _read_cake(self, dev):
        try:
            qdisc = self.enf.tin_stats(dev, timeout=KERNEL_TIMEOUT_S)
        except enforcer.KERNEL_ERRORS + (AttributeError,):
            qdisc = {}
        options = qdisc.get("options")
        bandwidth = _number(options.get("bandwidth")) if isinstance(options, dict) else None
        rate = bandwidth * 8 / 1e6 if bandwidth is not None and bandwidth >= 1 else None
        tins = qdisc.get("tins")
        if not isinstance(tins, list) or not 1 <= len(tins) <= 8 or not all(isinstance(tin, dict) for tin in tins):
            self._previous_tins.pop(dev, None)
            return rate, None

        sample_time = time.monotonic()
        mode = options.get("diffserv") if isinstance(options, dict) else None
        identity = (qdisc.get("handle"), mode, len(tins))
        current = [(_counter(tin.get("sent_bytes")), _counter(tin.get("sent_packets"))) for tin in tins]
        previous_time, previous_id, previous = self._previous_tins.get(dev, (sample_time, None, None))
        self._previous_tins[dev] = sample_time, identity, current
        elapsed = sample_time - previous_time
        rows = []
        for i, (tin, (sent, packets)) in enumerate(zip(tins, current)):
            backlog = _counter(tin.get("backlog_bytes"))
            peak = _counter(tin.get("peak_delay_us"))
            avg = _counter(tin.get("avg_delay_us"))
            throughput = None
            if previous_id == identity and 0 < elapsed <= TIN_MAX_INTERVAL_S and sent is not None:
                prev_sent, prev_packets = previous[i]
                if (prev_sent is not None and sent >= prev_sent
                        and (packets is None or prev_packets is None or packets >= prev_packets)):
                    throughput = (sent - prev_sent) * 8 / (elapsed * 1e6)
            name = policy.TIN_NAME[i + 1] if len(tins) == 4 and mode in (None, "diffserv4") else f"Tin {i + 1}"
            rows.append({
                "tin": name, "sent_bytes": sent, "sent_packets": packets, "throughput_mbit": throughput,
                "drops": _counter(tin.get("drops")), "backlog_bytes": backlog,
                "backlog_ms": backlog * 8 / (rate * 1000) if backlog is not None and rate else None,
                "peak_delay_ms": peak / 1000 if peak is not None else None,
                "avg_delay_ms": avg / 1000 if avg is not None else None,
            })
        return rate, rows

    def _collect(self):
        link, tins = {}, {}
        for direction, dev in (("dl", enforcer.LAN), ("ul", enforcer.WAN)):
            rate, tins[direction] = self._read_cake(dev)
            link[direction] = {"shaper_mbit": rate}
        gate = enforcer.gate_status()
        now = time.time()
        latency = _probe_latency(self.state_dir / PROBE_METRICS_FILE, now)
        telemetry, legacy_latency = _telemetry(self.out_dir / "telemetry.csv", now, legacy_latency=latency is None)
        for direction, values in telemetry.items():
            link[direction].update(values)
        devices, fairness = _devices(self.state_dir / "flows.json", now)
        return {
            "sampled_at": now,
            "link": {**_heartbeat(self.state_dir, gate), **link},
            "latency": latency if latency is not None else legacy_latency,
            "tins": tins,
            "devices": devices,
            "fairness": fairness,
            "leases": _leases(self.state_dir / "leases.json", now, gate, self.enf),
            "events": _events(self.out_dir / "events.jsonl", now),
        }
