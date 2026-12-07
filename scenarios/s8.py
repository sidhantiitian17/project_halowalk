#!/usr/bin/env python3
"""S8 "sudden call" (POST-HOC emulation, separate from the pre-registered matrix): job plan and dry-run.

Arms (scenario names, config is always C3): S8N no intent, S8A halo.autointent running, S8U a source=ui timer posted
15 s after the call starts, S8L a source=laya request 15 s after the call starts (the parse is simulated: no model in
the rig). Timing: 20/4 Mbit/s link, 8-flow bulk download from 0 s, a 30 s call on UDP/443 from 10 s.

  python3 scenarios/s8.py --dry-run --reps 1201 1202 1203      validate and print the job plan
  python3 scenarios/s8.py --reps 1201 1202 1203 > s8.jobs      write the vmlab job file

Run (not part of this change): /home/prashast-sidhant/halowalk/.orchestra/vmlab/vmlab.sh RUN_ID SOURCE_DIR s8.jobs
"""
import argparse, random, re, sys

ARMS = {"S8N": "no intent", "S8A": "auto-detect (halo.autointent)", "S8U": "UI timer at call start + 15 s",
        "S8L": "Laya request at call start + 15 s (simulated parse)"}
CONFIG = "C3"
CALL_START_S, CALL_DUR_S, INTENT_DELAY_S, INTENT_TTL_S = 10, 30, 15, 3600
LAYA_TEXT = "next 1 hour meri call smooth rakho"
REP_MIN = 1201                                   # S8 reps live in their own range, away from registered reps
LINE = re.compile(r"(S8[NAUL]) (C3) (\d+)")


def job_lines(reps, seed=0):
    """Blocks of one rep per arm, arm order shuffled per block with a fixed seed (paired by rep)."""
    rng = random.Random(seed)
    lines = []
    for rep in reps:
        arms = list(ARMS)
        rng.shuffle(arms)
        lines += [f"{arm} {CONFIG} {rep}" for arm in arms]
    return lines


def validate(lines):
    seen, reps = set(), {}
    for line in lines:
        m = LINE.fullmatch(line.strip())
        if not m:
            raise ValueError(f"bad job line {line!r}")
        arm, _, rep = m.groups()
        if int(rep) < REP_MIN:
            raise ValueError(f"rep {rep} is outside the post-hoc S8 range (>= {REP_MIN})")
        if (arm, rep) in seen:
            raise ValueError(f"duplicate job {line!r}")
        seen.add((arm, rep))
        reps.setdefault(rep, set()).add(arm)
    unpaired = {r: sorted(set(ARMS) - a) for r, a in reps.items() if a != set(ARMS)}
    if unpaired:
        raise ValueError(f"every rep needs all four arms; missing {unpaired}")
    return len(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--reps", type=int, nargs="+", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    lines = job_lines(a.reps, a.seed)
    n = validate(lines)
    if a.dry_run:
        print(f"S8 dry run: {n} jobs valid, {len(a.reps)} paired reps, arms:")
        for arm, text in ARMS.items():
            print(f"  {arm}: {text}")
        print(f"  call at +{CALL_START_S} s for {CALL_DUR_S} s; intent at call +{INTENT_DELAY_S} s, ttl {INTENT_TTL_S} s")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
