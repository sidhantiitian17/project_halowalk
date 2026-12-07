#!/usr/bin/env python3
"""Auto-intent: request a short, kernel-timed call priority when a device has a confidently classified call.

A small service that runs beside the controller (python3 -m halo.autointent). It reads the controller's flows.json
(class, confidence, rate, tin per flow: headers, sizes and timing only) and talks ONLY to the intent API
(POST /v1/intents, PUT /v1/intents/{id}, source "auto"). It never deletes, and never writes nft or tc: admission,
per-owner quota, Voice budget, concurrency, TTL maximum, the user cooldown and the hourly ceiling are the API's.
When the call ends it simply stops renewing; the kernel timeout ends the lease. A crash of this process, or a fault
inside its detector, means no new auto leases; existing ones expire in the kernel and the controller is untouched.
See docs/INTENT_LAYER.md section 5.
"""
import argparse, ipaddress, json, os, signal, sys, time, urllib.error, urllib.request
from dataclasses import dataclass

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from halo import intent_log

ALLOWED_CLASSES = ("call", "gaming")           # bulk and streaming are never boosted automatically
FLOWS_MAX_AGE_S = 10.0
DEVICES_REFRESH_S = 5.0
LONG_BACKOFF = ("auto_suppressed_by_user", "auto_hourly_ceiling")


@dataclass
class AutoConfig:
    min_conf: float = 0.9              # calibrated classifier confidence needed
    min_s: float = 3.0                 # ... for this long, continuously
    classes: tuple = ("call",)         # gaming is opt-in
    ttl_s: int = 600                   # short lease, renewed while the call persists
    renew_frac: float = 0.5            # renew when this fraction of the TTL is left
    persist_grace_s: float = 6.0       # no qualifying flow for this long means the call ended
    gap_s: float = 0.0                 # tolerated gap while still a candidate (0: confidence must hold on every tick)
    max_rate_mbit: float = 6.0         # the controller's voice_envelope: above it a flow is demoted, so never boosted
    backoff_s: float = 60.0            # after any refusal
    long_backoff_s: float = 300.0      # after a user cooldown or hourly ceiling refusal
    owner: str = "auto"

    def __post_init__(self):
        if not self.classes or set(self.classes) - set(ALLOWED_CLASSES):
            raise ValueError("classes must be a non-empty subset of %s (bulk and streaming are never auto-boosted)" % (ALLOWED_CLASSES,))
        if not 0.5 < self.min_conf <= 1.0:
            raise ValueError("min_conf must be in (0.5, 1]")
        if self.min_s < 0 or self.persist_grace_s <= 0 or self.gap_s < 0 or self.backoff_s < 0:
            raise ValueError("durations must be non-negative (persist_grace_s positive)")
        if not 1 <= int(self.ttl_s) <= 7200:
            raise ValueError("ttl_s must be 1..7200")
        if not 0 < self.renew_frac < 1:
            raise ValueError("renew_frac must be in (0, 1)")
        if not self.max_rate_mbit > 0:
            raise ValueError("max_rate_mbit must be positive")
        self.classes = tuple(self.classes)


class HttpApi:
    """Minimal bearer-token client for the intent API (standard library only)."""

    def __init__(self, base, token, timeout=5.0):
        self.base, self.token, self.timeout = base.rstrip("/"), token, timeout

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}


def _addr(ip):
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


class AutoIntent:
    """One tick per second. No I/O except through `api` and `log`; the clock is injectable."""

    def __init__(self, cfg=None, api=None, log=None, clock=time.time):
        self.cfg = cfg or AutoConfig()
        self.api, self.log, self.clock = api, log or (lambda *a, **k: None), clock
        self.dev = {}
        self.faulted = None
        self.requests = 0

    # ------------------------------------------------------------------ detection
    def qualifying(self, flows, devmap):
        """{device_key: {"ip", "p"}} for devices with a flow that may earn an auto boost; reports why others do not."""
        found, skipped = {}, {}
        for f in flows or ():
            key = f.get("key")
            if not (isinstance(key, list) and len(key) == 5) or f.get("cls") not in self.cfg.classes:
                continue
            ip = _addr(key[1])
            if ip is None or f.get("abstain") or f.get("override"):
                continue
            p = f.get("p")
            if not isinstance(p, (int, float)) or p < self.cfg.min_conf:
                continue
            dev = devmap.get(ip, (None, None))[0] or ip
            rate = f.get("rate_dn")
            if isinstance(rate, (int, float)) and rate > self.cfg.max_rate_mbit:
                skipped[dev] = ("rate_above_threshold(%.1f>%.1f Mbit/s)" % (rate, self.cfg.max_rate_mbit), ip, f["cls"])
                continue
            best = found.get(dev)
            if best is None or p > best["p"]:
                found[dev] = {"ip": ip, "p": float(p), "cls": f["cls"]}
        return found, {d: v for d, v in skipped.items() if d not in found}

    # ------------------------------------------------------------------ one pass
    def tick(self, flows, devmap=None, hints=(), now=None):
        """Advance every device state machine. Returns the list of (action, device_key) taken this tick."""
        if self.faulted:
            return []
        now = self.clock() if now is None else now
        try:
            return self._tick(flows, devmap or {}, set(hints), now)
        except Exception as error:                 # detector fault: stop requesting; leases already granted expire in the kernel
            self.faulted = repr(error)[:200]
            self.log("auto_fault", source="auto", reason="detector stopped: %s" % self.faulted)
            return [("fault", None)]

    def _name(self, key, ip, devmap):
        label = devmap.get(ip, (None, None))[1]
        return label or ip or key

    def _tick(self, flows, devmap, hints, now):
        cfg, actions = self.cfg, []
        found, skipped = self.qualifying(flows, devmap)
        for key, (why, ip, cls) in skipped.items():
            st = self.dev.setdefault(key, {"state": "IDLE"})
            if st.get("skip") != why.split("(")[0] and st["state"] == "IDLE":
                st["skip"] = why.split("(")[0]
                self.log("auto_skip", source="auto", device=ip, mac=key if ":" in key and len(key) == 17 else None,
                         label=devmap.get(ip, (None, None))[1], cls=cls,
                         reason="not boosting: %s (the controller demotes flows above this rate)" % why)
        for key, q in found.items():
            st = self.dev.setdefault(key, {"state": "IDLE"})
            st.pop("skip", None)
            st["last_q"], st["ip"], st["cls"] = now, q["ip"], q["cls"]
            if st["state"] == "IDLE":
                st.update(state="CANDIDATE", since=now, p_min=q["p"])
            elif st["state"] in ("CANDIDATE", "ACTIVE", "ENDED"):
                st["p_min"] = min(st.get("p_min", q["p"]), q["p"])
                if st["state"] == "ENDED":
                    st["state"] = "ACTIVE"          # the call resumed while its lease is still in the kernel
        for key, st in list(self.dev.items()):
            state = st["state"]
            if state == "CANDIDATE":
                if key not in found and now - st["last_q"] > cfg.gap_s:
                    st["state"] = "IDLE"
                elif now - st["since"] >= cfg.min_s and key in found:
                    actions.append(self._request(key, st, now, devmap, hints))
            elif state in ("ACTIVE", "ENDED"):
                if now >= st["expires_at"]:
                    st.update(state="IDLE")
                elif state == "ACTIVE" and now - st["last_q"] > cfg.persist_grace_s:
                    st["state"] = "ENDED"
                    self.log("auto_ended", source="auto", device=st["ip"], mac=st.get("lease_id"),
                             label=devmap.get(st["ip"], (None, None))[1], cls=st["cls"], expires_at=st["expires_at"],
                             reason="call ended, not renewing; the kernel ends the priority at its deadline")
                    actions.append(("ended", key))
                elif state == "ACTIVE" and st["expires_at"] - now <= cfg.ttl_s * cfg.renew_frac:
                    actions.append(self._renew(key, st, now, devmap))
            elif state == "BACKOFF" and now >= st["until"]:
                st["state"] = "IDLE"
        return [a for a in actions if a]

    # ------------------------------------------------------------------ API calls
    def _call(self, method, path, body):
        self.requests += 1
        try:
            return self.api.request(method, path, body)
        except Exception as error:
            return 599, {"reasons": ["api_unreachable: %s" % str(error)[:80]]}

    def _refuse(self, key, st, now, status, body, what):
        reasons = body.get("reasons") or ["http_%s" % status]
        long = any(str(r).startswith(LONG_BACKOFF) for r in reasons)
        st.update(state="BACKOFF", until=now + (self.cfg.long_backoff_s if long else self.cfg.backoff_s), reasons=reasons)
        self.log("auto_backoff", source="auto", device=st.get("ip"), mac=key if len(key) == 17 else None, cls=st.get("cls"),
                 reasons=reasons, reason="%s refused (%s); doing nothing else" % (what, "; ".join(map(str, reasons))))
        return ("refused", key)

    def _request(self, key, st, now, devmap, hints):
        cfg = self.cfg
        name = self._name(key, st["ip"], devmap)
        hint = " (client hint present)" if (st["ip"] in hints or key in hints) else ""
        reason = ("%s detected on %s (p=%.2f for %d s; rule: p>=%.2f for >=%g s)%s -> %s priority" % (
            st["cls"], name, st["p_min"], round(now - st["since"]), cfg.min_conf, cfg.min_s, hint,
            intent_log.fmt_duration(cfg.ttl_s)))
        status, body = self._call("POST", "/v1/intents", {"device": st["ip"], "cls": st["cls"], "ttl": int(cfg.ttl_s),
                                                           "owner": cfg.owner, "source": "auto", "reason": reason})
        if status == 201 and body.get("admitted"):
            st.update(state="ACTIVE", lease_id=body.get("lease_id", key),
                      expires_at=float(body.get("expires_at", now + cfg.ttl_s)))
            return ("requested", key)
        return self._refuse(key, st, now, status, body, "request")

    def _renew(self, key, st, now, devmap):
        cfg = self.cfg
        status, body = self._call("PUT", "/v1/intents/%s" % st["lease_id"], {
            "owner": cfg.owner, "ttl": int(cfg.ttl_s), "source": "auto",
            "reason": "call continues on %s -> renewed for %s" % (self._name(key, st["ip"], devmap),
                                                                  intent_log.fmt_duration(cfg.ttl_s))})
        if status == 200 and body.get("admitted"):
            st["expires_at"] = float(body.get("expires_at", now + cfg.ttl_s))
            return ("renewed", key)
        result = self._refuse(key, st, now, status, body, "renewal")
        st["expires_at"] = st.get("expires_at", now)                      # the existing lease still runs out in the kernel
        return result


# ---------------------------------------------------------------------- service
def read_flows(state_dir, now):
    try:
        with open(os.path.join(state_dir, "flows.json")) as f:
            snapshot = json.load(f)
        if 0 <= now - float(snapshot["t"]) <= FLOWS_MAX_AGE_S and isinstance(snapshot["flows"], list):
            return snapshot["flows"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return []


def read_hints(state_dir, now):
    """Optional client 'call active' hint: {"t": ..., "devices": [ip or mac, ...]}. A signal only, it never grants anything."""
    try:
        with open(os.path.join(state_dir, "call_hints.json")) as f:
            hints = json.load(f)
        if 0 <= now - float(hints["t"]) <= FLOWS_MAX_AGE_S:
            return {str(d) for d in hints["devices"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return set()


def device_map(api):
    try:
        status, body = api.request("GET", "/v1/devices")
        if status != 200:
            return {}
        out = {}
        for d in body.get("devices", []):
            for ip in d.get("ipv4", []) + d.get("ipv6", []):
                out[_addr(ip) or ip] = (d["mac"], d.get("label"))
        return out
    except Exception:
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default=os.environ.get("HALO_AUTO_API", "http://10.0.0.1:8080"))
    ap.add_argument("--state", default=os.environ.get("HALO_STATE", "/run/halo"))
    ap.add_argument("--out", default=os.environ.get("HALO_CTL_OUT", "/tmp/halo_ctl"))
    ap.add_argument("--classes", default="call", help="comma list: call, gaming")
    ap.add_argument("--min-conf", type=float, default=0.9)
    ap.add_argument("--min-s", type=float, default=3.0)
    ap.add_argument("--ttl", type=int, default=600)
    ap.add_argument("--max-rate", type=float, default=6.0, help="Mbit/s; flows above it are never auto-boosted")
    a = ap.parse_args(argv)
    token = os.environ.get("HALO_API_TOKEN", "")
    if not token:
        sys.exit("HALO_API_TOKEN is not set")
    cfg = AutoConfig(min_conf=a.min_conf, min_s=a.min_s, classes=tuple(a.classes.split(",")), ttl_s=a.ttl,
                     max_rate_mbit=a.max_rate)
    api = HttpApi(a.api, token)
    auto = AutoIntent(cfg, api, log=lambda event, **kw: intent_log.log_event(a.out, event, **kw))
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    devmap, devices_at = {}, 0.0
    while not stop and not auto.faulted:
        now = time.time()
        if now - devices_at >= DEVICES_REFRESH_S:
            devmap, devices_at = device_map(api), now
        auto.tick(read_flows(a.state, now), devmap, read_hints(a.state, now), now)
        time.sleep(max(0.05, 1.0 - (time.time() - now)))
    return 1 if auto.faulted else 0


if __name__ == "__main__":
    sys.exit(main())
