"""M2 - payload-free traffic classifier: features, deterministic baseline, calibrated ML model.

Feature policy (anti-shortcut): only packet sizes, directions, inter-arrival times, transport
protocol and rate-shape statistics. NEVER: payload, SNI/DNS, IP addresses, ports, TTL.
(TTL is recorded only so that the "with-TTL" ablation can show whether it leaks.)

  stage 1 : first 8 packets of the flow (signed size, IAT) + protocol        -> early decision
  stage 2 : stage 1 + rate-shape over the first h seconds (h = 2, 4, 6)      -> final decision
"""
import math, os, pickle

CLASSES = ["call", "gaming", "streaming", "bulk", "other"]
N1 = 8
HORIZONS = (2, 4, 6)

F1_NAMES = ["proto_udp", "n_pkts"] + ["size%d" % i for i in range(N1)] + ["iat%d" % i for i in range(N1)]
F2_NAMES = F1_NAMES + ["h", "dn_mean", "dn_max", "dn_min", "dn_idle_frac", "dn_cv", "up_mean",
                       "log_ratio", "dn_pktsize", "up_pktsize", "dn_pps", "up_pps"]
TTL_NAMES = ["ttl%d" % i for i in range(N1)]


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


def feat2(flow, h):
    return feat1(flow) + rate_shape(flow.get("bins", []), h)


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


TRANSFER_WINDOWS = 8
TRANSFER_DOMINANCE = 8
TRANSFER_PACKET_BYTES = 700
TRANSFER_MIN_BURST_MBPS = 0.75
TRANSFER_MIN_BULK_MBPS = 1.0
TRANSFER_MIN_BULK_SECONDS = 6.0


def transfer_shape(proto, packets, windows):
    """Infer TCP transfer shape from early large packets and rolling conntrack intervals.

    Sampled large packets must arrive in a short train (three within 250 ms).
    For streaming, look for downstream delivery, a lull, then delivery again.
    For bulk, require three consecutive similarly busy windows in either direction.
    Keep an idle tail out of the shape calculation so flow teardown isn't a burst.
    """
    unknown = ("other", 0.5, True)
    if proto != "tcp" or len(windows) < 3:
        return unknown
    # A reset or incomplete interval breaks the run of observed windows.
    good = []
    for dt, ub, db, up, dp in windows:
        if dt <= 0 or min(ub, db, up, dp) < 0:
            good.clear()
        else:
            good.append((dt, ub, db, up, dp))
    while good and good[-1][1] + good[-1][2] == 0:
        good.pop()
    if len(good) < 3:
        return unknown

    up, down = sum(w[1] for w in good), sum(w[2] for w in good)
    downstream = down > up
    dominant, reverse = (down, up) if downstream else (up, down)
    packets_sent = sum(w[4 if downstream else 3] for w in good)
    if (dominant < TRANSFER_DOMINANCE * reverse or not packets_sent
            or dominant < TRANSFER_PACKET_BYTES * packets_sent):
        return unknown
    direction = -1 if downstream else 1
    large = [t for t, size, _ in packets if direction * size >= TRANSFER_PACKET_BYTES]
    if not any(end - start <= 0.25 for start, end in zip(large, large[2:])):
        return unknown

    byte_index = 2 if downstream else 1
    rates = [w[byte_index] * 8e-6 / w[0] for w in good]
    if downstream:
        for i in range(1, len(rates) - 1):
            flank = min(max(rates[:i]), max(rates[i + 1:]))
            if flank >= TRANSFER_MIN_BURST_MBPS and rates[i] <= 0.45 * flank:
                return "streaming", 1.0, False

    recent = rates[-3:]
    if (sum(w[0] for w in good[-3:]) >= TRANSFER_MIN_BULK_SECONDS
            and min(recent) >= TRANSFER_MIN_BULK_MBPS and max(recent) <= 2.5 * min(recent)):
        return "bulk", 1.0, False
    return unknown


RT_MIN_DT = 0.5
RT_MIN_PPS = 20.0
RT_MIN_BPS = 20_000.0
RT_MAX_BPS = 4_000_000.0
RT_MIN_RATIO = 0.15
RT_PROMOTE_N = 2
RT_DEMOTE_HI_N = 2
RT_DEMOTE_LO_PPS = 8.0
RT_DEMOTE_LO_RATIO = 0.05
RT_DEMOTE_LO_N = 4
RT_COOLDOWN_S = 3.0


def realtime_step(st: dict, win: tuple, now: float) -> bool:
    """Stateful behavioural detector for bidirectional real-time UDP flows."""
    dt, ub, db, up, dp = win
    if dt < RT_MIN_DT or now < st.get("cooldown_until", 0.0):
        return bool(st.get("promoted", False))
    up_pps, dn_pps = up / dt, dp / dt
    up_bps, dn_bps = ub * 8.0 / dt, db * 8.0 / dt
    max_b = max(ub, db)
    ratio = (min(ub, db) / max_b) if max_b > 0 else 0.0
    metrics = f"pps={up_pps:.0f}/{dn_pps:.0f} kbps={up_bps/1e3:.0f}/{dn_bps/1e3:.0f} ratio={ratio:.2f}"
    if st.get("promoted"):
        hi = up_bps > RT_MAX_BPS or dn_bps > RT_MAX_BPS
        lo = up_pps < RT_DEMOTE_LO_PPS or dn_pps < RT_DEMOTE_LO_PPS or ratio < RT_DEMOTE_LO_RATIO
        st["hi"] = st.get("hi", 0) + 1 if hi else 0
        st["lo"] = st.get("lo", 0) + 1 if lo else 0
        if st["hi"] >= RT_DEMOTE_HI_N or st["lo"] >= RT_DEMOTE_LO_N:
            st.update(promoted=False, qual=0, hi=0, lo=0, cooldown_until=now + RT_COOLDOWN_S,
                      reason=("demote_high_rate: " if st["hi"] >= RT_DEMOTE_HI_N else "demote_low_act: ") + metrics)
            return False
        st["reason"] = "rt: " + metrics
        return True
    qual = (up_pps >= RT_MIN_PPS and dn_pps >= RT_MIN_PPS
            and RT_MIN_BPS <= up_bps <= RT_MAX_BPS and RT_MIN_BPS <= dn_bps <= RT_MAX_BPS
            and ratio >= RT_MIN_RATIO)
    if qual:
        st["qual"] = st.get("qual", 0) + 1
        if st["qual"] >= RT_PROMOTE_N:
            st.update(promoted=True, hi=0, lo=0, reason="rt: " + metrics)
            return True
        st["reason"] = f"rt_cand({st['qual']}/{RT_PROMOTE_N}): " + metrics
    else:
        st["qual"] = 0
        st["reason"] = "rt_skip: " + metrics
    return False


# ----------------------------------------------------------------------------- ML model
def _have_numpy():
    try:
        import numpy  # noqa: F401
        return True
    except ImportError:
        return False


class Model:
    """two calibrated XGBoost models (stage 1 / stage 2). Calibration = temperature or isotonic,
    whichever gave the lower ECE on the held-out calibration fold (stored in the bundle)."""

    def __init__(self, path):
        path = str(path)
        if not path.endswith(".json") and not _have_numpy():
            path = os.path.splitext(path)[0] + ".json"  # router build: no numpy/xgboost, use the exported trees
        if path.endswith(".json"):
            from halo import treemodel
            b = treemodel.load(path)
        else:
            with open(path, "rb") as f:
                b = pickle.load(f)
        self.b = b
        self.version = b.get("version", "?")

    @staticmethod
    def _cal(p, cal):
        if cal["kind"] == "temperature":
            q = [max(x, 1e-12) ** (1.0 / cal["T"]) for x in p]
        else:
            q = [max(1e-9, float(iso.predict([x])[0])) for x, iso in zip(p, cal["iso"])]
        s = sum(q)
        return [x / s for x in q]

    def _predict(self, stage, x):
        m = self.b["m%d" % stage]
        if hasattr(m, "trees"):  # halo.treemodel.Booster
            p = m.predict_proba(x)
        else:
            import numpy as np
            p = m.predict_proba(np.asarray([x], dtype=float))[0].tolist()
        p = self._cal(p, self.b["cal%d" % stage])
        i = max(range(len(p)), key=lambda k: p[k])
        return CLASSES[i], p[i], p

    def predict1(self, flow):
        return self._predict(1, feat1(flow))

    def predict2(self, flow, h):
        return self._predict(2, feat2(flow, h))


def ece(probs, labels, bins=15):
    """expected calibration error of the top-1 confidence"""
    n = len(labels)
    tot = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i in range(n) if lo < max(probs[i]) <= hi or (b == 0 and max(probs[i]) == 0)]
        if not idx:
            continue
        conf = sum(max(probs[i]) for i in idx) / len(idx)
        acc = sum(1 for i in idx if max(range(len(probs[i])), key=lambda k: probs[i][k]) == labels[i]) / len(idx)
        tot += len(idx) / n * abs(acc - conf)
    return tot
