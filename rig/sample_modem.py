#!/usr/bin/env python3
"""Read the physical bottleneck model's counters from inside the modem namespace."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

INTERVAL = 0.1
DEVICES = ("m-gw", "m-isp")


def counters(*args, debug_path=None):
    raw = ""
    try:
        raw = subprocess.check_output(["tc", "-j", "-s", *args], encoding="utf-8", errors="replace", timeout=2)
        rows = json.loads(raw)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("expected a JSON list of tc rows")
        return rows
    except (ValueError, RecursionError, subprocess.SubprocessError) as exc:
        # Some iproute2 builds emit empty stdout, tc text, or JSON mixed with text.
        if debug_path is not None:
            stdout = getattr(exc, "stdout", None)
            try:
                with debug_path.open("x", encoding="utf-8") as stream:
                    stream.write(stdout if isinstance(stdout, str) else raw)
            except OSError:
                pass
    output = subprocess.check_output(["tc", "-s", *args], encoding="utf-8", errors="replace", timeout=2)
    return parse_text(output)


_HEAD = re.compile(r"^(class|qdisc) (\S+) (\S+)")
_SENT = re.compile(r"Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+) requeues (\d+)\)")
_BACK = re.compile(r"backlog (\d+(?:\.\d+)?)([KMG]?b) (\d+)p")
_SIZE = {"b": 1, "Kb": 1024, "Mb": 1024**2, "Gb": 1024**3}


def parse_text(text):
    """`tc -s {class|qdisc} show` text -> rows shaped like the JSON form's counter fields."""
    rows, cur = [], None
    for line in text.splitlines():
        m = _HEAD.match(line)
        if m:
            cur = {"kind": m.group(2), "handle": m.group(3)}
            d = re.search(r" dev (\S+)", line)
            if d:
                cur["dev"] = d.group(1)
            rows.append(cur)
            continue
        if cur is None:
            continue
        m = _SENT.search(line)
        if m:
            cur.update(bytes=int(m.group(1)), packets=int(m.group(2)), drops=int(m.group(3)),
                       overlimits=int(m.group(4)), requeues=int(m.group(5)))
        m = _BACK.search(line)
        if m:
            size, unit, packets = m.groups()
            cur.update(backlog=round(float(size) * _SIZE[unit]), qlen=int(packets))
    return rows


def sample(debug_path=None):
    # Timestamp the FIFO read separately from the optional HTB class reads.
    t = time.time()
    qdiscs = {row["dev"]: row for row in counters("qdisc", "show", debug_path=debug_path)
              if row.get("handle") == "10:" and row.get("dev") in DEVICES
              and row.get("kind", "bfifo") == "bfifo"}
    result = {"t": t, "t_end": time.time(), "class": {}, "qdisc": qdiscs}
    if "m-gw" not in qdiscs:
        raise RuntimeError("modem download FIFO missing on m-gw")
    for dev in DEVICES:
        try:
            result["class"][dev] = next(
                row for row in counters("class", "show", "dev", dev, debug_path=debug_path)
                if row.get("handle") == "1:1"
            )
        except (StopIteration, OSError, subprocess.SubprocessError) as exc:
            result.setdefault("class_errors", {})[dev] = f"{type(exc).__name__}: {exc}"[:200]
    return result


def main():
    debug_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("modem_tc_raw_debug.txt")
    deadline = time.monotonic()
    while True:
        try:
            row = sample(debug_path)
        except Exception as exc:              # never die mid-run: record the failure and keep sampling
            row = {"t": time.time(), "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])}
        print(json.dumps(row, separators=(",", ":")), flush=True)
        now = time.monotonic()
        deadline = max(deadline + INTERVAL, now)
        time.sleep(deadline - now)


if __name__ == "__main__":
    main()
