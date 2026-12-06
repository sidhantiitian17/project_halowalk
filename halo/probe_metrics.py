"""Rolling dashboard statistics from the controller's existing probe outcomes."""
import json
import math
import os
import time
from collections import deque, namedtuple
from operator import itemgetter
from pathlib import Path

PROBE_WINDOW_S = 60
PROBE_TIMEOUT_S = 1.0  # both probers retire unanswered packets after one second
PROBE_METRICS_FILE = "probe_metrics.json"
MAX_OUTCOMES = 8192
PERCENTILES = (50, 95, 99)

Reply = namedtuple("Reply", "time reflector rtt up down excess_up excess_down excess_rtt")


def _delay_stats(replies, field, prefix, jitter_key=None):
    values, previous = [], {}
    jitter_sum = jitter_pairs = 0
    for reply in replies:
        value = getattr(reply, field)
        if value is None:
            continue
        values.append(value)
        if jitter_key is not None:
            reflector = reply.reflector
            before = previous.get(reflector)
            if before is not None:
                jitter_sum += abs(value - before)
                jitter_pairs += 1
            previous[reflector] = value
    values.sort()
    result = {f"{prefix}_p{p}_ms": values[(p * len(values) + 99) // 100 - 1] if values else None
              for p in PERCENTILES}
    if jitter_key is not None:
        result[jitter_key] = jitter_sum / jitter_pairs if jitter_pairs else None
    return result


class ProbeMetrics:
    def __init__(self, state_dir):
        self.path = Path(state_dir) / PROBE_METRICS_FILE
        self.tmp = self.path.with_suffix(".json.tmp")
        self.replies = deque(maxlen=MAX_OUTCOMES)
        self.timeouts = deque(maxlen=MAX_OUTCOMES)
        self._write_after = -math.inf

    def reply(self, t, reflector, rtt, up, down, excess_up, excess_down):
        if not math.isfinite(rtt) or rtt < 0:
            return
        if rtt > 1000 * PROBE_TIMEOUT_S:
            self.timeout(t - rtt / 1000)
            return
        max_delay = 1000 * PROBE_TIMEOUT_S
        if not (0 <= up <= max_delay and 0 <= down <= max_delay):
            up = down = None
        excess_rtt = excess_up + excess_down
        self.replies.append(Reply(t, reflector, rtt, up, down,
                                  excess_up if math.isfinite(excess_up) else None,
                                  excess_down if math.isfinite(excess_down) else None,
                                  excess_rtt if math.isfinite(excess_rtt) else None))

    def timeout(self, sent_at):
        self.timeouts.append(sent_at)

    def snapshot(self, now):
        start = now - PROBE_WINDOW_S
        # Loss uses send times with complete reply windows, even at the newest edge.
        first_send, last_send = start - PROBE_TIMEOUT_S, now - PROBE_TIMEOUT_S
        replied = 0
        replies = []
        for reply in self.replies.copy():
            if start <= reply.time <= now:
                replies.append(reply)
            replied += first_send <= reply.time - reply.rtt / 1000 <= last_send
        lost = sum(first_send <= t <= last_send for t in self.timeouts.copy())
        # Native batches may contain kernel timestamps from multiple sockets out of order.
        replies.sort(key=itemgetter(0))
        return {"t": now, "latency": {
            "window_s": PROBE_WINDOW_S,
            "loss_timeout_s": PROBE_TIMEOUT_S,
            "loss_pct": 100 * lost / (lost + replied) if lost + replied else None,
            **_delay_stats(replies, "rtt", "rtt", "rtt_jitter_ms"),
            **_delay_stats(replies, "excess_rtt", "excess_rtt"),
            "ul": {**_delay_stats(replies, "up", "owd", "jitter_ms"),
                   **_delay_stats(replies, "excess_up", "excess_owd")},
            "dl": {**_delay_stats(replies, "down", "owd", "jitter_ms"),
                   **_delay_stats(replies, "excess_down", "excess_owd")},
        }}

    def publish(self):
        if time.monotonic() < self._write_after:
            return
        try:
            self.tmp.write_text(json.dumps(self.snapshot(time.time()), allow_nan=False), encoding="utf-8")
            os.replace(self.tmp, self.path)
        except OSError:
            # State directory failures must not interfere with the controller.
            pass
        finally:
            self._write_after = time.monotonic() + 1.0
