#!/usr/bin/env python3
"""HALO-Walk controller daemon (runs inside the gateway).

  OBSERVE -> CLASSIFY -> ESTIMATE -> DECIDE -> SHIELD -> ENFORCE -> VERIFY -> COMMIT | ROLLBACK

threads: prober (OWD probes, 20 Hz aggregate), sniffer (kernel-sampled first packets of each flow),
main loop (100 ms tick: rates, estimators, transactions; 1 s: conntrack accounting + classification).
"""
import argparse, ipaddress, itertools, json, math, os, re, select, signal, socket, struct, subprocess, sys, threading, time
from bisect import insort
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from halo import owner, policy, verifier
from halo.classifier import (
    BULK_PORTS, CALL_PORTS, GAME_PORTS, HORIZONS, N1, TRANSFER_WINDOWS,
    Model, heuristic, realtime_step, transfer_shape,
)
from halo import enforcer as _enf_mod
from halo.enforcer import LAN, MON, STATE_DIR, WAN, Enforcer, grant_lock, override_timeout, safe_state, sh
from halo.estimator import DirEstimator, EstParams
from halo.capture import MIRROR_SNAPLEN, open_mirror
from halo.nflog import ipv4_samples, open_ipv4_samples
from halo import rtt_probe as _rtt_probe
from halo import sentinel as _sentinel
from halo.probe_gov import CONFIRM_N, CONFIRM_WIN, ProbeGovernor, collapsed, decay_peak, ewma_alpha
from halo.probe_metrics import PROBE_TIMEOUT_S, ProbeMetrics

LAN4, LAN6 = "10.0.0.", "fd00::"
PROBE_MAGIC = 0x48414C4F
LAN_CIDRS = tuple(ipaddress.ip_network(net) for net in os.environ.get("HALO_LAN_CIDRS", "").split())
# `conntrack -L -o extended`: original tuple, then "[UNREPLIED]" while the reply direction has seen no packet,
# then the reply tuple (then [ASSURED], mark=, zone=, use=). The flag between the tuples must be allowed, or every
# one-way / not-yet-answered flow (e.g. an upload-only UDP stream) never gets accounting bins.
CT_RE = re.compile(r"^(ipv4|ipv6)\s+\d+\s+(tcp|udp)\s+\d+\s+.*?src=(\S+) dst=(\S+) sport=(\d+) dport=(\d+) packets=(\d+) bytes=(\d+)\s+"
                   r"(?:\[\w+\]\s+)*src=\S+ dst=\S+ sport=\d+ dport=\d+ packets=(\d+) bytes=(\d+)")


def canon_ip(s):
    """one spelling per address, identical to the sniffer's inet_ntop() (e.g. fd00:0:0::10 -> fd00::10)"""
    return socket.inet_ntop(socket.AF_INET6, socket.inet_pton(socket.AF_INET6, s)) if ":" in s else s


def is_lan(ip):
    if LAN_CIDRS:
        addr = ipaddress.ip_address(ip)
        return any(addr in network for network in LAN_CIDRS)
    return ip.startswith(LAN4) or ip.startswith(LAN6)


def flow_sample(packet, family):
    """An IP header and ports -> the LAN-first key and size/TTL used by the classifier."""
    if family == socket.AF_INET and len(packet) >= 20:
        l4 = (packet[0] & 15) * 4
        if l4 < 20 or struct.unpack_from("!H", packet, 6)[0] & 0x1fff:
            return None
        proto, ttl, size = packet[9], packet[8], struct.unpack_from("!H", packet, 2)[0]
        src, dst = socket.inet_ntoa(packet[12:16]), socket.inet_ntoa(packet[16:20])
    elif family == socket.AF_INET6 and len(packet) >= 40:
        l4 = 40
        proto, ttl, size = packet[6], packet[7], struct.unpack_from("!H", packet, 4)[0] + 40
        src = socket.inet_ntop(family, packet[8:24])
        dst = socket.inet_ntop(family, packet[24:40])
    else:
        return None
    if proto not in (6, 17) or min(size, len(packet)) < l4 + 4:
        return None
    sp, dp = struct.unpack_from("!HH", packet, l4)
    pn = "tcp" if proto == 6 else "udp"
    if is_lan(src):
        return (pn, src, sp, dst, dp), size, ttl
    return (pn, dst, dp, src, sp), -size, ttl


def ct_entry(m):
    """CT_RE match -> (LAN-first key, (up_bytes, dn_bytes, up_pkts, dn_pkts)), oriented like the sniffer's key:
    a WAN-initiated entry (original src = WAN host) is flipped so it can still meet the sniffer's flow."""
    _, pn, src, dst, sp, dp, p_o, b_o, p_r, b_r = m.groups()
    src, dst = canon_ip(src), canon_ip(dst)
    if not is_lan(src) and is_lan(dst):
        return (pn, dst, int(dp), src, int(sp)), (int(b_r), int(b_o), int(p_r), int(p_o))
    return (pn, src, int(sp), dst, int(dp)), (int(b_o), int(b_r), int(p_o), int(p_r))


# ---- conntrack accounting over ctnetlink (no `conntrack` exec: a fork+exec+text parse per dump is the largest cost of
# the slow loop on the 2-vCPU emulated gateway; the kernel-side walk is the same) ----------------------------------
NETLINK_NETFILTER, CT_GET_DUMP = 12, (1 << 8) | 1          # NFNL_SUBSYS_CTNETLINK << 8 | IPCTNL_MSG_CT_GET
CTA_TUPLE_ORIG, CTA_COUNTERS_ORIG, CTA_COUNTERS_REPLY = 1, 9, 10
_REAL_SUBPROCESS = subprocess


def ct_request(seq=1):
    return struct.pack("IHHII", 20, CT_GET_DUMP, 0x301, seq, 0) + struct.pack("BBH", 0, 0, 0)   # REQUEST|DUMP, AF_UNSPEC


_HDR, _NLA, _U16, _Q = struct.Struct("IH"), struct.Struct("HH"), struct.Struct("!H"), struct.Struct("!Q")
_inet_ntoa, _inet_ntop, _AF6 = socket.inet_ntoa, socket.inet_ntop, socket.AF_INET6


def parse_ct_dump(buf):
    """ctnetlink CT_NEW messages -> (proto, src, sport, dst, dport, pkts_orig, bytes_orig, pkts_reply, bytes_reply)
    for tcp/udp entries (same fields the `conntrack -L -o extended` regex extracts). Flat loop on purpose: this runs
    inside the controller process, so its CPU counts; non-tcp/udp entries are skipped after their tuple."""
    off, n = 0, len(buf)
    nla = _NLA.unpack_from
    while off + 20 <= n:
        ln, typ = _HDR.unpack_from(buf, off)
        if ln < 16:
            return
        end = off + ln
        if typ == 256 and ln >= 20:                          # IPCTNL_MSG_CT_NEW
            src = dst = sp = dp = pn = None
            co = cr = (0, 0)
            a = off + 20
            while a + 4 <= end:
                al, t = nla(buf, a)
                if al < 4:
                    break
                t &= 0x3FFF
                if t == CTA_TUPLE_ORIG:
                    b, e2 = a + 4, a + al
                    while b + 4 <= e2:
                        bl, t2 = nla(buf, b)
                        t2 &= 0x3FFF
                        c, e3 = b + 4, b + bl
                        if t2 == 1:                          # CTA_TUPLE_IP
                            while c + 4 <= e3:
                                cl, t3 = nla(buf, c)
                                t3 &= 0x3FFF
                                if t3 == 1:
                                    src = _inet_ntoa(buf[c + 4:c + 8])
                                elif t3 == 2:
                                    dst = _inet_ntoa(buf[c + 4:c + 8])
                                elif t3 == 3:
                                    src = _inet_ntop(_AF6, buf[c + 4:c + 20])
                                elif t3 == 4:
                                    dst = _inet_ntop(_AF6, buf[c + 4:c + 20])
                                c += (cl + 3) & ~3
                        elif t2 == 2:                        # CTA_TUPLE_PROTO
                            while c + 4 <= e3:
                                cl, t3 = nla(buf, c)
                                t3 &= 0x3FFF
                                if t3 == 1:
                                    pn = buf[c + 4]
                                elif t3 == 2:
                                    sp = _U16.unpack_from(buf, c + 4)[0]
                                elif t3 == 3:
                                    dp = _U16.unpack_from(buf, c + 4)[0]
                                c += (cl + 3) & ~3
                        if bl < 4:
                            break
                        b += (bl + 3) & ~3
                    if pn != 6 and pn != 17:
                        break                                # icmp & co: no counters wanted
                elif t == CTA_COUNTERS_ORIG or t == CTA_COUNTERS_REPLY:
                    pk = by = 0
                    b, e2 = a + 4, a + al
                    while b + 4 <= e2:
                        bl, t2 = nla(buf, b)
                        t2 &= 0x3FFF
                        if t2 == 1:
                            pk = _Q.unpack_from(buf, b + 4)[0]
                        elif t2 == 2:
                            by = _Q.unpack_from(buf, b + 4)[0]
                        b += (bl + 3) & ~3
                    if t == CTA_COUNTERS_ORIG:
                        co = (pk, by)
                    else:
                        cr = (pk, by)
                        break                                # CTA_COUNTERS_REPLY is the last attribute we need
                a += (al + 3) & ~3
            if (pn == 6 or pn == 17) and src and dst and sp is not None and dp is not None:
                yield ("tcp" if pn == 6 else "udp", src, sp, dst, dp, co[0], co[1], cr[0], cr[1])
        off += (ln + 3) & ~3


def ct_entry_t(pn, src, sp, dst, dp, p_o, b_o, p_r, b_r):
    """parsed tuple -> (LAN-first key, counters): the orientation rule of ct_entry() for ctnetlink entries"""
    if not is_lan(src) and is_lan(dst):
        return (pn, dst, dp, src, sp), (b_r, b_o, p_r, p_o)
    return (pn, src, sp, dst, dp), (b_o, b_r, p_o, p_r)


def ct_dump_netlink():
    """{key: (up_b, dn_b, up_p, dn_p)} of every tcp/udp conntrack entry, read in-process"""
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_NETFILTER)
    out = {}
    try:
        s.settimeout(2.0)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 21)
        s.send(ct_request())
        while True:
            buf = s.recv(1 << 17)
            for ent in parse_ct_dump(buf):
                k, c = ct_entry_t(*ent)
                out[k] = c
            # the dump ends with NLMSG_DONE (3) (or an error message (2))
            o, last = 0, None
            while o + 16 <= len(buf):
                ln, last = struct.unpack_from("IH", buf, o)
                if ln < 16:
                    break
                o += (ln + 3) & ~3
            if last in (2, 3) or not buf:
                return out
    finally:
        s.close()


# many concurrent bulk flows: lower the shaped-rate ceiling (see Ctl.many_flows_cap and policy.many_flows_margin)
MANY_FLOWS_N = int(os.environ.get("HALO_MANY_FLOWS_N", policy.MANY_FLOWS_N))
MANY_FLOWS_MARGIN = float(os.environ.get("HALO_MANY_FLOWS_MARGIN", policy.MANY_FLOWS_MARGIN))
HEUR_SIZE_ACTS = os.environ.get("HALO_HEUR_SIZE_ACTS") == "1"     # diagnostics: act on the elephant (size) verdict
NEED_BINS = max(HORIZONS) + 1      # baseline poll + bins for the largest classification horizon
# Saturated shaper (arrival >= SAT_FRAC x shaped rate): a capacity drop matters most now and is detected by the delay vote, so
# the prober stays at the full rate instead of calm mode (calm adds 0.1-0.2 s to the first cut; M4). 0 = off (A/B).
SAT_FRAC = float(os.environ.get("HALO_SAT_FRAC", "0.9"))
CLASSIFY_BATCH_FLOWS = 32
DRAIN_MARK_ATTEMPTS = 3
GUARD_POLL_S = 5.0                 # otherwise dump only for the demote-on-behaviour / per-host rate guard
# A scratch check only creates a dummy link and writes/reads one local qdisc.
# Allow two seconds for scheduling under load without waiting a full health window.
SHADOW_TIMEOUT_S = 2.0


def background_thread():
    """classification/observation threads are best-effort work: SCHED_IDLE never delays packet forwarding (ksoftirqd)
    or the 10 Hz rate loop; child processes (conntrack) inherit it."""
    try:
        os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))
    except (AttributeError, OSError, PermissionError):
        pass


RATE_LOOP_NICE = -5


def name_thread(name):
    """kernel thread name (/proc/<pid>/task/<tid>/comm), so per-thread CPU is attributable; best effort"""
    try:
        import ctypes
        ctypes.CDLL(None).prctl(15, name.encode()[:15], 0, 0, 0)
    except Exception:
        pass


def rate_loop_thread():
    """the 10 Hz rate loop and the 20 Hz OWD prober are the control path of the shaper: a few ms of CPU per second, but
    when the emulated gateway is CPU-saturated (iperf + softirq) a nice-10 loop was seen to stall for 1-3 s between
    ticks (S2 telemetry: p99 tick gap 1.3 s, max 3.5 s), delaying the capacity-drop reaction by seconds. Only these
    two threads are raised (nice is per thread on Linux); classification and conntrack stay SCHED_IDLE."""
    try:
        os.setpriority(os.PRIO_PROCESS, 0, RATE_LOOP_NICE)
    except (AttributeError, OSError, PermissionError):
        pass


def boost_priority(nice=-10):
    """raise the CALLING THREAD (and the children it forks) above the data-plane load; used on the rollback path.
    Returns the previous nice value, or None if not permitted."""
    try:
        old = os.getpriority(os.PRIO_PROCESS, 0)
        os.setpriority(os.PRIO_PROCESS, 0, nice)
        return old
    except (AttributeError, OSError, PermissionError):
        return None


def restore_priority(old):
    if old is not None:
        try:
            os.setpriority(os.PRIO_PROCESS, 0, old)
        except (AttributeError, OSError, PermissionError):
            pass


def est_params(spec, **fixed):
    """EstParams with optional numeric overrides "name=value,name=value" (operator tuning / sweeps). Unknown names,
    non-numeric values and overrides of the fixed rate bounds are rejected (ValueError), never silently ignored."""
    kw = dict(fixed)
    for item in filter(None, (x.strip() for x in spec.split(","))):
        k, _, v = item.partition("=")
        k = k.strip()
        if k not in EstParams.__dataclass_fields__ or k in fixed:
            raise ValueError("unknown or fixed estimator parameter %r" % k)
        typ = type(getattr(EstParams, k))
        kw[k] = typ(float(v)) if typ is int else float(v)
    return EstParams(**kw)


def _read_recovery(path):
    try:
        with open(path) as f:
            request = json.load(f)
    except FileNotFoundError:
        return None
    except ValueError:
        return {}
    return request if isinstance(request, dict) else {}


def _recovery_epoch_valid(request, record, now):
    expiry = request.get("expires_at")
    return bool(record and request.get("epoch") == record["epoch"]
                and isinstance(expiry, (int, float)) and expiry > now)


class Ctl:
    _hb_fd = None
    _safe_latch_fd = None
    _calm_fsm = None

    def __init__(self, a, *, enforcer_factory=Enforcer):
        self.a = a
        os.makedirs(STATE_DIR, exist_ok=True)
        os.makedirs(a.out, exist_ok=True)
        self.ev = open(os.path.join(a.out, "events.jsonl"), "a", buffering=1)
        self.tel = open(os.path.join(a.out, "telemetry.csv"), "w", buffering=1 << 16)
        self.tel.write("t,r_dl,r_ul,c_dl,c_ul,st_dl,st_ul,ach_dl,ach_ul,d_dl,d_ul,bloat_dl,bloat_ul,fsm\n")
        self.lim = policy.Limits(r_min_dl=a.rmin_dl, r_max_dl=a.plan_dl, r_min_ul=a.rmin_ul, r_max_ul=a.plan_ul)
        self.enf = enforcer_factory()
        r_dl, r_ul = 0.95 * a.plan_dl, 0.95 * a.plan_ul
        self.est = {
            "dl": DirEstimator(est_params(os.environ.get("HALO_EST_DL", ""), r_min=a.rmin_dl, r_max=r_dl), rate=r_dl, behind=True),  # never above 95 % of plan
            "ul": DirEstimator(EstParams(r_min=a.rmin_ul, r_max=r_ul), rate=r_ul, behind=False)}
        if not a.reflectors and getattr(a, "rtt_reflectors", None):
            for e in self.est.values():          # round trips carry both directions' jitter (Wi-Fi power save, two
                e.p.thresh_ms = a.rtt_thresh     # paths): measured idle p90 ~27 ms excess at 20 Hz, so 15 ms is too tight
        self.dev = {"dl": LAN, "ul": WAN}
        self.autorate = a.autorate
        self.promote_p = a.promote_p
        self.fsm = "STEADY"
        self.probes = deque(maxlen=4000)          # (t, d_ul, d_dl, lost)
        self.probe_metrics = ProbeMetrics(STATE_DIR)
        self.pending = {}
        self.flows, self.flock = {}, threading.Lock()
        self._tin_lock, self._promoted, self.vid_on = threading.Lock(), {}, False
        self._promoted_dl, self.voice_dl = {}, 0.0
        self.model = None
        self.raw = open(os.path.join(a.out, "raw_flows.jsonl"), "a", buffering=1) if a.collect else None
        self.last_action = {"dl": 0.0, "ul": 0.0}
        self.rollbacks = deque(maxlen=16)
        self.txn = None
        self.stop = False
        self.gov = ProbeGovernor(a.probe_hz, getattr(a, "quiet_probe_hz", a.probe_hz), a.tick,
                                 getattr(a, "quiet_tick", a.tick), t0=time.time())
        self.kick = threading.Event()              # prober -> rate loop: act now (delay evidence), do not wait out the quiet tick
        self._pwake = socket.socketpair()          # rate loop -> prober: the full rate starts now
        self._pwake[0].setblocking(False)
        self._pwake[1].setblocking(False)
        self._burst = False
        self.sent = None                           # in-process C calm-mode sentinel (halo/sentinel.py), None = pure-Python calm path
        self._mwake = socket.socketpair()          # SIGUSR1 -> main loop: leave the sentinel wait (new transaction request / override)
        self._mwake[0].setblocking(False)
        self._mwake[1].setblocking(False)
        self.n_sent_alerts = {}
        self.cpu_poll = 0.0                        # ... of which the conntrack poll (slow loop)
        self.cpu_slow = 0.0                        # thread CPU seconds of the slow loop (diagnostic, in the gov event)
        self.n_slow = self.n_slow_poll = 0
        self.n_probe = self.n_tick_fast = self.n_tick = 0
        self._seq = itertools.count()
        self._rr = 0
        self.socks = []
        self._calm_sent = 0.0
        self.wake = threading.Event()              # set by SIGUSR1 (API override) -> the slow loop classifies at once
        self._ovr_cache = (None, {})
        self._flows_json = (0.0, None)
        self.host_rate = {}
        self._owner_fd = None                      # owner.lock, held from run() until close()
        self.debug_no_ctpoll = os.environ.get("HALO_DEBUG_NO_CTPOLL") == "1"
        self.event("start", mode=vars(a), diagnostics={
            "HALO_HEUR_SIZE_ACTS": HEUR_SIZE_ACTS,
            "HALO_DEBUG_NO_CTPOLL": self.debug_no_ctpoll,
        })

    def _install(self):
        a = self.a
        self.enf.install(0.95 * a.plan_dl, 0.95 * a.plan_ul, marks=True)
        self.model = Model(a.model) if a.classifier in ("ml", "hybrid") else None
        self.event("commit", lkg=self.enf.commit(self.params()), why="initial")

    def params(self):
        return {"autorate": self.autorate, "promote_p": self.promote_p, "tin_mode": "diffserv4"}

    def event(self, kind, **kw):
        kw.update(t=round(time.time(), 4), kind=kind)
        self.ev.write(json.dumps(kw) + "\n")

    # ---------------------------------------------------------------- prober (M3 input)
    def _probe_reply(self, ri, t, up, down, rtt):
        ul, dl = self.est["ul"], self.est["dl"]
        ul.on_probe(ri, up, t)
        dl.on_probe(ri, down, t)
        self.probes.append((t, ul.last_delta, dl.last_delta, 0))
        if self.probe_metrics is not None:
            self.probe_metrics.reply(t, ri, rtt, up, down, ul.last_delta, dl.last_delta)

    def _start_rtt_prober(self, ach):
        """live gateway on a real ISP: ICMP round-trip probes to public hosts (halo/rtt_probe.py) stand in for the OWD
        reflectors; each reply is attributed to the loaded direction(s) before it reaches the one-way estimators"""
        a = self.a
        base, attr = {}, _rtt_probe.Attributor()
        cal = _rtt_probe.JitterCalibrator(start=a.rtt_thresh)

        def reply(i, t, rtt):
            b = base[i] = min(base.get(i, rtt), rtt)
            e = self.est
            up, dn = attr.split(t, rtt, b, (ach["ul"], e["ul"].rate, e["ul"].state),
                                (ach["dl"], e["dl"].rate, e["dl"].state))
            if up == dn == min(b, rtt) and a.rtt_calibrate:
                th = cal.idle(rtt - b)
                if th is not None and th != e["dl"].p.thresh_ms:
                    for d in e.values():
                        d.p.thresh_ms = th
                    self.event("rtt_probe", msg="queue threshold %.1f ms (idle jitter p99 + 5 ms)" % th)
            self._probe_reply(i, t, up, dn, rtt)

        def loss(i, t):
            self.probes.append((t, float("nan"), float("nan"), 1))

        self.rtt = _rtt_probe.RttProber(a.rtt_reflectors, reply, loss, hz=a.rtt_hz)
        self.rtt.start()
        self.event("rtt_probe", msg="ICMP round-trip probes to %s at %.1f Hz (direction attributed by load)"
                   % (", ".join(a.rtt_reflectors), a.rtt_hz))

    def send_probe(self, i):
        """one OWD probe to reflector i; callable from the prober thread (full rate / bursts) and from the rate loop (the
        calm-mode probe rides on its tick, so a calm second costs one wakeup less)"""
        ts, seq = time.time(), next(self._seq)
        try:
            self.socks[i].send(struct.pack("!IId", PROBE_MAGIC, seq, ts))
            self.pending[seq] = (ts, i)
            self.n_probe += 1
        except (OSError, IndexError):
            pass

    def prober(self):
        """OWD prober. Full rate (--probe-hz, one probe per reflector in turn) whenever the governor says the link is not
        calm; in calm mode the rate loop sends the (--quiet-probe-hz) probes and this thread only receives. One selector
        over all reflector sockets + a wake pipe; no per-probe polling."""
        rate_loop_thread()
        name_thread("halo-prober")
        a, gov = self.a, self.gov
        socks = []
        for r in a.reflectors:
            s = socket.socket(socket.AF_INET6 if ":" in r else socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((r, 7000)); s.setblocking(False)
            s.setsockopt(socket.SOL_SOCKET, 35, 1)        # kernel RX timestamps (SO_TIMESTAMPNS)
            socks.append(s)
        self.socks = socks
        idx = {s: i for i, s in enumerate(socks)}
        wake_r = self._pwake[0]
        watch = socks + [wake_r]
        nxt = time.time()
        thresh = self.est["dl"].p.thresh_ms
        while not self.stop:
            t = time.time()
            burst = self._burst
            quiet = not gov.is_fast(t)
            if burst or (not quiet and t >= nxt):
                self._burst = False
                for i in (range(len(socks)) if burst else (self._rr % len(socks),)):
                    self.send_probe(i)
                if not burst:
                    self._rr += 1
                t = time.time()
                per = gov.probe_period(t)
                nxt = nxt + per if (not burst and t - nxt < per) else t + per
            # sleep until the next send (full rate) or the next pending probe turns late (0.4 s) / lost (1 s); in calm mode
            # there is no send to wait for (the rate loop sends), only a wake-up for the next governor change
            wake_at = nxt if not quiet else t + 5.0
            for v in tuple(self.pending.values()):
                wake_at = min(wake_at, v[0] + (PROBE_TIMEOUT_S if len(v) == 3 else 0.4) + 0.001)
            to = wake_at - time.time()
            ready = select.select(watch, [], [], to)[0] if to > 0 else []
            for s in ready:
                if s is wake_r:
                    try:
                        wake_r.recv(64)
                    except OSError:
                        pass
                    nxt = min(nxt, time.time())
                    continue
                try:
                    d, anc, _, _ = s.recvmsg(64, 64)
                except OSError:
                    continue
                if len(d) != 24:
                    continue
                try:
                    magic, sq, ts, tref = struct.unpack("!IIdd", d)
                    tr = time.time()
                    for lvl, typ, cd in anc:
                        if lvl == socket.SOL_SOCKET and typ == 35:
                            sec, nsec = struct.unpack("ll", cd[:16])
                            tr = sec + nsec * 1e-9
                except struct.error:
                    continue
                pending = self.pending.get(sq)
                ri = idx[s]
                if magic != PROBE_MAGIC or pending is None or (ts, ri) != pending[:2]:
                    continue
                up, dn, rtt = (tref - ts) * 1e3, (tr - tref) * 1e3, (tr - ts) * 1e3
                if not all(map(math.isfinite, (up, dn, rtt))):
                    continue
                self.pending.pop(sq)
                self._probe_reply(ri, tr, up, dn, rtt)
                act = gov.sample(time.time(), max(self.est["ul"].last_delta, self.est["dl"].last_delta) > thresh)
                if act == "burst":
                    self._burst = True
                    nxt = time.time()
                elif act == "fast":
                    nxt = min(nxt, time.time())
                    self.kick.set()
            t = time.time()
            for sq, v in tuple(self.pending.items()):
                age = t - v[0]
                if age > PROBE_TIMEOUT_S:
                    self.pending.pop(sq, None)
                    self.probes.append((t, float("nan"), float("nan"), 1))
                    gov.late(t)
                    if self.probe_metrics is not None:
                        self.probe_metrics.timeout(v[0])
                elif age > 0.4 and len(v) == 2:
                    # late reply: attribute the extra delay to the direction that currently shows the larger queue
                    d = "dl" if self.est["dl"].last_delta >= self.est["ul"].last_delta else "ul"
                    self.est[d].on_late(t, age * 1e3)
                    self.pending[sq] = v + (True,)
                    if not gov.is_fast(t):
                        nxt = min(nxt, t)
                        self.kick.set()
                    gov.late(t)

    def _on_usr1(self, *_):
        self.wake.set()                                      # slow loop: classify now
        try:
            self._mwake[1].send(b"x")                        # main loop: leave the sentinel wait (maybe a txn request)
        except OSError:
            pass

    def nudge_prober(self):
        """tell the prober the governor changed (full rate now): its sleep may be up to 1/quiet_hz long"""
        if self.sent is not None:
            return                                  # the C thread owns the probing
        self._burst = True                          # and one probe to every reflector, for a quick delay vote
        try:
            self._pwake[1].send(b"x")
        except OSError:
            pass

    # ---------------------------------------------------------------- sniffer (M1)
    def sniffer(self, nflog, mon):
        """Decode kernel-sampled headers from IPv4 pre-SNAT uploads and the mirrored egress frames."""
        background_thread()
        name_thread("halo-sniffer")
        families = {b"\x08\x00": socket.AF_INET, b"\x86\xdd": socket.AF_INET6}
        with nflog, mon:
            while not self.stop:
                for ready in select.select((nflog, mon), (), (), 1.0)[0]:
                    try:
                        if ready is nflog:
                            for packet, t in ipv4_samples(nflog.recv(65536), time.time()):
                                self.record_sample(t, flow_sample(packet, socket.AF_INET))
                        else:
                            frame, anc, _, _ = mon.recvmsg(MIRROR_SNAPLEN, 64)
                            t = time.time()
                            for lvl, typ, cd in anc:
                                if lvl == socket.SOL_SOCKET and typ == 35:
                                    sec, nsec = struct.unpack("ll", cd[:16]); t = sec + nsec * 1e-9
                            self.record_sample(t, flow_sample(frame[14:], families.get(frame[12:14])))
                    except OSError:
                        continue

    def record_sample(self, t, sample):
        if sample is None:
            return
        key, size, ttl = sample
        with self.flock:
            f = self.flows.get(key)
            if f is None:
                self.wake.set()  # classify the new flow at once (the slow loop may be idling)
                f = self.flows[key] = {"key": key, "proto": key[0], "pkts": [], "t0": t, "bins": [], "ct": None,
                                       "tot": (0, 0), "cls": "other", "p": 0.0, "abstain": True, "stage": 0,
                                       "tin": 2, "done_h": 0, "seen": t, "ovr": None, "t_tin": t}
            if len(f["pkts"]) < 2 * N1 or t < f["pkts"][-1][0]:
                # Samples from the two kernel sockets can be consumed out of timestamp order.
                insort(f["pkts"], (t, size, ttl))
                del f["pkts"][2 * N1:]

    # ---------------------------------------------------------------- conntrack accounting (M1)
    def record_window(self, f, d, now):
        if len(f["bins"]) < 8:
            f["bins"].append(d)
        if f.get("proto") == "tcp" and self.a.classifier == "heur":
            if "transfer_windows" not in f:
                f["transfer_windows"] = deque(maxlen=TRANSFER_WINDOWS)
            f["transfer_windows"].append(d)
        f["win"] = d
        f["win_n"] = f.get("win_n", 0) + 1
        f["rate"] = (d[1] * 8 / d[0] / 1e6, d[2] * 8 / d[0] / 1e6)
        if d[1] or d[2]:
            f["seen"] = now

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
                    self.record_window(f, d, now)
                    host[key[1]] = host.get(key[1], 0.0) + f["rate"][1]
                f["ct"], f["tot"] = (now, c), (c[0], c[1])
        self.host_rate = host

    def _classify_ml(self, f, age):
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

    # ---------------------------------------------------------------- classification + marks (M2 -> M5 -> M6)
    def _read_overrides(self):
        try:
            fn = os.path.join(STATE_DIR, "overrides.json")
            st = os.stat(fn)
            sig = (st.st_ino, st.st_mtime_ns, st.st_size)
            if self._ovr_cache[0] != sig:                    # re-parse only when the API rewrote it
                self._ovr_cache = (sig, json.load(open(fn)))
        except Exception:
            self._ovr_cache = (None, {})
        return self._ovr_cache[1]

    @staticmethod
    def _override_for(overrides, key, now):
        # Same precedence as the nft marks chain: active device IP, then exact flow.
        for name in (key[1], "|".join(map(str, key))):
            record = overrides.get(name)
            if record and record["until"] > now:
                return name, record
        return None, None

    def classify(self, now):
        a, dump = self.a, []
        ovr = self._read_overrides()
        with self.flock:
            items = list(self.flows.items())
        inputs, prepared, overrides_changed = {}, [], {}
        for key, f in items:
            age = now - f["t0"]
            if now - f["seen"] > 30:
                with self.__dict__.setdefault("_tin_lock", threading.Lock()), self.flock:
                    if self.flows.get(key) is f:
                        del self.flows[key]
                        if key in getattr(self, "_promoted_dl", {}):
                            self.voice_dl = max(0.0, self.voice_dl - self._promoted_dl.pop(key))
                continue
            old_cls = f["cls"]
            name, o = self._override_for(ovr, key, now)
            f["override_record"] = (name, o)
            if o:
                stamp = (name, o["cls"], o["until"])
                if stamp != f.get("override_stamp"):
                    overrides_changed[key] = stamp
                f.update(cls=o["cls"], p=1.0, abstain=False, stage=9, ovr=o["cls"])
                f.pop("rt", None)                            # behaviour evidence from before an override is stale after it
                f["rt_on"], f["rt_win_n"] = False, f.get("win_n", 0)
            else:
                if f["ovr"] is not None:
                    f.pop("override_stamp", None)
                    f["ovr"] = None
                    if a.classifier in ("ml", "hybrid"):
                        f.update(stage=0, done_h=0, cls="other", p=0.0, abstain=True)
                if a.classifier in ("heur", "hybrid"):
                    c, p, ab = heuristic(f)
                    if c == "bulk" and f["key"][4] not in BULK_PORTS and not HEUR_SIZE_ACTS:
                        # a cumulative-size verdict alone is advisory: paced streaming (DASH/TV) crosses any byte threshold
                        # and, demoted into CAKE's Bulk tin (rate/16 -> multi-10 ms standing queue), it raised the
                        # co-located game flow's p99 by ~20 ms (S3 C3 4/4 reps; r41 without the demotion: 17.7 ms).
                        # The size verdict is ignored here; HALO_HEUR_SIZE_ACTS=1 restores the old act. (Merged scheme: the
                        # Bulk tin is entered only by an explicit operator override - policy.tin_for AUTO_BULK_TIN=False -
                        # so even a port-rule bulk verdict is reported but stays in Best Effort.)
                        c, p, ab = "other", 0.5, True
                    if a.classifier == "heur" and ab and f["proto"] == "udp":
                        wn = f.get("win_n", 0)
                        if wn != f.get("rt_win_n", 0):
                            f["rt_win_n"] = wn
                            f["rt_on"] = realtime_step(f.setdefault("rt", {}), f["win"], now)
                        if f.get("rt_on"):
                            c, p, ab = "call", 1.0, False
                        f.update(cls=c, p=p, abstain=ab, stage=1)
                    elif a.classifier == "hybrid" and ab and f["proto"] == "udp":
                        self._classify_ml(f, age)
                    else:
                        if a.classifier == "heur" and ab and f.get("transfer_windows"):
                            c, p, ab = transfer_shape(f["proto"], f["pkts"], f["transfer_windows"])
                        f.update(cls=c, p=p, abstain=ab, stage=1)
                elif a.classifier == "ml":
                    self._classify_ml(f, age)
            if self.raw is not None and f.get("dumped") is None and (
                    len(f["bins"]) >= HORIZONS[-1] or (len(f["bins"]) >= 2 and now - f["seen"] > 3)):
                f["dumped"] = 1
                self.raw.write(json.dumps({"key": key, "proto": f["proto"], "t0": f["t0"], "pkts": f["pkts"], "bins": f["bins"]}) + "\n")
            tin = policy.tin_for(f["cls"], f["p"], f["abstain"], self.promote_p, explicit=f["ovr"] is not None)
            # demote-on-behaviour guard: an "interactive" flow that behaves like bulk loses its promotion
            if tin == 4 and f["ovr"] is None:
                wn = f.get("win_n")
                fresh = True if wn is None else (wn != f.get("beh_win_n"))
                if wn is not None and fresh:
                    f["beh_win_n"] = wn
                if fresh:
                    over = f.get("rate", (0, 0))[1] > a.voice_envelope
                    if not f.get("demoted"):
                        f["viol"] = f.get("viol", 0) + 1 if over else 0
                        if f["viol"] >= 2:
                            f["demoted"], f["t_demote"], f["ok_beh"] = True, now, 0
                            self.event("demote_on_behaviour", key=key, rate=f["rate"][1])
                    else:
                        f["ok_beh"] = 0 if over else f.get("ok_beh", 0) + 1
                if f.get("demoted") and f.get("ok_beh", 0) >= 2 and now - f.get("t_demote", 0.0) >= 3.0:
                    f["demoted"], f["viol"], f["ok_beh"] = False, 0, 0
            inputs[key] = (f, tin, f["ovr"] is not None, f.get("demoted", False))
            prepared.append((key, f, age, old_cls))

        _, changed, marked, events = self._update_tins(now, inputs=inputs, overrides_changed=overrides_changed)
        for kind, detail in events:
            self.event(kind, **detail)
        for key, f, age, old_cls in prepared:
            tin = f["tin"]
            if a.classifier != "none" and (old_cls != f["cls"] or key in changed):
                self.event("classify", key=key, cls=f["cls"], p=round(f["p"], 3), abstain=f["abstain"], tin=tin,
                           stage=f["stage"], age=round(age, 2))
            entry = {"key": key, "cls": f["cls"], "p": round(f["p"], 3), "abstain": f["abstain"], "tin": policy.TIN_NAME[tin],
                     "stage": f["stage"], "override": f["ovr"], "rate_dn": round(f["rate"][1], 3) if "rate" in f else None,
                     "model": getattr(self.model, "version", a.classifier)}
            if (totals := f.get("tot")) is not None:
                entry["bytes_up"], entry["bytes_dn"] = totals
            if f.get("ovr") is None and f.get("rt", {}).get("reason"):     # also why it is NOT promoted
                entry["reason"] = f["rt"]["reason"]
            dump.append(entry)
        # active TCP flows: seen within one conntrack poll period (GUARD_POLL_S + 1.5 s); a flow older than that must also
        # have moved bytes at the last poll. Young flows count at once (the sniffer sees them), so a 32-flow load is
        # recognised within the first second instead of after the first rate poll.
        # A flow has no rate until its SECOND conntrack poll (a delta needs two samples), i.e. up to 2 x GUARD_POLL_S after it
        # appeared; with the event-driven slow loop (polls every GUARD_POLL_S, not every second) it would drop out of the count
        # between age 5 s and its second poll (S1x32: n 33 -> 0 -> 32, the M3 ceiling released for ~1 s). Until it has been
        # measured it counts as active for 2 polls + margin.
        self.n_bulk = sum(1 for _, f in items if f["proto"] == "tcp" and (
            (now - f["t0"] < 2 * GUARD_POLL_S + 1.5) if "rate" not in f else
            (now - f["seen"] < GUARD_POLL_S + 1.5 and f["rate"][1] > 0.02)))
        # /v1/flows snapshot: rewritten when a classification changed, otherwise at most every 3 s
        sig = [(d["key"], d["cls"], d["tin"], d["override"]) for d in dump]
        if marked or sig != self._flows_json[1] or now - self._flows_json[0] >= 3.0:
            with open(os.path.join(STATE_DIR, "flows.json.tmp"), "w") as fj:
                fj.write(json.dumps({"t": now, "flows": dump}))      # dumps (C encoder), not dump (pure-Python chunked encoder)
            os.replace(os.path.join(STATE_DIR, "flows.json.tmp"), os.path.join(STATE_DIR, "flows.json"))
            self._flows_json = (now, sig)

    def many_flows_cap(self, now):
        """lower/restore the ceiling of the download rate with the number of concurrent active TCP flows (hysteresis).
        Many flows each hold >= 2 packets in flight: 32 flows offer ~2x a 20 Mbit link within one base RTT, so the sum of
        their windows overshoots the modem (which sits UPSTREAM of the shaper) in bursts and fills its FIFO; every real-time
        packet then waits in that FIFO (S1x32: call p99 +17..43 ms, 6 flows: +9 ms). More headroom between the shaped rate
        and the line rate keeps the burst inside the shaper's queue, where the call has its own tin."""
        e = self.est["dl"]
        base = 0.95 * self.a.plan_dl
        n = getattr(self, "n_bulk", 0)
        on = getattr(self, "many_on", False)
        if not on and n >= MANY_FLOWS_N:
            on = True
        elif on and n < MANY_FLOWS_N * 0.75 and now - getattr(self, "many_t", 0.0) > 4.0:
            on = False
        if on and n >= MANY_FLOWS_N * 0.75:
            self.many_t = now
        if on == getattr(self, "many_on", False) or e.state == "DRAIN":
            return
        self.many_on = on
        newmax = base * (MANY_FLOWS_MARGIN if on else 1.0)
        e.p.r_max = newmax
        self.event("many_flows", on=on, n=n, r_max=round(newmax, 3))
        if e.rate > newmax * 1.001:
            old = e.rate
            v = policy.shield_rate(newmax, old, self.lim.r_min_dl, self.lim.r_max_dl, self.lim, True, 1e9)
            decision_t = time.time()
            e.rate = v.value
            try:
                timing = self.enf.set_rate(self.dev["dl"], v.value)
            except Exception as ex:
                self.event("tc_error", err=str(ex)[:200])
                self.enter_safe("tc_failed")
                return
            self.last_action["dl"] = now
            self.event("rate", dir="dl", old=round(old, 3), new=v.value, why="many_flows", c_est=round(e.c_est, 3),
                       ach=0.0, shield=v.reasons, **({"decision_t": decision_t, **timing} if timing else {}))

    def _tin_rates(self):
        rates = getattr(self.enf, "rate", {})
        if rates:
            return rates.get(WAN), rates.get(LAN)
        return tuple(getattr(self.est.get(d), "rate", None) for d in ("ul", "dl"))

    def _commit_tins(self, now, inputs, decisions, refresh, overrides_changed):
        """Publish this batch's state only after its kernel marks are confirmed."""
        with grant_lock(STATE_DIR, blocking=False) as acquired:
            if not acquired or getattr(self, "fsm", None) == "SAFE":
                return False, set(), False, []
            return self._write_tins(now, inputs, decisions, refresh, overrides_changed)

    def _write_tins(self, now, inputs, decisions, refresh, overrides_changed):
        lines, marks, changed, events = [], [], set(), []
        overrides = self._read_overrides()
        stale, devices = set(), set()
        for key, (tin, capdem, _, _) in decisions.items():
            f, base, explicit, _ = inputs[key]
            live = self._override_for(overrides, key, time.time()) if overrides else (None, None)
            if live != f.get("override_record", (None, None)) or explicit != (live[1] is not None):
                stale.add(key)
                continue
            if capdem != f.get("capdem", False):
                events.append(("shield_voice_cap" if capdem else "voice_cap_restored", {"key": key}))
            if tin != f["tin"]:
                changed.add(key)
            mark = tin
            if capdem and not explicit and tin == 2:
                mark = _enf_mod.CAPPED_BE_MARK
            elif explicit and base == 4 and tin == 3:
                mark = _enf_mod.EXPLICIT_VIDEO_MARK
            # A newly observed flow can reuse a key with a live promoted mark.
            previous_flow = self._promoted.get(key, inputs[key])[0]
            previous = previous_flow.get("mark", previous_flow["tin"])
            refresh_due = refresh and now - f.get("t_mark", 0) > 10
            name, record = live
            ttl = override_timeout(record["until"]) if explicit else 30
            if ttl is None:
                continue
            if name == key[1]:
                # Restore the base device entry on first observation after a table
                # reinstall. Keep exact flow entries available for device expiry.
                if key in overrides_changed and name not in devices:
                    lines.extend((Enforcer.device_destroy(name), Enforcer.device_element(name, base, ttl)))
                    devices.add(name)
                device_video = mark == _enf_mod.EXPLICIT_VIDEO_MARK
                if device_video and (not f.get("device_video") or key in overrides_changed or refresh_due):
                    lines.extend((Enforcer.flow_destroy(key, device=True),
                                  Enforcer.flow_element(key, mark, ttl, device=True)))
                    marks.append((f, {"device_video": True, "t_mark": now}))
                elif not device_video and (f.get("device_video") or (base == 4 and key in overrides_changed)):
                    lines.append(Enforcer.flow_destroy(key, device=True))
                    marks.append((f, {"device_video": False}))
                continue
            if (self.a.classifier != "none" or explicit or previous_flow.get("t_mark")) and (
                    mark != previous or key in overrides_changed or (refresh_due and (tin != 2 or f.get("t_mark")))):
                lines.extend((Enforcer.flow_destroy(key), Enforcer.flow_element(key, mark, ttl)))
                marks.append((f, {"t_mark": now, "mark": mark}))
        if lines:
            try:
                self.enf.nft_batch(lines)
            except Exception as e:
                events.append(("nft_error", {"err": str(e)[:200]}))
                return False, set(), False, events[-1:]
            for f, updates in marks:
                f.update(updates)
        for key, (tin, capdem, since, rt_video) in decisions.items():
            if key in stale:
                continue
            item = inputs[key]
            f, base, explicit, demoted = item
            if base == 4 or "capdem" in f:
                f.update(capdem=capdem, over_since=since, rt_video=rt_video)
            if key in changed:
                f.update(tin=tin, t_tin=now)
            if key in overrides_changed:
                f["override_stamp"] = overrides_changed[key]
            load = 0.0
            if base == 4 and (explicit or not demoted):
                self._promoted[key] = item
                f.setdefault("t_voice", now)
                if tin in (3, 4):
                    load = max(0.0, f.get("rate", (0.0, 0.0))[1])
            else:
                self._promoted.pop(key, None)
                f.pop("t_voice", None)
            self.voice_dl += load - self._promoted_dl.pop(key, 0.0)
            if load:
                self._promoted_dl[key] = load
        self.voice_dl = max(0.0, self.voice_dl)
        return True, changed, bool(lines), events

    def _update_tins(self, now, *, inputs=None, draining=None, overrides_changed=(), voice_budget=None):
        with self.__dict__.setdefault("_tin_lock", threading.Lock()):
            if getattr(self, "fsm", None) == "SAFE":
                return False, set(), False, []
            self.__dict__.setdefault("_promoted", {})
            self.__dict__.setdefault("_promoted_dl", {})
            self.__dict__.setdefault("voice_dl", 0.0)
            self.__dict__.setdefault("vid_on", False)
            if draining is not None:
                # Expiry takes the tin lock before flock, so live entries stay
                # live through the commit. Keep stale marks for key reuse.
                with self.flock:
                    live = {key: item for key, item in self._promoted.items()
                            if self.flows.get(key) is item[0]}
                for key in self._promoted.keys() - live.keys():
                    self.voice_dl = max(0.0, self.voice_dl - self._promoted_dl.pop(key, 0.0))
                if voice_budget is not None and voice_budget < 1.05 * self.voice_dl:
                    return True, set(), False, []
                decisions = policy.decide_tins(live, *self._tin_rates(), draining, now, self.lim)
                result = self._commit_tins(now, live, decisions, False, ())
                if result[0]:
                    self.vid_on = draining
                    self._tin_epoch = getattr(self, "_tin_epoch", 0) + 1
                return result

        changed, marked, events = set(), False, []
        while True:
            with self._tin_lock:
                epoch, draining = getattr(self, "_tin_epoch", 0), self.vid_on
            decisions = policy.decide_tins(inputs, *self._tin_rates(), draining, now, self.lim)
            batches = iter(decisions.items())
            while batch := dict(itertools.islice(batches, CLASSIFY_BATCH_FLOWS)):
                with self._tin_lock:
                    if getattr(self, "fsm", None) == "SAFE":
                        return False, changed, marked, events
                    if epoch != getattr(self, "_tin_epoch", 0):
                        break
                    ok, moved, wrote, reports = self._commit_tins(now, inputs, batch, True, overrides_changed)
                changed.update(moved)
                marked |= wrote
                events.extend(reports)
                if not ok:
                    return False, changed, marked, events
                time.sleep(0)  # let a waiting rate tick acquire the lock between batches
            else:
                break

        # Retain expired flows' mark history until the kernel timeout for key reuse.
        for key in self._promoted.copy():
            if key not in inputs:
                with self._tin_lock:
                    item = self._promoted.get(key)
                    if item is not None and now >= item[0].get("t_mark", 0) + 30:
                        with self.flock:
                            if self.flows.get(key) is not item[0]:
                                self._promoted.pop(key)
                                self.voice_dl = max(0.0, self.voice_dl - self._promoted_dl.pop(key, 0.0))
        return True, changed, marked, events

    def _set_drain(self, now, draining, voice_budget=None):
        ok, changed, _, events = self._update_tins(now, draining=draining, voice_budget=voice_budget)
        for kind, detail in events:
            self.event(kind, **detail)
        if ok and self.vid_on == draining:
            self.event("voice_to_video" if draining else "video_to_voice", n=len(changed))
        return ok

    def voice_to_video(self, now):
        return self._set_drain(now, True)

    def video_to_voice(self, now):
        return self._set_drain(now, False)

    # ---------------------------------------------------------------- verifier window (M7)
    def window(self, t0, t1, d="dl"):
        idx = 2 if d == "dl" else 1
        s = [p for p in tuple(self.probes) if t0 <= p[0] <= t1]   # atomic snapshot (prober thread appends)
        owd = [max(p[1], p[2]) for p in s if not p[3]]
        lost = sum(p[3] for p in s)
        tp = [x[1] for x in tuple(self.ach_hist) if t0 <= x[0] <= t1]
        return {"owd": owd, "loss": lost / len(s) if s else float("nan"), "tput": sum(tp) / len(tp) if tp else None}

    # ---------------------------------------------------------------- two-phase transaction (M6)
    def start_txn(self, req, now):
        v = policy.shield_policy(req, self.lim)
        if not v.ok:
            self.event("txn_rejected", req=req, reasons=v.reasons)
            return
        cand = {LAN: req.get("rate_dl") or self.enf.rate[LAN], WAN: req.get("rate_ul") or self.enf.rate[WAN]}
        self.fsm = "VERIFYING"
        deadline = time.monotonic() + getattr(self.a, "shadow_timeout_s", SHADOW_TIMEOUT_S)
        txn = self.txn = {"stage": "SHADOW", "req": req, "cand": cand, "res": None, "deadline": deadline}

        def shadow():
            # SHADOW-CHECK (AFRO-style): apply the candidate in a scratch namespace and read it back first
            sc = (f"ip link add {LAN} type dummy && "
                  f"tc qdisc replace dev {LAN} root cake bandwidth {int(cand[LAN] * 1000)}kbit {Enforcer.DL_OPTS} "
                  f"&& tc -j qdisc show dev {LAN} root")
            if time.monotonic() >= deadline:
                txn["res"] = (None, "")
                return
            try:
                # Kill the entire scratch process group, including any ip/tc child.
                with subprocess.Popen(["unshare", "-n", "sh", "-c", sc], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, start_new_session=True) as proc:
                    try:
                        out, err = proc.communicate(timeout=max(0, deadline - time.monotonic()))
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        txn["res"] = (None, "")
                    else:
                        txn["res"] = ((None, "") if time.monotonic() >= deadline else
                                      (proc.returncode == 0 and '"cake"' in out, err[-120:]))
            except (OSError, ValueError) as ex:
                txn["res"] = (False, str(ex)[-120:])

        try:
            threading.Thread(target=shadow, daemon=True).start()
        except RuntimeError as ex:
            self.discard_txn("shadow_error", str(ex))

    def discard_txn(self, reason, error=None):
        """End verification before any candidate settings reach the live link."""
        self.txn, self.fsm = None, "STEADY"
        self.event("rollback", verdict="INSUFFICIENT_EVIDENCE", why=reason,
                   info={"reason": reason}, err=error[:200] if error else None, lkg=self.enf.lkg["hash"],
                   rolled_back=False, checkpoint_retained=True)

    def apply_txn(self, now):
        x = self.txn
        req, cand = x["req"], x["cand"]
        try:
            pre = self.window(now - self.a.health_s, now)
        except Exception as ex:
            self.discard_txn("verifier_error", str(ex))
            return
        self.event("txn_prepare", req=req, lkg=self.enf.lkg["hash"], shadow_check="ok",
                   pre={k: (len(v) if k == "owd" else v) for k, v in pre.items()})
        saved = (self.autorate, self.promote_p)
        download_apply = {}
        try:
            for d in (LAN, WAN):
                if abs(cand[d] - self.enf.rate[d]) > 1e-6:
                    decision_t = time.time() if d == LAN else None
                    timing = self.enf.set_rate(d, cand[d])
                    if d == LAN and timing:
                        download_apply = {"download_apply": {"decision_t": decision_t, **timing}}
            if "autorate" in req:
                self.autorate = bool(req["autorate"])
            if req.get("promote_p") is not None:
                self.promote_p = float(req["promote_p"])
            bad = self.enf.verify_applied(cand)
        except Exception as e:
            bad = [("apply", str(e)[:120])]
        self.est["dl"].rate, self.est["ul"].rate = self.enf.rate[LAN], self.enf.rate[WAN]
        self.event("txn_applied", readback_mismatch=bad, **download_apply)
        x.update(stage="HEALTH", t=time.time(), pre=pre, saved=saved, bad=bad)

    def txn_health(self, txn, now):
        try:
            post = self.window(txn["t"] + 0.3, now)
            verdict, info = verifier.verdict(txn["pre"], post)
        except Exception as ex:
            return "INSUFFICIENT_EVIDENCE", {"reason": "verifier_error", "error": str(ex)[:200]}
        # The verifier's numeric API reports sparse samples as NEUTRAL with a reason.
        # Only a measured NEUTRAL is eligible to commit an explicit transaction.
        if info.get("reason") == "too_few_samples":
            verdict = "INSUFFICIENT_EVIDENCE"
        return verdict, info

    def finish_txn(self, now):
        x = self.txn
        if x["stage"] == "SHADOW":
            result = x["res"]
            if result is None:
                if time.monotonic() < x["deadline"]:
                    return
                result = (None, "")
            passed, error = result
            if passed:
                self.apply_txn(now)
            else:
                reason = "shadow_timeout" if passed is None else "shadow_error"
                self.discard_txn(reason, error)
            return
        if not x["bad"] and now - x["t"] < self.a.health_s:
            # early exit: probe blackout or severe regression is visible long before the window ends
            if now - x["t"] < 1.5:
                return
            v, info = self.txn_health(x, now)
            if v != "REGRESSED":
                return
        else:
            v, info = ("REGRESSED", {"reason": "readback"}) if x["bad"] else self.txn_health(x, now)
        self.txn = None
        if v not in ("IMPROVED", "NEUTRAL"):
            t0 = time.time()
            self.autorate, self.promote_p = x["saved"]
            prio = boost_priority(-10)                      # the restore path outranks the data-plane load (nice 0)
            lkg_hash, error = None, None
            try:
                try:
                    with open(os.path.join(STATE_DIR, "heartbeat"), "w") as f:
                        f.write("%.3f ROLLBACK" % now)
                    ok, _, lkg = self.enf.rollback()
                    lkg_hash = lkg["hash"]
                finally:
                    restore_priority(prio)
            except Exception as ex:
                ok, error = False, str(ex)[:200]
            if error is None:
                self.est["dl"].rate, self.est["ul"].rate = self.enf.rate[LAN], self.enf.rate[WAN]
                self.rollbacks.append(now)
            rollback_done = time.time()
            verified, restored = ok, "previous" if ok else None
            try:
                if not ok:
                    self.enter_safe("rollback_failed")
                    verified = self._safe_verified
                    restored = "SAFE" if verified else None
            finally:
                finished = rollback_done if ok else time.time()
                self.event("rollback", verdict=v, info=info, why=info.get("reason"), ok=ok, lkg=lkg_hash, err=error,
                           detected_at=round(t0, 4), rolled_back=ok, restored=restored, verified=verified,
                           restored_at=round(finished, 4) if verified else None,
                           detect_s=round(t0 - x["t"], 3), rollback_s=round(rollback_done - t0, 3),
                           recovery_s=round(finished - t0, 3))
            if not ok:
                return
            if sum(1 for r in self.rollbacks if now - r < 600) > 3:
                self.fsm = "DEGRADED"                        # freeze at LKG
                self.autorate = False
                self.event("degraded", why=">3 rollbacks in 10 min")
            else:
                self.fsm = "STEADY"
        else:
            self.event("commit", verdict=v, info=info, lkg=self.enf.commit(self.params()))
            self.fsm = "STEADY"

    def recover_from_dashboard(self, path, now):
        # Requests are published with atomic rename. Start valid SAFE requests
        # even when a grant is holding the lock used to acknowledge requests.
        request = _read_recovery(path)
        record = owner.read()
        if (request and request.get("action") == "safe_reset"
                and _recovery_epoch_valid(request, record, now)
                and request != getattr(self, "_applied_safe_request", None)):
            self.enter_safe("dashboard_requested")
            self._applied_safe_request = request

        with grant_lock(STATE_DIR, blocking=False) as acquired:
            if not acquired:
                return
            current = _read_recovery(path)
            if current is None or current != request:
                return
            action = request.get("action")
            lkg = self.enf.lkg if action == "rollback" else None
            if not _recovery_epoch_valid(request, owner.read(), now):
                rejected = "stale_dashboard_request"
            elif action == "rollback" and (self.fsm == "SAFE" or not lkg or request.get("lkg_hash") != lkg["hash"]):
                rejected = "checkpoint_unavailable_or_changed"
            elif action not in ("rollback", "safe_reset"):
                rejected = "checkpoint_unavailable_or_changed"
            else:
                rejected = None
            try:
                revision = request.get("supersedes_policy")
                policy_path = os.path.join(STATE_DIR, "txn_request.json")
                if not rejected and revision is not None and owner.file_revision(policy_path) == revision:
                    os.unlink(policy_path)
                os.unlink(path)
            except OSError:
                return
        if rejected:
            self.event("recovery_rejected", why=rejected)
            return
        if action == "safe_reset":
            return
        self.txn = self._pending_cut = None
        try:
            ok, _, restored = self.enf.rollback()
            if ok:
                self.autorate = restored["params"]["autorate"]
                self.promote_p = restored["params"]["promote_p"]
                self.est["dl"].rate, self.est["ul"].rate = self.enf.rate[LAN], self.enf.rate[WAN]
                self.fsm = "STEADY"
        except _enf_mod.KERNEL_ERRORS:
            ok = False
        self.event("manual_rollback", lkg=lkg["hash"], verified=ok, why="dashboard_requested")
        if not ok:
            self.enter_safe("manual_rollback_failed")

    def enter_safe(self, why):
        # Closing the gate makes any in-flight grant or classifier mark inert.
        # Neither the grants lock nor the classifier lock may delay kernel SAFE.
        self.fsm, self.autorate, self.txn, self.vid_on = "SAFE", False, None, False
        self._pending_cut = None
        self.enf.latched = True
        # Signal the admission latch on an already-open descriptor. Failure
        # must never prevent the attempt to close the kernel gate.
        latch_error = None
        if self._safe_latch_fd is not None:
            try:
                owner.latch_safe(self._safe_latch_fd)
            except OSError as ex:
                latch_error = ex
        tin_lock = self.__dict__.setdefault("_tin_lock", threading.Lock())
        acquired = tin_lock.acquire(blocking=False)
        try:
            result = safe_state(self.a.safe_dl, self.a.safe_ul)
        finally:
            if acquired:
                tin_lock.release()
        if latch_error:
            self.event("safe_latch_error", why=str(latch_error)[:200])
        self._safe_verified = bool(result and result["verified"])
        self._safe_check_at = time.monotonic() + 2
        self.event("safe_state", why=why, verified=self._safe_verified)
        if self._hb_fd is not None and self._calm_fsm is None:
            self._publish_heartbeat(time.time())
        self._safe_mark_cleanup = True
        self._clear_safe_marks()

    def _clear_safe_marks(self):
        lock = self.__dict__.setdefault("_tin_lock", threading.Lock())
        if lock.acquire(blocking=False):
            try:
                self.vid_on = False
                self._promoted, self._promoted_dl, self.voice_dl = {}, {}, 0.0
                self._safe_mark_cleanup = False
            finally:
                lock.release()

    def maintain_safe(self):
        if getattr(self, "_safe_mark_cleanup", False):
            self._clear_safe_marks()
        if time.monotonic() < self._safe_check_at:
            return
        dl, ul = self.a.safe_dl, self.a.safe_ul
        if not self._safe_verified or not _enf_mod.check_safe(dl, ul)["verified"]:
            self._safe_verified = safe_state(dl, ul)["verified"]
            self.event("safe_state", why="repair", verified=self._safe_verified)
        self._safe_check_at = time.monotonic() + 2

    def _has_rt_candidate(self, t0):
        """a UDP flow whose verdict can still change soon: young, or with evidence accumulating (towards promotion or
        demotion). Anything else, including a long one-way stream, waits for the guard poll."""
        with self.flock:
            for f in self.flows.values():
                if (f.get("proto") != "udp" or f["ovr"] is not None or t0 - f.get("seen", f["t0"]) >= 5.0
                        or f["key"][4] in CALL_PORTS or f["key"][4] in GAME_PORTS):
                    continue
                st = f.get("rt", {})
                if f.get("rt_on"):
                    if st.get("hi") or st.get("lo"):
                        return True
                elif t0 - f["t0"] < 12.0 or st.get("qual"):
                    return True
        return False

    def poll_due(self, t0, last_poll):
        """conntrack accounting cadence: 1 s while a flow still collects the bins its classifier/collector needs
        (ML / hybrid / --collect) or a UDP candidate is active in heur; otherwise only every GUARD_POLL_S."""
        if t0 - last_poll >= GUARD_POLL_S:
            return True
        if self.a.classifier in ("ml", "hybrid") or self.raw is not None:
            with self.flock:
                if any(len(f["bins"]) < NEED_BINS and t0 - f.get("seen", f["t0"]) < 5.0 for f in self.flows.values()):
                    return True
        if self.a.classifier == "heur":
            return self._has_rt_candidate(t0)
        return False

    def slow_period(self, t0, last_poll, woken):
        """seconds until the slow loop must run again by itself. 1 s while anything can still change a verdict (a poll just
        landed, a flow is new, a wake-up, ML bins, UDP candidate, collection). A settled flow table is event-driven: the only
        timers left are the guard poll (GUARD_POLL_S) and the 10 s mark refresh; sniffer and SIGUSR1 wake at once."""
        if woken or self.raw is not None:
            return 1.0
        with self.flock:
            if any(t0 - f["t0"] < 3.0 for f in self.flows.values()):
                return 1.0
            if self.a.classifier in ("ml", "hybrid") and any(
                    len(f["bins"]) < NEED_BINS and t0 - f.get("seen", f["t0"]) < 5.0
                    for f in self.flows.values()):
                return 1.0                                   # bins are 1 s conntrack deltas: a timer by nature
        if self.a.classifier == "heur" and self._has_rt_candidate(t0):
            return 1.0
        until = [o.get("until", 0.0) - t0 for o in tuple(self._ovr_cache[1].values()) if isinstance(o, dict)]
        until = [u for u in until if u > 0]                  # an override that is about to expire reverts at once
        return min([GUARD_POLL_S] + [u + 0.05 for u in until])

    def slow_loop(self):
        """observe + classify + mark, off the fast control loop. Runs when a flow is new / an override arrives (wake), every
        second while ML flows still collect bins, otherwise only at the guard poll: a settled table costs no per-second pass"""
        background_thread()
        name_thread("halo-slow")
        last_poll = 0.0
        while not self.stop:
            t0, c0 = time.time(), time.thread_time()
            woken = self.wake.is_set()
            self.wake.clear()
            try:
                if not self.debug_no_ctpoll and self.poll_due(t0, last_poll) and not (woken and t0 - last_poll < 0.5):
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
        """decide whether the control path must run at the full rate (see halo/probe_gov.py)"""
        gov, hot = self.gov, False
        for d in ("dl", "ul"):
            e = self.est[d]
            peak[d] = decay_peak(peak[d], ach[d], dt)
            if e.state != "STEADY" and not (e.state == "PROBING_UP" and e.rate >= 0.999 * e.p.r_max):
                hot = True                                   # INIT / DEGRADED / DRAIN / still climbing
            elif e.bloat(now) or now - self.last_action[d] < 3.0:
                hot = True
            elif (e.rate < 0.999 * e.p.r_max and ach[d] >= 0.9 * e.p.load_thresh * e.rate
                  and now >= e.t_hold_until - 0.5):
                hot = True                                   # about to probe upwards
            elif collapsed(ach[d], e.rate, peak[d], e.p.collapse):
                hot = True                                   # the arrival rate fell away: possible capacity loss
            elif SAT_FRAC > 0 and ach[d] >= SAT_FRAC * e.rate:
                hot = True                                   # shaper saturated: a capacity drop would show as delay at once
        if self.txn is not None or self.fsm == "VERIFYING":
            hot = True               # (fsm "ADAPTING" is sticky after a rate change and is covered by the estimator states)
        if hot:
            was_quiet = not gov.is_fast(now)
            gov.force(now)
            if was_quiet:
                self.nudge_prober()

    # ---------------------------------------------------------------- in-process C sentinel (calm mode)
    def sent_params(self, now, ach, peak):
        """calm-mode inputs for the C thread: the same thresholds the Python governor / estimators use"""
        g, e1, e2 = self.gov, self.est["dl"], self.est["ul"]
        p = _sentinel.Params()
        p.tick_s, p.probe_s, p.thresh_ms, p.late_s = g.quiet_tick, 1.0 / g.quiet_hz, e1.p.thresh_ms, 0.4
        p.confirm_win, p.confirm_n, p.base_alpha, p.peak_tau = CONFIRM_WIN, CONFIRM_N, e1.p.base_alpha, 2.0
        p.gate_s, p.ewma_alpha_ref, p.ewma_dt_ref = _sentinel.GATE_S, 0.6, 0.1
        p.load_thresh, p.collapse, p.rr = e1.p.load_thresh, e1.p.collapse, self._rr
        p.sat_frac = SAT_FRAC
        for i, (d, e) in enumerate((("dl", e1), ("ul", e2))):
            p.rate[i], p.rmax[i], p.c_est[i], p.hold_until[i] = e.rate, e.p.r_max, e.c_est, e.t_hold_until
            p.ach[i], p.peak[i], p.last_delta[i] = ach[d], peak[d], e.last_delta
            p.st[i].value = e.state.encode()[:15]
        for ri, b in e2.base.items():                       # "ul" estimator = sender->reflector direction
            if 0 <= ri < _sentinel.MAXR:
                p.base_ul[ri], p.has_base_ul[ri] = b, 1
        for ri, b in e1.base.items():
            if 0 <= ri < _sentinel.MAXR:
                p.base_dl[ri], p.has_base_dl[ri] = b, 1
        p.fsm = self.fsm.encode()[:15]
        return p

    def sent_collect(self, now, ach, peak, calm=True):
        """replay what the C thread observed since the last call (probe samples -> estimators, ach samples -> histories,
        telemetry text -> file) and return its alert code (0 = none)"""
        sent, gov = self.sent, self.gov
        alert = sent.ack_alert()
        for kind, t, a, b, ri in sent.drain():
            if kind == _sentinel.EV_PROBE:
                self._probe_reply(ri, t, a, b, a + b)
            elif kind == _sentinel.EV_LOST:
                self.probes.append((t, float("nan"), float("nan"), 1))
                gov.late(t)
                if self.probe_metrics is not None:
                    self.probe_metrics.timeout(t - a / 1000)  # EV_LOST carries send age in ms
            elif kind == _sentinel.EV_ACH:
                self.est["dl"].ach_hist.append((t, a))
                self.est["ul"].ach_hist.append((t, b))
                self.ach_hist.append((t, a))
            elif kind == _sentinel.EV_LATE:
                d = "dl" if self.est["dl"].last_delta >= self.est["ul"].last_delta else "ul"
                self.est[d].on_late(t, a)
                gov.late(t)
            elif kind == _sentinel.EV_BURST:
                gov.n_burst += 1
            elif kind == _sentinel.EV_FAST:
                gov.n_fast += 1
                gov.force(t)
        if not calm:                                         # FAST mode: Python counts bytes and writes telemetry itself
            return alert, None, None
        st = sent.state()
        ach["dl"], ach["ul"], peak["dl"], peak["ul"] = st.ach[0], st.ach[1], st.peak[0], st.peak[1]
        txt = sent.telemetry()
        if txt:
            self.tel.write(txt)
        if alert:
            nm = _sentinel.ALERTS.get(alert, alert)
            self.n_sent_alerts[nm] = self.n_sent_alerts.get(nm, 0) + 1
            self.event("sent_alert", why=nm, ach_dl=round(ach["dl"], 2), ach_ul=round(ach["ul"], 2))
            if alert in (_sentinel.AL_COLLAPSE, _sentinel.AL_PROBEUP):
                gov.force(now)
        return alert, (st.rx, st.tx), st.t_counters

    def sent_failed(self, why):
        """the C thread reported an error: pure-Python path (full-rate prober thread) from now on"""
        self.event("sentinel", msg="%s: pure-Python calm path from now on" % why)
        try:
            self.sent.stop()
        except Exception:
            pass
        self.sent = None
        threading.Thread(target=self.prober, daemon=True).start()

    def _maybe_leave_drain(self, now):
        if not getattr(self, "vid_on", False) or self.fsm == "SAFE":
            return
        e = self.est["dl"]
        if not self.autorate:
            self._try_drain(now, False)
        elif e.state != "DRAIN":
            budget = e.rate * self.lim.voice_share
            if budget >= 1.05 * getattr(self, "voice_dl", 0.0):
                self._try_drain(now, False, voice_budget=budget)

    def _try_drain(self, now, draining, voice_budget=None):
        if self._set_drain(now, draining, voice_budget):
            self._drain_failures = 0
            return True
        self._drain_failures = getattr(self, "_drain_failures", 0) + 1
        if self._drain_failures >= DRAIN_MARK_ATTEMPTS:
            self.enter_safe("drain_marks_failed")
        return False

    def _rate_step(self, d, now, ach):
        # Routine autorate applies shielded changes directly. Explicit policy
        # transactions use shadow validation and a health window before commit.
        if self.fsm == "SAFE":
            return
        e = self.est[d]
        old = e.rate
        pending = getattr(self, "_pending_cut", None) if d == "dl" else None
        if pending is not None:
            v, why, decision_t = pending
        else:
            new, why = e.tick(now, ach)
            if d == "dl":
                self._maybe_leave_drain(now)
                if self.fsm == "SAFE":
                    return
            if why in ("bloat_unconfirmed", "burst_at_capacity"):
                return
            if why == "reflectors_lost_hold_rate":
                self.event("estimator_degraded", dir=d)
            if new is None:
                return
            bloat_cut = why in ("bloat_fast_down", "drain_refine")
            lo, hi = (self.lim.r_min_dl, self.lim.r_max_dl) if d == "dl" else (self.lim.r_min_ul, self.lim.r_max_ul)
            if d == "dl" and bloat_cut and getattr(self, "voice_dl", 0.0) > 0:
                lo = policy.voice_floor(lo, self.voice_dl, e.c_est, self.lim, self.lim.video_share)
            reopening = why in ("drain_reopen", "settle_at_margin")   # W01: staged reopen after a severe collapse
            v = policy.shield_rate(new, old, lo, hi, self.lim, bloat_cut or reopening,
                                   now - self.last_action[d], restore_to=new if reopening else None,
                                   probe=(why == "slow_up"))
            if not v.ok:
                e.rate = old
                return
            decision_t = time.time() if d == "dl" else None
        if d == "dl" and (pending is not None or (
                why in ("bloat_fast_down", "drain_refine") and not getattr(self, "vid_on", False))):
            e.rate = old
            self._pending_cut = (v, why, decision_t)
            if not self._try_drain(now, True):
                return
            self._pending_cut = None
        e.rate = v.value
        try:
            timing = self.enf.set_rate(self.dev[d], v.value)
        except Exception as ex:
            self.event("tc_error", err=str(ex)[:200])
            self.enter_safe("tc_failed")
            return
        self.last_action[d] = now
        self.fsm = "ADAPTING" if e.state in ("DRAIN", "PROBING_UP") else "STEADY"
        self.event("rate", dir=d, old=round(old, 3), new=v.value, why=why, c_est=round(e.c_est, 3),
                   ach=round(ach, 3), shield=v.reasons, **({"decision_t": decision_t, **timing} if timing else {}))

    def run(self):
        deadline = time.monotonic() + 5
        fd = owner.acquire()
        while fd is None and time.monotonic() < deadline:
            time.sleep(0.05)
            fd = owner.acquire()
        if fd is None:
            raise RuntimeError("controller could not acquire owner.lock")
        self._owner_fd = fd                        # released by close() (or by process exit), after the C thread stopped
        owner.publish(fd, time.time())
        try:
            os.unlink(os.path.join(STATE_DIR, "heartbeat"))
        except FileNotFoundError:
            pass
        if self.probe_metrics is not None:
            try:
                self.probe_metrics.path.unlink()
            except OSError:
                pass
        self._install()
        self._run()

    def _publish_heartbeat(self, now):
        msg = ("%.3f %s" % (now, self.fsm)).encode()
        try:
            if os.pwrite(self._hb_fd, msg, 0) != len(msg):
                raise OSError("short heartbeat write")
            os.ftruncate(self._hb_fd, len(msg))
        except OSError as ex:
            self.event("heartbeat_error", why=str(ex)[:200])
            return False
        return True

    def _run(self):
        rate_loop_thread()
        name_thread("halo-main")
        a = self.a
        if a.classifier != "none" or a.collect:
            nflog = open_ipv4_samples()
            try:
                mon = open_mirror(MON)
            except OSError:
                nflog.close()
                raise
            threading.Thread(target=self.sniffer, args=(nflog, mon), daemon=True).start()
            threading.Thread(target=self.slow_loop, daemon=True).start()
        # persistent fds + pread: the 10 Hz loop does no open/close (sysfs counters, heartbeat) - on the emulated
        # gateway every syscall and every wakeup shows up in the controller's CPU time
        fds = {p: os.open("/sys/class/net/%s/statistics/%s" % (WAN, p), os.O_RDONLY) for p in ("rx_bytes", "tx_bytes")}
        rd = lambda p: int(os.pread(fds[p], 32, 0))
        last_b, last_t = (rd("rx_bytes"), rd("tx_bytes")), time.time()
        with open(os.path.join(STATE_DIR, "ctl.pid"), "w") as f:
            f.write(str(os.getpid()))
        try:
            signal.signal(signal.SIGUSR1, self._on_usr1)
            signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        except ValueError:
            pass
        hb = os.path.join(STATE_DIR, "heartbeat")
        if not a.reflectors:
            self.event("sentinel", msg="disabled: no active probe reflectors configured")
        elif getattr(a, "sentinel", 0) and self.gov.enabled:
            self.sent = _sentinel.Sentinel.load(a.reflectors, WAN, hb, path=getattr(a, "sentinel_lib", None) or None,
                                                log=lambda m: self.event("sentinel", msg=m))
            if self.sent is not None:
                self.event("sentinel", msg="C calm-mode thread loaded")
        else:
            self.event("sentinel", msg="disabled (--sentinel 0 or adaptive probing off): pure-Python calm path")
        sent = self.sent
        if sent is not None:
            sent.set_fast(1.0 / self.gov.fast_hz, 0.4)      # the C thread probes at the full rate until the governor says calm
        elif a.reflectors:
            threading.Thread(target=self.prober, daemon=True).start()
        ach = {"dl": 0.0, "ul": 0.0}
        if not a.reflectors and getattr(a, "rtt_reflectors", None):
            self._start_rtt_prober(ach)
        self.ach_hist = deque(maxlen=600)
        self.host_rate = {}
        req_f = os.path.join(STATE_DIR, "txn_request.json")
        recovery_f = os.path.join(STATE_DIR, "recovery_request.json")
        t_flush, n_tick, t_gov = 0.0, 0, time.time()
        t_heavy = 0.0
        gov = self.gov
        peak = {"dl": 0.0, "ul": 0.0}
        with open(hb, "w") as f:
            f.write("%.3f STARTING" % time.time())
        self._hb_fd = os.open(hb, os.O_WRONLY)
        self._safe_latch_fd = owner.open_safe_latch(STATE_DIR)
        self.enf.open_gate()
        while not self.stop:
            # event-driven: the tick length follows the governor (a.tick when active, quiet_tick when calm) and a prober
            # alert (kick) ends the wait at once, but never before 50 ms of byte counters have accumulated
            if self._calm_fsm is not None:
                # calm mode: the C thread probes, counts bytes, writes telemetry + heartbeat and watches for the delay /
                # late / collapse / probe-up signals; this thread sleeps until an alert or its sync tick (liveness bump)
                r = select.select([sent.efd, self._mwake[0]], [], [], _sentinel.SYNC_S)[0]
                sent.bump()                                 # liveness: the heartbeat is gated on this counter
                now = time.time()
                if not r and now - t_heavy < _sentinel.HEAVY_S:
                    continue                                # light wake-up: nothing happened, nothing to replay yet
                t_heavy = now
                if self._mwake[0] in r:
                    try:
                        self._mwake[0].recv(64)
                    except OSError:
                        pass
                alert, last_b, last_t = self.sent_collect(now, ach, peak)
                dt = 0.0
                if alert:
                    self._calm_fsm = None                   # the C thread switched itself to full-rate probing
                    if alert == _sentinel.AL_ERROR:
                        self.sent_failed("C thread reported an error")
                        sent = None
                n_tick += 1
            else:
                self.kick.wait(gov.tick_period(time.time()))
                if self.kick.is_set():
                    self.kick.clear()
                    if time.time() - last_t < 0.05:
                        time.sleep(0.05 - (time.time() - last_t))
                now = time.time()
                b = (rd("rx_bytes"), rd("tx_bytes"))
                dt = now - last_t
                inst = {"dl": (b[0] - last_b[0]) * 8 / dt / 1e6, "ul": (b[1] - last_b[1]) * 8 / dt / 1e6}
                last_b, last_t = b, now
                al = ewma_alpha(dt)
                for d in ("dl", "ul"):
                    ach[d] += al * (inst[d] - ach[d])             # ~200 ms EWMA (alpha follows the tick length)
                self.ach_hist.append((now, ach["dl"]))
                n_tick += 1
                if sent is not None:                        # full-rate probe samples of the C thread -> estimators
                    if self.sent_collect(now, ach, peak, calm=False)[0] == _sentinel.AL_ERROR:
                        self.sent_failed("C thread reported an error")
                        sent = None
            if os.path.exists(recovery_f):
                self.recover_from_dashboard(recovery_f, now)
            if ((self._calm_fsm is not None or n_tick % 3 == 0) and self.txn is None and self.fsm in ("STEADY", "ADAPTING")
                    and getattr(self, "_pending_cut", None) is None and os.path.exists(req_f)):   # 0.3 s
                req = None
                with grant_lock(STATE_DIR, blocking=False) as acquired:
                    if acquired and not os.path.exists(recovery_f) and os.path.exists(req_f):
                        try:
                            with open(req_f) as f:
                                req = json.load(f)
                        finally:
                            os.remove(req_f)
                if req is not None:
                    self.start_txn(req, now)
            if self.txn is not None:
                self.finish_txn(now)
            if self.fsm == "SAFE":
                self.maintain_safe()
            elif self.autorate and self.txn is None and self.fsm != "DEGRADED":
                if getattr(self, "_pending_cut", None) is None:
                    self.many_flows_cap(now)
                for d in ("dl", "ul"):
                    if self.fsm == "SAFE":
                        break
                    self._rate_step(d, now, ach[d])
            elif not self.autorate and self.txn is None:
                self._pending_cut = None
                self._maybe_leave_drain(now)

            e1, e2 = self.est["dl"], self.est["ul"]
            if gov.enabled:
                self.govern(now, ach, peak, dt)
            promote = gov.is_fast(now) or self.txn is not None
            if self._calm_fsm is not None and (promote or self._calm_fsm != self.fsm):
                sent.set_fast(1.0 / gov.fast_hz, 0.4, promote)
                self._calm_fsm = None
                alert, last_b, last_t = self.sent_collect(now, ach, peak)
                if alert == _sentinel.AL_ERROR:
                    self.sent_failed("C thread reported an error")
                    sent = None
            self.n_tick += 1
            self.n_tick_fast += gov.is_fast(now)
            if (self._calm_fsm is None and self.socks and not gov.is_fast(now)
                    and now - self._calm_sent >= 1.0 / gov.quiet_hz - 0.5 * gov.quiet_tick):
                self._calm_sent = now                   # calm mode: this tick carries the (low-rate) probe
                self.send_probe(self._rr % len(self.socks))
                self._rr += 1
            if now - t_gov >= 10.0:
                t_gov = now
                self.event("gov", probes=self.n_probe, ticks=self.n_tick, ticks_full=self.n_tick_fast,
                           bursts=gov.n_burst, to_full=gov.n_fast, sentinel=sent is not None, sent_alerts=self.n_sent_alerts,
                           cpu_main=round(time.thread_time(), 2), cpu_slow=round(self.cpu_slow, 2), cpu_poll=round(self.cpu_poll, 2),
                           slow_runs=self.n_slow, slow_polls=self.n_slow_poll,
                           ct_in_c=sent is not None and not getattr(self, "_ct_c_broken", False))
            heartbeat_written = False
            if self._calm_fsm is None:
                self.tel.write("%.3f,%.3f,%.3f,%.3f,%.3f,%s,%s,%.3f,%.3f,%.2f,%.2f,%d,%d,%s\n" % (
                    now, e1.rate, e2.rate, e1.c_est, e2.c_est, e1.state, e2.state, ach["dl"], ach["ul"],
                    e1.last_delta, e2.last_delta, e1.bloat(now), e2.bloat(now), self.fsm))
                heartbeat_written = self._publish_heartbeat(time.time())
            if now - t_flush >= 1.0:                       # telemetry is block-buffered, flushed once a second
                self.tel.flush()
                t_flush = now
            if (sent is not None and heartbeat_written and gov.enabled and not self.stop and self.txn is None
                    and self.fsm != "VERIFYING" and not gov.is_fast(time.time())):
                # calm: hand the probing / byte counting / telemetry / heartbeat to the C thread
                sent.arm(self.sent_params(now, ach, peak))
                sent.bump()
                self._calm_fsm, t_heavy = self.fsm, time.time()
            if self.probe_metrics is not None:
                self.probe_metrics.publish()

    def close(self):
        """clean shutdown (SIGTERM -> KeyboardInterrupt in the main loop): stop the C thread (the heartbeat stops with it),
        flush the telemetry"""
        self.stop = True
        if self.sent is not None:
            try:
                self.sent.stop()
            except Exception:
                pass
            self.sent = None
        if self._hb_fd is not None:
            os.close(self._hb_fd)
            self._hb_fd = None
        if self._safe_latch_fd is not None:
            os.close(self._safe_latch_fd)
            self._safe_latch_fd = None
        try:
            self.tel.flush()
        except Exception:
            pass
        if self._owner_fd is not None:
            with self._tin_lock:
                self.enf.latched = True             # join any in-flight mark write before releasing ownership
                fd, self._owner_fd = self._owner_fd, None
                os.close(fd)


def main(*, enforcer_factory=Enforcer):
    p = argparse.ArgumentParser()
    p.add_argument("--plan-dl", type=float, default=100.0, dest="plan_dl")
    p.add_argument("--plan-ul", type=float, default=20.0, dest="plan_ul")
    p.add_argument("--rmin-dl", type=float, default=2.0, dest="rmin_dl")
    p.add_argument("--rmin-ul", type=float, default=0.5, dest="rmin_ul")
    p.add_argument("--safe-dl", type=float, default=8.0, dest="safe_dl")
    p.add_argument("--safe-ul", type=float, default=1.6, dest="safe_ul")
    p.add_argument("--autorate", type=int, default=1)
    p.add_argument("--classifier", choices=["none", "heur", "ml", "hybrid"], default="none")
    p.add_argument("--model", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "model.pkl"))
    p.add_argument("--collect", action="store_true")
    p.add_argument("--promote-p", type=float, default=0.9, dest="promote_p")
    p.add_argument("--voice-envelope", type=float, default=6.0, dest="voice_envelope")
    p.add_argument("--reflectors", nargs="*", default=["10.9.0.3", "10.9.0.4", "10.9.0.5", "fd00:9::6"],
                   help="HALO UDP timestamp reflectors. Pass the flag without addresses to disable active probes.")
    p.add_argument("--rtt-reflectors", nargs="*", default=[], dest="rtt_reflectors",
                   help="public hosts for ICMP round-trip probes, used only when --reflectors is empty (live gateway)")
    p.add_argument("--rtt-hz", type=float, default=_rtt_probe.DEFAULT_HZ, dest="rtt_hz")
    p.add_argument("--rtt-thresh", type=float, default=_rtt_probe.DEFAULT_THRESH_MS, dest="rtt_thresh",
                   help="excess round-trip delay (ms) that counts as a queue in --rtt-reflectors mode (start value)")
    p.add_argument("--rtt-calibrate", type=int, default=1, choices=[0, 1], dest="rtt_calibrate",
                   help="recalibrate the RTT queue threshold from idle jitter (p99 + 5 ms, 15..60 ms)")
    p.add_argument("--probe-hz", type=float, default=20.0, dest="probe_hz")
    p.add_argument("--tick", type=float, default=0.1)
    p.add_argument("--quiet-probe-hz", type=float, default=2.0, dest="quiet_probe_hz",
                   help="probe rate while the link is calm (no delay signal, estimators STEADY); --probe-hz otherwise. "
                        "Set equal to --probe-hz (and --quiet-tick to --tick) to disable adaptive probing")
    p.add_argument("--quiet-tick", type=float, default=0.25, dest="quiet_tick")
    p.add_argument("--sentinel", type=int, default=1, choices=[0, 1],
                   help="1: calm mode runs in the in-process C thread (halo/libhalo_sentinel.so, build with `make`); falls back to the "
                        "pure-Python calm path if the library cannot be loaded. 0: always pure Python")
    p.add_argument("--sentinel-lib", default="", dest="sentinel_lib", help="path of the sentinel shared library (default halo/libhalo_sentinel.so)")
    p.add_argument("--health-s", type=float, default=5.0, dest="health_s")
    p.add_argument("--shadow-timeout-s", type=float, default=SHADOW_TIMEOUT_S,
                   help="deadline in seconds for the explicit-policy scratch check")
    p.add_argument("--out", default="/tmp/halo_ctl")
    p.add_argument("--nice", type=int, default=10,
                   help="control plane runs below the data plane (ksoftirqd = nice 0) so it can never starve forwarding")
    a = p.parse_args()
    if not math.isfinite(a.shadow_timeout_s) or a.shadow_timeout_s <= 0:
        p.error("--shadow-timeout-s must be finite and greater than zero")
    if a.nice:
        os.nice(a.nice)
    c = Ctl(a, enforcer_factory=enforcer_factory)
    try:
        c.run()
    except KeyboardInterrupt:
        pass
    finally:
        c.close()


if __name__ == "__main__":
    main()
