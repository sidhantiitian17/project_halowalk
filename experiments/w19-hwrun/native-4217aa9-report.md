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
| native/S1/C0/r01 | off | download | call OWD | 543.22 | 608.90 | 609.56 | 0.45 | 3325 | 17.37 |  |
| native/S1/C1/r01 | static | download | call OWD | 10.37 | 10.70 | 11.17 | 0.00 | 3400 | 16.05 |  |
| native/S1/C3/r01 | halo | download | call OWD | 10.36 | 10.66 | 11.17 | 0.00 | 3400 | 15.96 |  |
| native/S2/C1/r01 | static | download | call OWD | 10.23 | 1145.94 | 1208.63 | 0.44 | 12186 | 32.25 | Capacity down and up steps recorded |
| native/S2/C3/r01 | halo | download | call OWD | 10.26 | 12.47 | 73.93 | 0.02 | 12237 | 24.42 | Capacity down and up steps recorded |
| native/S4/C3/r01 | halo | download | call OWD | 10.44 | 11.27 | 15.51 | 0.00 | 2723 | 7.34 | Crash lease expiry 15.03 s (PASS); Bulk floor 3.15 Mbit/s (PASS) |
| native/S6/C3/r01 | halo | download | call OWD | 10.37 | 10.66 | 11.14 | 0.00 | 1362 | 12.09 | Rollback 0.00 s (PASS); SAFE after kill 0.09 s (PASS) |
| native/S7/C3/r01 | halo | download | call OWD | 10.37 | 10.66 | 11.12 | 0.00 | 3400 | 15.68 |  |
| native/CPU/C1/r01 | static | download | call OWD | 10.16 | 10.28 | 10.39 | 0.00 | 4933 | 43.62 | Controller CPU 0.00% of one core (static CAKE, no controller process) |
| native/CPU/C3/r01 | halo | download | call OWD | 10.16 | 10.28 | 10.30 | 0.00 | 4933 | 43.62 | Controller CPU 0.75% of one core |
| native/S1/C0/r02 | off | download | call OWD | 541.07 | 608.83 | 609.53 | 0.45 | 3328 | 17.51 |  |
| native/S1/C1/r02 | static | download | call OWD | 10.37 | 10.70 | 11.22 | 0.00 | 3400 | 16.05 |  |
| native/S1/C3/r02 | halo | download | call OWD | 10.37 | 10.66 | 11.08 | 0.00 | 3400 | 16.05 |  |
| native/S2/C1/r02 | static | download | call OWD | 10.23 | 1198.89 | 1209.05 | 0.51 | 12178 | 32.25 | Capacity down and up steps recorded |
| native/S2/C3/r02 | halo | download | call OWD | 10.27 | 12.35 | 77.24 | 0.02 | 12237 | 24.33 | Capacity down and up steps recorded |
| native/S4/C3/r02 | halo | download | call OWD | 10.44 | 11.21 | 15.25 | 0.00 | 2723 | 7.34 | Crash lease expiry 15.03 s (PASS); Bulk floor 3.14 Mbit/s (PASS) |
| native/S6/C3/r02 | halo | download | call OWD | 10.36 | 10.64 | 11.04 | 0.00 | 1362 | 12.18 | Rollback 0.00 s (PASS); SAFE after kill 0.10 s (PASS) |
| native/S7/C3/r02 | halo | download | call OWD | 10.36 | 10.66 | 11.17 | 0.00 | 3400 | 15.73 |  |
| native/CPU/C1/r02 | static | download | call OWD | 10.16 | 10.28 | 10.39 | 0.00 | 4933 | 43.58 | Controller CPU 0.00% of one core (static CAKE, no controller process) |
| native/CPU/C3/r02 | halo | download | call OWD | 10.16 | 10.28 | 10.31 | 0.00 | 4933 | 43.62 | Controller CPU 0.65% of one core |
| native/S1/C0/r03 | off | download | call OWD | 543.76 | 608.99 | 609.62 | 0.53 | 3322 | 17.37 |  |
| native/S1/C1/r03 | static | download | call OWD | 10.37 | 10.68 | 11.18 | 0.00 | 3400 | 16.00 |  |
| native/S1/C3/r03 | halo | download | call OWD | 10.36 | 10.66 | 11.16 | 0.00 | 3400 | 16.00 |  |
| native/S2/C1/r03 | static | download | call OWD | 10.23 | 1137.29 | 1208.61 | 0.34 | 12199 | 32.25 | Capacity down and up steps recorded |
| native/S2/C3/r03 | halo | download | call OWD | 10.27 | 12.54 | 84.96 | 0.02 | 12238 | 24.35 | Capacity down and up steps recorded |
| native/S4/C3/r03 | halo | download | call OWD | 10.45 | 11.21 | 15.27 | 0.00 | 2723 | 7.38 | Crash lease expiry 15.03 s (PASS); Bulk floor 3.15 Mbit/s (PASS) |
| native/S6/C3/r03 | halo | download | call OWD | 10.36 | 10.65 | 11.03 | 0.00 | 1362 | 12.18 | Rollback 0.00 s (PASS); SAFE after kill 0.09 s (PASS) |
| native/S7/C3/r03 | halo | download | call OWD | 10.37 | 10.66 | 11.11 | 0.00 | 3400 | 15.68 |  |
| native/CPU/C1/r03 | static | download | call OWD | 10.16 | 10.28 | 10.34 | 0.00 | 4933 | 43.62 | Controller CPU 0.00% of one core (static CAKE, no controller process) |
| native/CPU/C3/r03 | halo | download | call OWD | 10.16 | 10.28 | 10.30 | 0.00 | 4933 | 43.58 | Controller CPU 0.75% of one core |

Verified trials: 30/30.
Phase gate: PASS (30/30 verified, 0 measured safety failures).

Trials with measured safety failures: 0.
Campaign evidence: COMPLETE.
