# S4 round 3: controlled cause experiments, predictions FROZEN 2026-11-29 before any run

Approved by the user ("Approve the next S4 repair round"). Emulation only (disposable KVM guest).
Basis: re-analysis of the stored round-2 raw data (reports/s4_fix_20261129/raw_eval.tar.xz); no new runs yet.

## Observed in stored data (not yet causal proof)
- H6 uplink: steady ~10 call packets/s lost = wan0 Voice-tin drops; call 1.04 Mbit/s vs Voice share 3.8/4 = 0.95.
- H5 downlink: modem FIFO holds 100-500 kB while the greedy UDP runs; router CAKE backlog reaches 2.2 MB while the
  controller cuts the shaper to 6 Mbit/s; call delay returns to 11 ms when the greedy flow ends.
- H3: base admitted the leased laptop's TCP to Voice (2.04 MB). Candidate: laptop bulk 10.49 -> 7.54 MB, TV 4.17 ->
  5.81 Mbit/s, PC 7.02 -> 6.53. (H3 inherits the default 8-flow same-device bulk.)

## Static experiments (no controller, hand-set marks, one factor per variant, N=3, 15 s of call)
Call "clean" = loss < 1 % and p99 one-way delay < 100 ms, from call start + 2 s, both directions.
H6 traffic (20/4, shaper 19/3.8):
| id | change | prediction |
|---|---|---|
| V1 | call Voice, greedy up BE (reproduction) | uplink loss 5-12 % in 3/3 |
| V2 | call Video | clean 3/3 |
| V3 | call unmarked (flow fairness) | clean 3/3 |
| V4 | call Voice, call uplink 100 pps (0.87 Mbit/s) | uplink loss < 1 % 3/3 |
| V5 | call Voice, no greedy | clean 3/3 |
H5 traffic (20/4, uplink shaper 3.8):
| id | change | prediction |
|---|---|---|
| W1 | shaper dl 19 ingress, call Voice (no controller) | not clean 3/3, median modem backlog > 100 kB |
| W2 | W1 without TCP background (pc, tv) | clean 3/3 |
| W3 | W1 without greedy | clean 3/3 |
| W4 | ingress 12 and 6, call Voice and Video | no variant clean (drops charged to the shaper starve it) |
| W5 | NO ingress keyword, dl 6, call Video | modem backlog median < 50 kB and clean 3/3, other-host goodput falls |
| W6 | no ingress keyword, dl 19, call Voice | not clean (modem queue stands) |
Cause statements are accepted only if their reproduction variant AND their removal variant both come out as predicted.
## H3 ablation (full controller scenario H3, N=6, reps 61-66)
A = candidate 76b038a plus one rule: non-UDP lease admission to Voice restored. Prediction: A returns PC median to
>= 0.98 x base and TV to <= 4.6 Mbit/s. If not, the TCP-boost explanation of H3 is rejected.
