"""M6 - Enforcer: open, inspectable enforcement with Linux tc (CAKE) + nftables.

  download : CAKE on the gateway LAN egress, after reverse NAT and nft marking
  upload   : CAKE on the gateway WAN egress
  tin      : CAKE `fwmark 0x0f` -> 1 Bulk, 2 Best Effort, 3 Video, 4 Voice  (diffserv4)
  marks    : nftables `inet` table (IPv4 + IPv6): per-flow maps written by the classifier,
             per-device override maps, and intent sets whose elements EXPIRE IN THE KERNEL.
Two-phase transaction: checkpoint(LKG) -> apply -> read-back -> health window -> commit | rollback.
`nft -f` is atomic; `tc` is not, so read-back + rollback covers it.
"""
import contextlib, ctypes, errno, fcntl, hashlib, ipaddress, json, math, os, re, socket, struct, subprocess, threading, time

from halo import owner

from halo.nflog import IPV4_SAMPLE_GROUP

DEFAULT_PAIR = ("lan0", "wan0")


def interface_names():
    pair = tuple(os.environ.get(key, default) for key, default in zip(("HALO_LAN", "HALO_WAN"), DEFAULT_PAIR))
    # These names are interpolated into tc commands and quoted nft ifname expressions.
    if any(not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", name) for name in pair):
        raise ValueError("invalid HALO_LAN or HALO_WAN interface name")
    if pair[0] == pair[1] or "mon0" in pair:
        raise ValueError("HALO_LAN and HALO_WAN must be distinct from each other and mon0")
    return pair


LAN, WAN = interface_names()
MON, IFB = "mon0", "ifb4wan0"
STATE_DIR = os.environ.get("HALO_STATE", "/run/halo")
SAMPLE_PKTS = 16                    # headers of the first N packets of each flow go to the observer
# lease boost budget per leased device, kbytes/s: udp (a call needs ~190 kB/s down / 125 up)
LEASE_UDP_DL, LEASE_UDP_UL, LEASE_BURST_KB = 500, 250, 25
LEASE_MIN_AVGPKT = 100              # ACK-only direction (bulk QUIC) must not enter Voice
# Reserve one second of the requested TTL when the request is longer than one second.
LEASE_TTL_MARGIN_S = 1
EXPLICIT_VIDEO_MARK = 0x203
CAPPED_BE_MARK = 0x202

NFT_TABLE = """
table inet halo {
  map flow4 { type inet_proto . ipv4_addr . inet_service . ipv4_addr . inet_service : mark; flags timeout; size 65535; }
  map flow6 { type inet_proto . ipv6_addr . inet_service . ipv6_addr . inet_service : mark; flags timeout; size 65535; }
  map dev4  { type ipv4_addr : mark; flags timeout; size 1024; }
  map dev6  { type ipv6_addr : mark; flags timeout; size 1024; }
  map flow_dev4 { type inet_proto . ipv4_addr . inet_service . ipv4_addr . inet_service : mark; flags timeout; size 65535; }
  map flow_dev6 { type inet_proto . ipv6_addr . inet_service . ipv6_addr . inet_service : mark; flags timeout; size 65535; }
  set intent_mac { type ether_addr; flags timeout; size 64; }
  set intent_v4  { type ipv4_addr;  flags timeout; size 256; }
  set intent_v6  { type ipv6_addr;  flags timeout; size 256; }
  map gate { type mark : verdict; }
  chain marks {
    iifname "%(lan)s" meta mark set meta l4proto . ip  saddr . th sport . ip  daddr . th dport map @flow4
    iifname "%(lan)s" meta mark set meta l4proto . ip6 saddr . th sport . ip6 daddr . th dport map @flow6
    oifname "%(lan)s" meta mark set meta l4proto . ip  daddr . th dport . ip  saddr . th sport map @flow4
    oifname "%(lan)s" meta mark set meta l4proto . ip6 daddr . th dport . ip6 saddr . th sport map @flow6
    # The device lookup takes precedence. A miss ends the rule before either
    # assignment. A second lookup can refine only a matched device Voice mark.
    iifname "%(lan)s" meta mark set ip  saddr map @dev4 meta mark 0x4 meta mark set meta l4proto . ip  saddr . th sport . ip  daddr . th dport map @flow_dev4
    iifname "%(lan)s" meta mark set ip6 saddr map @dev6 meta mark 0x4 meta mark set meta l4proto . ip6 saddr . th sport . ip6 daddr . th dport map @flow_dev6
    oifname "%(lan)s" meta mark set ip  daddr map @dev4 meta mark 0x4 meta mark set meta l4proto . ip  daddr . th dport . ip  saddr . th sport map @flow_dev4
    oifname "%(lan)s" meta mark set ip6 daddr map @dev6 meta mark 0x4 meta mark set meta l4proto . ip6 daddr . th dport . ip6 saddr . th sport map @flow_dev6
    # intent lease = a priority BUDGET, not a blank cheque: per leased device, bidirectional real-time (udp) traffic
    # (avgpkt >= LEASE_MIN_AVGPKT in both directions) is boosted to Voice up to LEASE_UDP_*. Packets over budget keep
    # the mark of their flow, so a boosted device cannot starve the other tins by opening bulk flows.
    iifname "%(lan)s" ether saddr @intent_mac meta mark != 0x3 meta mark != %(explicit_video)#x meta mark != %(capped_be)#x meta l4proto udp ct original avgpkt >= %(avg)d ct reply avgpkt >= %(avg)d meter lease_ul_u { ether saddr timeout 120s limit rate %(u_ul)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    oifname "%(lan)s" ip  daddr @intent_v4 meta mark != 0x3 meta mark != %(explicit_video)#x meta mark != %(capped_be)#x meta l4proto udp ct original avgpkt >= %(avg)d ct reply avgpkt >= %(avg)d meter lease_dl4_u { ip daddr timeout 120s limit rate %(u_dl)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    oifname "%(lan)s" ip6 daddr @intent_v6 meta mark != 0x3 meta mark != %(explicit_video)#x meta mark != %(capped_be)#x meta l4proto udp ct original avgpkt >= %(avg)d ct reply avgpkt >= %(avg)d meter lease_dl6_u { ip6 daddr timeout 120s limit rate %(u_dl)d kbytes/second burst %(burst)d kbytes } meta mark set 0x4
    meta mark %(explicit_video)#x meta mark set 0x3
    meta mark %(capped_be)#x meta mark set 0x2
    ct mark set meta mark
    # W02 (NAT): restore the conntrack mark on NAT replies before CAKE; IPv4 upload samples see the pre-SNAT tuple.
    meta nfproto ipv4 oifname "%(lan)s" ct direction reply ct status snat meta mark set ct mark
%(ipv4_samples)s
    ct packets < %(n)d meta mark set meta mark or 0x100
    accept
  }
  chain halo_forward {
    type filter hook forward priority mangle; policy accept;
%(scope)s\
    meta mark set 0x2
    meta mark vmap @gate
    # The open path has already saved and sampled before accepting. On a gate miss, save Best Effort and mirror.
    ct mark set meta mark
    ct packets < %(n)d meta mark set meta mark or 0x100
  }
}
"""


def nft_table(interfaces=None):
    """the ruleset text with the interface name, sampling threshold and lease budgets substituted"""
    lan, wan = (LAN, WAN) if interfaces is None else interfaces
    scope = ""
    if (lan, wan) != DEFAULT_PAIR:
        scope = (f'    iifname "{lan}" oifname "{wan}" goto pair_forward\n'
                 f'    iifname "{wan}" oifname "{lan}" goto pair_forward\n'
                 '  }\n  chain pair_forward {\n')
    upload = f'iifname "{lan}" oifname "{wan}" meta nfproto ipv4'
    # NFLOG's per-rule copy length ends at the ports for this exact IPv4 IHL.
    # Other uploads retain the original accept verdict without sampling post-SNAT.
    samples = [f'    {upload} ct packets < {SAMPLE_PKTS + 1} ip protocol {{ tcp, udp }} '
               f'ip frag-off & 0x1fff == 0 @nh,4,4 {ihl} ip length >= {4 * ihl + 4} '
               f'log group {IPV4_SAMPLE_GROUP} queue-threshold 1 snaplen {4 * ihl + 4} accept'
               for ihl in range(5, 16)]
    samples.append(f'    {upload} ct packets < {SAMPLE_PKTS + 1} accept')
    return NFT_TABLE % {"lan": lan, "wan": wan, "ipv4_samples": "\n".join(samples),
                        "n": SAMPLE_PKTS + 1, "explicit_video": EXPLICIT_VIDEO_MARK,
                        "capped_be": CAPPED_BE_MARK, "u_dl": LEASE_UDP_DL, "u_ul": LEASE_UDP_UL,
                        "avg": LEASE_MIN_AVGPKT, "burst": LEASE_BURST_KB, "scope": scope}


def lease_timeout(ttl):
    """Return the whole-second kernel element timeout with a one-second margin and a one-second minimum."""
    return max(1, int(ttl) - LEASE_TTL_MARGIN_S)


class CommandError(RuntimeError):
    def __init__(self, cmd, stderr):
        self.stderr = stderr.strip()
        super().__init__("cmd failed: %s\n%s" % (cmd, self.stderr))


# one SAFE apply or check has a single overall deadline: individual command timeouts alone add up when a tool hangs
SAFE_CMD_S, SAFE_ATTEMPT_S = 2.0, 4.0
_deadline = threading.local()


class CommandTimeout(RuntimeError):
    pass


@contextlib.contextmanager
def _attempt():
    """bound everything inside to SAFE_ATTEMPT_S; a nested attempt keeps the outer deadline"""
    outer = getattr(_deadline, "at", None)
    _deadline.at = time.monotonic() + SAFE_ATTEMPT_S if outer is None else outer
    try:
        yield
    finally:
        _deadline.at = outer


def _budget(limit):
    """seconds the next kernel operation may take; CommandTimeout once the attempt deadline has passed"""
    at = getattr(_deadline, "at", None)
    if at is None:
        return limit
    left = at - time.monotonic()
    if left <= 0:
        raise CommandTimeout("safe attempt deadline exceeded")
    return min(limit, left)


def sh(cmd, check=True, inp=None, timeout=5):
    try:
        r = subprocess.run(cmd, shell=isinstance(cmd, str), input=inp, capture_output=True, text=True,
                           timeout=timeout, env={**os.environ, "LC_ALL": "C"})
    except subprocess.TimeoutExpired as ex:
        raise CommandTimeout("command timed out: %s" % cmd) from ex
    if check and (r.returncode != 0 or (timeout <= SAFE_CMD_S and r.stderr)):     # safe path: any stderr is a failure
        raise CommandError(cmd, r.stderr)
    return r.stdout


_real_sh = sh


def _fast_ok():
    """in-process kernel access (libnftables / rtnetlink) only against the real shell: unit tests replace `sh` with a
    FakeKernel and must see every command, and HALO_NO_FASTPATH=1 forces the exec path (diagnostics)."""
    return sh is _real_sh and os.environ.get("HALO_NO_FASTPATH") != "1"


class NftLib:
    """nftables through libnftables.so (ctypes): no fork/exec, no libnftables load per call.
    On a 2-vCPU emulated gateway one `nft` exec costs 0.3-0.8 s under load; the in-process call a few ms."""

    def __init__(self):
        self.lock, self.ctx, self.lib, self.tried = threading.Lock(), None, None, False

    def available(self):
        if not self.tried:
            self.tried = True
            try:
                lib = ctypes.CDLL("libnftables.so.1")
                lib.nft_ctx_new.restype = ctypes.c_void_p
                lib.nft_ctx_new.argtypes = [ctypes.c_uint32]
                lib.nft_ctx_buffer_error.argtypes = [ctypes.c_void_p]
                lib.nft_run_cmd_from_buffer.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                lib.nft_ctx_get_error_buffer.restype = ctypes.c_char_p
                lib.nft_ctx_get_error_buffer.argtypes = [ctypes.c_void_p]
                ctx = lib.nft_ctx_new(0)
                if ctx:
                    lib.nft_ctx_buffer_error(ctx)
                    self.lib, self.ctx = lib, ctx
            except (OSError, AttributeError):
                self.lib = self.ctx = None
        return self.ctx is not None

    def run(self, text):
        """one nft transaction (atomic, like `nft -f -`); RuntimeError with the nft error text on failure"""
        with self.lock:
            rc = self.lib.nft_run_cmd_from_buffer(self.ctx, text.encode())
            if rc != 0:
                err = (self.lib.nft_ctx_get_error_buffer(self.ctx) or b"").decode(errors="replace")[-300:]
                raise RuntimeError("nft failed: %s" % err.strip())


NFT = NftLib()


def nft_run(text, check=True):
    """run nft commands (atomic batch): in-process libnftables, else `nft -f -`"""
    if _fast_ok() and NFT.available():
        try:
            NFT.run(text)
        except RuntimeError:
            if check:
                raise
    else:
        sh("nft -f -", inp=text, check=check)


@contextlib.contextmanager
def grant_lock(state_dir, *, blocking=True):
    """Serialize API grant changes with controller mark commits."""
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(state_dir, "grants.lock"), "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
        else:
            yield True


def override_timeout(deadline):
    """Round down to nftables' timeout resolution."""
    ms = math.floor((deadline - time.time()) * 1000)
    return f"{ms}ms" if ms > 0 else None


def _timeout(ttl):
    return ttl if isinstance(ttl, str) else f"{ttl}s"


# ---- rtnetlink: CAKE rate change + read-back without fork/exec ---------------------------------------------------
NLM_F_REQUEST, NLM_F_ACK, NLM_F_DUMP = 1, 4, 0x300
RTM_NEWQDISC, RTM_GETQDISC = 36, 38
TCA_KIND, TCA_OPTIONS, TCA_CAKE_BASE_RATE64 = 1, 2, 2
TC_H_ROOT = 0xFFFFFFFF


def _nla(typ, data):
    n = 4 + len(data)
    return struct.pack("HH", n, typ) + data + b"\0" * (-n % 4)


def cake_rate_msg(ifindex, mbit, seq=1):
    """RTM_NEWQDISC (no CREATE/REPLACE flag = `tc qdisc change`) for the root cake qdisc: bandwidth only,
    exactly what `tc qdisc change dev X root cake bandwidth <int(mbit*1000)>kbit` sends (kbit -> bytes/s = *125)."""
    rate = int(mbit * 1000) * 125
    body = struct.pack("BBHiIII", 0, 0, 0, ifindex, 0, TC_H_ROOT, 0) + _nla(TCA_KIND, b"cake\0") + \
        _nla(TCA_OPTIONS, _nla(TCA_CAKE_BASE_RATE64, struct.pack("Q", rate)))
    return struct.pack("IHHII", 16 + len(body), RTM_NEWQDISC, NLM_F_REQUEST | NLM_F_ACK, seq, 0) + body


def parse_cake_rates(buf):
    """RTM_NEWQDISC dump -> {ifindex: bandwidth bytes/s} for root cake qdiscs"""
    out, off = {}, 0
    while off + 16 <= len(buf):
        ln, typ = struct.unpack_from("IH", buf, off)
        if ln < 16:
            break
        if typ == RTM_NEWQDISC and ln >= 36:
            _, _, _, idx, _, parent, _ = struct.unpack_from("BBHiIII", buf, off + 16)
            kind, rate, a, end = None, None, off + 36, off + ln
            while a + 4 <= end:
                al, at = struct.unpack_from("HH", buf, a)
                if al < 4:
                    break
                at &= 0x3FFF
                if at == TCA_KIND:
                    kind = buf[a + 4:a + al].rstrip(b"\0")
                elif at == TCA_OPTIONS:
                    b = a + 4
                    while b + 4 <= a + al:
                        bl, bt = struct.unpack_from("HH", buf, b)
                        if bl < 4:
                            break
                        if bt & 0x3FFF == TCA_CAKE_BASE_RATE64 and bl >= 12:
                            rate = struct.unpack_from("Q", buf, b + 4)[0]
                        b += (bl + 3) & ~3
                a += (al + 3) & ~3
            if kind == b"cake" and parent == TC_H_ROOT and rate is not None:
                out[idx] = rate
        off += (ln + 3) & ~3
    return out


def _nl_talk(msg, want_dump):
    limit = _budget(SAFE_CMD_S)
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 0)
    try:
        deadline = time.monotonic() + limit
        s.settimeout(limit)
        s.bind((0, 0))
        s.send(msg)
        data = b""
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("rtnetlink deadline exceeded")
            s.settimeout(left)
            chunk = s.recv(65536)
            data += chunk
            if len(chunk) < 16:
                raise struct.error("short rtnetlink reply")
            length, typ = struct.unpack_from("IH", chunk)
            if not 16 <= length <= len(chunk):
                raise struct.error("invalid rtnetlink reply length")
            if typ == 2:                                        # NLMSG_ERROR: errno 0 = ACK
                e = struct.unpack_from("i", chunk, 16)[0]
                if e:
                    raise OSError(-e, os.strerror(-e))
                return data
            if not want_dump:
                raise struct.error("expected rtnetlink acknowledgement")
            if typ == 3:                                        # NLMSG_DONE
                return data
    finally:
        s.close()


def rtnl_cake_rates(devs):
    """{dev: Mbit/s} of the root cake qdisc of each device (kernel read-back, one dump)"""
    req = struct.pack("IHHII", 16 + 20, RTM_GETQDISC, NLM_F_REQUEST | NLM_F_DUMP, 1, 0) + b"\0" * 20
    got = parse_cake_rates(_nl_talk(req, True))
    return {d: got[socket.if_nametoindex(d)] * 8 / 1e6 for d in devs if socket.if_nametoindex(d) in got}


def rtnl_set_rates(rates):
    """{dev: Mbit/s}: change the root cake bandwidth of each device in place (queues kept)"""
    for i, (dev, mbit) in enumerate(rates.items()):
        _nl_talk(cake_rate_msg(socket.if_nametoindex(dev), mbit, i + 1), False)


def cake_cmd(dev, verb, mbit, extra, *, handle="1:"):
    return "tc qdisc %s dev %s root handle %s cake bandwidth %dkbit %s" % (verb, dev, handle, int(mbit * 1000), extra)


UL_FAIRNESS = "dual-srchost nat"


class Enforcer:
    DL_OPTS = "diffserv4 dual-dsthost ingress fwmark 0x0f"
    UL_OPTS = "diffserv4 %s ack-filter fwmark 0x0f" % UL_FAIRNESS

    def __init__(self, log=None, *, verify_preinstalled_table=None):
        self.verify_preinstalled_table = verify_preinstalled_table
        self.log = log or (lambda *a, **k: None)
        self.rate = {LAN: None, WAN: None}
        self.lkg = None
        self.latched = False
        self._ready_to_open = False
        os.makedirs(STATE_DIR, exist_ok=True)

    # ---- base data plane ---------------------------------------------------
    def _require_active(self):
        if self.latched:
            raise RuntimeError("enforcer is latched in SAFE")

    def install(self, rate_dl, rate_ul, marks=True):
        self._require_active()
        self._ready_to_open = False
        if marks and self.verify_preinstalled_table is not None:
            self.verify_preinstalled_table()
            _check_closed()
        try:
            invalidate_safe()
            if marks:
                if self.verify_preinstalled_table is None:
                    _load_closed()
                sh(["sysctl", "-qw", "net.netfilter.nf_conntrack_acct=1"], check=False)
                sh(["ip", "link", "add", MON, "type", "dummy"], check=False)
                sh(["ip", "link", "set", MON, "up"])
                for dev in (LAN, WAN):
                    sh(["tc", "qdisc", "add", "dev", dev, "clsact"], check=False)
                    sh(["tc", "filter", "del", "dev", dev, "egress"], check=False)
                    sh(["tc", "filter", "add", "dev", dev, "egress", "protocol", "all", "prio", "1",
                        "handle", "0x100/0x100", "fw", "action", "mirred", "egress", "mirror", "dev", MON])
            for dev, rate, opts in _shapers(rate_dl, rate_ul):
                _safe_sh(cake_cmd(dev, "replace", rate, opts).split())
            _verify_shapers(rate_dl, rate_ul)
            if marks:
                _check_closed()
            self.rate = {LAN: rate_dl, WAN: rate_ul}
            self._ready_to_open = marks
        except (Exception, KeyboardInterrupt) as ex:
            if marks:
                if self.verify_preinstalled_table is not None:
                    self.verify_preinstalled_table()
                _fail_closed(ex)
            raise

    def open_gate(self):
        self._require_active()
        if not self._ready_to_open:
            raise RuntimeError("no closed installation ready to open")
        self._ready_to_open = False
        if self.verify_preinstalled_table is not None:
            self.verify_preinstalled_table()
        try:
            _safe_sh(["nft", "-f", "-"], inp="add element inet halo gate { 0x2 : jump marks }\n")
            if _gate_elements() != OPEN_GATE:
                raise RuntimeError("gate did not open")
        except (Exception, KeyboardInterrupt) as ex:
            if self.verify_preinstalled_table is not None:
                self.verify_preinstalled_table()
            _fail_closed(ex)

    def set_rate(self, dev, mbit):
        """Change the rate in place and return successful download apply timing."""
        self._require_active()
        timed = dev == LAN
        if _fast_ok():
            try:
                start = time.time() if timed else None
                rtnl_set_rates({dev: mbit})                  # same RTM_NEWQDISC `tc qdisc change` sends, no fork/exec
            except (OSError, struct.error):
                pass
            else:
                end = time.time() if timed else None
                self.rate[dev] = mbit
                return {"apply_start_t": start, "apply_end_t": end, "apply_s": end - start} if timed else None
        cmd = "tc qdisc change dev %s root cake bandwidth %dkbit" % (dev, int(mbit * 1000))
        start = time.time() if timed else None
        sh(cmd)
        end = time.time() if timed else None
        self.rate[dev] = mbit
        return {"apply_start_t": start, "apply_end_t": end, "apply_s": end - start} if timed else None

    def read_rate(self, dev):
        j = json.loads(sh("tc -j qdisc show dev %s root" % dev))
        for q in j:
            if q.get("kind") == "cake":
                return q["options"]["bandwidth"] * 8 / 1e6          # bytes/s -> Mbit/s
        return None

    def tin_stats(self, dev, *, timeout=5):
        j = json.loads(sh(["tc", "-s", "-j", "qdisc", "show", "dev", dev, "root"], timeout=timeout))
        for q in j:
            if q.get("kind") == "cake":
                return q
        return {}

    # ---- marks ---------------------------------------------------------------
    def nft_batch(self, lines):
        """Apply an atomic nft batch. Non-replacement batches can fall back to individual commands."""
        if not lines:
            return
        self._require_active()
        try:
            nft_run("\n".join(lines) + "\n")
        except RuntimeError:
            # Controller replacements are atomic and hold the tin lock. A failed
            # batch is retried by the next classification, without per-flow calls.
            if lines[0].startswith(("destroy element inet halo flow", "destroy element inet halo dev")):
                raise
            for l in lines:
                nft_run(l + "\n", check=False)

    @staticmethod
    def flow_element(key, tin, ttl=30, *, device=False):
        proto, lip, lport, wip, wport = key
        m = ("flow_dev" if device else "flow") + ("6" if ":" in lip else "4")
        return "add element inet halo %s { %s . %s . %d . %s . %d timeout %s : 0x%x }" % (
            m, proto, lip, lport, wip, wport, _timeout(ttl), tin)

    @staticmethod
    def flow_delete(key):
        proto, lip, lport, wip, wport = key
        m = "flow6" if ":" in lip else "flow4"
        return "delete element inet halo %s { %s . %s . %d . %s . %d }" % (m, proto, lip, lport, wip, wport)

    @staticmethod
    def flow_destroy(key, *, device=False):
        """delete-if-present (nft >= 1.0.8, Linux >= 6.3): lets replace-in-place be one atomic transaction"""
        line = Enforcer.flow_delete(key).replace("delete element", "destroy element", 1)
        return line.replace("halo flow", "halo flow_dev", 1) if device else line

    def add_lease(self, mac, ips, ttl):
        self._require_active()
        ttl = lease_timeout(ttl)
        lines = ["add element inet halo intent_mac { %s timeout %ds }" % (mac, ttl)]
        for ip in ips:
            lines.append("add element inet halo %s { %s timeout %ds }" % ("intent_v6" if ":" in ip else "intent_v4", ip, ttl))
        nft_run("\n".join(lines) + "\n")

    def renew_lease(self, mac, ips, ttl, old_ips=()):
        """replace the lease elements in ONE atomic transaction (add element does not extend a running timeout).
        Raises if nft refuses it: no line-by-line fallback, which could destroy an element and fail to add it back."""
        self._require_active()
        ttl = lease_timeout(ttl)
        sets = lambda ip: "intent_v6" if ":" in ip else "intent_v4"
        lines = ["destroy element inet halo intent_mac { %s }" % mac,
                 "add element inet halo intent_mac { %s timeout %ds }" % (mac, ttl)]
        lines += ["destroy element inet halo %s { %s }" % (sets(ip), ip) for ip in dict.fromkeys(list(old_ips) + list(ips))]
        lines += ["add element inet halo %s { %s timeout %ds }" % (sets(ip), ip, ttl) for ip in ips]
        nft_run("\n".join(lines) + "\n")

    def del_lease(self, mac, ips):
        self._require_active()
        elements = [("intent_mac", mac)]
        elements.extend(("intent_v6" if ":" in ip else "intent_v4", ip) for ip in ips)
        for index, (name, value) in enumerate(elements):
            try:
                sh(["nft", "delete", "element", "inet", "halo", name, "{", value, "}"])
            except RuntimeError:
                # Kernel timeouts can precede the registry expiry. Destroy tolerates
                # a missing element and reports other errors to the caller.
                nft_run("".join("destroy element inet halo %s { %s }\n" % item for item in elements[index:]))
                break

    def leases(self, *, timeout=5):
        j = json.loads(sh(["nft", "-j", "list", "set", "inet", "halo", "intent_mac"], timeout=timeout))
        out = []
        for o in j.get("nftables", []):
            for e in o.get("set", {}).get("elem", []) or []:
                e = e.get("elem", e)
                out.append({"mac": e.get("val"), "expires_s": e.get("expires")})
        return out

    @staticmethod
    def device_destroy(ip):
        m = "dev6" if ":" in ip else "dev4"
        return "destroy element inet halo %s { %s }" % (m, ip)

    def device_flow_destroys(self, ip):
        """Find per-flow shield marks to remove alongside a revoked device override."""
        name = "flow_dev6" if ":" in ip else "flow_dev4"
        raw = sh(["nft", "-j", "-nn", "list", "map", "inet", "halo", name])
        lines = []
        for item in json.loads(raw or "{}").get("nftables", []):
            for pair in item.get("map", {}).get("elem", []):
                val, _ = pair
                proto, lip, lport, wip, wport = val.get("elem", {}).get("val", val)["concat"]
                if ipaddress.ip_address(lip) == ipaddress.ip_address(ip):
                    key = (proto, lip, int(lport), wip, int(wport))
                    lines.append(self.flow_destroy(key, device=True))
        return lines

    @staticmethod
    def device_element(ip, tin, ttl):
        m = "dev6" if ":" in ip else "dev4"
        return "add element inet halo %s { %s timeout %s : 0x%x }" % (m, ip, _timeout(ttl), tin)

    def override_device(self, ip, tin, ttl):
        # one atomic transaction (destroy = delete-if-present, nft >= 1.0.8 / Linux >= 6.3)
        self.nft_batch([self.device_destroy(ip), self.device_element(ip, tin, ttl)])

    # ---- checkpoint / rollback (Koo-Toueg: permanent = LKG, tentative = candidate) --------
    def snapshot(self, params=None):
        snap = {"t": time.time(), "rate": dict(self.rate), "params": params or {},
                "tc": {d: sh("tc qdisc show dev %s root" % d).strip() for d in (LAN, WAN)}}
        snap["hash"] = hashlib.sha256(json.dumps([snap["rate"], snap["params"], snap["tc"]], sort_keys=True).encode()).hexdigest()[:16]
        return snap

    def commit(self, params=None):
        self._require_active()
        self.lkg = self.snapshot(params)
        json.dump(self.lkg, open(os.path.join(STATE_DIR, "lkg.json"), "w"))
        self._prebuild(self.lkg)
        return self.lkg["hash"]

    def _prebuild(self, lkg):
        """render the restore batches now (commit time) so a rollback is syscalls only"""
        pairs = ((LAN, self.DL_OPTS), (WAN, self.UL_OPTS))
        self._pre = {"hash": lkg["hash"],
                     "change": "\n".join(cake_cmd(d, "change", lkg["rate"][d], o)[3:] for d, o in pairs) + "\n",
                     "replace": "\n".join(cake_cmd(d, "replace", lkg["rate"][d], o)[3:] for d, o in pairs) + "\n"}
        return self._pre

    def rates_now(self):
        if _fast_ok():
            try:
                return rtnl_cake_rates((LAN, WAN))
            except (OSError, struct.error):
                pass
        out = {}
        for q in json.loads(sh("tc -j qdisc show")):
            if q.get("kind") == "cake" and q.get("dev") in (LAN, WAN) and "root" in q:
                out[q["dev"]] = q["options"]["bandwidth"] * 8 / 1e6
        return out

    def rollback(self):
        """restore the last-known-good rates and params and verify by read-back.
        Fast path: the rate is restored with one rtnetlink change per direction and read back with one dump (no fork);
        fallback: one prebuilt `tc -batch` (in-place `change`, then `replace`) and `tc -j qdisc show`."""
        self._require_active()
        t0 = time.time()
        lkg = self.lkg or json.load(open(os.path.join(STATE_DIR, "lkg.json")))
        pre = getattr(self, "_pre", None)
        if not pre or pre["hash"] != lkg["hash"]:
            pre = self._prebuild(lkg)
        got = None
        if _fast_ok():
            try:
                rtnl_set_rates({d: lkg["rate"][d] for d in (LAN, WAN)})
                got = rtnl_cake_rates((LAN, WAN))
            except (OSError, struct.error):
                got = None
        if got is None:
            try:
                sh("tc -batch -", inp=pre["change"])
            except Exception:
                sh("tc -batch -", inp=pre["replace"])
            got = None
        self.rate = dict(lkg["rate"])
        if got is None:
            got = self.rates_now()
        ok = all(abs(got.get(d, 0) - lkg["rate"][d]) < 0.01 * lkg["rate"][d] + 0.01 for d in (LAN, WAN))
        return ok, time.time() - t0, lkg

    def verify_applied(self, want):
        """read-back: kernel state must equal intent"""
        got = self.rates_now()
        return [(d, r, got.get(d)) for d, r in want.items() if d not in got or abs(got[d] - r) > 0.01 * r + 0.01]


CLOSE_GATE = ["nft", "flush", "map", "inet", "halo", "gate"]
OPEN_GATE = [[2, {"jump": {"target": "marks"}}]]
META_MARK = {"meta": {"key": "mark"}}
BASE_RULES = [
    [{"mangle": {"key": META_MARK, "value": 2}}],
    [{"vmap": {"key": META_MARK, "data": "@gate"}}],
    [{"mangle": {"key": {"ct": {"key": "mark"}}, "value": META_MARK}}],
    [{"match": {"op": "<", "left": {"ct": {"key": "packets"}}, "right": SAMPLE_PKTS + 1}},
     {"mangle": {"key": META_MARK, "value": {"|": [META_MARK, 0x100]}}}],
]
CONTENT_FLUSHES = ([["flush", "set", "inet", "halo", name] for name in ("intent_mac", "intent_v4", "intent_v6")] +
                   [["flush", "map", "inet", "halo", name]
                    for name in ("flow4", "flow6", "dev4", "dev6", "flow_dev4", "flow_dev6")])
KERNEL_ERRORS = (OSError, RuntimeError, ValueError, TypeError, KeyError, OverflowError, struct.error)


def _safe_sh(argv, inp=None):
    return sh(argv, inp=inp, timeout=_budget(SAFE_CMD_S))


def _load_closed():
    _safe_sh(["nft", "-f", "-"], inp="destroy table inet halo\n" + nft_table())


def _nft_objects(*args):
    objects = json.loads(_safe_sh(["nft", "-j", "list", *args]))["nftables"]
    if not isinstance(objects, list) or not all(isinstance(o, dict) and len(o) == 1 and
                                                  isinstance(next(iter(o.values())), dict) for o in objects):
        raise ValueError("invalid nft object list")
    return objects


def _objects(objects, kind):
    return [o[kind] for o in objects if kind in o]


def _gate_elements(objects=None):
    if objects is None:
        objects = _nft_objects("map", "inet", "halo", "gate")
    maps = [m for m in _objects(objects, "map") if m.get("name") == "gate"]
    if len(maps) != 1:
        raise GateMismatch("missing or duplicate gate map")
    gate = maps[0]
    if any(gate.get(k) != v for k, v in
           {"family": "inet", "table": "halo", "type": "mark", "map": "verdict"}.items()):
        raise GateMismatch("unexpected gate map type")
    elements = gate.get("elem", [])
    if not isinstance(elements, list):
        raise ValueError("invalid gate elements")
    return elements


class GateMismatch(RuntimeError):
    pass


def _check_closed():
    objects = _nft_objects("table", "inet", "halo")
    tables = _objects(objects, "table")
    chains = _objects(objects, "chain")
    base = [c for c in chains if "hook" in c or c.get("name") == "halo_forward"]
    expected = {"family": "inet", "table": "halo", "name": "halo_forward", "hook": "forward",
                "type": "filter", "prio": -150, "policy": "accept"}
    rules = _objects(objects, "rule")
    forward_rules = [r["expr"] for r in rules if r.get("chain") == "halo_forward"]
    if (LAN, WAN) != DEFAULT_PAIR:
        dispatch = [
            [{"match": {"op": "==", "left": {"meta": {"key": key}}, "right": value}}
             for key, value in (("iifname", iif), ("oifname", oif))] + [{"goto": {"target": "pair_forward"}}]
            for iif, oif in ((LAN, WAN), (WAN, LAN))
        ]
        if forward_rules != dispatch:
            raise GateMismatch("unexpected interface pair wiring")
        forward_rules = [r["expr"] for r in rules if r.get("chain") == "pair_forward"]
    if (len(tables) != 1 or tables[0].get("family") != "inet" or tables[0].get("name") != "halo" or
            "dormant" in tables[0].get("flags", ()) or len(base) != 1 or
            any(base[0].get(k) != v for k, v in expected.items()) or
            any(r["family"] != "inet" or r["table"] != "halo" for r in rules) or
            forward_rules != BASE_RULES):
        raise GateMismatch("unexpected forward chain wiring")
    if _gate_elements(objects):
        raise GateMismatch("gate is open")


def gate_status():
    """Read the gate as open, closed, or unknown if the map cannot be verified."""
    try:
        elements = _gate_elements()
        if elements == OPEN_GATE:
            return True
        if not elements:
            return False
    except KERNEL_ERRORS:
        pass
    return None


def gate_open():
    return gate_status() is True


def _missing_nft(ex):
    return isinstance(ex, CommandError) and "Error: No such file or directory" in ex.stderr


def _fail_closed(cause):
    try:
        _close_gate()
    except KERNEL_ERRORS:
        pass
    try:
        _check_closed()
    except KERNEL_ERRORS as ex:
        raise RuntimeError("gate closure unconfirmed (%s): %s" % (ex, cause)) from cause
    raise RuntimeError("gate closure confirmed: %s" % cause) from cause


def _shapers(dl, ul):
    return ((LAN, dl, Enforcer.DL_OPTS), (WAN, ul, Enforcer.UL_OPTS))


def _read_shapers():
    rows = json.loads(_safe_sh(["tc", "-j", "qdisc", "show"]))
    if not isinstance(rows, list) or not all(isinstance(q, dict) and isinstance(q.get("kind"), str) for q in rows):
        raise ValueError("invalid qdisc list")
    roots = {}
    for q in rows:
        dev = q.get("dev")
        if dev in (LAN, WAN) and q.get("root") is True:
            if dev in roots:
                raise ValueError("duplicate root qdisc for " + dev)
            roots[dev] = q
    return roots


def _shaper_ok(q, dev, rate):
    return cake_matches(q, rate, download=dev == LAN)


def cake_matches(q, rate, *, download):
    if q.get("kind") != "cake":
        return False
    opts = q["options"]
    bw = opts["bandwidth"]
    fwmark = opts.get("fwmark", 0)
    if isinstance(fwmark, str):
        fwmark = int(fwmark, 0)
    return ((type(bw) in (int, float) and math.isfinite(bw) and bw > 0 and
             abs(bw * 8 / 1e6 - rate) <= 0.01 * rate + 0.01) and
            opts.get("diffserv") == "diffserv4" and type(fwmark) is int and fwmark == 15 and
            (opts.get("flowmode") == "dual-dsthost" and opts.get("ingress") is True if download else
             opts.get("flowmode") == "dual-srchost" and opts.get("nat") is True and
             opts.get("ack-filter") == "enabled") and
            opts.get("autorate") is None)


def _verify_shapers(dl, ul, roots=None):
    if roots is None:
        roots = _read_shapers()
    bad = [dev for dev, rate, _ in _shapers(dl, ul) if not _shaper_ok(roots.get(dev, {}), dev, rate)]
    if bad:
        raise RuntimeError("CAKE read-back mismatch: " + ", ".join(bad))


def _result(gate_closed=False, shapers_ok=False, errors=None):
    errors = [] if errors is None else errors
    return dict(gate_closed=gate_closed, shapers_ok=shapers_ok,
                verified=gate_closed and shapers_ok and not errors, errors=errors)


def check_safe(dl, ul):
    with _attempt():
        return _check_safe(dl, ul)


def _check_safe(dl, ul):
    errors = []
    try:
        _check_closed()
        closed = True
    except KERNEL_ERRORS as ex:
        errors.append(str(ex))
        closed = False
    try:
        _verify_shapers(dl, ul)
        shaped = True
    except KERNEL_ERRORS as ex:
        errors.append(str(ex))
        shaped = False
    return _result(closed, shaped, errors)


def _repair_shapers(dl, ul, errors):
    for dev, rate, _ in _shapers(dl, ul):
        try:
            if _fast_ok():
                rtnl_set_rates({dev: rate})
            else:
                _safe_sh(["tc", "qdisc", "change", "dev", dev, "root", "cake", "bandwidth",
                          "%dkbit" % int(rate * 1000)])
        except KERNEL_ERRORS as ex:
            if not ((isinstance(ex, OSError) and ex.errno in (errno.ENOENT, errno.EINVAL, errno.EOPNOTSUPP)) or
                    (isinstance(ex, CommandError) and
                     any(msg in ex.stderr for msg in ("No such file or directory", "Invalid argument",
                                                      "Operation not supported")))):
                errors.append(str(ex))
    try:
        roots = _read_shapers()
    except KERNEL_ERRORS as ex:
        errors.append(str(ex))
        return False
    repaired = False
    for dev, rate, opts in _shapers(dl, ul):
        q = roots.get(dev, {})
        try:
            if _shaper_ok(q, dev, rate):
                continue
        except KERNEL_ERRORS as ex:
            errors.append(str(ex))
        repaired = True
        try:
            try:
                _safe_sh(cake_cmd(dev, "replace", rate, opts).split())
            except KERNEL_ERRORS as ex:
                if not q or q.get("kind") == "cake":
                    raise
                if not isinstance(ex, CommandError) or not any(msg in ex.stderr for msg in
                        ("File exists", "Invalid argument", "Exclusivity flag", "Operation not supported")):
                    errors.append(str(ex))
                _safe_sh(["tc", "qdisc", "del", "dev", dev, "root"])
                _safe_sh(cake_cmd(dev, "add", rate, opts).split())
        except KERNEL_ERRORS as ex:
            errors.append(str(ex))
    try:
        _verify_shapers(dl, ul, None if repaired else roots)
        return True
    except KERNEL_ERRORS as ex:
        errors.append(str(ex))
        return False


def invalidate_safe():
    try:
        os.unlink(os.path.join(STATE_DIR, "safe.json"))
    except FileNotFoundError:
        pass


def _close_gate():
    try:
        _safe_sh(CLOSE_GATE)
    except CommandError as ex:
        if not _missing_nft(ex):
            raise
        _load_closed()


def _flush_contents(errors):
    """hygiene only (the closed gate already makes the contents inert)"""
    try:
        _safe_sh(["nft", "-f", "-"], inp="".join(" ".join(cmd) + "\n" for cmd in CONTENT_FLUSHES))
        return
    except CommandTimeout as ex:
        errors.append(str(ex))
        return                                    # nft is not answering: object-by-object retries would only hang too
    except KERNEL_ERRORS as ex:
        if not _missing_nft(ex):
            errors.append(str(ex))
    # A failed atomic batch may still leave individual objects to flush.
    for cmd in CONTENT_FLUSHES:
        try:
            _safe_sh(["nft", *cmd])
        except CommandTimeout as ex:
            errors.append(str(ex))
            return
        except KERNEL_ERRORS as ex:
            if not _missing_nft(ex):
                errors.append(str(ex))


def safe_state(dl, ul):
    """Apply and read back SAFE while the caller holds owner.lock."""
    with _attempt():
        return _safe_state(dl, ul)


def _safe_state(dl, ul):
    errors = []
    nft_hung = False
    try:
        _close_gate()
    except KERNEL_ERRORS as ex:
        nft_hung = isinstance(ex, CommandTimeout)
        errors.append(str(ex))
    shaped = _repair_shapers(dl, ul, errors)
    if not nft_hung:
        _flush_contents(errors)
    try:
        try:
            _check_closed()
        except (GateMismatch, CommandError) as ex:
            if isinstance(ex, CommandError) and not _missing_nft(ex):
                raise
            _load_closed()
            _check_closed()
        closed = True
    except KERNEL_ERRORS as ex:
        closed = False
        errors.append(str(ex))
    result = _result(closed, shaped, errors)
    rec = owner.read()
    try:
        owner.write_json("safe.json", dict(t=time.time(), epoch=rec["epoch"] if rec else None,
                                          rate_dl=dl, rate_ul=ul, **result))
    except OSError as ex:
        errors.append(str(ex))
        return _result(closed, shaped, errors)
    return result


def enforce_safe(dl, ul, *, expected=None, timeout=None):
    """Fence the recorded owner and apply SAFE under the exclusive lock."""
    rec = owner.read()
    fd = None
    try:
        if expected is not None and rec != expected:
            raise RuntimeError("controller ownership changed")
        fd = owner.acquire()
        if fd is None:
            if timeout is not None and rec is not None:
                age = owner.heartbeat_age(rec)
                if age is not None and age < timeout:
                    raise RuntimeError("controller heartbeat is fresh")
            try:
                owner.fence(rec)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + 0.2
            while fd is None and time.monotonic() < deadline:
                fd = owner.acquire()
                if fd is None:
                    time.sleep(0.01)
        if fd is None or owner.read() != rec:
            raise RuntimeError("could not fence controller epoch")
        return dict(safe_state(dl, ul), fenced=True)
    except KERNEL_ERRORS as ex:
        return dict(_result(errors=[str(ex)]), fenced=fd is not None and owner.read() == rec)
    finally:
        if fd is not None:
            os.close(fd)


def main():
    import sys
    dl, ul = map(float, sys.argv[2:4])
    if sys.argv[1] == "safe":
        result = enforce_safe(dl, ul)
        sys.exit(0 if result["verified"] and result["fenced"] else 1)
    elif sys.argv[1] == "static":
        fd = owner.acquire()
        if fd is None:
            sys.exit(1)
        try:
            Enforcer().install(dl, ul, marks=False)
        finally:
            os.close(fd)


if __name__ == "__main__":
    main()
