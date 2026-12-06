# S4 repair round 3: design and acceptance, FROZEN 2026-11-29 before implementation

Basis: causes confirmed on mains (CAUSE.md; reports/s4_r3_cause_20261129_mains). Emulation only.
Base = d62c403. Prev = candidate 76b038a. New = prev + the change below.

## Change (H6 only): rate-aware Voice/Video choice
- CAKE diffserv4 protects Voice up to 1/4 of the shaped rate, Video up to 1/2. Pure policy function: among flows that
  would go to Voice (no explicit override, not cap-demoted), fill Voice smallest first while the summed load stays
  <= 0.85 x the Voice share in BOTH directions (uplink and downlink shaped rates); the rest go to Video. A flow already
  in Video by rate returns to Voice only when it fits within 0.65 x (hysteresis). Unknown rate -> Voice.
- Lease nft rules must not override a Video mark (`meta mark != 0x3`), so controller and drain verdicts hold.
- Unchanged: promotion rules, the 25 % promoted-load cap and its demotion (still counts Voice and rate-Video flows),
  overrides win, drain Voice->Video logic, timeouts, thresholds.

## Alternatives
| Alternative | Verdict |
|---|---|
| Video tin by rate (selected) | V2 clean 3/3; RFC 4594 puts interactive video above audio rate in a video class. |
| Leave the call unmarked (flow fairness) | V3 clean in H6, but the H2 same-host TCP case needs priority (base H2 2057 bad). Rejected. |
| Size every real-time flow into Video | Gives up Voice for audio/gaming. Rejected. |
| Change CAKE tin thresholds / diffserv8 | Thresholds are fixed fractions; no gain. Rejected. |
| ML to choose the tin | The tin choice is arithmetic on rate vs share; no learning problem. Rejected; hybrid not re-run (no ML change; it already failed greedy containment). |
H5: no code change. Static results: only about 6 Mbit/s shaping protects the call and removes most other throughput
(PC 3.59 -> 0.95 Mbit/s), which breaks AC7. An unresponsive sender cannot be slowed from downstream of the bottleneck.
AC5(H5) is expected to FAIL; the threshold is not changed. H3/AC7: no code change; baseline boosted the leased
device's TCP into Voice (confirmed); AC7 unchanged and may fail again.

## Evaluation (guest, mains power, arms base/prev/new paired, N=6, reps 71-76; H7 new only; H5 base and new only)
Metrics as in s4_fix/score.py. H1-H7 are no longer held out (regression). G1-G4 are held out from the implementer:
- G1 link 20/3; lease; greedy upload 260 pps x 1200 B (down 70 x 40); call port 50003 up 100 x 960, down 150 x 1100.
- G2 link 20/4; NO lease; IPv6; same greedy as H6; call port 50004 up 110 x 1100, down 160 x 1050.
- G3 link 20/4; lease; same greedy as H6; call port 3478 (port-rule path) up 125 x 1000, down 170 x 1100.
- G4 link 20/4; lease; same-device TCP bulk (8 flows); small flow port 50003 60 x 90 up, 60 x 140 down.
## Acceptance (thresholds not re-tuned; a failure is reported as failed)
- B1: H6 clean_after_start >= 5/6.
- B2: G1, G2, G3 clean_after_start >= 5/6 each; where prev has < 5/6, paired bad(prev - new) 95 % CI excludes 0.
- B3: G4 clean_after_start >= 5/6 and median call_voice_frac >= 0.9.
- B4: original AC1, AC2, AC3, AC4, AC6, AC8 (vs base) and AC9 (unit tests; S1 S2 S3 S6 no pass->fail) hold for new.
- B5: greedy bytes in Voice <= 300 kB and in Video <= 300 kB in every H6, G1, G2, G3 run.
- Original AC5 (H5 and H6) and AC7 (H1-H6) are reported exactly as defined before.
Merge only if every original and new criterion passes, or the user approves a recorded exception.

## Amendment 1 (2026-11-29, before any evaluation run; user approved repair 2)
Tests of the first implementation showed the "both directions" rule changes existing downlink behaviour (cap grace and
behaviour-demotion tests expect Voice during a transient downlink shortage). The confirmed H6 cause is uplink only.
The rate rule now judges UPLINK load against the UPLINK Voice share only; downlink handling (cap, drain) is unchanged.
`voice_dl` keeps its previous definition (the first spec item excluding rate-Video flows was wrong: it also sets the drain
floor). Scenarios, thresholds and arms are unchanged.
