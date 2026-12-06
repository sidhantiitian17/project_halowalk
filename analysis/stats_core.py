#!/usr/bin/env python3
"""Reference implementation of the registered decision statistics (round 6; preregistration.md "Statistics").
Exact rational arithmetic throughout (fractions.Fraction); no floating-point epsilon anywhere.
P7.1 ports this module verbatim to Codebase/analysis/stats_core.py; the scorer, the S8 pilot/power simulation and the
evidence-brief generator MUST all call these functions (single implementation).

Registered conventions
- Input: one paired difference d_i per complete block (ms), produced ONLY by pair_difference() from the two per-run
  quantile texts (each quantized first). Fixtures may pass exact rationals directly to the test functions.
- Invalid input (None, NaN, +-inf, non-numeric) -> InvalidBlock (the block is INVALID, never silently dropped).
- Completeness: a member is evaluated only with exactly the frozen N complete blocks; otherwise WITHHELD (missing arm/block).
- Test: Wilcoxon signed-rank, EXACT for every N up to the cap of 96 (no normal approximation anywhere). Zeros (d_i - delta
  == 0) are dropped; tied |values| receive midranks; the null is the exact distribution of W+ over all sign assignments
  of the OBSERVED nonzero midranks (dynamic programming over doubled ranks). Result is invariant to row order.
- Confidence bounds: Walsh-average order statistics (Hodges-Lehmann construction). For a one-sided level 1 - a:
  c = largest integer with P0(W+ <= c) <= a under the untied null for N; upper bound = W_(M - c), lower bound = W_(c + 1),
  M = N(N+1)/2, Walsh averages sorted ascending (all N values, zeros included). If no such c exists the bound is +-inf.
- Superiority member (D1-D4, D6, F3, F7), margin delta0 = -5 ms, family size m:
      release  <=>  p_lower(d - delta0) <= alpha/m   AND   upper_bound(d, alpha/m) <= delta0        (both required)
- Harm VETO (precautionary, withholds release; per-member false-veto rate <= 2 alpha/m by the union bound):
      p_upper(d) <= alpha/m   OR   lower_bound(d, alpha/m) > 0
- Harm CLAIM (calibrated, reported as demonstrated harm):  p_upper(d) <= alpha/m  (exact; family FWER <= alpha, Bonferroni)
- Raw input (round 5): per-run quantile TEXT -> strict decimal parse -> quantize EACH to 0.001 ms (half even) -> subtract
  (pair_difference). Floats are not accepted on the decision path. Confirmatory members need unique block ids and the
  frozen N; pilot bootstrap draws must be tagged (draw_index, source_block_id).
- Equivalence (D5, F4), band +-5 ms:
      release  <=>  max(p_upper(d + 5), p_lower(d - 5)) <= alpha/m  AND  lower_bound(d, alpha/m) > -5  AND  upper_bound(d, alpha/m) < +5
  (the two one-sided bounds at alpha/m form the two-sided 1 - 2alpha/m interval; strict inclusion inside the open band).
- Family decision (round 6): ONE entry decide_family(frozen spec, run records, guards). The spec fixes the comparison ids, the
  registered block ids per comparison (N in [12, 96]) and the guard names; records are identity-checked (no duplicate,
  unregistered or missing comparison/block) BEFORE differences are extracted; pilot draws must use one validated source block
  across all comparisons per draw id. Harm claims, vetoes and failed guards are reported on every path.
"""
import math
from decimal import Decimal
from fractions import Fraction

ALPHA = Fraction(1, 20)
N_CAP = 96

class InvalidBlock(ValueError):
    pass

def exact(x, quantize=True):
    if isinstance(x, bool) or x is None:
        raise InvalidBlock(f"invalid value {x!r}")
    if isinstance(x, Fraction):
        v = x
    elif isinstance(x, int):
        v = Fraction(x)
    elif isinstance(x, float):
        if not math.isfinite(x): raise InvalidBlock(f"non-finite value {x!r}")
        v = Fraction(x)
    elif isinstance(x, (str, Decimal)):
        try: d = Decimal(str(x))
        except Exception: raise InvalidBlock(f"non-numeric value {x!r}")
        if not d.is_finite(): raise InvalidBlock(f"non-finite value {x!r}")
        v = Fraction(d)
    else:
        raise InvalidBlock(f"non-numeric value {x!r}")
    if quantize:
        q = Fraction(1, 1000)                 # registered resolution 0.001 ms
        v = round(v / q) * q                  # Fraction.__round__ rounds half to even, exactly
    return v

def as_block(values, quantize=True):
    return [exact(v, quantize) for v in values]

def _midranks(vals):
    a = sorted(abs(v) for v in vals); rank = {}; i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and a[j + 1] == a[i]: j += 1
        rank[a[i]] = Fraction(i + 1 + j + 1, 2); i = j + 1
    return [rank[abs(v)] for v in vals]

def _null(doubled):
    cnt = {0: 1}
    for k in doubled:
        new = dict(cnt)
        for w, c in cnt.items(): new[w + k] = new.get(w + k, 0) + c
        cnt = new
    return cnt

def p_lower(x):
    """exact one-sided p for H1: median < 0 (small W+). Zeros dropped; midranks; observed-rank null."""
    nz = [v for v in x if v != 0]
    if not nz: return Fraction(1)
    rk = _midranks(nz); doubled = [int(2 * r) for r in rk]
    w2 = sum(d for d, v in zip(doubled, nz) if v > 0)
    cnt = _null(doubled)
    return Fraction(sum(c for w, c in cnt.items() if w <= w2), 2 ** len(nz))

def p_upper(x):
    return p_lower([-v for v in x])

def _untied_cdf(n):
    cnt = _null([2 * r for r in range(1, n + 1)])
    tot = 2 ** n; acc = 0; cdf = {}
    for w2 in sorted(cnt):
        acc += cnt[w2]; cdf[w2 // 2] = Fraction(acc, tot)
    return cdf

_CDF = {}
def critical(n, a):
    """largest c with P0(W+ <= c) <= a for the untied null of size n, or None."""
    if n not in _CDF: _CDF[n] = _untied_cdf(n)
    best = None
    for c, pr in sorted(_CDF[n].items()):
        if pr <= a: best = c
        else: break
    return best

def walsh(d):
    n = len(d); return sorted((d[i] + d[j]) / 2 for i in range(n) for j in range(i, n))

def upper_bound(d, a):
    c = critical(len(d), a)
    if c is None: return math.inf
    w = walsh(d); return w[len(w) - 1 - c]

def lower_bound(d, a):
    c = critical(len(d), a)
    if c is None: return -math.inf
    return walsh(d)[c]

def _complete(d, n_frozen):
    return n_frozen is None or len(d) == n_frozen

def superiority(d, m, margin=Fraction(-5), n_frozen=None):
    a = ALPHA / m
    if not _complete(d, n_frozen): return {"status": "WITHHELD", "reason": f"N={len(d)} != frozen {n_frozen}", "release": False}
    p = p_lower([v - margin for v in d]); ub = upper_bound(d, a)
    return {"status": "EVALUATED", "p": p, "ub": ub, "p_ok": p <= a, "ub_ok": ub <= margin, "release": p <= a and ub <= margin}

def harm_claim(d, m):
    """calibrated positive harm decision: exact one-sided test (H1: median > 0) at alpha/m.
    Exactness of the conditional sign-flip null gives P(claim) <= alpha/m per member; Bonferroni gives family FWER <= alpha."""
    p = p_upper(d); return {"p": p, "claim": p <= ALPHA / m}

def harm_veto(d, m):
    """precautionary harm VETO (never a harm claim): p_upper <= alpha/m OR LB(alpha/m) > 0. Its per-member false-veto
    rate under the null is at most 2*alpha/m (union bound); fixture: 53/4096 at N = 14 with m = 4 (< 2*alpha/4).
    A veto only withholds a release; it is reported as 'possible harm', never as demonstrated harm."""
    a = ALPHA / m; p = p_upper(d); lb = lower_bound(d, a)
    return {"p": p, "lb": lb, "veto": p <= a or lb > 0}

def harm(d, m):   # backwards-compatible name used by fixtures: the precautionary veto
    h = harm_veto(d, m); return {"p": h["p"], "lb": h["lb"], "harm": h["veto"]}

def equivalence(d, m, band=Fraction(5), n_frozen=None):
    a = ALPHA / m
    if not _complete(d, n_frozen): return {"status": "WITHHELD", "release": False}
    p1 = p_upper([v + band for v in d]); p2 = p_lower([v - band for v in d])
    lb, ub = lower_bound(d, a), upper_bound(d, a)
    return {"status": "EVALUATED", "p": max(p1, p2), "lb": lb, "ub": ub,
            "release": max(p1, p2) <= a and lb > -band and ub < band}

# ---------------- raw input conversion (single registered order) ----------------
import re as _re
_DEC = _re.compile(r"-?(0|[1-9][0-9]{0,5})(\.[0-9]{1,9})?")   # fullmatch only: no trailing newline/space

def parse_ms(text):
    """strict decimal text in ms (no exponent, sign only '-', no spaces, <= 6 integer digits, <= 9 decimals)"""
    if not isinstance(text, str) or not _DEC.fullmatch(text): raise InvalidBlock(f"malformed ms text {text!r}")
    try: return Fraction(Decimal(text))
    except (ArithmeticError, ValueError): raise InvalidBlock(f"malformed ms text {text!r}")   # never leak a foreign exception

def quantize_ms(v):
    q = Fraction(1, 1000); return round(v / q) * q          # exact, half to even

def pair_difference(arm_text, comparator_text):
    """REGISTERED ORDER: parse each run's per-run quantile text, quantize EACH to 0.001 ms (half even), then subtract."""
    return quantize_ms(parse_ms(arm_text)) - quantize_ms(parse_ms(comparator_text))

# ---------------- family decision: ONE entry (round 8) ----------------
N_MIN, N_MAX = 12, 96
PREDICATES = ("S", "E")   # S = superiority / non-inferiority with margin delta; E = equivalence with band delta
GUARD_STATS = ("all_true", "hl_le", "lb_ge", "ub_le", "min_ge", "max_le")

def hodges_lehmann(x):
    w = walsh(x); k = len(w); return (w[(k - 1) // 2] + w[k // 2]) / 2

def guard_value(rule, xs, m):
    """registered guard calculation over the panel's observations WITH multiplicity (one entry per block or draw)"""
    st_, t = rule["stat"], (parse_ms(rule["threshold"]) if rule["stat"] != "all_true" else None)
    if st_ == "all_true": return all(xs)
    if st_ == "hl_le": return hodges_lehmann(xs) <= t
    if st_ == "lb_ge": return lower_bound(xs, ALPHA / m) >= t
    if st_ == "ub_le": return upper_bound(xs, ALPHA / m) <= t
    if st_ == "min_ge": return min(xs) >= t
    return max(xs) <= t

def _spec_check(spec):
    """the frozen spec is a reviewed artefact: any defect in it raises InvalidBlock (nothing is decided)"""
    if not isinstance(spec, dict): raise InvalidBlock("spec must be a dict")
    mem = spec.get("members")
    if not isinstance(mem, dict) or not mem: raise InvalidBlock("frozen spec has no members")
    mode = spec.get("mode", "confirm")
    if mode not in ("confirm", "pilot"): raise InvalidBlock(f"unknown mode {mode!r}")
    for cid, ms in mem.items():
        if not isinstance(ms, dict) or ms.get("predicate") not in PREDICATES: raise InvalidBlock(f"spec: {cid} needs predicate S or E")
        d = parse_ms(ms.get("delta", ""))
        if ms["predicate"] == "E" and d <= 0: raise InvalidBlock(f"spec: {cid} equivalence band must be positive")
        if mode == "confirm":
            blocks = ms.get("blocks", spec.get("blocks"))      # per-member block list (F2/F5 mix cells of different N)
            if not isinstance(blocks, (list, tuple)) or len(set(blocks)) != len(blocks) or not all(isinstance(x, str) for x in blocks): raise InvalidBlock(f"spec: {cid} blocks must be unique strings")
            if not (N_MIN <= len(blocks) <= N_MAX): raise InvalidBlock(f"spec: {cid} N={len(blocks)} outside [{N_MIN},{N_MAX}]")
    m = spec.get("m", len(mem))
    if type(m) is not int or m < len(mem): raise InvalidBlock("spec: multiplicity m must be an int >= the number of members")
    g = spec.get("guards")
    if not isinstance(g, (list, tuple)) or not g or len(set(g)) != len(g): raise InvalidBlock("frozen spec needs unique guard names")
    rules = spec.get("guard_rules")
    if rules is not None or mode == "pilot":
        if not isinstance(rules, dict) or set(rules) != set(g): raise InvalidBlock("spec: guard_rules must define every guard (required in pilot mode)")
        for k, r in rules.items():
            if not isinstance(r, dict) or r.get("stat") not in GUARD_STATS: raise InvalidBlock(f"spec: guard {k} has no registered statistic")
            if r["stat"] != "all_true": parse_ms(r.get("threshold", ""))
    if mode == "pilot":
        src, draws, n = spec.get("sources"), spec.get("draws"), spec.get("n")
        if not isinstance(src, (list, tuple)) or not src or len(set(src)) != len(src) or not all(isinstance(x, str) for x in src): raise InvalidBlock("pilot spec needs unique sources")
        if not isinstance(draws, (list, tuple)) or any(x not in src for x in draws): raise InvalidBlock("pilot draws must name registered sources")
        if type(n) is not int or n != len(draws): raise InvalidBlock("pilot spec: candidate n must equal the number of frozen draws")
        if not (N_MIN <= n <= N_MAX): raise InvalidBlock(f"spec: N={n} outside [{N_MIN},{N_MAX}]")
        sh = spec.get("shift", {})
        if not isinstance(sh, dict) or set(sh) - set(mem): raise InvalidBlock("pilot shift must be keyed by member")
        for v in sh.values(): parse_ms(v)
    return mem, m, list(g), mode, rules

def decide_family(spec, records, guards):
    """THE single registered decision entry (round 8). Only the frozen spec is trusted.
    spec (frozen): {"members": {id: {"predicate": "S"|"E", "delta": decimal text, "blocks": [ids] (confirm; optional per member)}},
                    "m": family multiplicity (default = #members), "guards": [names], "mode": "confirm"|"pilot",
                    "guard_rules": {name: {"stat": all_true|hl_le|lb_ge|ub_le|min_ge|max_le, "threshold": text}} (required in pilot),
                    confirm: "blocks": [default paired block ids] (N = len, 12..96 per member)
                    pilot  : "sources": [development source blocks], "draws": [source per draw] (frozen resampling plan),
                             "n": candidate N (= len(draws)), "shift": {id: decimal text} (re-centring per member)}
    records: confirm {"comparison","block","arm","comparator"}; pilot {"comparison","source","arm","comparator"} (WHOLE source
             records; draws are ASSEMBLED here, so a repeated source repeats its values and guard observations by construction)
    guards : with guard_rules: per-unit observations {block or source: {guard: bool or decimal text}}, evaluated by the registered
             statistic over the panel WITH multiplicity (every draw contributes its source's observation);
             without guard_rules (confirm only): family-level verdicts {guard: bool}.
    Pilot: the COMPLETE source panel (every member x every registered source, every guard observation) is validated before any draw.
    Never raises on bad records or guards: a defect invalidates only what it can be attributed to and is reported.
    Returns status RELEASE | NO_RELEASE | WITHHELD | INVALID, per-member outcomes and guard reports.
    Harm CLAIM: only for complete, valid members. Incomplete valid members report 'possible_harm' (precautionary only)."""
    mem, m, gnames, mode, rules = _spec_check(spec)
    reasons = []; inv = {c: [] for c in mem}; vals = {c: {} for c in mem}
    units = {c: (list(mem[c].get("blocks", spec.get("blocks"))) if mode == "confirm" else list(spec["sources"])) for c in mem}
    if not isinstance(records, (list, tuple)): reasons.append("INVALID: records must be a list"); records = []
    for r in records:
        cid = r.get("comparison") if isinstance(r, dict) else None
        if not isinstance(cid, str) or cid not in mem: reasons.append(f"INVALID: unattributable record for {cid!r}"); continue
        u = r.get("block" if mode == "confirm" else "source")
        if not isinstance(u, str) or u not in units[cid]: inv[cid].append(f"unregistered {'block' if mode == 'confirm' else 'source'} {u!r}"); continue
        if u in vals[cid]: inv[cid].append(f"duplicate record for {u!r}"); continue
        try: vals[cid][u] = pair_difference(r.get("arm"), r.get("comparator"))
        except InvalidBlock as e: inv[cid].append(f"{u!r}: {e}"); vals[cid][u] = None
    # guards
    failed, missing, gbad = [], [], []
    if rules is None:   # confirm-mode family-level verdicts
        if not isinstance(guards, dict): gbad.append("guards are not a dict")
        else:
            for k, v in guards.items():
                if k not in gnames: gbad.append(f"unregistered guard {k!r}")
                elif type(v) is not bool: gbad.append(f"non-boolean guard {k!r}")
                elif v is False: failed.append(k)
            missing.extend(k for k in gnames if k not in guards)
    else:
        gunits = sorted({u for c in mem for u in units[c]}) if mode == "confirm" else list(spec["sources"])
        obs = {k: {} for k in gnames}
        if not isinstance(guards, dict): gbad.append("guard observations must be {unit: {guard: value}}")
        else:
            gbad.extend(f"guard observations for unregistered unit {k!r}" for k in guards if not isinstance(k, str) or k not in gunits)
            for u in gunits:
                gd = guards.get(u)
                if not isinstance(gd, dict): missing.extend(f"{u}:{k}" for k in gnames); continue
                for k, v in gd.items():
                    if k not in gnames: gbad.append(f"{u}: unregistered guard {k!r}"); continue
                    try:
                        if rules[k]["stat"] == "all_true":
                            if type(v) is not bool: raise InvalidBlock("needs a boolean")
                            obs[k][u] = v
                        else: obs[k][u] = parse_ms(v)
                    except InvalidBlock as e: gbad.append(f"{u}: guard {k!r} {e}")
                missing.extend(f"{u}:{k}" for k in gnames if k not in gd)
        if not gbad and not missing:
            for k in gnames:
                xs = [obs[k][s_] for s_ in spec["draws"]] if mode == "pilot" else [obs[k][u] for u in gunits]
                if not guard_value(rules[k], xs, m): failed.append(k)
    # pilot: the complete source panel (records: member completeness below; guards: gunits = every registered source above)
    panel_gap = [f"{c}:{s_}" for c in mem for s_ in spec["sources"] if vals[c].get(s_) is None] if mode == "pilot" else []   # reported only
    members = {}
    for cid, ms in mem.items():
        o = {"predicate": ms["predicate"], "delta": ms["delta"], "invalid": list(inv[cid])}
        if mode == "confirm":
            have = [vals[cid][b] for b in units[cid] if vals[cid].get(b) is not None]
            o["n_frozen"], o["n_observed"] = len(units[cid]), len(have)
        else:
            sh = parse_ms(spec.get("shift", {}).get(cid, "0"))
            have = [vals[cid][s_] + sh for s_ in spec["draws"] if vals[cid].get(s_) is not None]
            o["n_frozen"], o["n_observed"] = spec["n"], len(have)
        o["complete"] = not o["invalid"] and o["n_observed"] == o["n_frozen"] and \
            (mode == "confirm" or all(vals[cid].get(s_) is not None for s_ in spec["sources"]))   # pilot: whole source panel
        if o["invalid"]: o.update(decision=None, harm_claim=None, harm_veto=None, possible_harm=None)
        elif o["complete"]:
            dl = parse_ms(ms["delta"])
            o["decision"] = superiority(have, m, dl) if ms["predicate"] == "S" else equivalence(have, m, band=dl)
            o["harm_claim"] = harm_claim(have, m); o["harm_veto"] = harm_veto(have, m); o["possible_harm"] = None
        else:
            o.update(decision=None, harm_claim=None, harm_veto=None)
            o["possible_harm"] = harm_veto(have, m) if have else None     # precautionary: partial data never DEMONSTRATES harm
        members[cid] = o
    out = {"members": members, "failed_guards": sorted(failed), "missing_guards": sorted(missing), "invalid_guards": sorted(gbad), "m": m,
           "incomplete_source_panel": panel_gap}
    invalid = list(reasons) + [f"INVALID: {c} {x}" for c, o in members.items() for x in o["invalid"]] + [f"INVALID: {x}" for x in gbad]
    if invalid: status, why = "INVALID", invalid
    elif any(not o["complete"] for o in members.values()) or missing:
        status, why = "WITHHELD", [f"incomplete {c}" for c, o in members.items() if not o["complete"]] + ([f"missing guards {sorted(missing)}"] if missing else [])
    elif any(o["harm_veto"]["veto"] for o in members.values()): status, why = "NO_RELEASE", ["harm veto"]
    elif failed: status, why = "NO_RELEASE", [f"guard failed {sorted(failed)}"]
    elif all(o["decision"]["release"] for o in members.values()): status, why = "RELEASE", ["all members release"]
    else: status, why = "NO_RELEASE", ["a member does not release"]
    out.update(status=status, release=status == "RELEASE", reason="; ".join(why))
    return out

def normal_approx_p_lower(x):
    """NOT registered; used only by the fixture that shows why the approximation is excluded."""
    nz = [v for v in x if v != 0]; n = len(nz); rk = _midranks(nz)
    w = sum(float(r) for r, v in zip(rk, nz) if v > 0); mu = n * (n + 1) / 4; sd = math.sqrt(n * (n + 1) * (2 * n + 1) / 24)
    z = (w + 0.5 - mu) / sd
    return 0.5 * math.erfc(-z / math.sqrt(2))
