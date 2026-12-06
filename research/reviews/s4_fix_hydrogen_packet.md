You implement a precisely specified change in a Python 3.12 router QoS engine. You cannot run commands.
Reply with ONE JSON object only (no prose, no code fence):
{"edits":[{"path":"halo/x.py","old":"<exact existing text, unique in the file>","new":"<replacement>"}],
 "new_files":[{"path":"tests_halo/test_realtime_flow.py","content":"..."}], "notes":"short"}
Rules: "old" must be copied EXACTLY (whitespace included) from the excerpts below. Allowed edit paths:
halo/classifier.py, halo/controller.py, halo/enforcer.py, halo/api.py. Only new file allowed:
tests_halo/test_realtime_flow.py. Do not edit existing tests. No new dependencies. Match the code style
(compact, comments only for non-obvious reasons). No scenario names or harness flags. Headers/counters only.

## Required changes

1. classifier.py: a pure, deterministic function `realtime_step(st: dict, win: tuple, now: float) -> bool`
   (st is mutable per-flow state, initially {}; win = (dt_s, up_bytes, down_bytes, up_pkts, down_pkts), one
   conntrack delta; returns whether the flow is currently promoted) plus named module constants. Behaviour:
   - windows with dt < 0.5 s are ignored (state unchanged).
   - a window "qualifies" if: pps >= 20 in EACH direction, bitrate 20 kbit/s .. 4 Mbit/s inclusive in EACH
     direction, and min(up_bytes,down_bytes)/max(up_bytes,down_bytes) >= 0.15.
   - promote after 2 CONSECUTIVE qualifying windows (a non-qualifying one resets the count).
   - while promoted: demote after 2 consecutive windows with either direction > 4 Mbit/s; or after 4
     consecutive windows in which a direction is < 8 pps or the byte ratio < 0.05 (a healthy window resets both).
   - after demotion: 3 s cooldown from `now` during which windows are ignored, then fresh entry evidence needed.
   - st["reason"] holds a short human-readable evidence string for the last decision.

2. controller.py:
   a. poll_conntrack: on every delta also store f["win"] = d (the 5-tuple already built) and increment
      f["win_n"], so that consumers can process each window exactly once. (f["win_n"] starts absent = 0.)
   b. classify, heuristic path: when the port rules abstain for a UDP flow (and no active override), feed each
      NEW window (win_n changed) to realtime_step. While promoted: cls="call", p=1.0, abstain=False, and the
      flow's /v1/flows entry gets "reason" (the evidence string); this reaches Voice through the existing
      policy.tin_for, voice cap and mark-writing code. When not promoted the flow stays "other"/abstain as now,
      and the existing code clears its mark. TCP flows are unchanged.
   c. polling: in heuristic mode conntrack is normally polled only every GUARD_POLL_S. poll_due and slow_period
      must also use the 1 s cadence while there is a UDP candidate: port-abstained UDP flow, not yet promoted,
      seen within 5 s, and (younger than 12 s OR its last window had >= 20 pps in some direction). Promoted
      flows and settled flows must NOT force 1 Hz polling (CPU budget). The port test must be cheap.
   d. new classifier mode "hybrid" (argparse choices, model loading, polling like "ml"): port rules first
      (the same heuristic handling as "heur", but WITHOUT the behavioural rule); only UDP flows for which the
      port rules abstain go through the existing ML staging code. Do not duplicate the ML block: factor it.
   e. defect: when an override has expired, f["ovr"] is never cleared in heur/ml paths. Clear it, and in
      ml/hybrid reset stage=0, done_h=0, cls="other", p=0.0, abstain=True so the model decides again.
   f. defect: the demote-on-behaviour guard counts the same rate sample on every classify call and never
      un-demotes. Count only fresh windows (win_n changed; if a flow has no win_n, keep today's per-call
      counting so existing behaviour/tests hold), and un-demote after 3 s once 2 fresh windows are back under
      a.voice_envelope.
3. enforcer.py: remove the three non-UDP lease rules (`meta l4proto != udp meter lease_*_o`) and the
   LEASE_OTHER_* constants (fix the nft_table() substitution and the comment). Add to each of the three
   remaining UDP lease rules the gate `ct original avgpkt >= %(avg)d ct reply avgpkt >= %(avg)d` (place it
   after `meta l4proto udp`, before `meter`), with module constant LEASE_MIN_AVGPKT = 100. Reason: an
   ACK-only direction (bulk QUIC) must not enter Voice. Add method renew_lease(mac, ips, ttl): ONE nft_batch
   that does `destroy element` then `add element` for intent_mac and each ip set (same line formats as
   add_lease, same lease_timeout()).
4. api.py:
   - POST /v1/intents: after device_addrs, if an active lease with lease_id == mac has a DIFFERENT owner,
     return 409 {"admitted": False, "reasons": ["device_already_leased"]}. Everything else unchanged.
   - new `PUT /v1/intents/{lease_id}` (same auth) with body {"owner": str, "ttl": int}: 404 if no active lease
     with that id; 409 reasons ["not_lease_owner"] if owner differs; validate ttl with policy.shield_lease
     against the OTHER active leases (reuse the stored device and cls); call enf.renew_lease; persist the new
     granted_at/expires_at only after it succeeds; return 200 {"admitted": True, ...lease}.
5. tests_halo/test_realtime_flow.py: pytest unit tests of realtime_step (promotion, ACK-only download never
   promotes, upload-only never promotes, demotion on high rate, cooldown, short windows ignored) and of the
   enforcer nft_table() text (no non-udp rule; gate present on the udp rules). Import as
   `from halo import classifier, enforcer`.

## Existing code (halo/)

### classifier.py : constants+heuristic
```python

# ----------------------------------------------------------------------------- deterministic baseline
CALL_PORTS = set(range(3478, 3482)) | set(range(16384, 16501)) | set(range(19302, 19310))
GAME_PORTS = {3074} | set(range(27000, 27101)) | set(range(30000, 30101))
BULK_PORTS = set(range(6881, 6890))


ELEPHANT_BYTES = 8_000_000


def heuristic(flow, h=0):
    """port / protocol / flow-size rules (the deterministic baseline B-CLS).
    Returns (class, confidence, abstain): 1.0 for a rule hit, otherwise abstain -> Best Effort."""
    port, proto = flow["key"][4], flow["proto"]
    if proto == "udp":
        if port in CALL_PORTS:
            return "call", 1.0, False
        if port in GAME_PORTS:
            return "gaming", 1.0, False
        return "other", 0.5, True
    if port in BULK_PORTS:
        return "bulk", 1.0, False
    tot = flow.get("tot", (0, 0))
    if max(tot) > ELEPHANT_BYTES:           # elephant-flow rule (cumulative bytes, either direction)
        return "bulk", 1.0, False
    return "other", 0.5, True


# ----------------------------------------------------------------------------- ML model
class Model:
    """two calibrated XGBoost models (stage 1 / stage 2). Calibration = temperature or isotonic,
    whichever gave the lower ECE on the held-out calibration fold (stored in the bundle)."""

    def __init__(self, path):
```

### classifier.py : import
```python
import argparse, itertools, json, os, re, select, signal, socket, struct, subprocess, sys, threading, time
from halo import policy, verifier
from halo.classifier import BULK_PORTS, HORIZONS, N1, Model, heuristic
from halo import enforcer as _enf_mod
from halo.enforcer import LAN, MON, STATE_DIR, WAN, Enforcer, safe_state, sh
from halo.estimator import DirEstimator, EstParams
from halo import sentinel as _sentinel
from halo.probe_gov import CONFIRM_N, CONFIRM_WIN, ProbeGovernor, collapsed, decay_peak, ewma_alpha
```

### controller.py : constants
```python
NEED_BINS = max(HORIZONS) + 1      # baseline poll + bins for the largest classification horizon
SAT_FRAC = float(os.environ.get("HALO_SAT_FRAC", "0.9"))
GUARD_POLL_S = 5.0                 # otherwise dump only for the demote-on-behaviour / per-host rate guard
```

### controller.py : model-load
```python
        self.pending = {}
        self.flows, self.flock = {}, threading.Lock()
        self.model = Model(a.model) if a.classifier == "ml" else None
        self.raw = open(os.path.join(a.out, "raw_flows.jsonl"), "a", buffering=1) if a.collect else None
        self.last_action = {"dl": 0.0, "ul": 0.0}
        self.rollbacks = deque(maxlen=16)
```

### controller.py : flow-init-in-sniffer
```python
                f = self.flows.get(key)
                if f is None:
                    self.wake.set()                           # classify the new flow at once (the slow loop may be idling)
                    f = self.flows[key] = {"key": key, "proto": pn, "pkts": [], "t0": t, "bins": [], "ct": None,
                                           "tot": (0, 0), "cls": "other", "p": 0.0, "abstain": True, "stage": 0,
                                           "tin": 2, "done_h": 0, "seen": t, "ovr": None, "t_tin": t}
                if len(f["pkts"]) < 2 * N1:
                    f["pkts"].append((t, size if up else -size, ttl))

```

### controller.py : poll_conntrack-and-classify
```python
    def poll_conntrack(self, now):
        # direct exec (no shell): one process per dump. A dump walks the whole conntrack table under the kernel's
        # bucket locks, which competes with packet forwarding (A/B in S3: game p99 22-38 ms with 1 s dumps vs 9-12 ms
        # without), so the slow loop only dumps every second while some flow still needs classification bins.
        seen = None
        sent = getattr(self, "sent", None)
        if sent is not None and subprocess is _REAL_SUBPROCESS and _enf_mod._fast_ok() and not getattr(self, "_ct_c_broken", False):
            try:                                             # dump + parse + match in C (the Python parser walks every entry)
                with self.flock:
                    keys = list(self.flows)
                seen = sent.ct_dump(keys)
            except OSError as e:
                self._ct_c_broken = True
                self.event("sentinel", msg="C conntrack dump unavailable (%s): Python parser" % e)
        if seen is None and subprocess is _REAL_SUBPROCESS and _enf_mod._fast_ok() and not getattr(self, "_ct_nl_broken", False):
            try:
                seen = ct_dump_netlink()
            except (OSError, struct.error):
                self._ct_nl_broken = True                    # no ctnetlink here: use the exec path from now on
        if seen is None:
            out = subprocess.run(["conntrack", "-L", "-o", "extended"], capture_output=True, text=True).stdout
            seen = {}
            for line in out.splitlines():
                m = CT_RE.match(line)
                if m:
                    k, c = ct_entry(m)
                    seen[k] = c
        now = time.time()
        host = {}
        with self.flock:
            for key, f in self.flows.items():
                c = seen.get(key)
                if c is None:
                    continue
                if f["ct"] is not None:
                    pt, pc = f["ct"]
                    d = (now - pt, c[0] - pc[0], c[1] - pc[1], c[2] - pc[2], c[3] - pc[3])
                    if len(f["bins"]) < 8:
                        f["bins"].append(d)
                    f["rate"] = (d[1] * 8 / d[0] / 1e6, d[2] * 8 / d[0] / 1e6)
                    if d[1] or d[2]:
                        f["seen"] = now
                    host[key[1]] = host.get(key[1], 0.0) + f["rate"][1]
                f["ct"], f["tot"] = (now, c), (c[0], c[1])
        self.host_rate = host

    # ---------------------------------------------------------------- classification + marks (M2 -> M5 -> M6)
    def classify(self, now):
        a, lines, dump = self.a, [], []
        ovr = {}
        try:
            fn = os.path.join(STATE_DIR, "overrides.json")
            st = os.stat(fn)
            sig = (st.st_mtime_ns, st.st_size)
            if self._ovr_cache[0] != sig:                    # re-parse only when the API rewrote it
                self._ovr_cache = (sig, json.load(open(fn)))
            ovr = self._ovr_cache[1]
        except Exception:
            self._ovr_cache = (None, {})
        with self.flock:
            items = list(self.flows.items())
        voice = []
        for key, f in items:
            age = now - f["t0"]
            if now - f["seen"] > 30:
                with self.flock:
                    self.flows.pop(key, None)
                continue
            old = (f["cls"], f["tin"])
            o = ovr.get("|".join(map(str, key))) or ovr.get(key[1])
            if o and o["until"] > now:
                f.update(cls=o["cls"], p=1.0, abstain=False, stage=9, ovr=o["cls"])
            elif a.classifier == "heur":
                c, p, ab = heuristic(f)
                if c == "bulk" and f["key"][4] not in BULK_PORTS and not HEUR_SIZE_ACTS:
                    # a cumulative-size verdict alone is advisory: paced streaming (DASH/TV) crosses any byte threshold
                    # and, demoted into CAKE's Bulk tin (rate/16 -> multi-10 ms standing queue), it raised the
                    # co-located game flow's p99 by ~20 ms (S3 C3 4/4 reps; r41 without the demotion: 17.7 ms).
                    # The size verdict is ignored here; HALO_HEUR_SIZE_ACTS=1 restores the old act. (Merged scheme: the
                    # Bulk tin is entered only by an explicit operator override - policy.tin_for AUTO_BULK_TIN=False -
                    # so even a port-rule bulk verdict is reported but stays in Best Effort.)
                    c, p, ab = "other", 0.5, True
                f.update(cls=c, p=p, abstain=ab, stage=1)
            elif a.classifier == "ml":
                try:
                    if f["stage"] == 0 and (len(f["pkts"]) >= N1 or age > 1.0) and len(f["pkts"]) >= 2:
                        c, p, _ = self.model.predict1(f)
                        f.update(cls=c, p=p, abstain=p < self.promote_p, stage=1)
                    for h in HORIZONS:
                        if f["done_h"] < h and len(f["bins"]) >= h:
                            c, p, _ = self.model.predict2(f, h)
                            if p >= self.promote_p or h == HORIZONS[-1]:
                                f.update(cls=c, p=p, abstain=p < self.promote_p, stage=2)
                            f["done_h"] = h
                except Exception as e:                       # model failure -> stay Best Effort
                    self.event("classifier_error", err=str(e))
            if self.raw is not None and f.get("dumped") is None and (
                    len(f["bins"]) >= HORIZONS[-1] or (len(f["bins"]) >= 2 and now - f["seen"] > 3)):
                f["dumped"] = 1
                self.raw.write(json.dumps({"key": key, "proto": f["proto"], "t0": f["t0"], "pkts": f["pkts"], "bins": f["bins"]}) + "\n")
            tin = policy.tin_for(f["cls"], f["p"], f["abstain"], self.promote_p, explicit=f["ovr"] is not None)
            # demote-on-behaviour guard: an "interactive" flow that behaves like bulk loses its promotion
            if tin == 4 and f["ovr"] is None:
                f["viol"] = f.get("viol", 0) + 1 if f.get("rate", (0, 0))[1] > a.voice_envelope else 0
                if f["viol"] >= 2 and not f.get("demoted"):
                    f["demoted"] = True
                    self.event("demote_on_behaviour", key=key, rate=f["rate"][1])
            if f.get("demoted") and tin == 4:
                tin = 2
            if tin == 4:
                f.setdefault("t_voice", now)
                voice.append((key, f.get("rate", (0, 0))[1], f["t_voice"]))
                if f.get("capdem"):                          # shield voice-cap demotion in force (see below)
                    tin = 2
                elif f.get("vid"):                           # drain in progress: promoted flows ride in Video (voice_to_video)
                    tin = 3
            if tin != f["tin"]:
                f["t_tin"] = now
            f["tin"] = tin
            if a.classifier != "none" and (old != (f["cls"], tin) or now - f.get("t_mark", 0) > 10):
                if tin != 2 or f.get("t_mark"):
                    if f.get("t_mark") and now - f["t_mark"] < 25:
                        lines.append(Enforcer.flow_delete(key))        # map elements are replaced, not updated
                    lines.append(Enforcer.flow_element(key, tin))
                    f["t_mark"] = now
                if old != (f["cls"], tin):
                    self.event("classify", key=key, cls=f["cls"], p=round(f["p"], 3), abstain=f["abstain"], tin=tin,
                               stage=f["stage"], age=round(age, 2))
            dump.append({"key": key, "cls": f["cls"], "p": round(f["p"], 3), "abstain": f["abstain"], "tin": policy.TIN_NAME[tin],
                         "stage": f["stage"], "override": f["ovr"], "rate_dn": round(f.get("rate", (0, 0))[1], 3),
                         "model": getattr(self.model, "version", a.classifier)})
        # shield invariant: promoted (Voice-tin) load <= 25 % of the shaped rate
        # The cap is judged against the shaped rate, which a congestion episode cuts to ~30 % of capacity for about a second
        # (S2: 3.1 Mbit -> cap 0.78 Mbit < a 1.5 Mbit call). A permanent demotion on that transient put the call into Best
        # Effort with the bulk flows (call p95 +470 ms, T_adapt 2.4 s). So: demote only after the budget has been exceeded for
        # VOICE_CAP_GRACE_S continuously, and re-promote as soon as it is met again (hysteresis, not a one-way latch).
        # active TCP flows: seen within one conntrack poll period (GUARD_POLL_S + 1.5 s); a flow older than that must also
```

### controller.py : poll_due-slow_period-slow_loop
```python
    def poll_due(self, t0, last_poll):
        """conntrack accounting cadence: 1 s while a flow still collects the bins its classifier/collector needs
        (ML / --collect); otherwise only every GUARD_POLL_S (cumulative byte counts for the elephant rule, per-host rate
        guard). The heuristic classifier never reads bins, so it no longer forces a 1 Hz dump."""
        if t0 - last_poll >= GUARD_POLL_S:
            return True
        if self.a.classifier == "ml" or self.raw is not None:
            with self.flock:
                return any(len(f["bins"]) < NEED_BINS and t0 - f.get("seen", f["t0"]) < 5.0 for f in self.flows.values())
        return False

    def slow_period(self, t0, last_poll, woken):
        """seconds until the slow loop must run again by itself. 1 s while anything can still change a verdict (a poll just
        landed, a flow is new, a wake-up, ML bins, collection). A settled flow table is event-driven: the only timers left
        are the guard poll (cumulative byte counts for the elephant rule, per-host rate guard: GUARD_POLL_S) and the
        10 s mark refresh; new flows (sniffer) and overrides (SIGUSR1) wake the loop at once."""
        if woken or self.raw is not None:
            return 1.0
        with self.flock:
            if any(t0 - f["t0"] < 3.0 for f in self.flows.values()):
                return 1.0
            if self.a.classifier == "ml" and any(len(f["bins"]) < NEED_BINS and t0 - f.get("seen", f["t0"]) < 5.0
                                                 for f in self.flows.values()):
                return 1.0                                   # bins are 1 s conntrack deltas: a timer by nature
        until = [o.get("until", 0.0) - t0 for o in tuple(self._ovr_cache[1].values()) if isinstance(o, dict)]
        until = [u for u in until if u > 0]                  # an override that is about to expire reverts at once
        return min([GUARD_POLL_S] + [u + 0.05 for u in until])

    def slow_loop(self):
        """observe + classify + mark, off the fast control loop. Runs when a flow is new / an override arrives (wake), every
        second while ML flows still collect bins, otherwise only at the guard poll: a settled table costs no per-second pass"""
        background_thread()
        name_thread("halo-slow")
        no_poll = os.environ.get("HALO_DEBUG_NO_CTPOLL") == "1"     # diagnostics only (A/B of the poll's cost)
        last_poll = 0.0
        while not self.stop:
            t0, c0 = time.time(), time.thread_time()
            woken = self.wake.is_set()
            self.wake.clear()
            try:
                if not no_poll and self.poll_due(t0, last_poll) and not (woken and t0 - last_poll < 0.5):
                    self.poll_conntrack(t0)
                    last_poll = t0
                    self.n_slow_poll += 1
                    self.cpu_poll += time.thread_time() - c0
                self.classify(time.time())
                self.n_slow += 1
            except Exception as e:
                self.event("slow_loop_error", err=repr(e)[:200])
            self.cpu_slow += time.thread_time() - c0
            self.wake.wait(max(0.05, self.slow_period(t0, last_poll, woken) - (time.time() - t0)))

    # ---------------------------------------------------------------- main loop
    def govern(self, now, ach, peak, dt):
```

### controller.py : other-classifier-uses
```python
        name_thread("halo-main")
        a = self.a
        if a.classifier != "none" or a.collect:
            threading.Thread(target=self.sniffer, daemon=True).start()
            threading.Thread(target=self.slow_loop, daemon=True).start()
    p.add_argument("--classifier", choices=["none", "heur", "ml"], default="none")
```

### enforcer.py : constants
```python
STATE_DIR = os.environ.get("HALO_STATE", "/run/halo")
SAMPLE_PKTS = 16                    # headers of the first N packets of each flow go to the observer
# lease boost budget per leased device, kbytes/s: udp (a call needs ~190 kB/s down / 125 up) and everything else
LEASE_UDP_DL, LEASE_UDP_UL, LEASE_OTHER_DL, LEASE_OTHER_UL, LEASE_BURST_KB = 500, 250, 125, 60, 25
# the kernel timeout is set this much UNDER the granted TTL: a lease may end early but never outlive its TTL
# (nft timeouts are whole seconds from the instant the element is added, which is after the API accepted it)
LEASE_TTL_MARGIN_S = 1

```

### enforcer.py : table
```python
NFT_TABLE = """
table inet halo {
  map flow4 { type inet_proto . ipv4_addr . inet_service . ipv4_addr . inet_service : mark; flags timeout; size 65535; }
  map flow6 { type inet_proto . ipv6_addr . inet_service . ipv6_addr . inet_service : mark; flags timeout; size 65535; }
  map dev4  { type ipv4_addr : mark; flags timeout; size 1024; }
  map dev6  { type ipv6_addr : mark; flags timeout; size 1024; }
  set intent_mac { type ether_addr; flags timeout; size 64; }
  set intent_v4  { type ipv4_addr;  flags timeout; size 256; }
  set intent_v6  { type ipv6_addr;  flags timeout; size 256; }
  chain halo_forward {
    type filter hook forward priority mangle; policy accept;
    meta mark set 0x2
    iifname "%(lan)s" meta mark set meta l4proto . ip  saddr . th sport . ip  daddr . th dport map @flow4
    iifname "%(lan)s" meta mark set meta l4proto . ip6 saddr . th sport . ip6 daddr . th dport map @flow6
    oifname "%(lan)s" meta mark set meta l4proto . ip  daddr . th dport . ip  saddr . th sport map @flow4
    oifname "%(lan)s" meta mark set meta l4proto . ip6 daddr . th dport . ip6 saddr . th sport map @flow6
    iifname "%(lan)s" meta mark set ip  saddr map @dev4
    iifname "%(lan)s" meta mark set ip6 saddr map @dev6
    oifname "%(lan)s" meta mark set ip  daddr map @dev4
    oifname "%(lan)s" meta mark set ip6 daddr map @dev6
    # intent lease = a priority BUDGET, not a blank cheque: per leased device, real-time (udp) traffic is boosted to
    # Voice up to LEASE_UDP_*, anything else (tcp, ...) only up to LEASE_OTHER_*. Packets over budget keep the mark
    # of their flow, so a boosted device cannot starve the other tins by opening bulk flows.
    iifname "%(lan)s" ether saddr @intent_mac meta l4proto udp meter lease_ul_u { ether saddr timeout 120s limit rate %(u_ul)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    iifname "%(lan)s" ether saddr @intent_mac meta l4proto != udp meter lease_ul_o { ether saddr timeout 120s limit rate %(o_ul)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    oifname "%(lan)s" ip  daddr @intent_v4 meta l4proto udp meter lease_dl4_u { ip daddr timeout 120s limit rate %(u_dl)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    oifname "%(lan)s" ip  daddr @intent_v4 meta l4proto != udp meter lease_dl4_o { ip daddr timeout 120s limit rate %(o_dl)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    oifname "%(lan)s" ip6 daddr @intent_v6 meta l4proto udp meter lease_dl6_u { ip6 daddr timeout 120s limit rate %(u_dl)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    oifname "%(lan)s" ip6 daddr @intent_v6 meta l4proto != udp meter lease_dl6_o { ip6 daddr timeout 120s limit rate %(o_dl)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    ct mark set meta mark
    ct packets < %(n)d meta mark set meta mark or 0x100
  }
}
"""


def nft_table():
    """the ruleset text with the interface name, sampling threshold and lease budgets substituted"""
    return NFT_TABLE % {"lan": LAN, "n": SAMPLE_PKTS + 1, "u_dl": LEASE_UDP_DL, "u_ul": LEASE_UDP_UL,
                        "o_dl": LEASE_OTHER_DL, "o_ul": LEASE_OTHER_UL, "burst": LEASE_BURST_KB}


def lease_timeout(ttl):
def lease_timeout(ttl):
    """kernel element timeout (whole seconds) for a lease of `ttl` s: strictly under the TTL, at least 1 s"""
    return max(1, int(ttl) - LEASE_TTL_MARGIN_S)


```

### enforcer.py : leases
```python
    def add_lease(self, mac, ips, ttl):
        ttl = lease_timeout(ttl)
        lines = ["add element inet halo intent_mac { %s timeout %ds }" % (mac, ttl)]
        for ip in ips:
            lines.append("add element inet halo %s { %s timeout %ds }" % ("intent_v6" if ":" in ip else "intent_v4", ip, ttl))
        self.nft_batch(lines)

    def del_lease(self, mac, ips):
        lines = ["delete element inet halo intent_mac { %s }" % mac]
        for ip in ips:
            lines.append("delete element inet halo %s { %s }" % ("intent_v6" if ":" in ip else "intent_v4", ip))
        for l in lines:
            sh("nft " + l, check=False)

    def leases(self):
```

### api.py : models
```python
class Intent(BaseModel):
    device: str = Field(..., description="LAN IPv4/IPv6 address of the device to protect")
    cls: str = "call"
    ttl: int = Field(3600, description="seconds; the kernel expires the lease")
    owner: str = "user"
    reason: str = ""


class Override(BaseModel):
    device: str | None = None
    flow: list | None = Field(None, description="[proto, lan_ip, lan_port, wan_ip, wan_port]")
    cls: str
    ttl: int = 600


class Policy(BaseModel):
    rate_dl: float | None = None
    rate_ul: float | None = None
    autorate: int | None = None
    promote_p: float | None = None
    tin_mode: str | None = None
    note: str | None = None


@app.get("/v1/health")
def health():
```

### api.py : intents
```python
@app.post("/v1/intents", status_code=201, dependencies=[Depends(auth)])
def add_intent(i: Intent):
    now = time.time()
    active = [l for l in load(LEASES, []) if l["expires_at"] > now]
    v = policy.shield_lease(i.model_dump(), active, lim)
    if not v.ok:
        return JSONResponse({"admitted": False, "reasons": v.reasons}, status_code=409)
    mac, ips = device_addrs(i.device)
    if not mac:
        return JSONResponse({"admitted": False, "reasons": ["device_not_found_on_lan"]}, status_code=404)
    enf.add_lease(mac, ips, i.ttl)
    lease = {"lease_id": mac, "device": i.device, "ips": ips, "cls": i.cls, "owner": i.owner, "reason": i.reason,
             "granted_at": now, "expires_at": now + i.ttl}
    save(LEASES, active + [lease])
    return {"admitted": True, **lease}


@app.get("/v1/intents", dependencies=[Depends(auth)])
def list_intents():
    return {"kernel": enf.leases(), "registry": [l for l in load(LEASES, []) if l["expires_at"] > time.time()]}


@app.delete("/v1/intents/{lease_id}", dependencies=[Depends(auth)])
def del_intent(lease_id: str):
    ls = load(LEASES, [])
    for l in ls:
        if l["lease_id"] == lease_id:
            enf.del_lease(l["lease_id"], l["ips"])
    save(LEASES, [l for l in ls if l["lease_id"] != lease_id])
    return {"revoked": lease_id}


def poke_controller():
    """SIGUSR1 -> the controller's slow loop classifies now (it picks up overrides.json) instead of at its next 1 s tick.
    Only a live process whose cmdline is the controller is signalled (a stale pid file must never hit another process)."""
    try:
        pid = int(open(os.path.join(STATE_DIR, "ctl.pid")).read())
        if b"halo.controller" in open("/proc/%d/cmdline" % pid, "rb").read():
            os.kill(pid, signal.SIGUSR1)
    except (OSError, ValueError):
        pass


def write_label(o):
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "override_labels.jsonl"), "a") as f:
        f.write(json.dumps({"t": time.time(), **o.model_dump()}) + "\n")


@app.post("/v1/overrides", dependencies=[Depends(auth)])
```
