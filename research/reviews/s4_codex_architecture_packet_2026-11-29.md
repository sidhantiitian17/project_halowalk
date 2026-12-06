# Task: architecture review (reasoning only; do not run commands, do not write files)
You are the consulted algorithms reviewer for an adaptive home-router QoS engine (Linux CAKE diffserv4 on
lan0 egress "dual-dsthost ingress fwmark 0x0f", nftables marking, Python controller, kernel 6.8).
Constraints: no payload decryption (headers, sizes, timing, tc/conntrack counters only); IPv4+IPv6; bounded,
reversible, observable automation; starvation prevention; classifiers expose confidence and allow correction;
temporary user intent (e.g. "prioritise my work call") while retaining fairness; controller CPU target <= 2 %
(currently failing at ~9 %, so extra CPU matters); adaptation <= 2 s; do not overfit one scenario; where AI is
used it must beat a deterministic baseline on a measurable outcome.

## Verified experimental findings (emulation in KVM netns, N=6 per configuration, pre-registered)
Scenario: 20/4 Mbit link; laptop gets a device lease (cls=call, ttl 16 s); 20 s bidirectional UDP call to port 443
(1.5 Mbit down 170 pps x 1100 B, 1.0 Mbit up 120 pps x 1040 B); the SAME laptop starts 8 bulk TCP downloads;
other devices run 4 bulk + 2 DASH-like TV streams.
A. First second of the leased call: ~55 lost/late (>100 ms) packets, Voice-tin peak delay ~150 ms. Cause: the
   lease's non-UDP rule `limit rate 125 kbytes/second burst 25 kbytes` has a token bucket of rate+burst
   (kernel v6.8 nft_limit.c), full at element creation: measured 241 kB of bulk TCP entered Voice in 1 s, then
   exactly 128 kB/s. Burst absent with no non-UDP admission, no lease, bulk on another device, or no bulk; moves
   with bulk start.
B. After lease expiry: p99 one-way delay ~540 ms, because UDP/443 is "unclassified" (port heuristic), so the call
   falls to best effort and shares the laptop's host share with its 8 bulk flows. Absent when the call's flow has
   its own Voice mark (override), uses a recognised port, or bulk is on another device.
   A flow-level Voice mark with NO lease: whole call clean (p99 ~24 ms incl. start). No lease at all: 84 % loss.
   The existing ML classifier (XGBoost on first-8-packet sizes/IATs + 2/4/6 s rate shape, trained on synthetic
   traffic from this repo) classifies this call and keeps it clean after the lease (3/3).
C. Renewal is broken: same-owner re-POST is rejected (leases_per_owner=1); on 6.8, `add element` does not extend
   an existing element's timeout.
D. Flow marks are nft map elements with 30 s timeout refreshed by the controller; if the controller dies they
   expire (fail-safe by design).

## Candidate designs
1. Lease: (a) no non-UDP admission; (b) non-UDP admission only for small packets (nft `meta length` bound);
   (c) admission only for flows the controller has classified interactive (flow-level), device lease only raises
   confidence/threshold; (d) keep as is but pre-drain the bucket (not possible in nft?).
2. Call protection independent of port and lease: (a) deterministic behavioural rule for bidirectional real-time
   UDP from conntrack 1 s deltas (both directions sustained pps, mean packet size, up/down byte ratio, rate
   envelope); (b) ML only for UDP flows the port heuristic abstains on (cascade, calibrated p >= 0.9);
   (c) 2a then 2b only when the rule is uncertain; (d) always-on ML; (e) queue-protection style scoring
   (RFC 9957) / existing demote-on-behaviour guard as the safety net.
3. Renewal: same owner + same device = renew via one atomic `destroy element`+`add element` batch; other owner on
   a leased device rejected.

## Questions (answer concisely, ranked, with the failure cases you foresee)
1. Which combination do you recommend, and why, against: startup latency, steady latency, loss/jitter, expiry
   robustness, classification accuracy, CPU, throughput, fairness, privacy, complexity, deployability?
2. Give concrete thresholds/state machine for the behavioural rule (hysteresis, promotion delay, demotion),
   and name the traffic that would fool it (QUIC download, QUIC upload/backup, VPN, cloud gaming, camera-off call,
   screen share, DNS bursts, torrent/uTP, video upload/live streaming).
3. Is 1(a)/(b)/(c) safe for TCP-fallback calls and for adversarial or greedy devices? Any simpler kernel
   mechanism I missed?
4. What held-out, pre-registered tests would falsify your recommendation? Include a fair deterministic-vs-AI test.
5. Point out any flaw in the causal reasoning above.

## Code excerpts (halo/, commit d62c403)
```python
LEASE_UDP_DL, LEASE_UDP_UL, LEASE_OTHER_DL, LEASE_OTHER_UL, LEASE_BURST_KB = 500, 250, 125, 60, 25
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
    def add_lease(self, mac, ips, ttl):
        ttl = lease_timeout(ttl)
        lines = ["add element inet halo intent_mac { %s timeout %ds }" % (mac, ttl)]
        for ip in ips:
            lines.append("add element inet halo %s { %s timeout %ds }" % ("intent_v6" if ":" in ip else "intent_v4", ip, ttl))
        self.nft_batch(lines)

    def del_lease(self, mac, ips):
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
        with open(path, "rb") as f:
            b = pickle.load(f)
        self.b = b
        self.version = b.get("version", "?")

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
        with open(path, "rb") as f:
            b = pickle.load(f)


def feat1(flow):
    """flow: {"proto": "tcp"|"udp", "pkts": [(t, signed_size, ttl), ...]} (first packets, both directions)"""
    pk = flow["pkts"][:N1]
    sizes = [p[1] for p in pk] + [0] * (N1 - len(pk))
    iats = [0.0] + [min(2000.0, (b[0] - a[0]) * 1e3) for a, b in zip(pk, pk[1:])]
    iats += [0.0] * (N1 - len(iats))
    return [1.0 if flow["proto"] == "udp" else 0.0, float(len(pk))] + [float(s) for s in sizes] + iats


def feat_ttl(flow):
    pk = flow["pkts"][:N1]
    return [float(p[2]) for p in pk] + [0.0] * (N1 - len(pk))


def rate_shape(bins, h):
    """bins: [(dt, up_bytes, dn_bytes, up_pkts, dn_pkts)] consecutive conntrack deltas since flow start."""
    b = bins[:h]
    if not b:
        return [float(h)] + [0.0] * 11
    dn = [x[2] * 8 / max(x[0], 1e-3) / 1e6 for x in b]
    up = [x[1] * 8 / max(x[0], 1e-3) / 1e6 for x in b]
    mx, mean = max(dn), sum(dn) / len(dn)
    idle = sum(1 for v in dn if v < max(0.05, 0.1 * mx)) / len(dn)
    cv = (math.sqrt(sum((v - mean) ** 2 for v in dn) / len(dn)) / mean) if mean > 0 else 0.0
    upm = sum(up) / len(up)
    T = sum(x[0] for x in b)
    dnb, upb = sum(x[2] for x in b), sum(x[1] for x in b)
    dnp, upp = sum(x[4] for x in b), sum(x[3] for x in b)
    return [float(h), mean, mx, min(dn), idle, cv, upm, math.log10((dnb + 1.0) / (upb + 1.0)),
            dnb / dnp if dnp else 0.0, upb / upp if upp else 0.0, dnp / T, upp / T]
def tin_for(cls, p, abstain, promote_p=0.9, explicit=False, auto_bulk=None):
    """never promote on doubt: a flow leaves Best Effort only with calibrated p >= promote_p.
    A classifier-decided "bulk" is not demoted to the Bulk tin unless AUTO_BULK_TIN (an explicit override is)."""
    if abstain or cls not in TIN or p < promote_p:
        return TIN["other"]
    if cls == "bulk" and not explicit and not (AUTO_BULK_TIN if auto_bulk is None else auto_bulk):
        return TIN["other"]
    return TIN[cls]

def shield_lease(req, active, lim: Limits):
    """admit / reject an intent lease. req: {device, ttl, owner, cls}; active: list of leases."""
    reasons = []
    ttl = int(req.get("ttl", 0))
    if ttl <= 0 or ttl > lim.max_lease_ttl:
        reasons.append("ttl_out_of_bounds(1..%d)" % lim.max_lease_ttl)
    if len(active) >= lim.max_leases:
        reasons.append("max_concurrent_leases(%d)" % lim.max_leases)
    if sum(1 for l in active if l.get("owner") == req.get("owner")) >= lim.leases_per_owner:
        reasons.append("owner_quota")
    if req.get("cls", "call") not in INTERACTIVE:
        reasons.append("only_interactive_boost")
    return Verdict(not reasons, req, reasons)
def admit_voice(flows, rate_dl, lim: Limits):
    """keep promoted (Voice-tin) load <= voice_share * rate; demote newest first. flows: [(key, mbps, t_promoted)]"""
    budget = lim.voice_share * rate_dl
    keep, demote, used = [], [], 0.0
    for key, mbps, _ in sorted(flows, key=lambda f: f[2]):
        if used + mbps <= budget:
            keep.append(key); used += mbps
        else:
            demote.append(key)
    return keep, demote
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
```
