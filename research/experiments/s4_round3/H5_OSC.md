# H5 controller oscillation: prediction and decision rule, FROZEN 2026-11-29 before running

Full controller scenario H5 (guest.sh spec H5), same tree in both arms, N=6 paired seeds: `on` = default,
`off` = `--autorate 0` (shaper held at 0.95 x plan). Metric: call "bad" packets (lost or > 100 ms), downlink;
secondary: PC and TV goodput, clean_after_start.
Prediction: neither arm is clean (modem FIFO stands, as static W1). `off` has fewer bad packets than `on`.
Rule: oscillation "contributes" only if the paired bootstrap 95 % CI of bad(on - off) is above 0.

## Arithmetic bound (analysis, not a measurement)
H5 offers 13.9 Mbit/s unresponsive greedy + 1.55 Mbit/s call on a 20 Mbit/s modem, leaving about 4.5 Mbit/s for all
other hosts if the modem queue is to stay empty. Round-2 base PC + TV counters were about 5.4 Mbit/s (counted before
the shaper, so they may include later drops). If delivered goodput is near that, AC5(H5) clean and AC7 (>= 95 %) on H5
cannot both hold for any router-side method. This is a claim to test against delivered (not offered) goodput.
