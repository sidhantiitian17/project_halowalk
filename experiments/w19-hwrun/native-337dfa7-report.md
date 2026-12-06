# W19 hardware campaign

Each metric row is one trial. Native proof for S6 covers the adaptive window before rollback and kill.
Scope: native emulation only. Missing native rows remain incomplete.

- campaign restore: after-00 CLEAN, after-01 CLEAN, after-02 CLEAN
- native restore: after-00 CLEAN
- Pinned baseline before-native CLEAN
- Pinned baseline after-native CLEAN
- Pinned baseline final CLEAN

## native emulation

| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Notes |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| native/S1/C0/r01 | off | download | call OWD | 542.69 | 608.92 | 609.58 | 0.51 | 3325 | 17.46 |  |
| native/S1/C1/r01 | static | download | call OWD | 10.37 | 10.72 | 11.18 | 0.00 | 3400 | 16.05 |  |
| native/S1/C3/r01 | halo | download | call OWD | 10.36 | 10.66 | 11.10 | 0.00 | 3400 | 16.05 |  |
| native/S2/C1/r01 | static | download | call OWD | 10.23 | 1193.59 | 1208.79 | 0.48 | 12181 | 32.27 | Capacity down and up steps recorded |
| native/S2/C3/r01 | halo | download | call OWD | 10.26 | 12.59 | 76.26 | 0.03 | 12236 | 24.41 | Capacity down and up steps recorded |
| native/S4/C3/r01 | halo | download | call OWD | 10.45 | 11.27 | 15.51 | 0.00 | 2723 | 7.45 | Crash lease expiry 15.03 s (PASS); Bulk floor 3.15 Mbit/s (PASS) |
| native/S6/C3/r01 |  |  |  |  |  |  |  |  |  | Incomplete: no call samples in the load window |
| native/S7/C3/r01 | halo | download | call OWD | 10.37 | 10.66 | 11.09 | 0.00 | 3400 | 15.68 |  |
| native/CPU/C1/r01 |  |  |  |  |  |  |  |  |  | Incomplete: invalid measurement: nan |
| native/CPU/C3/r01 | halo | download | call OWD | 10.16 | 10.28 | 10.31 | 0.00 | 4933 | 43.62 | Controller CPU 0.75% of one core |
| native/S1/C0/r02 | off | download | call OWD | 542.48 | 608.89 | 609.51 | 0.51 | 3325 | 17.42 |  |
| native/S1/C1/r02 | static | download | call OWD | 10.37 | 10.67 | 11.19 | 0.00 | 3400 | 15.96 |  |
| native/S1/C3/r02 | halo | download | call OWD | 10.37 | 10.66 | 11.09 | 0.00 | 3400 | 15.96 |  |
| native/S2/C1/r02 | static | download | call OWD | 10.23 | 1159.53 | 1208.58 | 0.48 | 12181 | 32.25 | Capacity down and up steps recorded |
| native/S2/C3/r02 | halo | download | call OWD | 10.26 | 12.47 | 78.13 | 0.02 | 12237 | 24.62 | Capacity down and up steps recorded |
| native/S4/C3/r02 | halo | download | call OWD | 10.45 | 11.19 | 15.51 | 0.00 | 2723 | 7.38 | Crash lease expiry 15.04 s (PASS); Bulk floor 4.19 Mbit/s (PASS) |
| native/S6/C3/r02 |  |  |  |  |  |  |  |  |  | Incomplete: no call samples in the load window |
| native/S7/C3/r02 | halo | download | call OWD | 10.36 | 10.66 | 11.11 | 0.00 | 3400 | 15.68 |  |
| native/CPU/C1/r02 |  |  |  |  |  |  |  |  |  | Incomplete: invalid measurement: nan |
| native/CPU/C3/r02 | halo | download | call OWD | 10.16 | 10.28 | 10.31 | 0.00 | 4933 | 43.58 | Controller CPU 0.80% of one core |
| native/S1/C0/r03 | off | download | call OWD | 543.54 | 608.93 | 609.60 | 0.42 | 3327 | 17.41 |  |
| native/S1/C1/r03 | static | download | call OWD | 10.37 | 10.67 | 11.13 | 0.00 | 3400 | 16.00 |  |
| native/S1/C3/r03 | halo | download | call OWD | 10.36 | 10.66 | 11.16 | 0.00 | 3400 | 16.05 |  |
| native/S2/C1/r03 | static | download | call OWD | 10.23 | 1130.02 | 1208.60 | 0.48 | 12181 | 32.25 | Capacity down and up steps recorded |
| native/S2/C3/r03 | halo | download | call OWD | 10.26 | 12.51 | 78.88 | 0.02 | 12237 | 24.40 | Capacity down and up steps recorded |
| native/S4/C3/r03 | halo | download | call OWD | 10.43 | 11.26 | 14.68 | 0.00 | 2723 | 7.45 | Crash lease expiry 15.03 s (PASS); Bulk floor 4.19 Mbit/s (PASS) |
| native/S6/C3/r03 |  |  |  |  |  |  |  |  |  | Incomplete: no call samples in the load window |
| native/S7/C3/r03 | halo | download | call OWD | 10.37 | 10.65 | 11.05 | 0.00 | 3400 | 15.68 |  |
| native/CPU/C1/r03 |  |  |  |  |  |  |  |  |  | Incomplete: invalid measurement: nan |
| native/CPU/C3/r03 | halo | download | call OWD | 10.16 | 10.28 | 10.31 | 0.00 | 4933 | 43.59 | Controller CPU 0.65% of one core |

Verified trials: 24/30.
Phase gate: STOP (24/30 verified, 0 measured safety failures).

Trials with measured safety failures: 0.
Campaign evidence: INCOMPLETE.
