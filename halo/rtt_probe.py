"""Round-trip (ICMP echo) delay probes for the live gateway (M3 input on a real ISP).

The emulated rig and the hybrid phone test measure one-way delay against HALO's own UDP timestamp reflectors
(halo/gen.py). On a real ISP there is no such reflector, so the live gateway can only measure round-trip time to public
hosts that answer ICMP echo. A round trip cannot tell which direction the queue is in, so each reply is attributed to
the direction(s) whose shaper is loaded (see attribute_rtt): a queue that appears while only the download is busy is
evidence about the download, and delay that appears while HALO's own traffic is light is not ours to act on.

Pure helpers (packet build/parse, attribution) are unit-tested; RttProber does the socket I/O.
"""
import os
import select
import socket
import struct
import threading
import time

ICMP_ECHO_REQUEST = 8
ICMP_ECHO_REPLY = 0
DEFAULT_HOSTS = ("1.1.1.1", "8.8.8.8", "9.9.9.9", "208.67.222.222")
DEFAULT_HZ = 20.0              # aggregate probes per second (5/s per host with the defaults, like `ping -i 0.2`). At
                               # 5 Hz an idle Wi-Fi laptop dozes (power save): median excess RTT 46 ms; at 20 Hz 19 ms
DEFAULT_THRESH_MS = 35.0       # excess RTT that counts as a queue; 20 Hz idle on Wi-Fi: p90 27 ms, p99 55 ms
TIMEOUT_S = 3.0                # a reply behind a standing queue is late, not lost: it is the strongest evidence there is
LOAD_FRAC = 0.5                # a direction is "loaded" when it delivers at least half its shaper rate ...
LOAD_HOLD_S = 10.0             # ... and stays loaded this long after: a capacity drop pulls delivery far below the
                               # shaper rate exactly when the delay evidence matters (emulated S2: 10 of 47.5 Mbit/s)


def checksum(data):
    if len(data) % 2:
        data += b"\0"
    s = sum(struct.unpack("!%dH" % (len(data) // 2), data))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return ~s & 0xFFFF


def build_echo(ident, seq, payload=b"HALO-RTT"):
    hdr = struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0, 0, ident & 0xFFFF, seq & 0xFFFF)
    return struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0, checksum(hdr + payload), ident & 0xFFFF, seq & 0xFFFF) + payload


def parse_reply(packet, ident, raw=True):
    """Return the sequence number of an echo reply addressed to `ident`, else None. Raw sockets deliver the IPv4
    header first; ping (DGRAM) sockets do not, and the kernel rewrites the identifier, so it is not checked there."""
    if raw:
        if len(packet) < 20 or packet[0] >> 4 != 4:
            return None
        packet = packet[(packet[0] & 0x0F) * 4:]
    if len(packet) < 8:
        return None
    typ, code, _, rid, seq = struct.unpack("!BBHHH", packet[:8])
    if typ != ICMP_ECHO_REPLY or code != 0 or (raw and rid != ident & 0xFFFF):
        return None
    return seq


def attribute_rtt(rtt_ms, base_ms, load_ul, load_dl, frac=LOAD_FRAC):
    """Split one round trip into the (up, down) delay samples the one-way estimators expect.

    load_* = delivered / shaper rate. A loaded direction gets the full RTT (its estimator subtracts its own baseline);
    an unloaded direction gets the baseline, i.e. "no extra delay". When neither direction is loaded the reply is
    reported as baseline to both: the delay comes from traffic HALO does not carry, and cutting HALO's rate would not
    remove it."""
    base = min(base_ms, rtt_ms)
    return (rtt_ms if load_ul >= frac else base, rtt_ms if load_dl >= frac else base)


class Attributor:
    """attribute_rtt with memory: a direction counts as loaded from the moment it delivers >= frac of its shaper rate
    until hold seconds after it last did, and whenever its estimator is not STEADY (an episode in progress)."""

    def __init__(self, frac=LOAD_FRAC, hold=LOAD_HOLD_S):
        self.frac, self.hold = frac, hold
        self.busy_until = {"ul": -1e9, "dl": -1e9}

    def loaded(self, d, t, delivered, rate, state="STEADY"):
        if rate > 0 and delivered >= self.frac * rate:
            self.busy_until[d] = t + self.hold
        return state not in ("STEADY", "INIT", "DEGRADED") or t <= self.busy_until[d]

    def split(self, t, rtt_ms, base_ms, ul, dl):
        """ul, dl: (delivered, shaper rate, estimator state)"""
        lu, ld = self.loaded("ul", t, *ul), self.loaded("dl", t, *dl)
        return attribute_rtt(rtt_ms, base_ms, 1.0 if lu else 0.0, 1.0 if ld else 0.0, frac=0.5)


class JitterCalibrator:
    """the queue threshold in RTT mode, from the probes' own idle jitter: p99 excess delay over the per-host minimum while
    neither direction is loaded, plus a margin, clamped to [lo, hi]. A quiet wired path keeps the one-way default
    (15 ms); a dozing Wi-Fi radio pushes it up (measured idle p99 55 ms at 20 Hz)."""

    def __init__(self, start=None, lo=15.0, hi=60.0, margin=5.0, every=100, window=400):
        self.lo, self.hi, self.margin, self.every = lo, hi, margin, every
        self.thresh = DEFAULT_THRESH_MS if start is None else start
        self.samples, self.window, self.n = [], window, 0

    def idle(self, excess_ms):
        """record one idle excess; returns the new threshold when it was recomputed, else None"""
        self.samples.append(max(0.0, excess_ms))
        del self.samples[:-self.window]
        self.n += 1
        if self.n % self.every:
            return None
        srt = sorted(self.samples)
        p99 = srt[min(len(srt) - 1, int(0.99 * len(srt)))]
        self.thresh = min(self.hi, max(self.lo, p99 + self.margin))
        return self.thresh


def open_socket(host):
    """Prefer an unprivileged ping socket; fall back to a raw socket (needs root, as the controller has)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
        raw = False
    except OSError:
        s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
        raw = True
    s.connect((host, 0))
    s.setblocking(False)
    return s, raw


class RttProber:
    """Round-robin ICMP echo to `hosts` at `hz` aggregate. on_reply(i, t, rtt_ms) and on_loss(i, t) are called from
    the prober thread."""

    def __init__(self, hosts, on_reply, on_loss=None, hz=DEFAULT_HZ, opener=open_socket, clock=time.time):
        self.hosts = tuple(hosts)
        self.on_reply, self.on_loss = on_reply, on_loss or (lambda i, t: None)
        self.period = 1.0 / max(0.2, float(hz))
        self.opener, self.clock = opener, clock
        self.ident = os.getpid() & 0xFFFF
        self.pending = {}               # seq -> (t_sent, host index)
        self.seq = 0
        self.stop = False
        self.sent = self.replies = self.lost = 0

    def handle(self, i, packet, raw, t):
        seq = parse_reply(packet, self.ident, raw)
        p = self.pending.get(seq) if seq is not None else None
        if p is None or p[1] != i:
            return False
        del self.pending[seq]
        self.replies += 1
        self.on_reply(i, t, (t - p[0]) * 1e3)
        return True

    def expire(self, t):
        for seq, (ts, i) in list(self.pending.items()):
            if t - ts > TIMEOUT_S:
                del self.pending[seq]
                self.lost += 1
                self.on_loss(i, t)

    def run(self):
        socks = [self.opener(h) for h in self.hosts]
        idx = {s: i for i, (s, _) in enumerate(socks)}
        nxt, rr = self.clock(), 0
        try:
            while not self.stop:
                t = self.clock()
                if t >= nxt:
                    i = rr % len(socks)
                    rr += 1
                    self.seq = (self.seq + 1) & 0xFFFF
                    try:
                        socks[i][0].send(build_echo(self.ident, self.seq))
                        self.pending[self.seq] = (t, i)
                        self.sent += 1
                    except OSError:
                        pass
                    nxt = max(nxt + self.period, t)
                for s in select.select([s for s, _ in socks], [], [], max(0.0, nxt - self.clock()))[0]:
                    try:
                        data = s.recv(1500)
                    except OSError:
                        continue
                    i = idx[s]
                    self.handle(i, data, socks[i][1], self.clock())
                self.expire(self.clock())
        finally:
            for s, _ in socks:
                s.close()

    def start(self):
        th = threading.Thread(target=self.run, name="halo-rtt-prober", daemon=True)
        th.start()
        return th
