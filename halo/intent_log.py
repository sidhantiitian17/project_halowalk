"""Intent activity log, plain-word reasons and the auto-lease time ledger (pure helpers, no kernel access).

Events are appended to the controller's events.jsonl (kind "intent"); the dashboard timeline is derived from them.
Kernel expiry is never logged at runtime: build_timeline derives it from the registry deadline the kernel enforces.
"""
import json, os, time

TAIL_BYTES = 256 * 1024
SOURCES = ("ui", "auto", "laya", "api")
SOURCE_NAME = {"ui": "You", "auto": "Auto", "laya": "Laya", "api": "API"}

PLAIN = {
    "owner_quota": "You already have a priority running. Only one per person at a time.",
    "max_concurrent_leases": "The network already has the maximum number of priorities running.",
    "only_interactive_boost": "Only calls and gaming can be prioritised. Downloads and video cannot.",
    "ttl_out_of_bounds": "The time must be between 1 second and the maximum shown.",
    "ttl_invalid": "The time must be between 1 second and the maximum shown.",
    "priority_budget_dl": "Not enough protected download bandwidth is left for another priority.",
    "priority_budget_ul": "Not enough protected upload bandwidth is left for another priority.",
    "priority_rate_unavailable_dl": "The gateway cannot read the download rate, so it cannot admit a priority.",
    "priority_rate_unavailable_ul": "The gateway cannot read the upload rate, so it cannot admit a priority.",
    "device_already_leased": "Someone else already has a priority on this device.",
    "override_owned_by_another_principal": "Another person has corrected this device. Wait for that to end.",
    "auto_suppressed_by_user": "Automatic priority is paused for this device because you cancelled it.",
    "auto_hourly_ceiling": "Automatic priority has used its limit for this device this hour.",
    "device_not_found_on_lan": "The gateway cannot see this device on the network right now.",
    "not_lease_owner": "This priority belongs to someone else.",
    "lease_not_found": "There is no active priority on this device.",
    "enforcement_failed": "The gateway could not apply the change. Nothing was changed.",
    "registry_write_failed": "The gateway could not record the change and undid it.",
    "admin_required": "Only an administrator can do this.",
}


def _code(reason):
    text = str(reason)
    for sep in ("(", ":"):
        text = text.split(sep, 1)[0]
    return text


def plain_reason(reason):
    return PLAIN.get(_code(reason), "Refused by the safety rules (%s)." % str(reason)[:80])


def plain_reasons(reasons):
    return [plain_reason(r) for r in reasons or ()]


def fmt_duration(seconds):
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    parts = [f"{h} h" if h else "", f"{m} min" if m else "", f"{sec} s" if sec or not s else ""]
    return " ".join(p for p in parts if p)


def log_event(out_dir, event, **fields):
    """Append one intent event. Never raises: observability must not block enforcement."""
    record = {"kind": "intent", "event": event, "t": round(time.time(), 3), **fields}
    try:
        line = (json.dumps(record, default=str) + "\n").encode()
        fd = os.open(os.path.join(out_dir, "events.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line)                  # one write on an O_APPEND fd: lines of the controller never interleave
        finally:
            os.close(fd)
        return True
    except (OSError, TypeError, ValueError):
        return False


def read_events(out_dir, limit_bytes=TAIL_BYTES):
    """Complete intent records from the tail of events.jsonl, oldest first."""
    path = os.path.join(out_dir, "events.jsonl")
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2)
            offset = max(0, size - limit_bytes)
            f.seek(offset)
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    rows = data.split("\n")
    if offset:
        rows = rows[1:]
    out = []
    for line in rows:
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(record, dict) and record.get("kind") == "intent" and isinstance(record.get("t"), (int, float)):
            out.append(record)
    return out


_EXTEND = ("admit", "renew", "adjust")


def build_timeline(events, now):
    """Events plus derived 'expired' rows (a lease-extending event not followed by a cancel or a later extension
    before its expires_at). Returned oldest first."""
    ordered = sorted(events, key=lambda e: e["t"])
    out, open_lease = [], {}

    def lapse(mac, before):
        prev = open_lease.get(mac)
        if prev is not None and prev["expires_at"] <= before:
            out.append({"kind": "intent", "event": "expired", "t": prev["expires_at"], "source": prev.get("source"),
                        "device": prev.get("device"), "label": prev.get("label"), "mac": mac, "kernel": True})
            open_lease.pop(mac, None)

    for event in ordered:
        mac = event.get("mac")
        if mac:
            lapse(mac, event["t"])
        out.append(event)
        if mac and event.get("event") in _EXTEND and isinstance(event.get("expires_at"), (int, float)):
            open_lease[mac] = event
        elif mac and event.get("event") == "cancel":
            open_lease.pop(mac, None)
    for mac in list(open_lease):
        lapse(mac, now)
    return sorted(out, key=lambda e: e["t"])


def summarize(event):
    src = event.get("source") or "api"
    who = SOURCE_NAME.get(src, src)
    dev = event.get("label") or event.get("device") or event.get("mac") or "device"
    kind = event.get("event")
    reason = (event.get("reason") or "").strip()
    ttl = event.get("ttl")
    if kind == "admit":
        base = reason or f"{event.get('cls', 'call')} priority on {dev}" + (f" for {fmt_duration(ttl)}" if ttl else "")
        return f"{who}: {base}"
    if kind == "renew":
        return f"{who}: renewed priority on {dev}" + (f" for {fmt_duration(ttl)}" if ttl else "")
    if kind == "adjust":
        return f"{who}: changed time on {dev} to {fmt_duration(event.get('remaining_s', ttl or 0))} left"
    if kind == "cancel":
        return f"{who}: cancelled priority on {dev}"
    if kind == "override":
        return f"{who}: set {event.get('cls')} on {dev}" + (f" ({reason})" if reason else "")
    if kind == "suppress":
        until = event.get("until")
        stamp = time.strftime("%H:%M", time.localtime(until)) if isinstance(until, (int, float)) else "later"
        return f"Auto priority paused for {dev} until {stamp} because you cancelled it"
    if kind == "expired":
        return f"Priority on {dev} ended (kernel timeout)"
    if kind == "auto_ended":
        return f"Auto: call ended on {dev}; not renewing, the kernel ends the priority at its deadline"
    if kind == "auto_skip":
        return f"Auto: {reason} on {dev}"
    if kind == "auto_backoff":
        why = "; ".join(plain_reasons(event.get("reasons"))) or "refused"
        return f"Auto: refused on {dev}: {why} Doing nothing else."
    if kind == "auto_fault":
        return f"Auto: {reason}. No new automatic priorities until it is restarted."
    if kind == "reject":
        why = "; ".join(plain_reasons(event.get("reasons"))) or "refused"
        return f"{who}: refused on {dev}: {why}"
    return f"{who}: {kind}"


def present(events, now, limit=50):
    """Timeline rows for the API: newest first, with summary and plain-word reasons."""
    rows = []
    for event in reversed(build_timeline(events, now)[-limit:]):
        row = dict(event)
        row["summary"] = summarize(event)
        if event.get("reasons"):
            row["reasons_plain"] = plain_reasons(event["reasons"])
        rows.append(row)
    return rows


# --- auto-lease time ledger: intervals [start, end] of time covered by auto leases, per device -----------------------
def _merge(intervals):
    merged = []
    for a, b in sorted(intervals):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def ledger_prune(intervals, now, window=3600.0):
    return [[a, b] for a, b in _merge([(float(a), float(b)) for a, b in intervals]) if b > now - window]


def ledger_used(intervals, now, window=3600.0):
    """Seconds of auto coverage inside the last `window` seconds (future coverage counts in full)."""
    return sum(b - max(a, now - window) for a, b in _merge([(float(a), float(b)) for a, b in intervals])
               if b > now - window)


def ledger_extra(intervals, start, end, now, window=3600.0):
    """Extra covered seconds a new interval [start, end] would add."""
    before = ledger_used(intervals, now, window)
    after = ledger_used(list(intervals) + [[start, end]], now, window)
    return after - before
