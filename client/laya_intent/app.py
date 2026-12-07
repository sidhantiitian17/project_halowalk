"""Confidence gate, target resolution, API mapping and undo. Every call goes through the gateway's normal API."""
import json, time
from dataclasses import dataclass
from typing import Callable, Optional

from .duration import parse_duration  # noqa: F401  (re-exported for callers)

GATE = 0.8
UNDO_S = 10.0
REASON_MAX = 120
DEFAULT_BOOST_S = 1800
DEFAULT_EXTEND_S = 900
DEFAULT_SLOW_S = 1800
FALLBACK_PLAIN = "The gateway's safety rules refused this."
DETAIL_PLAIN = {"not_lease_owner": "This priority belongs to someone else, so you cannot change it.",
                "admin_required": "Only an administrator can do this.",
                "device_already_leased": "Someone else already has a priority on this device.",
                "auto_source_requires_auto_principal": "Only the automatic detector may use that."}


@dataclass
class Outcome:
    status: str                         # applied | declined | refused | nothing | error
    message: str
    undo: Optional[Callable[[], str]] = None
    undo_until: float = 0.0


def fmt(seconds):
    s = int(seconds)
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return " ".join(p for p in (f"{h} h" if h else "", f"{m} min" if m else "", f"{sec} s" if sec or not s else "") if p)


class IntentApp:
    def __init__(self, gateway, parser, my_ip, *, owner="user", confirm=lambda question: False, gate=GATE,
                 undo_s=UNDO_S, clock=time.time, history_path=None):
        self.gw, self.parser, self.my_ip, self.owner = gateway, parser, my_ip, owner
        self.confirm, self.gate, self.undo_s, self.clock, self.history_path = confirm, gate, undo_s, clock, history_path

    # ------------------------------------------------------------------ helpers
    def _device(self, devices, target):
        if target in (None, "self"):
            for d in devices["devices"]:
                if self.my_ip in d["ipv4"] + d["ipv6"]:
                    return d, None
            return None, "I could not tell which device is yours. Pass --device-ip."
        if str(target).startswith("unmatched:"):
            names = ", ".join(d["label"] for d in devices["devices"] if d["label"]) or "none named yet"
            return None, f"No device is named like '{target.split(':', 1)[1]}'. Named devices: {names}."
        hit = [d for d in devices["devices"] if (d["label"] or "").lower() == target.lower()]
        return (hit[0], None) if len(hit) == 1 else (None, f"'{target}' does not match exactly one named device.")

    @staticmethod
    def _addr(d):
        return (d["ipv4"] or d["ipv6"] or [None])[0]

    def _refusal(self, status, body):
        detail = body.get("detail") if isinstance(body, dict) else None
        plain = body.get("reasons_plain") or ([DETAIL_PLAIN.get(detail, FALLBACK_PLAIN)] if status in (401, 403) or detail else [FALLBACK_PLAIN])
        return Outcome("refused", "Not done: " + " ".join(plain))

    def _log(self, text, parsed, outcome):
        if not self.history_path:
            return
        with open(self.history_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": self.clock(), "text": text, "parsed": parsed.__dict__, "status": outcome.status},
                               ensure_ascii=False) + "\n")

    # ------------------------------------------------------------------ main entry
    def handle(self, text):
        devices = self.gw.devices()
        labels = [d["label"] for d in devices["devices"] if d["label"]]
        parsed = self.parser.parse(text, labels)
        outcome = self._handle(text, parsed, devices)
        self._log(text, parsed, outcome)
        return outcome

    def _handle(self, text, parsed, devices):
        if parsed.action == "none":
            return Outcome("nothing", "I did not understand that as a request to change priority. Nothing was changed.")
        dev, problem = self._device(devices, parsed.target)
        if dev is None:
            return Outcome("refused", problem)
        name = dev["label"] or self._addr(dev)
        question = self._describe(parsed, name)
        if parsed.confidence < self.gate:
            if not self.confirm(f"I am not sure ({parsed.confidence:.0%}). Did you mean: {question}?"):
                return Outcome("declined", "Okay, nothing was changed.")
        reason = text.strip()[:REASON_MAX]
        return self._apply(parsed, dev, name, reason, devices)

    @staticmethod
    def _describe(p, name):
        d = f" for {fmt(p.duration_s)}" if p.duration_s else ""
        return {
            "boost": f"give {p.cls or 'call'} priority to {name}{d}",
            "stop": f"stop the priority on {name}",
            "extend": f"add {fmt(p.duration_s or DEFAULT_EXTEND_S)} to the priority on {name}",
            "deprioritize": f"slow down downloads on {name}{d}",
        }[p.action]

    def _done(self, message, undo):
        return Outcome("applied", message + f" You can undo this for {int(self.undo_s)} s.", undo, self.clock() + self.undo_s)

    def _guarded(self, fn):
        def undo():
            if self.clock() > self._deadline:
                return "Too late to undo."
            return fn()
        return undo

    def _apply(self, p, dev, name, reason, devices):
        gw, now_server = self.gw, devices["t"]
        lease, mac, addr = dev.get("lease"), dev["mac"], self._addr(dev)
        self._deadline = self.clock() + self.undo_s
        if p.action == "boost":
            ttl = p.duration_s or DEFAULT_BOOST_S
            s, b = gw.request("POST", "/v1/intents", {"device": addr, "cls": p.cls or "call", "ttl": ttl,
                                                        "owner": self.owner, "source": "laya", "reason": reason})
            if s != 201:
                return self._refusal(s, b)
            return self._done(f"{(p.cls or 'call').capitalize()} priority on {name} for {fmt(ttl)}.",
                              self._guarded(lambda: self._say(gw.request("DELETE", f"/v1/intents/{mac}?source=laya"), "Priority cancelled.")))
        if p.action == "stop":
            if not lease:
                return Outcome("nothing", f"There is no priority running on {name}.")
            left = max(1, int(lease["expires_at"] - now_server))
            s, b = gw.request("DELETE", f"/v1/intents/{mac}?source=laya")
            if s != 200:
                return self._refusal(s, b)
            back = {"device": addr, "cls": lease["cls"], "ttl": left, "owner": self.owner, "source": "laya",
                    "reason": "undo: " + reason}
            return self._done(f"Priority on {name} stopped.",
                              self._guarded(lambda: self._say(gw.request("POST", "/v1/intents", back), "Priority restored.")))
        if p.action == "extend":
            if not lease:
                return Outcome("nothing", f"There is no priority running on {name} to extend.")
            before = max(1, int(lease["expires_at"] - now_server))
            s, b = gw.request("PATCH", f"/v1/intents/{mac}", {"owner": self.owner, "delta_s": p.duration_s or DEFAULT_EXTEND_S,
                                                             "source": "laya", "reason": reason})
            if s != 200:
                return self._refusal(s, b)
            return self._done(f"Priority on {name} extended by {fmt(p.duration_s or DEFAULT_EXTEND_S)}.",
                              self._guarded(lambda: self._say(gw.request("PATCH", f"/v1/intents/{mac}", {
                                  "owner": self.owner, "remaining_s": before, "source": "laya", "reason": "undo"}), "Time restored.")))
        ttl = p.duration_s or DEFAULT_SLOW_S                                   # deprioritize: the operator correction path
        s, b = gw.request("POST", "/v1/overrides", {"device": addr, "cls": "bulk", "ttl": ttl, "source": "laya", "reason": reason})
        if s != 200:
            return self._refusal(s, b if isinstance(b, dict) and b.get("reasons") else {"reasons_plain": [
                "Slowing a device needs an administrator token or a priority you own." if s == 403 else FALLBACK_PLAIN]})
        return self._done(f"Traffic on {name} set to low priority for {fmt(ttl)}.",
                          self._guarded(lambda: self._say(gw.request("POST", "/v1/overrides", {
                              "device": addr, "cls": "other", "ttl": 1, "source": "laya", "reason": "undo"}), "Back to normal.")))

    @staticmethod
    def _say(result, ok):
        return ok if result[0] in (200, 201) else "Could not undo: " + " ".join(result[1].get("reasons_plain") or [FALLBACK_PLAIN])
