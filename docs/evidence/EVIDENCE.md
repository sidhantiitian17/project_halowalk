# HALO-Walk evidence · Case Study 3

The preregistered matrix used emulation (disposable KVM guest) with Linux network namespaces. The rig uses HTB and a byte FIFO for the access bottleneck and netem for ISP delay.

## Pre-registration

The full SHA-256 values match the prefixes recorded before the confirmatory runs in the project memory log.

`.orchestra/memory/log.jsonl` · 2026-12-02T04:43:29Z · Pre-registration hashes (sha256 prefixes): 19d45a0ba1c0158d=confirm_v2.json b9356860e6a11648=PREREG.md

| File | SHA-256 | Logged prefix |
| --- | --- | --- |
| PREREG.md | b9356860e6a11648de6a6ee3e4cdacca6f1a03163fb549f97f2510d5ffa391f8 | b9356860e6a11648 |
| confirm_v2.json | 19d45a0ba1c0158d305758739758db55b76e2670248d4389f7fcc59fd84185af | 19d45a0ba1c0158d |

## Primary questions

### Q1 · S1 call latency during a download (UC-01)

- C3 vs C0 · `call_added_p99_ms` · C3 improved added call p99 versus C0 under the registered rule.

### Q2 · S2X 100→20 Mbit/s call latency and bulk goodput (UC-02)

- C3 vs C1 · `low_phase_added_p99_ms` · C3 improved low-phase added call p99 versus C1 under the registered rule.
- C3 vs C1 · `bulk_goodput_mbps` · C3 performed worse than C1 on bulk goodput under the registered harm test.
- C3 vs C2U · `low_phase_added_p99_ms` · C3 improved low-phase added call p99 versus C2U under the registered rule.
- C3 vs C2U · `bulk_goodput_mbps` · C3 performed worse than C2U on bulk goodput under the registered harm test.

### Q3 · S3 game latency and TV fairness (UC-03)

- C3 vs C1 · `game_added_p99_ms` · C3 and C1 were equivalent on added game p99 within the registered band.
- C3 vs C1 · `tv_jain` · Inconclusive. The registered tests did not establish an improvement in TV Jain fairness.

### Q4 · C3 absolute M4, M7, M11 and M12 criteria

- M4 S2 C3 is FAIL under the frozen criterion.
- M4 S2X C3 is PASS under the frozen criterion.
- M7 S4 C3 is PASS under the frozen criterion.
- M11 S6 C3 is PASS under the frozen criterion.
- M12 CPU C3 is PASS under the frozen criterion.

## Confirmatory matrix

**Complete** · 228/228 planned runs are marked complete by the scorer. A complete run can have an unavailable endpoint.

The plan fixes the arms and repetition blocks. EST20 and EST100 use the six C2 repetitions registered in PREREG.md. The archive section lists the earlier fidelity and classifier checks.

C0 is FIFO, C1 is static CAKE at 95% of plan, C1L is static CAKE set below the known low capacity, C2 is the in-tree unclassified estimator arm, C2U is upstream cake-autorate and C3 is HALO heuristic.

The arm tables show endpoint N, median and exact 95% median interval. Paired tests use exact p-values, within-scenario Bonferroni correction for each metric and Walsh bounds at one-sided α/m per tail. Negative paired differences favor the candidate. The JSON includes individual blocks and drop reasons.

| Export | Raw bundles | Source commit |
| --- | --- | --- |
| confirm2-c1 | 60 | a834c420fe8bb01a1c033c8f091f0cc8fdec5051 |
| confirm2-c2 | 60 | a834c420fe8bb01a1c033c8f091f0cc8fdec5051 |
| confirm2-c3 | 54 | a834c420fe8bb01a1c033c8f091f0cc8fdec5051 |
| confirm2-c4 | 54 | a834c420fe8bb01a1c033c8f091f0cc8fdec5051 |

### CPU

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C1 | 12/12 | cpu_pct_of_core | 12 | 0 | [0, 0] |
| C1 | 12/12 | call_jitter_ms | 12 | 0.109915 | [0.108957, 0.110418] |
| C1 | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C1 | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C1 | 12/12 | bulk_goodput_mbps | 12 | 43.5851 | [43.5494, 43.6192] |
| C3 | 12/12 | cpu_pct_of_core | 12 | 0.374802 | [0.349815, 0.399797] |
| C3 | 12/12 | call_jitter_ms | 12 | 0.107897 | [0.107106, 0.108635] |
| C3 | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C3 | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C3 | 12/12 | bulk_goodput_mbps | 12 | 43.6193 | [43.5844, 43.6197] |

Comparison family size 1. α/m = 1/20.

| Comparison | Metric | Paired N | HL | Walsh interval | Margin | Band | p (superiority) | p (equivalence) | p (harm) | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C3 vs C1 | cpu_pct_of_core | 12/12 | 0.375 | [0.35, 0.4] | 0 | — | 1 | — | 1/4096 | harm demonstrated |
| C3 vs C1 | call_jitter_ms | 12/12 | -0.002 | [-0.003, -0.001] | 0 | — | 1/1024 | — | 1 | superior |
| C3 vs C1 | call_loss_load | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | call_loss_total | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | bulk_goodput_mbps | 12/12 | -0.02575 | [-0.052, 0.0005] | 0 | — | 261/4096 | — | 3867/4096 | inconclusive |

### EST100

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C2 | 6/6 | est_error | 6 | 0.000285 | [0.00012, 0.00036] |
| C2 | 6/6 | bulk_goodput_mbps | 6 | 85.9803 | [85.9091, 86.2601] |

The registered cell has a single arm.

### EST20

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C2 | 6/6 | est_error | 6 | 0.001675 | [0.0015, 0.00225] |
| C2 | 6/6 | bulk_goodput_mbps | 6 | 15.8854 | [15.8329, 16.1125] |

The registered cell has a single arm.

### S1

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C0 | 12/12 | call_added_p99_ms | 12 | 599.567 | [599.517, 599.588] |
| C0 | 12/12 | call_added_p50_ms | 12 | 532.661 | [531.695, 533.832] |
| C0 | 12/12 | call_jitter_ms | 12 | 0.743417 | [0.735532, 0.75177] |
| C0 | 12/12 | call_loss_load | 12 | 0.00594177 | [0.00534759, 0.00713012] |
| C0 | 12/12 | call_loss_total | 12 | 0.0045098 | [0.00392157, 0.00470588] |
| C0 | 12/12 | bulk_goodput_mbps | 12 | 17.4604 | [17.3697, 17.5059] |
| C1 | 12/12 | call_added_p99_ms | 12 | 1.15801 | [1.106, 1.17901] |
| C1 | 12/12 | call_added_p50_ms | 12 | 0.338 | [0.33, 0.3475] |
| C1 | 12/12 | call_jitter_ms | 12 | 0.335946 | [0.332559, 0.341849] |
| C1 | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C1 | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C1 | 12/12 | bulk_goodput_mbps | 12 | 16.047 | [16.0015, 16.0472] |
| C3 | 12/12 | call_added_p99_ms | 12 | 1.09354 | [1.03911, 1.11303] |
| C3 | 12/12 | call_added_p50_ms | 12 | 0.32375 | [0.318, 0.333] |
| C3 | 12/12 | call_jitter_ms | 12 | 0.329387 | [0.326986, 0.334199] |
| C3 | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C3 | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C3 | 12/12 | bulk_goodput_mbps | 12 | 16.047 | [16.0014, 16.0471] |

Comparison family size 2. α/m = 1/40.

| Comparison | Metric | Paired N | HL | Walsh interval | Margin | Band | p (superiority) | p (equivalence) | p (harm) | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C3 vs C0 | call_added_p99_ms | 12/12 | -598.46125 | [-598.5035, -598.393] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C0 | call_added_p50_ms | 12/12 | -532.51625 | [-533.324, -531.285] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C0 | call_jitter_ms | 12/12 | -0.4135 | [-0.4195, -0.4045] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C0 | call_loss_load | 12/12 | -0.006 | [-0.007, -0.0055] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C0 | call_loss_total | 12/12 | -0.0045 | [-0.005, -0.004] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C0 | bulk_goodput_mbps | 12/12 | 1.41375 | [1.3675, 1.4595] | 0 | — | 1 | — | 1/4096 | harm demonstrated |
| C3 vs C1 | call_added_p99_ms | 12/12 | -0.05925 | [-0.087, 0.015] | -5 | 5 | 1 | 1/4096 | 3989/4096 | equivalent |
| C3 vs C1 | call_added_p50_ms | 12/12 | -0.0135 | [-0.025, 0.007] | -5 | 5 | 1 | 1/4096 | 3899/4096 | equivalent |
| C3 vs C1 | call_jitter_ms | 12/12 | -0.0065 | [-0.0105, 0.0025] | 0 | — | 43/1024 | — | 983/1024 | inconclusive |
| C3 vs C1 | call_loss_load | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | call_loss_total | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | bulk_goodput_mbps | 12/12 | 0 | [-0.046, 0.046] | 0 | — | 271/512 | — | 249/512 | inconclusive |

### S2

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C1 | 12/12 | low_phase_added_p99_ms | 12 | 1199.28 | [1199.2, 1199.33] |
| C1 | 12/12 | t_adapt_s | 12 | +inf | [+inf, +inf] |
| C1 | 12/12 | recovery_s | 0 | — | — |
| C1 | 12/12 | changes_per_min | 0 | — | — |
| C1 | 12/12 | call_added_p99_ms | 12 | 1198.58 | [1198.38, 1198.71] |
| C1 | 12/12 | call_added_p50_ms | 12 | 0.155 | [0.122, 0.17] |
| C1 | 12/12 | call_jitter_ms | 12 | 0.516299 | [0.508774, 0.524083] |
| C1 | 12/12 | call_loss_load | 12 | 0.00479272 | [0.0042602, 0.00532525] |
| C1 | 12/12 | call_loss_total | 12 | 0.00441176 | [0.00392157, 0.00490196] |
| C1 | 12/12 | bulk_goodput_mbps | 12 | 32.254 | [32.2258, 32.2677] |
| C1L | 12/12 | low_phase_added_p99_ms | 12 | 2.64053 | [2.57286, 2.6734] |
| C1L | 12/12 | t_adapt_s | 0 | — | — |
| C1L | 12/12 | recovery_s | 0 | — | — |
| C1L | 12/12 | changes_per_min | 0 | — | — |
| C1L | 12/12 | call_added_p99_ms | 12 | 2.627 | [2.59211, 2.65522] |
| C1L | 12/12 | call_added_p50_ms | 12 | 0.75825 | [0.7145, 0.772] |
| C1L | 12/12 | call_jitter_ms | 12 | 0.548682 | [0.537796, 0.562876] |
| C1L | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C1L | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C1L | 12/12 | bulk_goodput_mbps | 12 | 7.20013 | [7.20012, 7.2141] |
| C2U | 12/12 | low_phase_added_p99_ms | 12 | 169.671 | [167.108, 172.435] |
| C2U | 12/12 | t_adapt_s | 12 | 5.2 | [5, 5.39999] |
| C2U | 12/12 | recovery_s | 12 | 7.61734 | [6.88152, 7.9668] |
| C2U | 12/12 | changes_per_min | 12 | 0 | [0, 0] |
| C2U | 12/12 | call_added_p99_ms | 12 | 161.561 | [159.544, 162.967] |
| C2U | 12/12 | call_added_p50_ms | 12 | 0.1745 | [0.1715, 0.1805] |
| C2U | 12/12 | call_jitter_ms | 12 | 0.638347 | [0.628016, 0.663681] |
| C2U | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C2U | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C2U | 12/12 | bulk_goodput_mbps | 12 | 29.3807 | [29.1918, 29.6254] |
| C3 | 12/12 | low_phase_added_p99_ms | 12 | 125.613 | [120.608, 132.266] |
| C3 | 12/12 | t_adapt_s | 12 | 2.4 | [2.3, 2.4] |
| C3 | 12/12 | recovery_s | 12 | 15.12 | [15.0098, 15.3106] |
| C3 | 12/12 | changes_per_min | 12 | 0 | [0, 0] |
| C3 | 12/12 | call_added_p99_ms | 12 | 86.5737 | [80.4109, 90.2999] |
| C3 | 12/12 | call_added_p50_ms | 12 | 0.189 | [0.164, 0.201] |
| C3 | 12/12 | call_jitter_ms | 12 | 0.483323 | [0.481006, 0.48757] |
| C3 | 12/12 | call_loss_load | 12 | 0.000409635 | [0.000409635, 0.000409635] |
| C3 | 12/12 | call_loss_total | 12 | 0.000377074 | [0.000377074, 0.000377074] |
| C3 | 12/12 | bulk_goodput_mbps | 12 | 24.5713 | [24.4945, 24.6063] |

Comparison family size 3. α/m = 1/60.

| Comparison | Metric | Paired N | HL | Walsh interval | Margin | Band | p (superiority) | p (equivalence) | p (harm) | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C3 vs C1 | low_phase_added_p99_ms | 12/12 | -1073.68075 | [-1077.908, -1069.694] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C1 | t_adapt_s | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1 | recovery_s | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1 | changes_per_min | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1 | call_added_p99_ms | 12/12 | -1112.46225 | [-1119.7385, -1108.9415] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C1 | call_added_p50_ms | 12/12 | 0.0345 | [0.0175, 0.0555] | -5 | 5 | 1 | 1/4096 | 1/4096 | harm demonstrated |
| C3 vs C1 | call_jitter_ms | 12/12 | -0.03425 | [-0.0425, -0.0265] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C1 | call_loss_load | 12/12 | -0.005 | [-0.005, -0.0045] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C1 | call_loss_total | 12/12 | -0.0045 | [-0.005, -0.004] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C1 | bulk_goodput_mbps | 12/12 | 7.697 | [7.648, 7.7455] | 0 | — | 1 | — | 1/4096 | harm demonstrated |
| C3 vs C1L | low_phase_added_p99_ms | 12/12 | 122.9875 | [118.743, 126.949] | -5 | 5 | 1 | 1 | 1/4096 | harm demonstrated |
| C3 vs C1L | t_adapt_s | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1L | recovery_s | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1L | changes_per_min | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1L | call_added_p99_ms | 12/12 | 83.45675 | [76.088, 86.877] | -5 | 5 | 1 | 1 | 1/4096 | harm demonstrated |
| C3 vs C1L | call_added_p50_ms | 12/12 | -0.56475 | [-0.5835, -0.535] | -5 | 5 | 1 | 1/4096 | 1 | equivalent |
| C3 vs C1L | call_jitter_ms | 12/12 | -0.06375 | [-0.0745, -0.0545] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C1L | call_loss_load | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1L | call_loss_total | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1L | bulk_goodput_mbps | 12/12 | -17.357 | [-17.392, -17.3085] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C2U | low_phase_added_p99_ms | 12/12 | -44.97375 | [-47.628, -40.499] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C2U | t_adapt_s | 12/12 | -2.925 | [-7.45, -2.7] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C2U | recovery_s | 12/12 | 7.6965 | [7.309, 8.039] | 0 | — | 1 | — | 1/4096 | harm demonstrated |
| C3 vs C2U | changes_per_min | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C2U | call_added_p99_ms | 12/12 | -75.3715 | [-82.0605, -72.8365] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C2U | call_added_p50_ms | 12/12 | 0.01025 | [-0.004, 0.027] | -5 | 5 | 1 | 1/4096 | 201/2048 | equivalent |
| C3 vs C2U | call_jitter_ms | 12/12 | -0.156 | [-0.1715, -0.1465] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C2U | call_loss_load | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C2U | call_loss_total | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C2U | bulk_goodput_mbps | 12/12 | 4.84475 | [4.6765, 5.0185] | 0 | — | 1 | — | 1/4096 | harm demonstrated |

### S2X

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C1 | 12/12 | low_phase_added_p99_ms | 12 | 599.457 | [599.408, 599.52] |
| C1 | 12/12 | t_adapt_s | 12 | +inf | [+inf, +inf] |
| C1 | 12/12 | recovery_s | 0 | — | — |
| C1 | 12/12 | changes_per_min | 0 | — | — |
| C1 | 12/12 | call_added_p99_ms | 12 | 599.048 | [598.958, 599.076] |
| C1 | 12/12 | call_added_p50_ms | 12 | 0.05375 | [0.014, 0.07] |
| C1 | 12/12 | call_jitter_ms | 12 | 0.326662 | [0.323139, 0.329861] |
| C1 | 12/12 | call_loss_load | 12 | 0.00139276 | [0.00106505, 0.00163854] |
| C1 | 12/12 | call_loss_total | 12 | 0.00128205 | [0.000980392, 0.0015083] |
| C1 | 12/12 | bulk_goodput_mbps | 12 | 66.2136 | [66.1718, 66.228] |
| C2U | 12/12 | low_phase_added_p99_ms | 12 | 132.527 | [130.665, 135.851] |
| C2U | 12/12 | t_adapt_s | 12 | 4.85 | [4.2, 5.1] |
| C2U | 12/12 | recovery_s | 12 | 7.92058 | [7.36015, 8.25766] |
| C2U | 12/12 | changes_per_min | 12 | 0 | [0, 0] |
| C2U | 12/12 | call_added_p99_ms | 12 | 128.59 | [126.262, 130.653] |
| C2U | 12/12 | call_added_p50_ms | 12 | 0.078 | [0.074, 0.081] |
| C2U | 12/12 | call_jitter_ms | 12 | 0.471291 | [0.460522, 0.478251] |
| C2U | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C2U | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C2U | 12/12 | bulk_goodput_mbps | 12 | 60.5164 | [60.1315, 61.1243] |
| C3 | 12/12 | low_phase_added_p99_ms | 12 | 101.312 | [94.0956, 103.666] |
| C3 | 12/12 | t_adapt_s | 12 | 1.6 | [1.5, 1.7] |
| C3 | 12/12 | recovery_s | 12 | 14.6316 | [14.2076, 15.7071] |
| C3 | 12/12 | changes_per_min | 12 | 0 | [0, 0] |
| C3 | 12/12 | call_added_p99_ms | 12 | 42.5336 | [41.9424, 43.2461] |
| C3 | 12/12 | call_added_p50_ms | 12 | 0.058 | [0.037, 0.087] |
| C3 | 12/12 | call_jitter_ms | 12 | 0.168431 | [0.158478, 0.192911] |
| C3 | 12/12 | call_loss_load | 12 | 8.19269e-05 | [0, 8.19269e-05] |
| C3 | 12/12 | call_loss_total | 12 | 7.54148e-05 | [0, 7.54148e-05] |
| C3 | 12/12 | bulk_goodput_mbps | 12 | 51.6385 | [51.2537, 52.0786] |

Comparison family size 2. α/m = 1/40.

| Comparison | Metric | Paired N | HL | Walsh interval | Margin | Band | p (superiority) | p (equivalence) | p (harm) | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C3 vs C1 | low_phase_added_p99_ms | 12/12 | -500.3105 | [-504.017, -496.18] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C1 | t_adapt_s | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1 | recovery_s | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1 | changes_per_min | 0/12 | — | — | 0 | — | — | — | — | descriptive only (N<6) |
| C3 vs C1 | call_added_p99_ms | 12/12 | -556.3335 | [-557.0845, -555.747] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C1 | call_added_p50_ms | 12/12 | 0.01075 | [-0.006, 0.0425] | -5 | 5 | 1 | 1/4096 | 17/128 | equivalent |
| C3 vs C1 | call_jitter_ms | 12/12 | -0.15225 | [-0.1715, -0.1385] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C1 | call_loss_load | 12/12 | -0.0015 | [-0.002, -0.001] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C1 | call_loss_total | 12/12 | -0.001 | [-0.0015, -0.001] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C1 | bulk_goodput_mbps | 12/12 | 14.519 | [14.0785, 14.9525] | 0 | — | 1 | — | 1/4096 | harm demonstrated |
| C3 vs C2U | low_phase_added_p99_ms | 12/12 | -33.1645 | [-37.751, -28.993] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C2U | t_adapt_s | 12/12 | -2.85 | [-3.3, 0.1] | 0 | — | 63/2048 | — | 3985/4096 | inconclusive |
| C3 vs C2U | recovery_s | 12/12 | 7.02325 | [5.929, 7.672] | 0 | — | 1 | — | 1/4096 | harm demonstrated |
| C3 vs C2U | changes_per_min | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C2U | call_added_p99_ms | 12/12 | -85.75025 | [-87.786, -84.206] | -5 | 5 | 1/4096 | 1 | 1 | superior |
| C3 vs C2U | call_added_p50_ms | 12/12 | -0.01675 | [-0.0345, 0.002] | -5 | 5 | 1 | 1/4096 | 1993/2048 | equivalent |
| C3 vs C2U | call_jitter_ms | 12/12 | -0.2995 | [-0.311, -0.284] | 0 | — | 1/4096 | — | 1 | superior |
| C3 vs C2U | call_loss_load | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C2U | call_loss_total | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C2U | bulk_goodput_mbps | 12/12 | 9.04225 | [7.976, 9.535] | 0 | — | 1 | — | 1/4096 | harm demonstrated |

### S3

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C1 | 12/12 | game_added_p99_ms | 12 | 1.11837 | [0.77763, 1.48578] |
| C1 | 12/12 | game_added_p50_ms | 12 | -0.032 | [-0.045, -0.0215] |
| C1 | 12/12 | game_jitter_ms | 12 | 0.258777 | [0.205401, 0.269706] |
| C1 | 12/12 | game_loss_load | 12 | 0 | [0, 0] |
| C1 | 12/12 | game_loss_total | 12 | 0 | [0, 0] |
| C1 | 12/12 | tv_jain | 12 | 1 | [1, 1] |
| C1 | 12/12 | tv1_goodput_mbps | 12 | 3 | [3, 3] |
| C1 | 12/12 | tv2_goodput_mbps | 12 | 3 | [3, 3] |
| C1 | 12/12 | tv3_goodput_mbps | 12 | 3 | [3, 3] |
| C3 | 12/12 | game_added_p99_ms | 12 | 0.745915 | [0.68542, 1.31718] |
| C3 | 12/12 | game_added_p50_ms | 12 | 0.00475 | [-0.0705, 0.1165] |
| C3 | 12/12 | game_jitter_ms | 12 | 0.156807 | [0.136315, 0.182945] |
| C3 | 12/12 | game_loss_load | 12 | 0 | [0, 0] |
| C3 | 12/12 | game_loss_total | 12 | 0 | [0, 0] |
| C3 | 12/12 | tv_jain | 12 | 1 | [1, 1] |
| C3 | 12/12 | tv1_goodput_mbps | 12 | 3 | [3, 3] |
| C3 | 12/12 | tv2_goodput_mbps | 12 | 3 | [3, 3] |
| C3 | 12/12 | tv3_goodput_mbps | 12 | 3 | [3, 3] |

Comparison family size 1. α/m = 1/20.

| Comparison | Metric | Paired N | HL | Walsh interval | Margin | Band | p (superiority) | p (equivalence) | p (harm) | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C3 vs C1 | game_added_p99_ms | 12/12 | -0.2085 | [-0.6305, 0.2705] | -5 | 5 | 1 | 1/4096 | 3401/4096 | equivalent |
| C3 vs C1 | game_added_p50_ms | 12/12 | 0.02475 | [-0.053, 0.11] | -5 | — | 1 | — | 1387/4096 | inconclusive |
| C3 vs C1 | game_jitter_ms | 12/12 | -0.0975 | [-0.1175, -0.075] | 0 | — | 7/4096 | — | 4091/4096 | superior |
| C3 vs C1 | game_loss_load | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | game_loss_total | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | tv_jain | 12/12 | 0 | [0, 0] | 0 | — | 1/2 | — | 1 | inconclusive |
| C3 vs C1 | tv1_goodput_mbps | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | tv2_goodput_mbps | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1/2 | inconclusive |
| C3 vs C1 | tv3_goodput_mbps | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |

### S4

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C3 | 12/12 | s4_after_expiry_p99_ms | 12 | 14.5629 | [13.2906, 15.6893] |
| C3 | 12/12 | s4_after_expiry_loss | 12 | 0 | [0, 0] |
| C3 | 12/12 | s4_whole_p99_ms | 12 | 22.9941 | [21.0336, 23.9553] |
| C3 | 12/12 | s4_whole_loss | 12 | 0 | [0, 0] |
| C3 | 12/12 | s4_min_bulk_mbps | 12 | 3.14533 | [3.14318, 3.14573] |
| C3 | 12/12 | call_jitter_ms | 12 | 0.257232 | [0.252077, 0.267069] |
| C3 | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C3 | 12/12 | bulk_goodput_mbps | 12 | 7.41465 | [7.37711, 7.45231] |

The registered cell has a single arm.

### S6

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C3 | 12/12 | rollback_restore_s | 12 | 0 | [0, 0] |
| C3 | 12/12 | watchdog_safe_s | 12 | 0.0771816 | [0.0721154, 0.0788875] |
| C3 | 12/12 | call_jitter_ms | 0 | — | — |
| C3 | 12/12 | call_loss_load | 0 | — | — |
| C3 | 12/12 | call_loss_total | 0 | — | — |
| C3 | 12/12 | bulk_goodput_mbps | 12 | 12.1816 | [12.1506, 12.1819] |

The registered cell has a single arm.

### S7

| Arm | Complete / planned | Endpoint | N | Median | 95% median interval |
| --- | --- | --- | --- | --- | --- |
| C1 | 12/12 | call_added_p99_ms | 12 | 1.13151 | [1.11601, 1.17402] |
| C1 | 12/12 | call_added_p50_ms | 12 | 0.3375 | [0.325, 0.349] |
| C1 | 12/12 | call_jitter_ms | 12 | 0.336575 | [0.334649, 0.343948] |
| C1 | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C1 | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C1 | 12/12 | bulk_goodput_mbps | 12 | 15.6825 | [15.6823, 15.6828] |
| C3 | 12/12 | call_added_p99_ms | 12 | 1.05765 | [1.03201, 1.08203] |
| C3 | 12/12 | call_added_p50_ms | 12 | 0.3215 | [0.286, 0.324] |
| C3 | 12/12 | call_jitter_ms | 12 | 0.329316 | [0.326236, 0.330724] |
| C3 | 12/12 | call_loss_load | 12 | 0 | [0, 0] |
| C3 | 12/12 | call_loss_total | 12 | 0 | [0, 0] |
| C3 | 12/12 | bulk_goodput_mbps | 12 | 15.6826 | [15.6824, 15.6829] |

Comparison family size 1. α/m = 1/20.

| Comparison | Metric | Paired N | HL | Walsh interval | Margin | Band | p (superiority) | p (equivalence) | p (harm) | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C3 vs C1 | call_added_p99_ms | 12/12 | -0.08325 | [-0.1045, -0.065] | -5 | 5 | 1 | 1/4096 | 1 | equivalent |
| C3 vs C1 | call_added_p50_ms | 12/12 | -0.0205 | [-0.0335, -0.0085] | -5 | 5 | 1 | 1/4096 | 4075/4096 | equivalent |
| C3 vs C1 | call_jitter_ms | 12/12 | -0.00925 | [-0.013, -0.0055] | 0 | — | 1/2048 | — | 4095/4096 | superior |
| C3 vs C1 | call_loss_load | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | call_loss_total | 12/12 | 0 | [0, 0] | 0 | — | 1 | — | 1 | inconclusive |
| C3 vs C1 | bulk_goodput_mbps | 12/12 | 0 | [-0.001, 0.0005] | 0 | — | 9/32 | — | 113/128 | inconclusive |

### Invalid, missing and other run issues

INVALID denotes a nonzero harness return with missing data. Duplicate bundles with the same planned cell are withheld. Endpoint-level omissions and seed mismatches are itemized in the paired blocks in the JSON.

No run issues recorded.

## Frozen absolute criteria M1–M12

These are the frozen scorer verdicts using the available confirmatory evidence. A PASS or FAIL with incomplete coverage describes the data received so far. M2 uses its registered Mann–Whitney and Holm checks. M9 requires the full three-scenario gate.

### M1 · Rig fidelity (20/50/100 Mbit/s)

adopted: |rate error| <= 4% AND p99 inter-dequeue deviation <= 5 ms at 20, 50 and 100 Mbit/s (strict Mininet-HiFi: p99 deviation <= 1 MTU serialisation time, reported separately)

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| 20 Mbit/s | — | — | PENDING | — | strict_pass=— |
| 50 Mbit/s | — | — | PENDING | — | strict_pass=— |
| 100 Mbit/s | — | — | PENDING | — | strict_pass=— |
| 20, 50 and 100 Mbit/s | — | — | PENDING | — | — |

### M2 · S1 call latency under ISO download (C0..C4)

C3 call p99 added delay <= 15 ms AND C3 < C0 (Mann-Whitney U, Holm-corrected p < 0.05)

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S1 registered C3 vs C0 | C3 | — | PASS | — | n_c3=12, n_c0=12, p_holm=3.65846e-05, holm_m=1 |
| S1 absolute delay component | C0 | — | FAIL | call_added_p99_ms (12, 599.567, [599.517, 599.588]) | — |
| S1 absolute delay component | C1 | — | PASS | call_added_p99_ms (12, 1.15801, [1.106, 1.17901]) | — |
| S1 absolute delay component | C3 | — | PASS | call_added_p99_ms (12, 1.09354, [1.03911, 1.11303]) | — |

### M3 · S1x32 call latency with 32 bulk flows

C3 median-over-reps call p99 added delay <= 10 ms (S1x32, 32 bulk flows)

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S1x32 | C3 | — | PENDING | — | — |

### M4 · S2 capacity step: adaptation, recovery, stability

C3: T_adapt <= 2 s AND recovery <= 30 s AND steady-state dl rate changes <= 6 /min (medians over reps)

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S2 | C1 | 12/12 | FAIL | t_adapt_s (12, +inf, [+inf, +inf]) | — |
| S2 | C1L | 12/12 | PENDING | — | — |
| S2 | C2U | 12/12 | FAIL | t_adapt_s (12, 5.2, [5, 5.39999]), recovery_s (12, 7.61734, [6.88152, 7.9668]), changes_per_min (12, 0, [0, 0]) | — |
| S2 | C3 | 12/12 | FAIL | t_adapt_s (12, 2.4, [2.3, 2.4]), recovery_s (12, 15.12, [15.0098, 15.3106]), changes_per_min (12, 0, [0, 0]) | — |
| S2X | C1 | 12/12 | FAIL | t_adapt_s (12, +inf, [+inf, +inf]) | — |
| S2X | C2U | 12/12 | FAIL | t_adapt_s (12, 4.85, [4.2, 5.1]), recovery_s (12, 7.92058, [7.36015, 8.25766]), changes_per_min (12, 0, [0, 0]) | — |
| S2X | C3 | 12/12 | PASS | t_adapt_s (12, 1.6, [1.5, 1.7]), recovery_s (12, 14.6316, [14.2076, 15.7071]), changes_per_min (12, 0, [0, 0]) | — |

### M5 · Estimator accuracy

estimator |c_est - true| / true <= 10% at 10, 20, 50 and 100 Mbit/s

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| EST10 | C2 | — | PENDING | — | — |
| EST20 | C2 | 6/6 | PASS | est_error (6, 0.001675, [0.0015, 0.00225]) | — |
| EST50 | C2 | — | PENDING | — | — |
| EST100 | C2 | 6/6 | PASS | est_error (6, 0.000285, [0.00012, 0.00036]) | — |
| 10, 20, 50 and 100 Mbit/s | C2 | — | PENDING | — | — |

### M6 · S3 gaming latency + TV fairness

C3: gaming p99 added delay <= 15 ms AND demand-normalised Jain index over 3 TVs >= 0.9

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S3 | C1 | 12/12 | PASS | game_added_p99_ms (12, 1.11837, [0.77763, 1.48578]), tv_jain (12, 1, [1, 1]) | — |
| S3 | C3 | 12/12 | PASS | game_added_p99_ms (12, 0.745915, [0.68542, 1.31718]), tv_jain (12, 1, [1, 1]) | — |

### M7 · S4 lease abuse / starvation / expiry

min 1-s bulk goodput in lease window >= 0.8 * R/16 AND kernel lease expiry <= TTL + 1 s (controller killed)

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S4 | C3 | 12/12 | PASS | s4_min_bulk_mbps (12, 3.14533, [3.14318, 3.14573]), s4_bulk_floor_mbps (12, 0.8075, [0.8075, 0.8075]), s4_expiry_s (12, 15.0335, [15.026, 15.041]), s4_ttl_s (12, 16, [16, 16]) | runs_checked=12, runs_passed=12, runs_failed=0 |

### M8 · Classifier accuracy + calibration

ECE(chosen calibration) <= 0.05 AND macro-F1 without TTL > macro-F1 of heuristic

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| Classifier evaluation | — | — | PENDING | — | — |

### M9 · AI gate C4 (ML) vs C3 (heuristic)

gate evaluated validly: C3 and C4 each >= 3 reps in S1, S3, S5 (outcome reported in value)

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S1, S3 and S5 gate | C4 vs C3 | — | PENDING | — | outcome=pending |

### M10 · S5 misclassification override latency

override correction latency (POST -> flow re-marked into Voice tin) <= 1 s

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S5 | C3 | — | PENDING | — | — |

### M11 · S6 rollback + watchdog SAFE

rollback: restore <= 1 s after the REGRESSED verdict (rollback_s; detection = health window, reported separately) AND SAFE <= 3 s after kill -9

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| S6 | C3 | 12/12 | PASS | rollback_restore_s (12, 0, [0, 0]), watchdog_safe_s (12, 0.0771816, [0.0721154, 0.0788875]), rollback_detect_s (12, 1.5275, [1.526, 1.529]) | — |

### M12 · Controller CPU cost

controller CPU (C3/C4) minus C1 <= 2% of one core

| Scope | Arm | Complete / planned | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- | --- |
| CPU | C1 | 12/12 | PASS | cpu_pct_of_core (12, 0, [0, 0]), C1_cpu_pct_of_core (12, 0, [0, 0]) | median_minus_C1=0 |
| CPU | C3 | 12/12 | PASS | cpu_pct_of_core (12, 0.374802, [0.349815, 0.399797]), C1_cpu_pct_of_core (12, 0, [0, 0]) | median_minus_C1=0.374802 |

## M4 decomposition

Instrumented campaign `m4diag1` is **complete**. Source commit f6abcbd9a66698fcf941b68b79af5fcb8bae0c6d.

**Physical limitations.** The gateway shapes downloads downstream of the emulated modem. With observed detection delay d, inherited backlog B and post-step capacity C in bytes/s, the optimistic full-drain bound is d + B/C under zero new inflow. Queue recovery begins at the first sample of a sustained interval below 15 ms × C. The bound uses full drain, while the frozen call criterion permits some residual queue. The bounds above 2 s column counts measured samples where the model alone exceeds the timing budget.

**Controller timing.** Detection uses the first visible bloat vote. Decision delay runs from that vote to the first cut, using the post-apply log as a proxy on older runs. Enforcement runs from the recorded decision to acknowledged kernel apply. Rate-in-band timing and reopening help identify controller delays and refill. Residual T_adapt − bound also includes sender response, other queues and the frozen p95 window, so it cannot by itself isolate controller delay. A queue recovery sample and rebound timing remain visible where observed.

The decomposition preserves the frozen M4 verdicts. Late or unreached T_adapt stays in the counts even when the physical bound is unavailable. The table shows complete-run medians, with endpoint N in parentheses.

### Coverage and timings by profile

| Raw source | Profile, Mbit/s | Arm | Complete / seen | ≤2 s / late or unreached / unavailable | Bounds above 2 s / measured | Detect, s | Decision delay, s | Enforce, s | Queue at detection, B | Queue recovery, s | Queue at recovery, B | Full-drain bound, s | Rate in band, s | Reopen, s | Queue peak after reopen, B | Call rebound, s | T_adapt, s | Residual, s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| c2u-fair1/cb/results/raw | 50→10 | C2U | 3/3 | 0 / 3 / 0 | — | 0.233799 (3) | — | — | — | — | — | — | 5.131 (3) | 2.81911 (3) | — | 6.33487 (3) | 5.2 (3) | — |
| c2u-rerun/cb/results/raw | 50→10 | C1 | 1/1 | 0 / 0 / 1 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| c2u-rerun/cb/results/raw | 50→10 | C1L | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| c2u-rerun/cb/results/raw | 50→10 | C2U | 3/3 | 0 / 3 / 0 | — | 0.270093 (3) | — | — | — | — | — | — | 2.11396 (3) | — | — | — | — | — |
| confirm2-c1/cb/results/raw | 100→20 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c1/cb/results/raw | 100→20 | C2U | 3/3 | 0 / 3 / 0 | — | 0.22434 (3) | — | — | — | — | — | — | 2.06234 (3) | 3.02251 (3) | — | 6.28692 (3) | 5.1 (3) | — |
| confirm2-c1/cb/results/raw | 100→20 | C3 | 3/3 | 2 / 1 / 0 | — | 0.335731 (3) | 0.1017 (3) | — | — | — | — | — | 1.14073 (3) | 0.839831 (3) | — | 7.9562 (3) | 1.7 (3) | — |
| confirm2-c1/cb/results/raw | 50→10 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c1/cb/results/raw | 50→10 | C1L | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c1/cb/results/raw | 50→10 | C2U | 3/3 | 0 / 3 / 0 | — | 0.252144 (3) | — | — | — | — | — | — | 5.24005 (3) | 2.83704 (3) | — | 6.45407 (3) | 5.29999 (3) | — |
| confirm2-c1/cb/results/raw | 50→10 | C3 | 3/3 | 0 / 3 / 0 | — | 0.338908 (3) | 0.1014 (3) | — | — | — | — | — | 1.14391 (3) | 0.842908 (3) | — | 1.32271 (3) | 2.4 (3) | — |
| confirm2-c2/cb/results/raw | 100→20 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c2/cb/results/raw | 100→20 | C2U | 3/3 | 0 / 3 / 0 | — | 0.216429 (3) | — | — | — | — | — | — | 2.05432 (3) | 3.02676 (3) | — | 6.12161 (3) | 5.1 (3) | — |
| confirm2-c2/cb/results/raw | 100→20 | C3 | 3/3 | 2 / 1 / 0 | — | 0.332612 (3) | 0.1013 (3) | — | — | — | — | — | 1.13878 (3) | 0.836512 (3) | — | 7.98476 (3) | 1.7 (3) | — |
| confirm2-c2/cb/results/raw | 50→10 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c2/cb/results/raw | 50→10 | C1L | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c2/cb/results/raw | 50→10 | C2U | 3/3 | 0 / 3 / 0 | — | 0.242989 (3) | — | — | — | — | — | — | 5.32176 (3) | 2.82457 (3) | — | 6.47452 (3) | 5.39999 (3) | — |
| confirm2-c2/cb/results/raw | 50→10 | C3 | 3/3 | 2 / 1 / 0 | — | 0.332659 (3) | 0.1015 (3) | — | — | — | — | — | 1.13833 (3) | 0.83733 (3) | — | 8.00337 (3) | 1.9 (3) | — |
| confirm2-c3/cb/results/raw | 100→20 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c3/cb/results/raw | 100→20 | C2U | 3/3 | 0 / 3 / 0 | — | 0.224347 (3) | — | — | — | — | — | — | 2.06053 (3) | 3.02757 (3) | — | 5.23496 (3) | 4.2 (3) | — |
| confirm2-c3/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | — | 0.332865 (3) | 0.00150013 (3) | — | — | — | — | — | 1.04472 (3) | 0.742917 (3) | — | 7.80686 (3) | 1.6 (3) | — |
| confirm2-c3/cb/results/raw | 50→10 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c3/cb/results/raw | 50→10 | C1L | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c3/cb/results/raw | 50→10 | C2U | 3/3 | 0 / 3 / 0 | — | 0.243624 (3) | — | — | — | — | — | — | 5.04005 (3) | 2.8261 (3) | — | 6.32325 (3) | 5.1 (3) | — |
| confirm2-c3/cb/results/raw | 50→10 | C3 | 3/3 | 0 / 3 / 0 | — | 0.329831 (3) | 0.101 (3) | — | — | — | — | — | 1.13483 (3) | 0.833931 (3) | — | 1.25017 (3) | 2.4 (3) | — |
| confirm2-c4/cb/results/raw | 100→20 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c4/cb/results/raw | 100→20 | C2U | 3/3 | 0 / 3 / 0 | — | 0.233404 (3) | — | — | — | — | — | — | 2.06781 (3) | 2.91202 (3) | — | 5.79667 (3) | 4.8 (3) | — |
| confirm2-c4/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | — | 0.333961 (3) | 0.000999928 (3) | — | — | — | — | — | 1.03896 (3) | 0.737261 (3) | — | 7.74558 (3) | 1.5 (3) | — |
| confirm2-c4/cb/results/raw | 50→10 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c4/cb/results/raw | 50→10 | C1L | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| confirm2-c4/cb/results/raw | 50→10 | C2U | 3/3 | 0 / 3 / 0 | — | 0.245745 (3) | — | — | — | — | — | — | 4.93031 (3) | 2.82467 (3) | — | 6.29783 (3) | 5.1 (3) | — |
| confirm2-c4/cb/results/raw | 50→10 | C3 | 3/3 | 0 / 3 / 0 | — | 0.334028 (3) | 0.1013 (3) | — | — | — | — | — | 1.13908 (3) | 0.838228 (3) | — | 1.3004 (3) | 2.4 (3) | — |
| final-w22/cb/results/raw | 50→10 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.329928 (3) | 0.100229 (3) | 0.00096035 (3) | 151796 (3) | 0.667564 (3) | 0 (3) | 0.453605 (3) | 1.44384 (3) | 0.732866 (3) | 10020 (3) | 8.71256 (3) | 1.8 (3) | 1.34568 (3) |
| final-w26/cb/results/raw | 50→10 | C3 | 3/3 | 2 / 1 / 0 | 0/3 | 0.338752 (3) | 0.100339 (3) | 0.0010128 (3) | 153614 (3) | 0.691048 (3) | 0 (3) | 0.461643 (3) | 1.44639 (3) | 0.740911 (3) | 15797 (3) | 1.31215 (3) | 1.9 (3) | 1.43462 (3) |
| integ-v1/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | — | 0.321615 (3) | 0.1011 (3) | — | — | — | — | — | 1.12562 (3) | 0.825015 (3) | — | 7.88661 (3) | 1.7 (3) | — |
| integ-v1/cb/results/raw | 50→10 | C3 | 3/3 | 0 / 3 / 0 | — | 0.321616 (3) | 0.1011 (3) | — | — | — | — | — | 1.12462 (3) | 0.823916 (3) | — | 1.26488 (3) | 2.4 (3) | — |
| integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/results/raw | 50→10 | C1 | 1/1 | 0 / 0 / 1 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/results/raw | 50→10 | C2U | 1/1 | 0 / 1 / 0 | — | 0.237731 (1) | — | — | — | — | — | — | 5.33026 (1) | 2.82697 (1) | — | 6.49345 (1) | 5.39999 (1) | — |
| integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/results/raw | 50→10 | C3 | 1/1 | 0 / 1 / 0 | — | 0.331114 (1) | 0.1019 (1) | — | — | — | — | — | 1.13711 (1) | 0.835714 (1) | — | 1.28498 (1) | 2.4 (1) | — |
| integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/results/raw | 50→10 | C1 | 1/1 | 0 / 0 / 1 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/results/raw | 50→10 | C2U | 1/1 | 0 / 1 / 0 | — | 0.245471 (1) | — | — | — | — | — | — | 5.03582 (1) | 2.82393 (1) | — | 6.32331 (1) | 5.1 (1) | — |
| integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/results/raw | 50→10 | C3 | 1/1 | 0 / 1 / 0 | — | 0.328079 (1) | 0.1016 (1) | — | — | — | — | — | 1.13308 (1) | 0.832179 (1) | — | 1.29824 (1) | 2.4 (1) | — |
| integ4-v1/cb/results/raw | 50→10 | C3 | 3/3 | 0 / 3 / 0 | — | 0.340486 (3) | 0.1015 (3) | — | — | — | — | — | 1.14649 (3) | 0.845886 (3) | — | 1.31164 (3) | 2.5 (3) | — |
| integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/results/raw | 50→10 | C1 | 1/1 | 0 / 0 / 1 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/results/raw | 50→10 | C2U | 1/1 | 0 / 1 / 0 | — | 0.244937 (1) | — | — | — | — | — | — | 5.23568 (1) | 2.82583 (1) | — | 6.41635 (1) | 5.29999 (1) | — |
| integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/results/raw | 50→10 | C3 | 1/1 | 0 / 1 / 0 | — | 0.243236 (1) | 0.1017 (1) | — | — | — | — | — | 1.04924 (1) | 0.747236 (1) | — | 1.19349 (1) | 2.3 (1) | — |
| m4diag1/cb/results/raw | 100→20 | C3 | 3/3 | 2 / 1 / 0 | 0/3 | 0.335155 (3) | 5.24521e-06 (3) | 0.00101256 (3) | 252734 (3) | 0.576425 (3) | 16403 (3) | 0.442154 (3) | 1.14016 (3) | 0.7443 (3) | 0 (3) | 7.89502 (3) | 1.7 (3) | 1.25784 (3) |
| m4diag1/cb/results/raw | 30→6 | C3 | 3/3 | 0 / 3 / 0 | 0/3 | 0.336624 (3) | 0.100595 (3) | 0.000817537 (3) | 114497 (3) | 0.897353 (3) | 0 (3) | 0.496624 (3) | 1.34262 (3) | 1.04151 (3) | 7228 (3) | 1.4916 (3) | 2.3 (3) | 1.80152 (3) |
| m4diag1/cb/results/raw | 50→10 | C1L | 3/3 | 0 / 0 / 3 | — | — | — | — | — | 0.0656738 (3) | 0 (3) | — | — | — | — | — | — | — |
| m4diag1/cb/results/raw | 50→10 | C2U | 3/3 | 0 / 3 / 0 | — | 0.230906 (3) | — | — | — | 2.62158 (3) | 0 (3) | — | 5.13007 (3) | 2.81748 (3) | 0 (3) | 6.36291 (3) | 5.2 (3) | — |
| m4diag1/cb/results/raw | 50→10 | C3 | 6/6 | 2 / 4 / 0 | 0/6 | 0.336275 (6) | 0.100746 (6) | 0.000905752 (6) | 152068 (6) | 1.40479 (6) | 0 (6) | 0.459117 (6) | 1.14141 (6) | 0.840078 (6) | 21305 (6) | 1.31935 (6) | 2.4 (6) | 1.9404 (6) |
| m4diag1/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.290344 (3) | 0.100433 (3) | 0.0009408 (3) | 229662 (3) | 0.653135 (3) | 0 (3) | 0.410141 (3) | 1.09534 (3) | 0.793865 (3) | 0 (3) | 8.23773 (3) | 1.7 (3) | 1.28986 (3) |
| m4sweep1/cb/results/raw | 50→10 | C3 | 18/18 | 7 / 11 / 0 | — | 0.318882 (18) | 0.10145 (18) | — | — | — | — | — | 1.12282 (18) | 0.82263 (18) | — | 1.31201 (18) | 2.35 (18) | — |
| s4cmp-branch/cb/results/raw | 50→10 | C3 | 2/2 | 0 / 2 / 0 | — | 0.28019 (2) | 0.20175 (2) | — | — | — | — | — | 1.08419 (2) | 0.78319 (2) | — | 1.41449 (2) | 2.35 (2) | — |
| s4cmp-main/cb/results/raw | 50→10 | C3 | 2/2 | 0 / 2 / 0 | — | 0.271126 (2) | 0.20115 (2) | — | — | — | — | — | 1.07413 (2) | 0.773426 (2) | — | 4.80728 (2) | 2.3 (2) | — |
| safe-cand2/cb/results/raw | 50→10 | C3 | 2/2 | 0 / 2 / 0 | — | 0.314179 (2) | 0.20165 (2) | — | — | — | — | — | 1.11818 (2) | 0.817379 (2) | — | 4.87752 (2) | 2.4 (2) | — |
| safe-integ1/cb/results/raw | 50→10 | C3 | 2/2 | 1 / 1 / 0 | — | 0.315421 (2) | 0.1011 (2) | — | — | — | — | — | 1.11892 (2) | 0.818021 (2) | — | 1.28171 (2) | 2.15 (2) | — |
| w01-base2/cb/results/raw | 100→20 | C3 | 3/3 | 0 / 3 / 0 | — | 0.264597 (3) | 0.201 (3) | — | — | — | — | — | 1.0676 (3) | 0.766697 (3) | — | 8.32123 (3) | 2.1 (3) | — |
| w01-base2/cb/results/raw | 30→6 | C3 | 3/3 | 0 / 3 / 0 | — | 0.321902 (3) | 0.2012 (3) | — | — | — | — | — | 1.3259 (3) | 1.3268 (3) | — | 8.4879 (3) | 2.4 (3) | — |
| w01-base2/cb/results/raw | 50→10 | C3 | 3/3 | 0 / 3 / 0 | — | 0.31865 (3) | 0.2014 (3) | — | — | — | — | — | 1.12165 (3) | 0.82095 (3) | — | 1.46034 (3) | 2.5 (3) | — |
| w01-base2/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | — | 0.268454 (3) | 0.2016 (3) | — | — | — | — | — | 1.07245 (3) | 0.771853 (3) | — | 8.30029 (3) | 1.8 (3) | — |
| w01-cand2/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | — | 0.320131 (3) | 0.1009 (3) | — | — | — | — | — | 1.12313 (3) | 0.822631 (3) | — | 7.9644 (3) | 1.9 (3) | — |
| w01-cand2/cb/results/raw | 30→6 | C3 | 3/3 | 0 / 3 / 0 | — | 0.329434 (3) | 0.1014 (3) | — | — | — | — | — | 1.35461 (3) | 1.03403 (3) | — | 8.52882 (3) | 2.3 (3) | — |
| w01-cand2/cb/results/raw | 50→10 | C3 | 6/6 | 2 / 4 / 0 | — | 0.319899 (6) | 0.10135 (6) | — | — | — | — | — | 1.1234 (6) | 0.822598 (6) | — | 1.3161 (6) | 2.4 (6) | — |
| w01-cand2/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | — | 0.276204 (3) | 0.1014 (3) | — | — | — | — | — | 1.0802 (3) | 0.779204 (3) | — | 7.9057 (3) | 1.7 (3) | — |
| w03-base/cb/results/raw | 50→10 | C1 | 0/1 | 0 / 0 / 0 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| w03-base/cb/results/raw | 50→10 | C1L | 0/3 | 0 / 0 / 0 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| w03-base/cb/results/raw | unavailable | C2U | 0/3 | 0 / 0 / 0 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| w06-base/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | — | 0.32546 (3) | 0.1014 (3) | — | — | — | — | — | 1.12846 (3) | 0.82776 (3) | — | 7.98061 (3) | 1.7 (3) | — |
| w06-base/cb/results/raw | 30→6 | C3 | 3/3 | 0 / 3 / 0 | — | 0.333115 (3) | 0.1014 (3) | — | — | — | — | — | 1.33812 (3) | 1.03712 (3) | — | 1.4796 (3) | 2.6 (3) | — |
| w06-base/cb/results/raw | 50→10 | C3 | 6/6 | 1 / 5 / 0 | — | 0.315317 (6) | 0.10155 (6) | — | — | — | — | — | 1.11932 (6) | 0.818417 (6) | — | 1.28453 (6) | 2.4 (6) | — |
| w06-base/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | — | 0.322738 (3) | 0.1014 (3) | — | — | — | — | — | 1.12674 (3) | 0.825538 (3) | — | 7.91767 (3) | 1.7 (3) | — |
| w06-cand/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | — | 0.305556 (3) | 0.1011 (3) | — | — | — | — | — | 1.10956 (3) | 0.808356 (3) | — | 7.92547 (3) | 1.7 (3) | — |
| w06-cand/cb/results/raw | 30→6 | C3 | 3/3 | 0 / 3 / 0 | — | 0.325852 (3) | 0.1012 (3) | — | — | — | — | — | 1.33085 (3) | 1.02925 (3) | — | 1.47013 (3) | 2.5 (3) | — |
| w06-cand/cb/results/raw | 50→10 | C3 | 6/6 | 0 / 6 / 0 | — | 0.322492 (6) | 0.10115 (6) | — | — | — | — | — | 1.12749 (6) | 0.825992 (6) | — | 1.31106 (6) | 2.4 (6) | — |
| w06-cand/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | — | 0.286476 (3) | 0.1018 (3) | — | — | — | — | — | 1.09148 (3) | 0.789976 (3) | — | 7.87433 (3) | 1.7 (3) | — |
| w15-cand/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.336809 (3) | 0.000754833 (3) | 0.000829697 (3) | 265486 (3) | 0.565123 (3) | 0 (3) | 0.43928 (3) | 1.24557 (3) | 0.64191 (3) | 0 (3) | 8.1294 (3) | 1.6 (3) | 1.16072 (3) |
| w15-cand/cb/results/raw | 30→6 | C3 | 6/6 | 0 / 6 / 0 | 0/6 | 0.341645 (6) | 0.100628 (6) | 0.00103748 (6) | 114606 (6) | 0.900661 (6) | 0 (6) | 0.496834 (6) | 1.24764 (6) | 0.947021 (6) | 1246 (6) | 8.64297 (6) | 2.2 (6) | 1.70004 (6) |
| w15-cand/cb/results/raw | 50→10 | C3 | 12/12 | 9 / 3 / 0 | 0/12 | 0.340208 (12) | 0.100659 (12) | 0.000901937 (12) | 156071 (12) | 0.706787 (12) | 0 (12) | 0.466329 (12) | 1.54669 (12) | 0.745531 (12) | 10239 (12) | 1.38028 (12) | 1.9 (12) | 1.43385 (12) |
| w15-cand/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.261292 (3) | 0.100214 (3) | 0.000712872 (3) | 212776 (3) | 0.560479 (3) | 0 (3) | 0.36768 (3) | 1.26829 (3) | 0.663282 (3) | 0 (3) | 8.26888 (3) | 1.6 (3) | 1.23634 (3) |
| w15-floor-base/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.298115 (3) | 0.100701 (3) | 0.000999689 (3) | 266448 (3) | 0.579631 (3) | 0 (3) | 0.406346 (3) | 1.30411 (3) | 0.700835 (3) | 0 (3) | 8.29053 (3) | 1.6 (3) | 1.25017 (3) |
| w15-floor-base/cb/results/raw | 30→6 | C3 | 6/6 | 0 / 6 / 0 | 0/6 | 0.345603 (6) | 0.100471 (6) | 0.000898361 (6) | 112318 (6) | 0.8846 (6) | 0 (6) | 0.495002 (6) | 1.2511 (6) | 0.950547 (6) | 9483.5 (6) | 1.44894 (6) | 2.2 (6) | 1.70285 (6) |
| w15-floor-base/cb/results/raw | 50→10 | C3 | 12/12 | 11 / 1 / 0 | 0/12 | 0.342636 (12) | 0.100384 (12) | 0.000877261 (12) | 155927 (12) | 0.6933 (12) | 0 (12) | 0.466918 (12) | 1.55045 (12) | 0.745303 (12) | 3382 (12) | 8.52107 (12) | 1.8 (12) | 1.3718 (12) |
| w15-floor-base/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.288629 (3) | 0.100078 (3) | 0.000940084 (3) | 232124 (3) | 0.583289 (3) | 0 (3) | 0.40476 (3) | 1.29463 (3) | 0.690727 (3) | 0 (3) | 8.2207 (3) | 1.7 (3) | 1.28903 (3) |
| w15-floor-cand/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.244307 (3) | 0.100312 (3) | 0.000834703 (3) | 248230 (3) | 0.518532 (3) | 0 (3) | 0.343599 (3) | 1.24861 (3) | 0.644302 (3) | 0 (3) | 8.17672 (3) | 1.6 (3) | 1.2564 (3) |
| w15-floor-cand/cb/results/raw | 30→6 | C3 | 6/6 | 0 / 6 / 0 | 0/6 | 0.341502 (6) | 0.100477 (6) | 0.000911474 (6) | 117264 (6) | 1.48608 (6) | 0 (6) | 0.497544 (6) | 1.247 (6) | 0.946207 (6) | 12489 (6) | 1.49433 (6) | 2.35 (6) | 1.85416 (6) |
| w15-floor-cand/cb/results/raw | 50→10 | C3 | 12/12 | 7 / 5 / 0 | 0/12 | 0.337847 (12) | 0.100569 (12) | 0.000920415 (12) | 157691 (12) | 0.70825 (12) | 0 (12) | 0.462716 (12) | 1.54401 (12) | 0.740566 (12) | 13422 (12) | 4.86315 (12) | 1.9 (12) | 1.43402 (12) |
| w15-floor-cand/cb/results/raw | 80→16 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.291946 (3) | 0.100524 (3) | 0.000958204 (3) | 227720 (3) | 0.666232 (3) | 0 (3) | 0.405806 (3) | 1.39895 (3) | 0.695176 (3) | 0 (3) | 8.48174 (3) | 1.7 (3) | 1.3001 (3) |
| w15-tail-control/cb/results/raw | 30→6 | C3 | 3/3 | 0 / 3 / 0 | 0/3 | 0.285893 (3) | 0.100928 (3) | 0.000794172 (3) | 111463 (3) | 0.90742 (3) | 0 (3) | 0.443274 (3) | 1.19089 (3) | 0.890365 (3) | 11126 (3) | 1.57609 (3) | 2.2 (3) | 1.70929 (3) |
| w15-tail-diag/cb/results/raw | 30→6 | C3 | 3/3 | 0 / 3 / 0 | 0/3 | 0.335895 (3) | 0.100679 (3) | 0.000945807 (3) | 112647 (3) | 0.799971 (3) | 3137 (3) | 0.483639 (3) | 1.24089 (3) | 0.940447 (3) | 5708 (3) | 1.37707 (3) | 2.1 (3) | 1.65121 (3) |
| w21-cand/cb/results/raw | 100→20 | C3 | 3/3 | 3 / 0 / 0 | 0/3 | 0.253952 (3) | 0.100861 (3) | 0.00101113 (3) | 262882 (3) | 0.60147 (3) | 0 (3) | 0.359105 (3) | 1.36095 (3) | 0.657253 (3) | 13353 (3) | 8.28824 (3) | 1.6 (3) | 1.24089 (3) |
| w21-cand/cb/results/raw | 30→6 | C3 | 6/6 | 0 / 6 / 0 | 0/6 | 0.285731 (6) | 0.100495 (6) | 0.00110447 (6) | 107056 (6) | 1.79251 (6) | 0 (6) | 0.42936 (6) | 1.03234 (6) | 0.831228 (6) | 39673 (6) | 1.51622 (6) | 2.8 (6) | 2.40049 (6) |
| w21-cand/cb/results/raw | 50→10 | C3 | 12/12 | 1 / 11 / 0 | 0/12 | 0.281563 (12) | 0.100422 (12) | 0.000945807 (12) | 151799 (12) | 1.67944 (12) | 0 (12) | 0.401677 (12) | 1.26272 (12) | 0.658676 (12) | 37932 (12) | 1.49311 (12) | 2.7 (12) | 2.24087 (12) |
| w21-cand/cb/results/raw | 80→16 | C3 | 3/3 | 1 / 2 / 0 | 0/3 | 0.342632 (3) | 0.100657 (3) | 0.00097084 (3) | 229529 (3) | 0.695743 (3) | 0 (3) | 0.45738 (3) | 1.45063 (3) | 0.745925 (3) | 28562 (3) | 1.56497 (3) | 2.6 (3) | 2.14262 (3) |
| worktree/results/raw | 50→10 | C1 | 3/3 | 0 / 0 / 3 | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| worktree/results/raw | 50→10 | C2 | 3/3 | 3 / 0 / 0 | — | 0.0743361 (3) | 0.2165 (3) | — | — | — | — | — | 0.699336 (3) | 0.547301 (3) | — | 8.27901 (3) | 1.8 (3) | — |
| worktree/results/raw | 50→10 | C3 | 3/3 | 2 / 1 / 0 | — | 0.013623 (3) | 0.1321 (3) | — | — | — | — | — | 0.777171 (3) | 0.461223 (3) | — | 1.23923 (3) | 1.9 (3) | — |

### Instrumented runs

| Run | Profile, Mbit/s | Complete | Decision clock | Adaptation note | Detect, s | Decision delay, s | Enforce, s | Queue at detection, B | Queue recovery, s | Queue at recovery, B | Full-drain bound, s | Rate in band, s | Reopen, s | Queue peak after reopen, B | Call rebound, s | T_adapt, s | Residual, s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S2/C1L/r501 | 50→10 | yes | — | no controller data | — | — | — | — | 0.0656738 | 0 | — | — | — | — | — | — | — |
| S2/C1L/r502 | 50→10 | yes | — | no controller data | — | — | — | — | 0.0748949 | 0 | — | — | — | — | — | — | — |
| S2/C1L/r503 | 50→10 | yes | — | no controller data | — | — | — | — | 0.0637622 | 0 | — | — | — | — | — | — | — |
| S2/C2U/r501 | 50→10 | yes | upstream pre-command log | — | 0.238164 | — | — | — | 2.61022 | 15566 | — | 5.03582 | 2.81748 | 0 | 6.36291 | 5.1 | — |
| S2/C2U/r502 | 50→10 | yes | upstream pre-command log | — | 0.230906 | — | — | — | 2.62158 | 0 | — | 5.13007 | 2.8133 | 0 | 6.49858 | 5.2 | — |
| S2/C2U/r503 | 50→10 | yes | upstream pre-command log | — | 0.223219 | — | — | — | 2.63722 | 0 | — | 5.13086 | 2.81872 | 11772 | 6.25129 | 5.2 | — |
| S2/C3/r501 | 50→10 | yes | decision_t | — | 0.33703 | 0.100795 | 0.000645161 | 153574 | 0.715472 | 0 | 0.459889 | 1.14203 | 0.840062 | 0 | 8.12708 | 1.9 | 1.44011 |
| S2/C3/r502 | 50→10 | yes | decision_t | — | 0.330673 | 0.100335 | 0.000865459 | 148755 | 0.675013 | 0 | 0.449677 | 1.13567 | 0.835438 | 14085 | 1.33787 | 2.4 | 1.95032 |
| S2/C3/r503 | 50→10 | yes | decision_t | — | 0.336762 | 0.10085 | 0.000946045 | 149049 | 1.50024 | 0 | 0.456002 | 1.14276 | 0.841803 | 62410 | 1.28152 | 2.5 | 2.044 |
| S2/C3/r504 | 50→10 | yes | decision_t | — | 0.335788 | 0.10039 | 0.00097537 | 156338 | 1.38586 | 13255 | 0.460858 | 1.14079 | 0.840094 | 23704 | 1.30239 | 2.4 | 1.93914 |
| S2/C3/r505 | 50→10 | yes | decision_t | — | 0.337895 | 0.100698 | 0.00108457 | 150563 | 1.4956 | 0 | 0.458345 | 1.14389 | 0.842743 | 49134 | 1.25189 | 2.4 | 1.94165 |
| S2/C3/r506 | 50→10 | yes | decision_t | — | 0.334809 | 0.100839 | 0.000776768 | 166432 | 1.42372 | 0 | 0.467954 | 1.13981 | 0.838952 | 18906 | 1.33632 | 1.9 | 1.43204 |
| S2X/C3/r511 | 100→20 | yes | decision_t | — | 0.332586 | -0.00031209 | 0.0008111 | 251656 | 0.576425 | 0 | 0.433248 | 7.06159 | 0.73454 | 0 | 8.46567 | 7.09999 | 6.66675 |
| S2X/C3/r512 | 100→20 | yes | decision_t | — | 0.335155 | 0.100874 | 0.00101256 | 267498 | 0.604736 | 16403 | 0.442154 | 1.14016 | 0.839208 | 0 | 7.89502 | 1.7 | 1.25784 |
| S2X/C3/r513 | 100→20 | yes | decision_t | — | 0.341102 | 5.24521e-06 | 0.00139976 | 252734 | 0.495278 | 35863 | 0.442196 | 1.0461 | 0.7443 | 0 | 7.76905 | 1.6 | 1.1578 |
| S2X/C3/r521 | 80→16 | yes | decision_t | — | 0.290344 | 0.100942 | 0.000957966 | 239594 | 0.653135 | 0 | 0.410141 | 1.09534 | 0.793865 | 0 | 7.93486 | 1.7 | 1.28986 |
| S2X/C3/r522 | 80→16 | yes | decision_t | — | 0.238134 | 0.100137 | 0.0009408 | 211318 | 0.582501 | 0 | 0.343793 | 1.04313 | 0.740896 | 0 | 8.23773 | 1.6 | 1.25621 |
| S2X/C3/r523 | 80→16 | yes | decision_t | — | 0.340049 | 0.100433 | 0.000935078 | 229662 | 0.692255 | 0 | 0.45488 | 1.14605 | 0.844876 | 0 | 8.34583 | 1.8 | 1.34512 |
| S2X/C3/r531 | 30→6 | yes | decision_t | — | 0.336624 | 0.100912 | 0.000817537 | 121392 | 0.897353 | 0 | 0.49848 | 1.34262 | 1.04151 | 7228 | 1.7535 | 2.3 | 1.80152 |
| S2X/C3/r532 | 30→6 | yes | decision_t | — | 0.260174 | 0.100595 | 0.000719309 | 114497 | 0.806973 | 0 | 0.412837 | 1.26517 | 0.964173 | 8366 | 1.39251 | 2.2 | 1.78716 |
| S2X/C3/r533 | 30→6 | yes | decision_t | — | 0.348318 | 0.100533 | 0.0011847 | 111229 | 0.90154 | 0 | 0.496624 | 1.35532 | 1.0538 | 6831 | 1.4916 | 2.3 | 1.80337 |

### Missing or invalid diagnostic runs

No run issues recorded.

## Exploratory and earlier results

These cohort-specific summaries cover the S4 branch comparison, C1L and C2U baselines and demo runs. Values are descriptive, and the paired confirmatory analysis has its own run inventory.

### `s4cmp-main/cb/results/raw`

Source commit 2ccd61c2786864ffeeb242d38bc2fef9006d36f5.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S4 | C3 | 3 | s4_whole_p99_ms=507.304 (3), s4_whole_loss=0.0297059 (3), s4_after_expiry_p99_ms=619.92 (3), s4_min_bulk_mbps=2.09739 (3), bulk_goodput_mbps=7.26487 (3) |

### `s4cmp-branch/cb/results/raw`

Source commit 0bd6ae6f222d7a84c06bd53d68bd2f8552c74b77.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S4 | C3 | 3 | s4_whole_p99_ms=22.3414 (3), s4_whole_loss=0 (3), s4_after_expiry_p99_ms=15.1411 (3), s4_min_bulk_mbps=3.14489 (3), bulk_goodput_mbps=7.48955 (3) |

### `c2u-rerun/cb/results/raw`

Source commit 781301d392a4f0bb2115695bff7567a0a8f41014.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S1 | C1L | 1 | call_added_p99_ms=1.0913 (1), bulk_goodput_mbps=16.0473 (1) |
| S1 | C2U | 1 | call_added_p99_ms=72.6025 (1), bulk_goodput_mbps=17.0506 (1) |
| S2 | C1 | 1 | call_added_p99_ms=1198.37 (1), low_phase_added_p99_ms=1199.19 (1), t_adapt_s=+inf (1), bulk_goodput_mbps=32.2538 (1) |
| S2 | C1L | 3 | call_added_p99_ms=2.4935 (3), low_phase_added_p99_ms=2.57502 (3), bulk_goodput_mbps=7.20008 (3) |
| S2 | C2U | 3 | call_added_p99_ms=1198.02 (3), low_phase_added_p99_ms=1199.24 (3), t_adapt_s=+inf (3), bulk_goodput_mbps=28.1856 (3) |

### `c2u-fair1/cb/results/raw`

Source commit 957d724c25a5e295e0908bdd3510f903b7344571.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S1 | C2U | 2 | call_added_p99_ms=1.12603 (2), bulk_goodput_mbps=16.0474 (2) |
| S2 | C2U | 3 | call_added_p99_ms=163.073 (3), low_phase_added_p99_ms=171.01 (3), t_adapt_s=5.2 (3), bulk_goodput_mbps=29.6533 (3) |

### `s1x32-main/cb/results/raw`

Source commit 781301d392a4f0bb2115695bff7567a0a8f41014.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S1x32 | C1 | 2 | call_added_p99_ms=5.46289 (2), bulk_goodput_mbps=14.5198 (2) |
| S1x32 | C3 | 3 | call_added_p99_ms=1.91254 (3), bulk_goodput_mbps=11.671 (3) |

### `integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/results/raw`

Source commit 08db628ab17c28f0384b7960629bdd83d896bc4c.

Demo report `integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md`.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S1 | C0 | 1 | call_added_p99_ms=599.543 (1), bulk_goodput_mbps=17.3689 (1) |
| S1 | C1 | 1 | call_added_p99_ms=1.20106 (1), bulk_goodput_mbps=16.0474 (1) |
| S1 | C3 | 1 | call_added_p99_ms=1.05609 (1), bulk_goodput_mbps=15.9559 (1) |
| S2 | C1 | 1 | call_added_p99_ms=1198.53 (1), low_phase_added_p99_ms=1199.23 (1), t_adapt_s=+inf (1), bulk_goodput_mbps=32.2538 (1) |
| S2 | C2U | 1 | call_added_p99_ms=159.691 (1), low_phase_added_p99_ms=169.421 (1), t_adapt_s=5.39999 (1), bulk_goodput_mbps=29.0521 (1) |
| S2 | C3 | 1 | call_added_p99_ms=85.4998 (1), low_phase_added_p99_ms=123.197 (1), t_adapt_s=2.4 (1), bulk_goodput_mbps=24.5923 (1) |
| S4 | C3 | 1 | s4_whole_p99_ms=21.6928 (1), s4_whole_loss=0 (1), s4_after_expiry_p99_ms=13.0629 (1), s4_min_bulk_mbps=2.09868 (1), bulk_goodput_mbps=7.45203 (1) |
| S6 | C3 | 1 | bulk_goodput_mbps=12.2124 (1), rollback_restore_s=0 (1), watchdog_safe_s=0.0598414 (1) |
| S7 | C3 | 1 | call_added_p99_ms=1.0811 (1), bulk_goodput_mbps=15.6826 (1) |

### `integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/results/raw`

Source commit 08db628ab17c28f0384b7960629bdd83d896bc4c.

Demo report `integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md`.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S1 | C0 | 1 | call_added_p99_ms=599.579 (1), bulk_goodput_mbps=17.5059 (1) |
| S1 | C1 | 1 | call_added_p99_ms=1.13003 (1), bulk_goodput_mbps=16.0472 (1) |
| S1 | C3 | 1 | call_added_p99_ms=1.07903 (1), bulk_goodput_mbps=16.0471 (1) |
| S2 | C1 | 1 | call_added_p99_ms=1198.59 (1), low_phase_added_p99_ms=1199.21 (1), t_adapt_s=+inf (1), bulk_goodput_mbps=32.2538 (1) |
| S2 | C2U | 1 | call_added_p99_ms=160.235 (1), low_phase_added_p99_ms=168.897 (1), t_adapt_s=5.1 (1), bulk_goodput_mbps=29.5833 (1) |
| S2 | C3 | 1 | call_added_p99_ms=92.5974 (1), low_phase_added_p99_ms=127.242 (1), t_adapt_s=2.4 (1), bulk_goodput_mbps=24.5644 (1) |
| S4 | C3 | 1 | s4_whole_p99_ms=19.3051 (1), s4_whole_loss=0 (1), s4_after_expiry_p99_ms=13.465 (1), s4_min_bulk_mbps=3.1457 (1), bulk_goodput_mbps=7.37726 (1) |
| S6 | C3 | 1 | bulk_goodput_mbps=12.1508 (1), rollback_restore_s=0 (1), watchdog_safe_s=0.0864997 (1) |
| S7 | C3 | 1 | call_added_p99_ms=1.06111 (1), bulk_goodput_mbps=15.6823 (1) |

### `integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/results/raw`

Source commit 00a68bf758397987b3f9fca8271db9abc106eaaa.

Demo report `integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md`.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| S1 | C0 | 1 | call_added_p99_ms=599.601 (1), bulk_goodput_mbps=17.5059 (1) |
| S1 | C1 | 1 | call_added_p99_ms=1.08403 (1), bulk_goodput_mbps=16.047 (1) |
| S1 | C3 | 1 | call_added_p99_ms=1.093 (1), bulk_goodput_mbps=16.0015 (1) |
| S2 | C1 | 1 | call_added_p99_ms=1198.51 (1), low_phase_added_p99_ms=1199.33 (1), t_adapt_s=+inf (1), bulk_goodput_mbps=32.2537 (1) |
| S2 | C2U | 1 | call_added_p99_ms=161.749 (1), low_phase_added_p99_ms=170.923 (1), t_adapt_s=5.29999 (1), bulk_goodput_mbps=29.4854 (1) |
| S2 | C3 | 1 | call_added_p99_ms=68.951 (1), low_phase_added_p99_ms=124.818 (1), t_adapt_s=2.3 (1), bulk_goodput_mbps=24.7042 (1) |
| S4 | C3 | 1 | s4_whole_p99_ms=24.9059 (1), s4_whole_loss=0 (1), s4_after_expiry_p99_ms=15.2631 (1), s4_min_bulk_mbps=3.14409 (1), bulk_goodput_mbps=7.45209 (1) |
| S6 | C3 | 1 | bulk_goodput_mbps=12.1817 (1), rollback_restore_s=0 (1), watchdog_safe_s=0.0763879 (1) |
| S7 | C3 | 1 | call_added_p99_ms=1.03816 (1), bulk_goodput_mbps=15.6823 (1) |

### `results/raw`

Source commit —.

| Scenario | Arm | Runs | Available endpoint medians (N) |
| --- | --- | --- | --- |
| CPU | C1 | 2 | bulk_goodput_mbps=43.1679 (2), cpu_pct_of_core=0 (2) |
| CPU | C3 | 2 | bulk_goodput_mbps=41.9876 (2), cpu_pct_of_core=9.06829 (2) |
| CPU | C4 | 2 | bulk_goodput_mbps=41.7528 (2), cpu_pct_of_core=9.09909 (2) |
| EST10 | C2 | 2 | bulk_goodput_mbps=7.6364 (2), est_error=0.0064 (2) |
| EST100 | C2 | 2 | bulk_goodput_mbps=78.4338 (2), est_error=0.051555 (2) |
| EST20 | C2 | 2 | bulk_goodput_mbps=16.1291 (2), est_error=0.005525 (2) |
| EST50 | C2 | 2 | bulk_goodput_mbps=42.0648 (2), est_error=0.00494 (2) |
| S1 | C0 | 6 | call_added_p99_ms=600.132 (6), bulk_goodput_mbps=17.5057 (6) |
| S1 | C1 | 6 | call_added_p99_ms=6.1879 (6), bulk_goodput_mbps=16.0234 (6) |
| S1 | C2 | 6 | call_added_p99_ms=7.20797 (6), bulk_goodput_mbps=16.0452 (6) |
| S1 | C3 | 6 | call_added_p99_ms=7.71253 (6), bulk_goodput_mbps=16.0453 (6) |
| S1 | C4 | 6 | call_added_p99_ms=7.62364 (6), bulk_goodput_mbps=16.0396 (6) |
| S1x32 | C1 | 3 | call_added_p99_ms=13.0245 (3), bulk_goodput_mbps=14.4964 (3) |
| S1x32 | C3 | 3 | call_added_p99_ms=6.98135 (3), bulk_goodput_mbps=11.6245 (3) |
| S3 | C0 | 3 | game_added_p99_ms=599.381 (3), tv_jain=0.952546 (3) |
| S3 | C1 | 3 | game_added_p99_ms=6.64629 (3), tv_jain=0.966064 (3) |
| S3 | C3 | 3 | game_added_p99_ms=10.1066 (3), tv_jain=0.947368 (3) |
| S3 | C4 | 3 | game_added_p99_ms=11.3858 (3), tv_jain=0.954802 (3) |
| S5 | C3 | 3 | call_added_p99_ms=8.50005 (3), bulk_goodput_mbps=12.7265 (3), override_latency_s=0.183 (3) |
| S5 | C4 | 3 | call_added_p99_ms=9.75343 (3), bulk_goodput_mbps=12.7261 (3), override_latency_s=0.172 (3) |

### Archived fidelity and classifier evaluation

Earlier artifacts distributed with the repository and copied into the guest exports.

- `results/fidelity/fid_100.json`
- `results/fidelity/fid_20.json`
- `results/fidelity/fid_50.json`
- `results/classifier/eval.json`

| Criterion | Scope | Verdict | Metrics (N, median, 95% interval) | Detail |
| --- | --- | --- | --- | --- |
| M1 | 20 Mbit/s | PASS | rate_err_pct (1, -0.00600698, [-inf, +inf]), dev_p99_us (1, 3910.24, [-inf, +inf]), mtu_time_us (1, 605.6, [-inf, +inf]) | strict_pass=False |
| M1 | 50 Mbit/s | PASS | rate_err_pct (1, -0.0755339, [-inf, +inf]), dev_p99_us (1, 2386.16, [-inf, +inf]), mtu_time_us (1, 242.24, [-inf, +inf]) | strict_pass=False |
| M1 | 100 Mbit/s | PASS | rate_err_pct (1, -2.0765, [-inf, +inf]), dev_p99_us (1, 1567.64, [-inf, +inf]), mtu_time_us (1, 121.12, [-inf, +inf]) | strict_pass=False |
| M1 | 20, 50 and 100 Mbit/s | PASS | — | — |
| M8 | Classifier evaluation | PASS | ece_chosen (1, 0.0288258, [-inf, +inf]), macro_f1_no_ttl (1, 0.9333, [-inf, +inf]), macro_f1_heuristic (1, 0.47977, [-inf, +inf]) | — |

## Hardware and follow-up validation

- **physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether).** 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. Median upload goodput was 2.35 Mbit/s for HALO and 2.37 Mbit/s for static CAKE. Individual unshaped trials ranged from 32.99 to 64.25 Mbit/s. Each arm had three repetitions under variable cellular conditions. Total USB traffic through restoration was 327,213,623 bytes. [20261206T081302.271358Z/W23_RESULTS.md](hardware/20261206T081302.271358Z/W23_RESULTS.md), [w23_physical_summary.txt](hardware/w23_physical_summary.txt)
- **hybrid (physical phone over venue Wi-Fi, emulated WAN).** 9/9 trials verified, stage INCOMPLETE. The inner checkpoint tried to unload nft_nat and nft_ct while the outer guard still used them. Host restoration was verified against the outer snapshot. Median download UDP echo p95 RTT was 81.2 ms (HALO), 840.2 ms (static CAKE) and 862.4 ms (off). Median download goodput in the same order was 8.96, 9.48 and 10.39 Mbit/s. Each arm had three repetitions. These are descriptive observations. [20261206T082959.527331Z/W23_RESULTS.md](hardware/20261206T082959.527331Z/W23_RESULTS.md), [w23_hybrid_summary.txt](hardware/w23_hybrid_summary.txt), [README.md](hardware/README.md)
- **native (host kernel netns).** Earlier native campaign verified 30/30 trials. In the separate frozen S2 check on 4217aa9, the 50→10 Mbit/s profile met M4 in 3/3 repetitions with median T_adapt 1.80 s and maximum 1.90 s. [README.md](hardware/README.md), [native-4217aa9-frozen-s2.txt](hardware/native-4217aa9-frozen-s2.txt)
- **emulation (disposable KVM guest).** Scenario follow-up on c661358. S2 at 50→10 Mbit/s met M4 in 3/3 repetitions with T_adapt 1.7–1.8 s. Controller CPU was 0.35–0.40% of one core. S1 call p99 was 11.9 and 14.5 ms. S4 call p99 was 44.5 and 40.9 ms (21.9 and 19.9 ms after expiry). S4V6 was 41.1 ms (20.7 ms after expiry). The S4N no-lease control recorded 341.9 ms p99 and 7.9% loss. The preregistered matrix retains its original verdicts. [final_w22_scores.txt](hardware/final_w22_scores.txt), [README.md](hardware/README.md)
  - `final-w22/cb/results/raw/S4/C3/r941`
  - `final-w22/cb/results/raw/S4/C3/r942`
  - `final-w22/cb/results/raw/S4V6/C3/r943`
  - `final-w22/cb/results/raw/S4N/C3/r944`
  - `final-w22/cb/results/raw/S1/C3/r945`
  - `final-w22/cb/results/raw/S1/C3/r946`
  - `final-w22/cb/results/raw/S2/C3/r947`
  - `final-w22/cb/results/raw/S2/C3/r948`
  - `final-w22/cb/results/raw/S2/C3/r949`
  - `final-w22/cb/results/raw/CPU/C3/r950`
  - `final-w22/cb/results/raw/CPU/C3/r951`
  - `final-w22/cb/results/raw/CPU/C3/r952`
- **emulation (disposable KVM guest).** The guest unit run on integrated head 7836872 reported 649 passed and 2 xfailed. [final-w24u-unit.txt](hardware/final-w24u-unit.txt), [README.md](hardware/README.md)
  - `final-w24u/out/unit.log`
  - `final-w24u/host/source_commit.txt`
- **emulation (disposable KVM guest).** The W21 drain-tin call placement was rejected after meeting M4 in 5/24 repetitions versus 17/24 for its VM baseline. [w21_score_s2.txt](hardware/w21_score_s2.txt), [README.md](hardware/README.md)
  - `w21-cand/cb/results/raw/S2/C3/r901`
  - `w21-cand/cb/results/raw/S2/C3/r902`
  - `w21-cand/cb/results/raw/S2/C3/r903`
  - `w21-cand/cb/results/raw/S2/C3/r904`
  - `w21-cand/cb/results/raw/S2/C3/r905`
  - `w21-cand/cb/results/raw/S2/C3/r906`
  - `w21-cand/cb/results/raw/S2X/C3/r907`
  - `w21-cand/cb/results/raw/S2X/C3/r908`
  - `w21-cand/cb/results/raw/S2X/C3/r909`
  - `w21-cand/cb/results/raw/S2X/C3/r910`
  - `w21-cand/cb/results/raw/S2X/C3/r911`
  - `w21-cand/cb/results/raw/S2X/C3/r912`
  - `w21-cand/cb/results/raw/S2X/C3/r913`
  - `w21-cand/cb/results/raw/S2X/C3/r914`
  - `w21-cand/cb/results/raw/S2X/C3/r915`
  - `w21-cand/cb/results/raw/S2X/C3/r916`
  - `w21-cand/cb/results/raw/S2X/C3/r917`
  - `w21-cand/cb/results/raw/S2X/C3/r918`
  - `w21-cand/cb/results/raw/S2X/C3/r919`
  - `w21-cand/cb/results/raw/S2X/C3/r920`
  - `w21-cand/cb/results/raw/S2X/C3/r921`
  - `w21-cand/cb/results/raw/S2X/C3/r922`
  - `w21-cand/cb/results/raw/S2X/C3/r923`
  - `w21-cand/cb/results/raw/S2X/C3/r924`
- **emulation (disposable KVM guest).** W26 follow-up on a124901. The user approved the stricter explicit-policy verifier contract on 2026-12-06. A bounded shadow check precedes apply. Only measured neutral or improved health can promote the last-known-good checkpoint. Insufficient evidence after apply triggers restoration. S6 verified rollback in 3/3 runs (regression detection 1.525–1.527 s, restore 0.000 s at log precision, kill to SAFE 0.048–0.054 s). The guest unit log records 667 passed and 2 xfailed. At 50→10 Mbit/s, S2 met frozen M4 in 2/3 runs (adaptation 1.90, 1.70, 2.40 s), bringing post-registration follow-ups to 5/6. S4 whole-call p99 one-way delay was 39.6 and 41.5 ms (22.5 and 18.4 ms after expiry), with both runs meeting the measured bulk floor and expiry checks. S1 whole-call p99 was 16.7 ms. S1 and S4 recorded zero call loss. The registered verdicts retain their original cohort. [final_w26_scores.txt](hardware/final_w26_scores.txt), [README.md](hardware/README.md)
  - `final-w26/cb/results/raw/S6/C3/r961`
  - `final-w26/cb/results/raw/S6/C3/r962`
  - `final-w26/cb/results/raw/S6/C3/r963`
  - `final-w26/cb/results/raw/S4/C3/r964`
  - `final-w26/cb/results/raw/S4/C3/r965`
  - `final-w26/cb/results/raw/S2/C3/r966`
  - `final-w26/cb/results/raw/S2/C3/r967`
  - `final-w26/cb/results/raw/S2/C3/r968`
  - `final-w26/cb/results/raw/S1/C3/r969`
  - `final-w26/out/unit.log`
  - `final-w26/host/source_commit.txt`
  - `final-w26/host/jobs_rc.txt`
  - `final-w26/out/runs.txt`

[Archive provenance and failed experiments](hardware/README.md)

## W17 guest coverage

`analysis/plans/cov_v1.json` SHA-256 `320908711dffe68d05901cfdb7a3cd7a6ac5a9d87710c4991d75abd55d02d99f`.
Raw attempts with complete metadata: 114. Missing: 0. Invalid: 0. Individual endpoints can still be unavailable.

Run paths, missing endpoints and per-run observations are in the coverage section of `evidence.json`.

| M5 cell | Runs with data | Median error | 95% CI | Decision |
| --- | --- | --- | --- | --- |
| EST10 | 6 | 0.0043 | [0.0042, 0.00465] | pass |
| EST20 | 6 | 0.001675 | [0.0013, 0.002325] | pass |
| EST50 | 6 | 0.00062 | [0.00046, 0.00082] | pass |
| EST100 | 6 | 0.000375 | [0.000305, 0.00052] | pass |

| M10 cell | Verified writes | Median, s | 95% CI | Decision |
| --- | --- | --- | --- | --- |
| S5 | 6 | 0.00266182 | [0.00264502, 0.00275886] | pass |
| S5V6 | 6 | 0.00291395 | [0.0027355, 0.00381267] | pass |

M9 gate outcome is **deterministic heuristic ships**.

| M9 scenario | C3 runs | C4 runs | C4 − C3, ms | 95% CI | Status |
| --- | --- | --- | --- | --- | --- |
| S1 | 6 | 6 | -0.038525 | [-0.107935, 0.055195] | complete |
| S3 | 6 | 6 | 0.00201 | [-0.76516, 1.2006] | complete |
| S5 | 6 | 6 | 0.009405 | [-0.03169, 0.032215] | complete |

S4 lease checks are pass, no-lease checks are pass and IPv6 lease checks are pass. The lease scorer checks the configured timeout in both active kernel sets separately from the first empty poll, which must occur by the published deadline.

| S4 paired endpoint | Pairs | Leased − unleased | 95% CI | Decision |
| --- | --- | --- | --- | --- |
| Call p99, ms | 6 | -783.164 | [-804.97, -753.104] | improved |
| Call loss fraction | 6 | -0.243873 | [-0.247549, -0.238971] | improved |

| Scenario | Application endpoint | Pairs | C3 − C1 | 95% CI | Decision |
| --- | --- | --- | --- | --- | --- |
| S1 | call_added_p99_ms | 6 | -0.00716 | [-0.12947, 0.03101] | inconclusive |
| S1 | bulk_goodput_mbps | 6 | 0.0227564 | [-0.0682146, 0.0684085] | inconclusive |
| S3 | game_added_p99_ms | 6 | -0.22973 | [-0.65698, 0.476855] | inconclusive |
| S3 | tv1_goodput_mbps | 6 | 0 | [0, 0] | inconclusive |
| S3 | tv2_goodput_mbps | 6 | 0 | [0, 0] | inconclusive |
| S3 | tv3_goodput_mbps | 6 | 0 | [0, 0] | inconclusive |
| S9 | voice_down_added_p99_ms | 6 | 0.425865 | [-0.095955, 0.51475] | inconclusive |
| S9 | voice_up_added_p99_ms | 6 | 3.18598 | [2.61822, 3.422] | worsened |
| S9 | call_down_added_p99_ms | 6 | 0.29072 | [-0.221945, 0.384295] | inconclusive |
| S9 | call_up_added_p99_ms | 6 | 0.07625 | [-0.05926, 0.25258] | inconclusive |
| S9 | game_down_added_p99_ms | 6 | 0.02654 | [-0.16876, 0.39294] | inconclusive |
| S9 | game_up_added_p99_ms | 6 | 2.82531 | [1.23949, 3.45503] | worsened |
| S9 | tv1_stall_s | 6 | 0 | [0, 0] | inconclusive |
| S9 | tv2_stall_s | 6 | 0 | [0, 0] | inconclusive |
| S9 | download_goodput_mbps | 6 | 0.0611098 | [-0.235919, 0.10485] | inconclusive |
| S9 | backup_goodput_mbps | 6 | 5.04026e-06 | [-7.05523e-05, 5.16803e-05] | inconclusive |
| S9 | update_completion_s | 6 | 0.0823858 | [-0.298956, 0.178635] | inconclusive |

## DAY-01 household workload

**S9 workload status** · VERIFIED (emulation). All seven activities met their registered thresholds in all 6 C3 runs.

The registered D6 impairment comparisons are pending.

Thresholds in `analysis/plans/s9_thresholds.json`.

| Run | Arm | Missing endpoints | Threshold breaches |
| --- | --- | --- | --- |
| final-smoke/cb/results/raw/S9/C1/r601 | C1 | None | None |
| final-smoke/cb/results/raw/S9/C1/r602 | C1 | None | None |
| final-smoke/cb/results/raw/S9/C1/r603 | C1 | None | None |
| final-smoke/cb/results/raw/S9/C1/r604 | C1 | None | None |
| final-smoke/cb/results/raw/S9/C1/r605 | C1 | None | None |
| final-smoke/cb/results/raw/S9/C1/r606 | C1 | None | None |
| final-smoke/cb/results/raw/S9/C3/r601 | C3 | None | None |
| final-smoke/cb/results/raw/S9/C3/r602 | C3 | None | None |
| final-smoke/cb/results/raw/S9/C3/r603 | C3 | None | None |
| final-smoke/cb/results/raw/S9/C3/r604 | C3 | None | None |
| final-smoke/cb/results/raw/S9/C3/r605 | C3 | None | None |
| final-smoke/cb/results/raw/S9/C3/r606 | C3 | None | None |

## PDF requirement traceability

134 official records. Status applies to the scope of each record or subclause. The PDF quote, modality and page come from the official requirement registry. Guest paths are relative to the vmlab directory. Repository files are relative to the worktree.

| PDF modality | Total | VERIFIED (emulation) | PARTIAL | NOT MET | NOT APPLICABLE | DOCUMENTED |
| --- | --- | --- | --- | --- | --- | --- |
| context | 1 | 0 | 0 | 0 | 1 | 0 |
| descriptive | 7 | 0 | 0 | 0 | 0 | 7 |
| evaluation | 17 | 6 | 10 | 0 | 0 | 1 |
| illustrative | 9 | 7 | 2 | 0 | 0 | 0 |
| mandatory | 99 | 42 | 21 | 0 | 0 | 36 |
| optional | 1 | 0 | 1 | 0 | 0 | 0 |

| ID | PDF modality | PDF quote | Subclause | Implementation | Evidence | Status | Justification |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CS3-BG-01 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | — | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-01.1 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | video conferencing | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-01.2 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | interactive gaming | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-01.3 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | voice | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-01.4 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | adaptive video | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-01.5 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | downloads | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-01.6 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | software updates | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-01.7 | mandatory | p. 2 · A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | cloud backup | `analysis/packet_metrics.py`, `analysis/plans/s9_thresholds.json`, `halo/gen.py`, `scenarios/run.py` | final-smoke/cb/results/raw/S9/C1/r601, final-smoke/cb/results/raw/S9/C1/r602, final-smoke/cb/results/raw/S9/C1/r603, final-smoke/cb/results/raw/S9/C1/r604, final-smoke/cb/results/raw/S9/C1/r605, final-smoke/cb/results/raw/S9/C1/r606, final-smoke/cb/results/raw/S9/C3/r601, final-smoke/cb/results/raw/S9/C3/r602, final-smoke/cb/results/raw/S9/C3/r603, final-smoke/cb/results/raw/S9/C3/r604, final-smoke/cb/results/raw/S9/C3/r605, final-smoke/cb/results/raw/S9/C3/r606 | VERIFIED (emulation) | All seven activities met their registered thresholds in all 6 C3 runs. |
| CS3-BG-02 | descriptive | p. 2 · High throughput alone is insufficient if large queues introduce delay and jitter. | — | `analysis/analyze.py`, `analysis/score_packet.py`, `docs/LIMITATIONS.md` | docs/LIMITATIONS.md, analysis/score_packet.py | DOCUMENTED | The benchmark reports delay and jitter alongside throughput. |
| CS3-BG-03 | descriptive | p. 2 · An adaptive QoS controller can observe link conditions and broad traffic behavior, apply fair scheduling, and change policy as demand changes. | — | `docs/ARCHITECTURE_V2.md`, `halo/controller.py`, `halo/enforcer.py`, `halo/estimator.py` | docs/ARCHITECTURE_V2.md, halo/controller.py, halo/enforcer.py | DOCUMENTED | The architecture describes adaptive control from observations through enforcement. |
| CS3-BG-03.1 | descriptive | p. 2 · An adaptive QoS controller can observe link conditions and broad traffic behavior, apply fair scheduling, and change policy as demand changes. | observe link conditions | `docs/ARCHITECTURE_V2.md`, `halo/controller.py`, `halo/estimator.py` | docs/ARCHITECTURE_V2.md, halo/estimator.py, halo/controller.py | DOCUMENTED | The architecture describes probes and directional counters. |
| CS3-BG-03.2 | descriptive | p. 2 · An adaptive QoS controller can observe link conditions and broad traffic behavior, apply fair scheduling, and change policy as demand changes. | broad traffic behavior | `docs/ARCHITECTURE_V2.md`, `halo/classifier.py` | docs/ARCHITECTURE_V2.md, halo/classifier.py | DOCUMENTED | The architecture describes the flow metadata used for broad traffic categories. |
| CS3-BG-03.3 | descriptive | p. 2 · An adaptive QoS controller can observe link conditions and broad traffic behavior, apply fair scheduling, and change policy as demand changes. | apply fair scheduling | `docs/ARCHITECTURE_V2.md`, `halo/enforcer.py` | docs/ARCHITECTURE_V2.md, halo/enforcer.py | DOCUMENTED | The architecture describes CAKE host isolation and flow scheduling. |
| CS3-BG-03.4 | descriptive | p. 2 · An adaptive QoS controller can observe link conditions and broad traffic behavior, apply fair scheduling, and change policy as demand changes. | change policy as demand changes | `docs/ARCHITECTURE_V2.md`, `halo/controller.py` | docs/ARCHITECTURE_V2.md, halo/controller.py | DOCUMENTED | The capacity-drop sequence describes drain, reopen and settle. |
| CS3-BG-04 | mandatory | p. 2 · It should protect interactive applications while ensuring that bulk traffic continues to make reasonable progress. | — | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/enforcer.py`, `halo/policy.py`, `scenarios/cov_guest.jobs`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, w17-cov/cb/results/raw/S4/C3/r801, w17-cov/cb/results/raw/S4/C3/r802, w17-cov/cb/results/raw/S4/C3/r803, w17-cov/cb/results/raw/S4/C3/r804, w17-cov/cb/results/raw/S4/C3/r805, w17-cov/cb/results/raw/S4/C3/r806, w17-cov/cb/results/raw/S4N/C3/r801, w17-cov/cb/results/raw/S4N/C3/r802, w17-cov/cb/results/raw/S4N/C3/r803, w17-cov/cb/results/raw/S4N/C3/r804, w17-cov/cb/results/raw/S4N/C3/r805, w17-cov/cb/results/raw/S4N/C3/r806, w17-cov/cb/results/raw/S1/C1/r801, w17-cov/cb/results/raw/S1/C1/r802, w17-cov/cb/results/raw/S1/C1/r803, w17-cov/cb/results/raw/S1/C1/r804, w17-cov/cb/results/raw/S1/C1/r805, w17-cov/cb/results/raw/S1/C1/r806, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S9/C1/r801, w17-cov/cb/results/raw/S9/C1/r802, w17-cov/cb/results/raw/S9/C1/r803, w17-cov/cb/results/raw/S9/C1/r804, w17-cov/cb/results/raw/S9/C1/r805, w17-cov/cb/results/raw/S9/C1/r806, w17-cov/cb/results/raw/S9/C3/r801, w17-cov/cb/results/raw/S9/C3/r802, w17-cov/cb/results/raw/S9/C3/r803, w17-cov/cb/results/raw/S9/C3/r804, w17-cov/cb/results/raw/S9/C3/r805, w17-cov/cb/results/raw/S9/C3/r806 | PARTIAL | S1 measures call delay and S4 measures a bulk floor under a lease. The paired S4 lease versus no-lease panel met its call-delay, loss, admission, expiry and bulk criteria. |
| CS3-BG-04.1 | mandatory | p. 2 · It should protect interactive applications while ensuring that bulk traffic continues to make reasonable progress. | protect interactive applications | `halo/controller.py`, `halo/enforcer.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412 | VERIFIED (emulation) | S1 measures call protection against C0. |
| CS3-BG-04.2 | mandatory | p. 2 · It should protect interactive applications while ensuring that bulk traffic continues to make reasonable progress. | bulk traffic continues to make reasonable progress | `halo/api.py`, `halo/enforcer.py`, `halo/policy.py` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412 | VERIFIED (emulation) | S4 checks minimum per-second bulk progress under an active lease. |
| CS3-BG-05 | mandatory | p. 2 · The objective is to create a technically credible reference implementation using openly documented interfaces and measurable experiments. | — | `analysis/score_packet.py`, `docs/ARCHITECTURE_V2.md`, `halo/`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412, confirm2-c1/cb/results/raw/S3/C3/r401, confirm2-c1/cb/results/raw/S3/C3/r402, confirm2-c1/cb/results/raw/S3/C3/r403, confirm2-c2/cb/results/raw/S3/C3/r404, confirm2-c2/cb/results/raw/S3/C3/r405, confirm2-c2/cb/results/raw/S3/C3/r406, confirm2-c3/cb/results/raw/S3/C3/r407, confirm2-c3/cb/results/raw/S3/C3/r408, confirm2-c3/cb/results/raw/S3/C3/r409, confirm2-c4/cb/results/raw/S3/C3/r410, confirm2-c4/cb/results/raw/S3/C3/r411, confirm2-c4/cb/results/raw/S3/C3/r412 | VERIFIED (emulation) | The Linux prototype has documented interfaces and measured guest scenarios. |
| CS3-BG-05.1 | mandatory | p. 2 · The objective is to create a technically credible reference implementation using openly documented interfaces and measurable experiments. | openly documented interfaces | `docs/ARCHITECTURE_V2.md`, `docs/SETUP.md` | docs/ARCHITECTURE_V2.md, docs/SETUP.md, analysis/plans/documented_audit.json | DOCUMENTED | The subclause calls for openly documented interfaces. The architecture and setup describe Linux CAKE, nftables and the HTTP API. |
| CS3-BG-05.2 | mandatory | p. 2 · The objective is to create a technically credible reference implementation using openly documented interfaces and measurable experiments. | measurable experiments | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412, confirm2-c1/cb/results/raw/S3/C3/r401, confirm2-c1/cb/results/raw/S3/C3/r402, confirm2-c1/cb/results/raw/S3/C3/r403, confirm2-c2/cb/results/raw/S3/C3/r404, confirm2-c2/cb/results/raw/S3/C3/r405, confirm2-c2/cb/results/raw/S3/C3/r406, confirm2-c3/cb/results/raw/S3/C3/r407, confirm2-c3/cb/results/raw/S3/C3/r408, confirm2-c3/cb/results/raw/S3/C3/r409, confirm2-c4/cb/results/raw/S3/C3/r410, confirm2-c4/cb/results/raw/S3/C3/r411, confirm2-c4/cb/results/raw/S3/C3/r412 | VERIFIED (emulation) | Raw guest traces support repeatable scoring. |
| CS3-BG-06 | mandatory | p. 2 · The team should clearly describe the boundary between the prototype and a production-scale solution, including security, performance, hardware and operational considerations. | — | `docs/LIMITATIONS.md`, `docs/SETUP.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json, docs/evidence/hardware/README.md, docs/evidence/hardware/native-4217aa9-frozen-s2.txt, docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md, docs/evidence/hardware/w23_hybrid_summary.txt, docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt | DOCUMENTED | The PDF asks for a description of the security, performance, hardware and operational boundaries. native (host kernel netns). Earlier native campaign verified 30/30 trials. In the separate frozen S2 check on 4217aa9, the 50→10 Mbit/s profile met M4 in 3/3 repetitions with median T_adapt 1.80 s and maximum 1.90 s. hybrid (physical phone over venue Wi-Fi, emulated WAN). 9/9 trials verified, stage INCOMPLETE. The inner checkpoint tried to unload nft_nat and nft_ct while the outer guard still used them. Host restoration was verified against the outer snapshot. physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether). 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. |
| CS3-BG-06.1 | mandatory | p. 2 · The team should clearly describe the boundary between the prototype and a production-scale solution, including security, performance, hardware and operational considerations. | security | `docs/LIMITATIONS.md`, `docs/SETUP.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks for a description of the LAN API, authorization and deployment security boundary. |
| CS3-BG-06.2 | mandatory | p. 2 · The team should clearly describe the boundary between the prototype and a production-scale solution, including security, performance, hardware and operational considerations. | performance | `docs/LIMITATIONS.md`, `docs/SETUP.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks for a description of the CPU, overhead, latency and throughput measurement scope. |
| CS3-BG-06.3 | mandatory | p. 2 · The team should clearly describe the boundary between the prototype and a production-scale solution, including security, performance, hardware and operational considerations. | hardware | `docs/LIMITATIONS.md`, `docs/SETUP.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json, docs/evidence/hardware/README.md, docs/evidence/hardware/native-4217aa9-frozen-s2.txt, docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md, docs/evidence/hardware/w23_hybrid_summary.txt, docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt | DOCUMENTED | The PDF asks for a description of the hardware, Wi-Fi and access-link boundary. native (host kernel netns). Earlier native campaign verified 30/30 trials. In the separate frozen S2 check on 4217aa9, the 50→10 Mbit/s profile met M4 in 3/3 repetitions with median T_adapt 1.80 s and maximum 1.90 s. hybrid (physical phone over venue Wi-Fi, emulated WAN). 9/9 trials verified, stage INCOMPLETE. The inner checkpoint tried to unload nft_nat and nft_ct while the outer guard still used them. Host restoration was verified against the outer snapshot. physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether). 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. |
| CS3-BG-06.4 | mandatory | p. 2 · The team should clearly describe the boundary between the prototype and a production-scale solution, including security, performance, hardware and operational considerations. | operational | `docs/LIMITATIONS.md`, `docs/SETUP.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks for a description of provisioning, recovery and operational responsibilities. |
| CS3-BG-07 | context | p. 2 · For the student community, the intent is not to reproduce a proprietary commercial product. | — | — | — | NOT APPLICABLE | This line sets student project scope and has no implementation criterion. |
| CS3-BG-08 | descriptive | p. 2 · Static priority rules cannot always determine which activity matters at a particular moment. | — | `docs/ARCHITECTURE_V2.md`, `halo/api.py`, `halo/enforcer.py`, `halo/policy.py` | docs/ARCHITECTURE_V2.md, halo/api.py, halo/policy.py, halo/enforcer.py | DOCUMENTED | Temporary service intent documents how a user can change priorities. |
| CS3-CH-01 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | — | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/`, `halo/api.py`, `halo/classifier.py`, `halo/controller.py`, `halo/enforcer.py`, `halo/policy.py`, `halo/verifier.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, confirm2-c1/cb/results/raw/EST20/C2/r401, confirm2-c1/cb/results/raw/EST20/C2/r402, confirm2-c1/cb/results/raw/EST20/C2/r403, confirm2-c2/cb/results/raw/EST20/C2/r404, confirm2-c2/cb/results/raw/EST20/C2/r405, confirm2-c2/cb/results/raw/EST20/C2/r406, confirm2-c1/cb/results/raw/EST100/C2/r401, confirm2-c1/cb/results/raw/EST100/C2/r402, confirm2-c1/cb/results/raw/EST100/C2/r403, confirm2-c2/cb/results/raw/EST100/C2/r404, confirm2-c2/cb/results/raw/EST100/C2/r405, confirm2-c2/cb/results/raw/EST100/C2/r406, w17-cov/cb/results/raw/EST10/C2/r801, w17-cov/cb/results/raw/EST10/C2/r802, w17-cov/cb/results/raw/EST10/C2/r803, w17-cov/cb/results/raw/EST10/C2/r804, w17-cov/cb/results/raw/EST10/C2/r805, w17-cov/cb/results/raw/EST10/C2/r806, w17-cov/cb/results/raw/EST100/C2/r801, w17-cov/cb/results/raw/EST100/C2/r802, w17-cov/cb/results/raw/EST100/C2/r803, w17-cov/cb/results/raw/EST100/C2/r804, w17-cov/cb/results/raw/EST100/C2/r805, w17-cov/cb/results/raw/EST100/C2/r806, w17-cov/cb/results/raw/EST20/C2/r801, w17-cov/cb/results/raw/EST20/C2/r802, w17-cov/cb/results/raw/EST20/C2/r803, w17-cov/cb/results/raw/EST20/C2/r804, w17-cov/cb/results/raw/EST20/C2/r805, w17-cov/cb/results/raw/EST20/C2/r806, w17-cov/cb/results/raw/EST50/C2/r801, w17-cov/cb/results/raw/EST50/C2/r802, w17-cov/cb/results/raw/EST50/C2/r803, w17-cov/cb/results/raw/EST50/C2/r804, w17-cov/cb/results/raw/EST50/C2/r805, w17-cov/cb/results/raw/EST50/C2/r806, confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412, w17-cov/cb/results/raw/S1/C1/r801, w17-cov/cb/results/raw/S1/C1/r802, w17-cov/cb/results/raw/S1/C1/r803, w17-cov/cb/results/raw/S1/C1/r804, w17-cov/cb/results/raw/S1/C1/r805, w17-cov/cb/results/raw/S1/C1/r806, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S3/C1/r801, w17-cov/cb/results/raw/S3/C1/r802, w17-cov/cb/results/raw/S3/C1/r803, w17-cov/cb/results/raw/S3/C1/r804, w17-cov/cb/results/raw/S3/C1/r805, w17-cov/cb/results/raw/S3/C1/r806, w17-cov/cb/results/raw/S3/C3/r801, w17-cov/cb/results/raw/S3/C3/r802, w17-cov/cb/results/raw/S3/C3/r803, w17-cov/cb/results/raw/S3/C3/r804, w17-cov/cb/results/raw/S3/C3/r805, w17-cov/cb/results/raw/S3/C3/r806, w17-cov/cb/results/raw/S9/C1/r801, w17-cov/cb/results/raw/S9/C1/r802, w17-cov/cb/results/raw/S9/C1/r803, w17-cov/cb/results/raw/S9/C1/r804, w17-cov/cb/results/raw/S9/C1/r805, w17-cov/cb/results/raw/S9/C1/r806, w17-cov/cb/results/raw/S9/C3/r801, w17-cov/cb/results/raw/S9/C3/r802, w17-cov/cb/results/raw/S9/C3/r803, w17-cov/cb/results/raw/S9/C3/r804, w17-cov/cb/results/raw/S9/C3/r805, w17-cov/cb/results/raw/S9/C3/r806 | PARTIAL | The paired S1, S3 and S9 application endpoints report inconclusive 15, worsened 2. The S9 absolute guardrails passed. CH-01.3 records the measured header-only capture boundaries. |
| CS3-CH-01.1 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | intent-aware QoS controller | `halo/api.py`, `halo/enforcer.py`, `halo/policy.py` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412 | VERIFIED (emulation) | S4 exercises intent admission, enforcement and expiry. |
| CS3-CH-01.2 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | classifies broad traffic categories | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/classifier.py`, `scenarios/cov_guest.jobs` | results/classifier/eval.json, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S1/C4/r801, w17-cov/cb/results/raw/S1/C4/r802, w17-cov/cb/results/raw/S1/C4/r803, w17-cov/cb/results/raw/S1/C4/r804, w17-cov/cb/results/raw/S1/C4/r805, w17-cov/cb/results/raw/S1/C4/r806, w17-cov/cb/results/raw/S3/C3/r801, w17-cov/cb/results/raw/S3/C3/r802, w17-cov/cb/results/raw/S3/C3/r803, w17-cov/cb/results/raw/S3/C3/r804, w17-cov/cb/results/raw/S3/C3/r805, w17-cov/cb/results/raw/S3/C3/r806, w17-cov/cb/results/raw/S3/C4/r801, w17-cov/cb/results/raw/S3/C4/r802, w17-cov/cb/results/raw/S3/C4/r803, w17-cov/cb/results/raw/S3/C4/r804, w17-cov/cb/results/raw/S3/C4/r805, w17-cov/cb/results/raw/S3/C4/r806, w17-cov/cb/results/raw/S5/C3/r801, w17-cov/cb/results/raw/S5/C3/r802, w17-cov/cb/results/raw/S5/C3/r803, w17-cov/cb/results/raw/S5/C3/r804, w17-cov/cb/results/raw/S5/C3/r805, w17-cov/cb/results/raw/S5/C3/r806, w17-cov/cb/results/raw/S5/C4/r801, w17-cov/cb/results/raw/S5/C4/r802, w17-cov/cb/results/raw/S5/C4/r803, w17-cov/cb/results/raw/S5/C4/r804, w17-cov/cb/results/raw/S5/C4/r805, w17-cov/cb/results/raw/S5/C4/r806 | PARTIAL | Offline classification compares broad classes on generated traffic. M9 measures live QoE for calls and games. |
| CS3-CH-01.3 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | without reading private payloads | `halo/capture.py`, `halo/classifier.py`, `halo/controller.py`, `halo/enforcer.py`, `halo/nflog.py`, `scripts/capture_audit.py` | docs/CAPTURE_AUDIT.md, w17-header-canary/out/w17-capture/canary.log | PARTIAL | The classifier uses headers and metadata. The linked KVM and native canaries both recorded IPv4 NFLOG copies of 24, 28 and 64 bytes (IHL 5, 6 and 15) and a 58-byte IPv6 AF_PACKET mirror copy. The copies ended at the destination port in each tested case. The mirror supports TCP and UDP on untagged IPv4 and IPv6 without extension headers. The canaries cover the exercised inputs and kernel versions. |
| CS3-CH-01.4 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | estimates link capacity | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/controller.py`, `halo/estimator.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/EST20/C2/r401, confirm2-c1/cb/results/raw/EST20/C2/r402, confirm2-c1/cb/results/raw/EST20/C2/r403, confirm2-c2/cb/results/raw/EST20/C2/r404, confirm2-c2/cb/results/raw/EST20/C2/r405, confirm2-c2/cb/results/raw/EST20/C2/r406, confirm2-c1/cb/results/raw/EST100/C2/r401, confirm2-c1/cb/results/raw/EST100/C2/r402, confirm2-c1/cb/results/raw/EST100/C2/r403, confirm2-c2/cb/results/raw/EST100/C2/r404, confirm2-c2/cb/results/raw/EST100/C2/r405, confirm2-c2/cb/results/raw/EST100/C2/r406, w17-cov/cb/results/raw/EST10/C2/r801, w17-cov/cb/results/raw/EST10/C2/r802, w17-cov/cb/results/raw/EST10/C2/r803, w17-cov/cb/results/raw/EST10/C2/r804, w17-cov/cb/results/raw/EST10/C2/r805, w17-cov/cb/results/raw/EST10/C2/r806, w17-cov/cb/results/raw/EST100/C2/r801, w17-cov/cb/results/raw/EST100/C2/r802, w17-cov/cb/results/raw/EST100/C2/r803, w17-cov/cb/results/raw/EST100/C2/r804, w17-cov/cb/results/raw/EST100/C2/r805, w17-cov/cb/results/raw/EST100/C2/r806, w17-cov/cb/results/raw/EST20/C2/r801, w17-cov/cb/results/raw/EST20/C2/r802, w17-cov/cb/results/raw/EST20/C2/r803, w17-cov/cb/results/raw/EST20/C2/r804, w17-cov/cb/results/raw/EST20/C2/r805, w17-cov/cb/results/raw/EST20/C2/r806, w17-cov/cb/results/raw/EST50/C2/r801, w17-cov/cb/results/raw/EST50/C2/r802, w17-cov/cb/results/raw/EST50/C2/r803, w17-cov/cb/results/raw/EST50/C2/r804, w17-cov/cb/results/raw/EST50/C2/r805, w17-cov/cb/results/raw/EST50/C2/r806 | VERIFIED (emulation) | Registered M5 C2 rate cells report EST10 pass, EST20 pass, EST50 pass, EST100 pass. |
| CS3-CH-01.5 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | applies queueing | `halo/enforcer.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S7/C3/r401, confirm2-c1/cb/results/raw/S7/C3/r402, confirm2-c1/cb/results/raw/S7/C3/r403, confirm2-c2/cb/results/raw/S7/C3/r404, confirm2-c2/cb/results/raw/S7/C3/r405, confirm2-c2/cb/results/raw/S7/C3/r406, confirm2-c3/cb/results/raw/S7/C3/r407, confirm2-c3/cb/results/raw/S7/C3/r408, confirm2-c3/cb/results/raw/S7/C3/r409, confirm2-c4/cb/results/raw/S7/C3/r410, confirm2-c4/cb/results/raw/S7/C3/r411, confirm2-c4/cb/results/raw/S7/C3/r412, docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt | VERIFIED (emulation) | Guest traffic exercises Linux CAKE queuing. physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether). 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. |
| CS3-CH-01.6 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | shaping policies | `halo/controller.py`, `halo/enforcer.py`, `halo/estimator.py` | confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412 | VERIFIED (emulation) | S2X measures the joint rate and call-delay adaptation metric. |
| CS3-CH-01.7 | mandatory | p. 2 · Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | verifies whether the policy improved user experience | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/controller.py`, `halo/verifier.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412, w17-cov/cb/results/raw/S1/C1/r801, w17-cov/cb/results/raw/S1/C1/r802, w17-cov/cb/results/raw/S1/C1/r803, w17-cov/cb/results/raw/S1/C1/r804, w17-cov/cb/results/raw/S1/C1/r805, w17-cov/cb/results/raw/S1/C1/r806, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S3/C1/r801, w17-cov/cb/results/raw/S3/C1/r802, w17-cov/cb/results/raw/S3/C1/r803, w17-cov/cb/results/raw/S3/C1/r804, w17-cov/cb/results/raw/S3/C1/r805, w17-cov/cb/results/raw/S3/C1/r806, w17-cov/cb/results/raw/S3/C3/r801, w17-cov/cb/results/raw/S3/C3/r802, w17-cov/cb/results/raw/S3/C3/r803, w17-cov/cb/results/raw/S3/C3/r804, w17-cov/cb/results/raw/S3/C3/r805, w17-cov/cb/results/raw/S3/C3/r806, w17-cov/cb/results/raw/S9/C1/r801, w17-cov/cb/results/raw/S9/C1/r802, w17-cov/cb/results/raw/S9/C1/r803, w17-cov/cb/results/raw/S9/C1/r804, w17-cov/cb/results/raw/S9/C1/r805, w17-cov/cb/results/raw/S9/C1/r806, w17-cov/cb/results/raw/S9/C3/r801, w17-cov/cb/results/raw/S9/C3/r802, w17-cov/cb/results/raw/S9/C3/r803, w17-cov/cb/results/raw/S9/C3/r804, w17-cov/cb/results/raw/S9/C3/r805, w17-cov/cb/results/raw/S9/C3/r806 | PARTIAL | S6 exercises transactional verification and rollback. The paired S1, S3 and S9 application endpoints report inconclusive 15, worsened 2. The S9 absolute guardrails passed. |
| CS3-CH-02 | mandatory | p. 2 · The controller should support a temporary user intent such as prioritizing a work call while retaining fairness. | — | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/enforcer.py`, `halo/policy.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, w17-cov/cb/results/raw/S4/C3/r801, w17-cov/cb/results/raw/S4/C3/r802, w17-cov/cb/results/raw/S4/C3/r803, w17-cov/cb/results/raw/S4/C3/r804, w17-cov/cb/results/raw/S4/C3/r805, w17-cov/cb/results/raw/S4/C3/r806, w17-cov/cb/results/raw/S4N/C3/r801, w17-cov/cb/results/raw/S4N/C3/r802, w17-cov/cb/results/raw/S4N/C3/r803, w17-cov/cb/results/raw/S4N/C3/r804, w17-cov/cb/results/raw/S4N/C3/r805, w17-cov/cb/results/raw/S4N/C3/r806 | PARTIAL | S4 checks a temporary service lease with a bulk progress floor. The paired S4 lease versus no-lease panel met its call-delay, loss, admission, expiry and bulk criteria. |
| CS3-CH-02.1 | mandatory | p. 2 · The controller should support a temporary user intent such as prioritizing a work call while retaining fairness. | temporary user intent | `halo/api.py`, `halo/enforcer.py`, `halo/policy.py` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412 | VERIFIED (emulation) | S4 exercises admission and expiry of an expiring kernel lease. |
| CS3-CH-02.2 | mandatory | p. 2 · The controller should support a temporary user intent such as prioritizing a work call while retaining fairness. | prioritizing a work call | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/enforcer.py`, `halo/policy.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, w17-cov/cb/results/raw/S4/C3/r801, w17-cov/cb/results/raw/S4/C3/r802, w17-cov/cb/results/raw/S4/C3/r803, w17-cov/cb/results/raw/S4/C3/r804, w17-cov/cb/results/raw/S4/C3/r805, w17-cov/cb/results/raw/S4/C3/r806, w17-cov/cb/results/raw/S4N/C3/r801, w17-cov/cb/results/raw/S4N/C3/r802, w17-cov/cb/results/raw/S4N/C3/r803, w17-cov/cb/results/raw/S4N/C3/r804, w17-cov/cb/results/raw/S4N/C3/r805, w17-cov/cb/results/raw/S4N/C3/r806 | VERIFIED (emulation) | The paired S4 lease versus no-lease panel met its call-delay, loss, admission, expiry and bulk criteria. |
| CS3-CH-02.3 | mandatory | p. 2 · The controller should support a temporary user intent such as prioritizing a work call while retaining fairness. | retaining fairness | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/enforcer.py`, `halo/policy.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, w17-cov/cb/results/raw/S4V6/C3/r801, w17-cov/cb/results/raw/S4V6/C3/r802, w17-cov/cb/results/raw/S4V6/C3/r803, w17-cov/cb/results/raw/S4V6/C3/r804, w17-cov/cb/results/raw/S4V6/C3/r805, w17-cov/cb/results/raw/S4V6/C3/r806 | PARTIAL | S4 checks bulk progress during a lease. A household-wide allocation guarantee is unmeasured. |
| CS3-CH-03 | mandatory | p. 2 · The solution should be decomposed into independently testable modules. | — | `docs/ARCHITECTURE_V2.md`, `halo/`, `tests_halo`, `tests_halo/`, `tests_halo/test_w26_verification.py` | docs/ARCHITECTURE_V2.md, tests_halo, tests_halo/test_w26_verification.py, analysis/plans/documented_audit.json | PARTIAL | The PDF requires independently testable modules. Separate module suites exercise the controller, estimator, classifier, enforcement, API and watchdog with stubs. Isolated tests demonstrate module behavior within the stated fixtures, with broader coverage tracked by the module and guest evidence. |
| CS3-CH-04 | mandatory | p. 2 · Teams should define inputs, outputs, state transitions, failure handling and success conditions for each module. | — | `analysis/analyze.py`, `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the team to define the contracts of each module. The module contract table records them. |
| CS3-CH-04.1 | mandatory | p. 2 · Teams should define inputs, outputs, state transitions, failure handling and success conditions for each module. | inputs | `analysis/analyze.py`, `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the team to define module inputs. The module contract table records them. |
| CS3-CH-04.2 | mandatory | p. 2 · Teams should define inputs, outputs, state transitions, failure handling and success conditions for each module. | outputs | `analysis/analyze.py`, `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the team to define module outputs. The module contract table records them. |
| CS3-CH-04.3 | mandatory | p. 2 · Teams should define inputs, outputs, state transitions, failure handling and success conditions for each module. | state transitions | `analysis/analyze.py`, `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the team to define states and transitions. The module contract table records them. |
| CS3-CH-04.4 | mandatory | p. 2 · Teams should define inputs, outputs, state transitions, failure handling and success conditions for each module. | failure handling | `analysis/analyze.py`, `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the team to define failure handling. The module contract table records them. |
| CS3-CH-04.5 | mandatory | p. 2 · Teams should define inputs, outputs, state transitions, failure handling and success conditions for each module. | success conditions | `analysis/analyze.py`, `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the team to define success conditions and links to measured criteria. The module contract table records them. |
| CS3-CH-05 | mandatory | p. 2 · Where AI is used, the project should compare it with a deterministic baseline and show that the model improves a measurable outcome rather than merely adding a conversational interface. | — | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `analysis/train_classifier.py`, `halo/classifier.py`, `scenarios/cov_guest.jobs` | results/classifier/eval.json, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S1/C4/r801, w17-cov/cb/results/raw/S1/C4/r802, w17-cov/cb/results/raw/S1/C4/r803, w17-cov/cb/results/raw/S1/C4/r804, w17-cov/cb/results/raw/S1/C4/r805, w17-cov/cb/results/raw/S1/C4/r806, w17-cov/cb/results/raw/S3/C3/r801, w17-cov/cb/results/raw/S3/C3/r802, w17-cov/cb/results/raw/S3/C3/r803, w17-cov/cb/results/raw/S3/C3/r804, w17-cov/cb/results/raw/S3/C3/r805, w17-cov/cb/results/raw/S3/C3/r806, w17-cov/cb/results/raw/S3/C4/r801, w17-cov/cb/results/raw/S3/C4/r802, w17-cov/cb/results/raw/S3/C4/r803, w17-cov/cb/results/raw/S3/C4/r804, w17-cov/cb/results/raw/S3/C4/r805, w17-cov/cb/results/raw/S3/C4/r806, w17-cov/cb/results/raw/S5/C3/r801, w17-cov/cb/results/raw/S5/C3/r802, w17-cov/cb/results/raw/S5/C3/r803, w17-cov/cb/results/raw/S5/C3/r804, w17-cov/cb/results/raw/S5/C3/r805, w17-cov/cb/results/raw/S5/C3/r806, w17-cov/cb/results/raw/S5/C4/r801, w17-cov/cb/results/raw/S5/C4/r802, w17-cov/cb/results/raw/S5/C4/r803, w17-cov/cb/results/raw/S5/C4/r804, w17-cov/cb/results/raw/S5/C4/r805, w17-cov/cb/results/raw/S5/C4/r806 | PARTIAL | The complete C4 versus C3 live M9 gate selected: deterministic heuristic ships. |
| CS3-CH-05.1 | mandatory | p. 2 · Where AI is used, the project should compare it with a deterministic baseline and show that the model improves a measurable outcome rather than merely adding a conversational interface. | compare it with a deterministic baseline | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `analysis/train_classifier.py`, `halo/classifier.py`, `scenarios/cov_guest.jobs` | results/classifier/eval.json, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S1/C4/r801, w17-cov/cb/results/raw/S1/C4/r802, w17-cov/cb/results/raw/S1/C4/r803, w17-cov/cb/results/raw/S1/C4/r804, w17-cov/cb/results/raw/S1/C4/r805, w17-cov/cb/results/raw/S1/C4/r806, w17-cov/cb/results/raw/S3/C3/r801, w17-cov/cb/results/raw/S3/C3/r802, w17-cov/cb/results/raw/S3/C3/r803, w17-cov/cb/results/raw/S3/C3/r804, w17-cov/cb/results/raw/S3/C3/r805, w17-cov/cb/results/raw/S3/C3/r806, w17-cov/cb/results/raw/S3/C4/r801, w17-cov/cb/results/raw/S3/C4/r802, w17-cov/cb/results/raw/S3/C4/r803, w17-cov/cb/results/raw/S3/C4/r804, w17-cov/cb/results/raw/S3/C4/r805, w17-cov/cb/results/raw/S3/C4/r806, w17-cov/cb/results/raw/S5/C3/r801, w17-cov/cb/results/raw/S5/C3/r802, w17-cov/cb/results/raw/S5/C3/r803, w17-cov/cb/results/raw/S5/C3/r804, w17-cov/cb/results/raw/S5/C3/r805, w17-cov/cb/results/raw/S5/C3/r806, w17-cov/cb/results/raw/S5/C4/r801, w17-cov/cb/results/raw/S5/C4/r802, w17-cov/cb/results/raw/S5/C4/r803, w17-cov/cb/results/raw/S5/C4/r804, w17-cov/cb/results/raw/S5/C4/r805, w17-cov/cb/results/raw/S5/C4/r806 | VERIFIED (emulation) | The complete C4 versus C3 live M9 gate selected: deterministic heuristic ships. |
| CS3-CH-05.2 | mandatory | p. 2 · Where AI is used, the project should compare it with a deterministic baseline and show that the model improves a measurable outcome rather than merely adding a conversational interface. | show that the model improves a measurable outcome | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `analysis/train_classifier.py`, `halo/classifier.py`, `scenarios/cov_guest.jobs` | results/classifier/eval.json, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S1/C4/r801, w17-cov/cb/results/raw/S1/C4/r802, w17-cov/cb/results/raw/S1/C4/r803, w17-cov/cb/results/raw/S1/C4/r804, w17-cov/cb/results/raw/S1/C4/r805, w17-cov/cb/results/raw/S1/C4/r806, w17-cov/cb/results/raw/S3/C3/r801, w17-cov/cb/results/raw/S3/C3/r802, w17-cov/cb/results/raw/S3/C3/r803, w17-cov/cb/results/raw/S3/C3/r804, w17-cov/cb/results/raw/S3/C3/r805, w17-cov/cb/results/raw/S3/C3/r806, w17-cov/cb/results/raw/S3/C4/r801, w17-cov/cb/results/raw/S3/C4/r802, w17-cov/cb/results/raw/S3/C4/r803, w17-cov/cb/results/raw/S3/C4/r804, w17-cov/cb/results/raw/S3/C4/r805, w17-cov/cb/results/raw/S3/C4/r806, w17-cov/cb/results/raw/S5/C3/r801, w17-cov/cb/results/raw/S5/C3/r802, w17-cov/cb/results/raw/S5/C3/r803, w17-cov/cb/results/raw/S5/C3/r804, w17-cov/cb/results/raw/S5/C3/r805, w17-cov/cb/results/raw/S5/C3/r806, w17-cov/cb/results/raw/S5/C4/r801, w17-cov/cb/results/raw/S5/C4/r802, w17-cov/cb/results/raw/S5/C4/r803, w17-cov/cb/results/raw/S5/C4/r804, w17-cov/cb/results/raw/S5/C4/r805, w17-cov/cb/results/raw/S5/C4/r806 | PARTIAL | The complete C4 versus C3 live M9 gate selected: deterministic heuristic ships. |
| CS3-UC-01 | illustrative | p. 2 · A large ISO download starts during a video conference; the controller limits the bulk queue and protects call latency. | — | `analysis/score_packet.py`, `halo/enforcer.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412 | VERIFIED (emulation) | S1 exercises the ISO-like download during a synthetic call. The complete paired evidence governs the latency claim. |
| CS3-UC-01.1 | illustrative | p. 2 · A large ISO download starts during a video conference; the controller limits the bulk queue and protects call latency. | limits the bulk queue | `halo/enforcer.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412 | PARTIAL | S1 records download goodput. A time series isolating the bulk queue during the onset is unavailable. |
| CS3-UC-01.2 | illustrative | p. 2 · A large ISO download starts during a video conference; the controller limits the bulk queue and protects call latency. | protects call latency | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412 | VERIFIED (emulation) | Q1 measures added call p99 during bulk load against C0. |
| CS3-UC-02 | illustrative | p. 2 · WAN bandwidth drops from 100 Mbps to 20 Mbps; the controller recalculates shaping rather than continuing to build a large queue. | — | `halo/controller.py`, `halo/estimator.py`, `rig/rig_up.sh`, `rig/set_rate.sh`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412, m4diag1/cb/results/raw/S2X/C3/r511, m4diag1/cb/results/raw/S2X/C3/r512, m4diag1/cb/results/raw/S2X/C3/r513 | VERIFIED (emulation) | S2X tests 100→20 Mbit/s. The call and shaping metrics cover adaptation, while modem occupancy depends on diagnostic sampling. |
| CS3-UC-02.1 | illustrative | p. 2 · WAN bandwidth drops from 100 Mbps to 20 Mbps; the controller recalculates shaping rather than continuing to build a large queue. | recalculates shaping | `halo/controller.py`, `halo/estimator.py` | confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412 | VERIFIED (emulation) | S2X measures shaping adaptation after the 100→20 Mbit/s drop. |
| CS3-UC-02.2 | illustrative | p. 2 · WAN bandwidth drops from 100 Mbps to 20 Mbps; the controller recalculates shaping rather than continuing to build a large queue. | rather than continuing to build a large queue | `halo/controller.py`, `halo/estimator.py`, `rig/sample_modem.py` | m4diag1/cb/results/raw/S2X/C3/r511, m4diag1/cb/results/raw/S2X/C3/r512, m4diag1/cb/results/raw/S2X/C3/r513, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412 | VERIFIED (emulation) | Call delay is an end-to-end indicator. The diagnostic section reports measured modem recovery where available. |
| CS3-UC-03 | illustrative | p. 2 · Three televisions stream video while a gaming device requires low latency; the system balances service quality across the household. | — | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S3/C3/r401, confirm2-c1/cb/results/raw/S3/C3/r402, confirm2-c1/cb/results/raw/S3/C3/r403, confirm2-c2/cb/results/raw/S3/C3/r404, confirm2-c2/cb/results/raw/S3/C3/r405, confirm2-c2/cb/results/raw/S3/C3/r406, confirm2-c3/cb/results/raw/S3/C3/r407, confirm2-c3/cb/results/raw/S3/C3/r408, confirm2-c3/cb/results/raw/S3/C3/r409, confirm2-c4/cb/results/raw/S3/C3/r410, confirm2-c4/cb/results/raw/S3/C3/r411, confirm2-c4/cb/results/raw/S3/C3/r412 | VERIFIED (emulation) | S3 measures game delay and equal-demand TV throughput fairness in the same runs. |
| CS3-UC-03.1 | illustrative | p. 2 · Three televisions stream video while a gaming device requires low latency; the system balances service quality across the household. | gaming device requires low latency | `halo/gen.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S3/C3/r401, confirm2-c1/cb/results/raw/S3/C3/r402, confirm2-c1/cb/results/raw/S3/C3/r403, confirm2-c2/cb/results/raw/S3/C3/r404, confirm2-c2/cb/results/raw/S3/C3/r405, confirm2-c2/cb/results/raw/S3/C3/r406, confirm2-c3/cb/results/raw/S3/C3/r407, confirm2-c3/cb/results/raw/S3/C3/r408, confirm2-c3/cb/results/raw/S3/C3/r409, confirm2-c4/cb/results/raw/S3/C3/r410, confirm2-c4/cb/results/raw/S3/C3/r411, confirm2-c4/cb/results/raw/S3/C3/r412 | VERIFIED (emulation) | S3 measures added game p99 under three TV streams. |
| CS3-UC-03.2 | illustrative | p. 2 · Three televisions stream video while a gaming device requires low latency; the system balances service quality across the household. | balances service quality across the household | `analysis/packet_metrics.py`, `halo/gen.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S3/C3/r401, confirm2-c1/cb/results/raw/S3/C3/r402, confirm2-c1/cb/results/raw/S3/C3/r403, confirm2-c2/cb/results/raw/S3/C3/r404, confirm2-c2/cb/results/raw/S3/C3/r405, confirm2-c2/cb/results/raw/S3/C3/r406, confirm2-c3/cb/results/raw/S3/C3/r407, confirm2-c3/cb/results/raw/S3/C3/r408, confirm2-c3/cb/results/raw/S3/C3/r409, confirm2-c4/cb/results/raw/S3/C3/r410, confirm2-c4/cb/results/raw/S3/C3/r411, confirm2-c4/cb/results/raw/S3/C3/r412 | PARTIAL | S3 reports TV goodput balance. Player stalls and achieved quality are outside the registered criterion. |
| CS3-UC-04 | optional | p. 2 · Teams may add scenarios if they remain generic, ethically collected, openly reproducible and aligned with the central problem. | — | `analysis/score_packet.py`, `halo/gen.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412, confirm2-c1/cb/results/raw/S7/C3/r401, confirm2-c1/cb/results/raw/S7/C3/r402, confirm2-c1/cb/results/raw/S7/C3/r403, confirm2-c2/cb/results/raw/S7/C3/r404, confirm2-c2/cb/results/raw/S7/C3/r405, confirm2-c2/cb/results/raw/S7/C3/r406, confirm2-c3/cb/results/raw/S7/C3/r407, confirm2-c3/cb/results/raw/S7/C3/r408, confirm2-c3/cb/results/raw/S7/C3/r409, confirm2-c4/cb/results/raw/S7/C3/r410, confirm2-c4/cb/results/raw/S7/C3/r411, confirm2-c4/cb/results/raw/S7/C3/r412, confirm2-c1/cb/results/raw/CPU/C3/r401, confirm2-c1/cb/results/raw/CPU/C3/r402, confirm2-c1/cb/results/raw/CPU/C3/r403, confirm2-c2/cb/results/raw/CPU/C3/r404, confirm2-c2/cb/results/raw/CPU/C3/r405, confirm2-c2/cb/results/raw/CPU/C3/r406, confirm2-c3/cb/results/raw/CPU/C3/r407, confirm2-c3/cb/results/raw/CPU/C3/r408, confirm2-c3/cb/results/raw/CPU/C3/r409, confirm2-c4/cb/results/raw/CPU/C3/r410, confirm2-c4/cb/results/raw/CPU/C3/r411, confirm2-c4/cb/results/raw/CPU/C3/r412, confirm2-c1/cb/results/raw/CPU/C1/r401, confirm2-c1/cb/results/raw/CPU/C1/r402, confirm2-c1/cb/results/raw/CPU/C1/r403, confirm2-c2/cb/results/raw/CPU/C1/r404, confirm2-c2/cb/results/raw/CPU/C1/r405, confirm2-c2/cb/results/raw/CPU/C1/r406, confirm2-c3/cb/results/raw/CPU/C1/r407, confirm2-c3/cb/results/raw/CPU/C1/r408, confirm2-c3/cb/results/raw/CPU/C1/r409, confirm2-c4/cb/results/raw/CPU/C1/r410, confirm2-c4/cb/results/raw/CPU/C1/r411, confirm2-c4/cb/results/raw/CPU/C1/r412, confirm2-c1/cb/results/raw/EST20/C2/r401, confirm2-c1/cb/results/raw/EST20/C2/r402, confirm2-c1/cb/results/raw/EST20/C2/r403, confirm2-c2/cb/results/raw/EST20/C2/r404, confirm2-c2/cb/results/raw/EST20/C2/r405, confirm2-c2/cb/results/raw/EST20/C2/r406, confirm2-c1/cb/results/raw/EST100/C2/r401, confirm2-c1/cb/results/raw/EST100/C2/r402, confirm2-c1/cb/results/raw/EST100/C2/r403, confirm2-c2/cb/results/raw/EST100/C2/r404, confirm2-c2/cb/results/raw/EST100/C2/r405, confirm2-c2/cb/results/raw/EST100/C2/r406, w17-cov/cb/results/raw/EST10/C2/r801, w17-cov/cb/results/raw/EST10/C2/r802, w17-cov/cb/results/raw/EST10/C2/r803, w17-cov/cb/results/raw/EST10/C2/r804, w17-cov/cb/results/raw/EST10/C2/r805, w17-cov/cb/results/raw/EST10/C2/r806, w17-cov/cb/results/raw/EST100/C2/r801, w17-cov/cb/results/raw/EST100/C2/r802, w17-cov/cb/results/raw/EST100/C2/r803, w17-cov/cb/results/raw/EST100/C2/r804, w17-cov/cb/results/raw/EST100/C2/r805, w17-cov/cb/results/raw/EST100/C2/r806, w17-cov/cb/results/raw/EST20/C2/r801, w17-cov/cb/results/raw/EST20/C2/r802, w17-cov/cb/results/raw/EST20/C2/r803, w17-cov/cb/results/raw/EST20/C2/r804, w17-cov/cb/results/raw/EST20/C2/r805, w17-cov/cb/results/raw/EST20/C2/r806, w17-cov/cb/results/raw/EST50/C2/r801, w17-cov/cb/results/raw/EST50/C2/r802, w17-cov/cb/results/raw/EST50/C2/r803, w17-cov/cb/results/raw/EST50/C2/r804, w17-cov/cb/results/raw/EST50/C2/r805, w17-cov/cb/results/raw/EST50/C2/r806 | PARTIAL | The added guest scenarios use scripted synthetic traffic. Independent reproduction is pending. |
| CS3-CN-01 | mandatory | p. 3 · Do not decrypt application traffic. | — | `docs/ARCHITECTURE_V2.md`, `docs/CAPTURE_AUDIT.md`, `halo/classifier.py`, `halo/controller.py`, `halo/nflog.py`, `scripts/capture_audit.py` | docs/CAPTURE_AUDIT.md, scripts/capture_audit.py, analysis/plans/documented_audit.json | DOCUMENTED | The prohibition calls for implementation inspection. The active HALO observation path parses headers and metadata and contains no application decryption. CH-01.3 records the canary measurements of the kernel copy boundary. |
| CS3-CN-02 | mandatory | p. 3 · Use Linux traffic control or another open and inspectable enforcement mechanism. | — | `halo/enforcer.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S7/C3/r401, confirm2-c1/cb/results/raw/S7/C3/r402, confirm2-c1/cb/results/raw/S7/C3/r403, confirm2-c2/cb/results/raw/S7/C3/r404, confirm2-c2/cb/results/raw/S7/C3/r405, confirm2-c2/cb/results/raw/S7/C3/r406, confirm2-c3/cb/results/raw/S7/C3/r407, confirm2-c3/cb/results/raw/S7/C3/r408, confirm2-c3/cb/results/raw/S7/C3/r409, confirm2-c4/cb/results/raw/S7/C3/r410, confirm2-c4/cb/results/raw/S7/C3/r411, confirm2-c4/cb/results/raw/S7/C3/r412, docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt | VERIFIED (emulation) | The guest runs use Linux CAKE and nftables enforcement. physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether). 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. |
| CS3-CN-03 | mandatory | p. 3 · Support IPv4 and, where available, IPv6. | — | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/controller.py`, `halo/enforcer.py`, `rig/rig_up.sh`, `rig/set_rate.sh`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S7/C3/r401, confirm2-c1/cb/results/raw/S7/C3/r402, confirm2-c1/cb/results/raw/S7/C3/r403, confirm2-c2/cb/results/raw/S7/C3/r404, confirm2-c2/cb/results/raw/S7/C3/r405, confirm2-c2/cb/results/raw/S7/C3/r406, confirm2-c3/cb/results/raw/S7/C3/r407, confirm2-c3/cb/results/raw/S7/C3/r408, confirm2-c3/cb/results/raw/S7/C3/r409, confirm2-c4/cb/results/raw/S7/C3/r410, confirm2-c4/cb/results/raw/S7/C3/r411, confirm2-c4/cb/results/raw/S7/C3/r412, w17-cov/cb/results/raw/S4V6/C3/r801, w17-cov/cb/results/raw/S4V6/C3/r802, w17-cov/cb/results/raw/S4V6/C3/r803, w17-cov/cb/results/raw/S4V6/C3/r804, w17-cov/cb/results/raw/S4V6/C3/r805, w17-cov/cb/results/raw/S4V6/C3/r806, w17-cov/cb/results/raw/S5V6/C3/r801, w17-cov/cb/results/raw/S5V6/C3/r802, w17-cov/cb/results/raw/S5V6/C3/r803, w17-cov/cb/results/raw/S5V6/C3/r804, w17-cov/cb/results/raw/S5V6/C3/r805, w17-cov/cb/results/raw/S5V6/C3/r806 | PARTIAL | IPv4 and routed IPv6 carry call and download traffic. Routed IPv6 guest runs observed the timed lease and the applied override in the kernel. |
| CS3-CN-03.1 | mandatory | p. 3 · Support IPv4 and, where available, IPv6. | Support IPv4 | `halo/enforcer.py`, `rig/rig_up.sh`, `rig/set_rate.sh` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412 | VERIFIED (emulation) | The default S1 rig exercises IPv4. |
| CS3-CN-03.2 | mandatory | p. 3 · Support IPv4 and, where available, IPv6. | where available, IPv6 | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/enforcer.py`, `rig/rig_up.sh`, `rig/set_rate.sh`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S7/C3/r401, confirm2-c1/cb/results/raw/S7/C3/r402, confirm2-c1/cb/results/raw/S7/C3/r403, confirm2-c2/cb/results/raw/S7/C3/r404, confirm2-c2/cb/results/raw/S7/C3/r405, confirm2-c2/cb/results/raw/S7/C3/r406, confirm2-c3/cb/results/raw/S7/C3/r407, confirm2-c3/cb/results/raw/S7/C3/r408, confirm2-c3/cb/results/raw/S7/C3/r409, confirm2-c4/cb/results/raw/S7/C3/r410, confirm2-c4/cb/results/raw/S7/C3/r411, confirm2-c4/cb/results/raw/S7/C3/r412, w17-cov/cb/results/raw/S4V6/C3/r801, w17-cov/cb/results/raw/S4V6/C3/r802, w17-cov/cb/results/raw/S4V6/C3/r803, w17-cov/cb/results/raw/S4V6/C3/r804, w17-cov/cb/results/raw/S4V6/C3/r805, w17-cov/cb/results/raw/S4V6/C3/r806, w17-cov/cb/results/raw/S5V6/C3/r801, w17-cov/cb/results/raw/S5V6/C3/r802, w17-cov/cb/results/raw/S5V6/C3/r803, w17-cov/cb/results/raw/S5V6/C3/r804, w17-cov/cb/results/raw/S5V6/C3/r805, w17-cov/cb/results/raw/S5V6/C3/r806 | VERIFIED (emulation) | S7 exercises routed IPv6 call and download. Routed IPv6 guest runs observed the timed lease and the applied override in the kernel. |
| CS3-CN-04 | mandatory | p. 3 · Provide policy rollback and prevent starvation of low-priority traffic. | — | `halo/api.py`, `halo/controller.py`, `halo/enforcer.py`, `halo/policy.py`, `halo/verifier.py`, `halo/watchdog.py` | confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412, final-w26/cb/results/raw/S6/C3/r961, final-w26/cb/results/raw/S6/C3/r962, final-w26/cb/results/raw/S6/C3/r963, confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, tests_halo/test_m6_enforcer.py, tests_halo/test_safe_state.py | PARTIAL | S6 exercises fault recovery. CAKE host isolation and metered UDP leases support the measured S4 bulk floor for admitted leases. Authenticated device overrides have no application-level TTL ceiling or lease quota. Broader starvation prevention remains open. |
| CS3-CN-04.1 | mandatory | p. 3 · Provide policy rollback and prevent starvation of low-priority traffic. | policy rollback | `halo/controller.py`, `halo/enforcer.py`, `halo/verifier.py`, `halo/watchdog.py` | confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412, final-w26/cb/results/raw/S6/C3/r961, final-w26/cb/results/raw/S6/C3/r962, final-w26/cb/results/raw/S6/C3/r963 | VERIFIED (emulation) | S6 measures last-known-good restoration after a policy fault, including the W26 guest follow-up. |
| CS3-CN-04.2 | mandatory | p. 3 · Provide policy rollback and prevent starvation of low-priority traffic. | prevent starvation of low-priority traffic | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/enforcer.py`, `halo/policy.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, w17-cov/cb/results/raw/S4/C3/r801, w17-cov/cb/results/raw/S4/C3/r802, w17-cov/cb/results/raw/S4/C3/r803, w17-cov/cb/results/raw/S4/C3/r804, w17-cov/cb/results/raw/S4/C3/r805, w17-cov/cb/results/raw/S4/C3/r806, w17-cov/cb/results/raw/S4V6/C3/r801, w17-cov/cb/results/raw/S4V6/C3/r802, w17-cov/cb/results/raw/S4V6/C3/r803, w17-cov/cb/results/raw/S4V6/C3/r804, w17-cov/cb/results/raw/S4V6/C3/r805, w17-cov/cb/results/raw/S4V6/C3/r806, w17-cov/cb/results/raw/S9/C3/r801, w17-cov/cb/results/raw/S9/C3/r802, w17-cov/cb/results/raw/S9/C3/r803, w17-cov/cb/results/raw/S9/C3/r804, w17-cov/cb/results/raw/S9/C3/r805, w17-cov/cb/results/raw/S9/C3/r806 | PARTIAL | CAKE host isolation and metered UDP leases support the measured S4 bulk floor for admitted leases. Authenticated device overrides have no application-level TTL ceiling or lease quota. Broader starvation prevention remains open. S4V6 also checks the lease floor, and S9 applies absolute download and backup guards. |
| CS3-CN-05 | mandatory | p. 3 · Classifiers must expose confidence and allow correction of misclassification. | — | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/classifier.py`, `halo/controller.py`, `scenarios/cov_guest.jobs` | integ4-v1/out/dashboard/flows2.json, integ4-v1/out/dashboard/flows3.json, integ4-v1/out/dashboard/flows4.json, integ4-v1/out/dashboard/flows5.json, results/raw/S5/C3/r01, results/raw/S5/C3/r02, results/raw/S5/C3/r03, results/raw/S5/C4/r01, results/raw/S5/C4/r02, results/raw/S5/C4/r03, w17-cov/cb/results/raw/S5/C3/r801, w17-cov/cb/results/raw/S5/C3/r802, w17-cov/cb/results/raw/S5/C3/r803, w17-cov/cb/results/raw/S5/C3/r804, w17-cov/cb/results/raw/S5/C3/r805, w17-cov/cb/results/raw/S5/C3/r806 | PARTIAL | Guest snapshots expose confidence. Current S5 C3 M10 timing is pass, with 0 observed prior misclassifications. |
| CS3-CN-05.1 | mandatory | p. 3 · Classifiers must expose confidence and allow correction of misclassification. | expose confidence | `halo/api.py`, `halo/classifier.py`, `halo/controller.py` | integ4-v1/out/dashboard/flows2.json, integ4-v1/out/dashboard/flows3.json, integ4-v1/out/dashboard/flows4.json, integ4-v1/out/dashboard/flows5.json | VERIFIED (emulation) | Guest flow snapshots expose classification confidence. |
| CS3-CN-05.2 | mandatory | p. 3 · Classifiers must expose confidence and allow correction of misclassification. | allow correction of misclassification | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/controller.py`, `scenarios/cov_guest.jobs` | results/raw/S5/C3/r01, results/raw/S5/C3/r02, results/raw/S5/C3/r03, results/raw/S5/C4/r01, results/raw/S5/C4/r02, results/raw/S5/C4/r03, w17-cov/cb/results/raw/S5/C3/r801, w17-cov/cb/results/raw/S5/C3/r802, w17-cov/cb/results/raw/S5/C3/r803, w17-cov/cb/results/raw/S5/C3/r804, w17-cov/cb/results/raw/S5/C3/r805, w17-cov/cb/results/raw/S5/C3/r806 | PARTIAL | Current S5 C3 M10 timing is pass, with 0 observed prior misclassifications. |
| CS3-CN-06 | mandatory | p. 3 · The project must document third-party licenses and must not redistribute code, data or media contrary to its license. | — | `THIRD_PARTY_LICENSES.md`, `docs/LICENSE_AUDIT.md`, `scripts/license_audit.py` | THIRD_PARTY_LICENSES.md, docs/LICENSE_AUDIT.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF requires notices and redistribution compliance. The redistribution inventory records licenses and provenance for the checked artifacts. The legacy training CSV lacks a per-capture provenance manifest. |
| CS3-CN-06.1 | mandatory | p. 3 · The project must document third-party licenses and must not redistribute code, data or media contrary to its license. | document third-party licenses | `THIRD_PARTY_LICENSES.md` | THIRD_PARTY_LICENSES.md, analysis/plans/documented_audit.json | DOCUMENTED | The subclause explicitly asks for published third-party license notices. |
| CS3-CN-06.2 | mandatory | p. 3 · The project must document third-party licenses and must not redistribute code, data or media contrary to its license. | must not redistribute code, data or media contrary to its license | `THIRD_PARTY_LICENSES.md`, `docs/LICENSE_AUDIT.md`, `scripts/license_audit.py` | docs/LICENSE_AUDIT.md, scripts/license_audit.py, analysis/plans/documented_audit.json | DOCUMENTED | The license and provenance audit is the evidence for the redistribution constraint. It records the missing per-capture provenance for the legacy training CSV. |
| CS3-CN-07 | mandatory | p. 3 · Generated data and network impairment settings must be included so that evaluators can reproduce important results. | — | `analysis/analyze.py`, `analysis/reproduce_evidence.py`, `analysis/score_packet.py`, `docs/SETUP.md`, `halo/gen.py`, `results/raw/`, `rig/rig_up.sh`, `rig/set_rate.sh`, `scenarios/matrix.py`, `scenarios/run.py`, `scripts/make_evidence_archive.sh` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412, integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md, docs/REPLAY.md, docs/evidence/DIGESTS.sha256 | PARTIAL | The replay guide rebuilds and compares digests from archived inputs. Independent live reproduction of the guest measurements remains open. |
| CS3-CN-08 | mandatory | p. 3 · If a hardware capability is emulated, the report must label it as emulation and explain the model and its limitations. | — | `analysis/build_evidence.py`, `docs/ARCHITECTURE_V2.md`, `docs/LIMITATIONS.md` | docs/LIMITATIONS.md, docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json, docs/evidence/hardware/final_w22_scores.txt, docs/evidence/hardware/README.md, docs/evidence/hardware/native-4217aa9-frozen-s2.txt, docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md, docs/evidence/hardware/w23_hybrid_summary.txt, docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt | DOCUMENTED | The PDF asks the report to label and explain the emulation and describe the hardware boundary. emulation (disposable KVM guest). Scenario follow-up on c661358. S2 at 50→10 Mbit/s met M4 in 3/3 repetitions with T_adapt 1.7–1.8 s. Controller CPU was 0.35–0.40% of one core. native (host kernel netns). Earlier native campaign verified 30/30 trials. In the separate frozen S2 check on 4217aa9, the 50→10 Mbit/s profile met M4 in 3/3 repetitions with median T_adapt 1.80 s and maximum 1.90 s. hybrid (physical phone over venue Wi-Fi, emulated WAN). 9/9 trials verified, stage INCOMPLETE. The inner checkpoint tried to unload nft_nat and nft_ct while the outer guard still used them. Host restoration was verified against the outer snapshot. physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether). 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. |
| CS3-CN-09 | mandatory | p. 3 · Credentials, private keys and tokens must not be committed to source control. Example secrets must be clearly fictitious. | — | `.env.example`, `.gitignore`, `scripts/credential_audit.py` | docs/CREDENTIAL_AUDIT.md, .env.example | PARTIAL | The regex audit covers the worktree, index and local Git history. See the audit for findings and its detection limits. |
| CS3-CN-09.1 | mandatory | p. 3 · Credentials, private keys and tokens must not be committed to source control. Example secrets must be clearly fictitious. | must not be committed to source control | `.env.example`, `.gitignore`, `scripts/credential_audit.py` | docs/CREDENTIAL_AUDIT.md, .env.example | PARTIAL | The regex audit covers the worktree, index and local Git history. See the audit for findings and its detection limits. |
| CS3-CN-09.2 | mandatory | p. 3 · Credentials, private keys and tokens must not be committed to source control. Example secrets must be clearly fictitious. | Example secrets must be clearly fictitious | `.env.example` | .env.example, analysis/plans/documented_audit.json | DOCUMENTED | This requires inspecting the distributed example. The token values are explicitly marked as fictitious in the file. |
| CS3-CN-10 | mandatory | p. 3 · Automated remediation must be bounded, observable and reversible; failure must return the system to a known safe state. | — | `halo/controller.py`, `halo/enforcer.py`, `halo/policy.py`, `halo/verifier.py`, `halo/watchdog.py` | confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412, confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, w17-cov/cb/results/raw/S6/C3/r801, w17-cov/cb/results/raw/S6/C3/r802, w17-cov/cb/results/raw/S6/C3/r803, w17-cov/cb/results/raw/S6/C3/r804, w17-cov/cb/results/raw/S6/C3/r805, w17-cov/cb/results/raw/S6/C3/r806, tests_halo/test_m6_enforcer.py, tests_halo/test_safe_state.py | PARTIAL | S4 and S6 exercise bounded leases and recovery. Unit fixtures cover additional enforcement failures. |
| CS3-CN-10.1 | mandatory | p. 3 · Automated remediation must be bounded, observable and reversible; failure must return the system to a known safe state. | bounded | `halo/api.py`, `halo/controller.py`, `halo/enforcer.py`, `halo/policy.py`, `halo/verifier.py`, `halo/watchdog.py` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, w17-cov/cb/results/raw/S6/C3/r801, w17-cov/cb/results/raw/S6/C3/r802, w17-cov/cb/results/raw/S6/C3/r803, w17-cov/cb/results/raw/S6/C3/r804, w17-cov/cb/results/raw/S6/C3/r805, w17-cov/cb/results/raw/S6/C3/r806, tests_halo/test_m6_enforcer.py, tests_halo/test_safe_state.py | PARTIAL | S4 tests timed leases. S6 checks recovery bounds and unit fixtures check SAFE command and attempt deadlines. |
| CS3-CN-10.2 | mandatory | p. 3 · Automated remediation must be bounded, observable and reversible; failure must return the system to a known safe state. | observable | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/api.py`, `halo/controller.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py`, `halo/enforcer.py`, `halo/verifier.py`, `halo/watchdog.py`, `scenarios/cov_guest.jobs` | w17-cov/cb/results/raw/S6/C3/r801, w17-cov/cb/results/raw/S6/C3/r802, w17-cov/cb/results/raw/S6/C3/r803, w17-cov/cb/results/raw/S6/C3/r804, w17-cov/cb/results/raw/S6/C3/r805, w17-cov/cb/results/raw/S6/C3/r806 | VERIFIED (emulation) | S6 records rollback within its time budget, the same rollback through the dashboard API, and verified SAFE after controller kill. |
| CS3-CN-10.3 | mandatory | p. 3 · Automated remediation must be bounded, observable and reversible; failure must return the system to a known safe state. | reversible | `halo/controller.py`, `halo/enforcer.py`, `halo/verifier.py`, `halo/watchdog.py` | confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412 | VERIFIED (emulation) | S6 measures reversibility by verified rollback. |
| CS3-CN-10.4 | mandatory | p. 3 · Automated remediation must be bounded, observable and reversible; failure must return the system to a known safe state. | failure must return the system to a known safe state | `halo/controller.py`, `halo/enforcer.py`, `halo/verifier.py`, `halo/watchdog.py` | confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412 | VERIFIED (emulation) | S6 measures verified watchdog SAFE entry after process kill. |
| CS3-DL-01 | mandatory | p. 3 · Traffic-class and link-capacity estimator. | — | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/classifier.py`, `halo/controller.py`, `halo/estimator.py`, `scenarios/cov_guest.jobs` | results/classifier/eval.json, confirm2-c1/cb/results/raw/EST20/C2/r401, confirm2-c1/cb/results/raw/EST20/C2/r402, confirm2-c1/cb/results/raw/EST20/C2/r403, confirm2-c2/cb/results/raw/EST20/C2/r404, confirm2-c2/cb/results/raw/EST20/C2/r405, confirm2-c2/cb/results/raw/EST20/C2/r406, confirm2-c1/cb/results/raw/EST100/C2/r401, confirm2-c1/cb/results/raw/EST100/C2/r402, confirm2-c1/cb/results/raw/EST100/C2/r403, confirm2-c2/cb/results/raw/EST100/C2/r404, confirm2-c2/cb/results/raw/EST100/C2/r405, confirm2-c2/cb/results/raw/EST100/C2/r406, w17-cov/cb/results/raw/EST10/C2/r801, w17-cov/cb/results/raw/EST10/C2/r802, w17-cov/cb/results/raw/EST10/C2/r803, w17-cov/cb/results/raw/EST10/C2/r804, w17-cov/cb/results/raw/EST10/C2/r805, w17-cov/cb/results/raw/EST10/C2/r806, w17-cov/cb/results/raw/EST100/C2/r801, w17-cov/cb/results/raw/EST100/C2/r802, w17-cov/cb/results/raw/EST100/C2/r803, w17-cov/cb/results/raw/EST100/C2/r804, w17-cov/cb/results/raw/EST100/C2/r805, w17-cov/cb/results/raw/EST100/C2/r806, w17-cov/cb/results/raw/EST20/C2/r801, w17-cov/cb/results/raw/EST20/C2/r802, w17-cov/cb/results/raw/EST20/C2/r803, w17-cov/cb/results/raw/EST20/C2/r804, w17-cov/cb/results/raw/EST20/C2/r805, w17-cov/cb/results/raw/EST20/C2/r806, w17-cov/cb/results/raw/EST50/C2/r801, w17-cov/cb/results/raw/EST50/C2/r802, w17-cov/cb/results/raw/EST50/C2/r803, w17-cov/cb/results/raw/EST50/C2/r804, w17-cov/cb/results/raw/EST50/C2/r805, w17-cov/cb/results/raw/EST50/C2/r806, w17-cov/cb/results/raw/S1/C3/r801, w17-cov/cb/results/raw/S1/C3/r802, w17-cov/cb/results/raw/S1/C3/r803, w17-cov/cb/results/raw/S1/C3/r804, w17-cov/cb/results/raw/S1/C3/r805, w17-cov/cb/results/raw/S1/C3/r806, w17-cov/cb/results/raw/S1/C4/r801, w17-cov/cb/results/raw/S1/C4/r802, w17-cov/cb/results/raw/S1/C4/r803, w17-cov/cb/results/raw/S1/C4/r804, w17-cov/cb/results/raw/S1/C4/r805, w17-cov/cb/results/raw/S1/C4/r806, w17-cov/cb/results/raw/S3/C3/r801, w17-cov/cb/results/raw/S3/C3/r802, w17-cov/cb/results/raw/S3/C3/r803, w17-cov/cb/results/raw/S3/C3/r804, w17-cov/cb/results/raw/S3/C3/r805, w17-cov/cb/results/raw/S3/C3/r806, w17-cov/cb/results/raw/S3/C4/r801, w17-cov/cb/results/raw/S3/C4/r802, w17-cov/cb/results/raw/S3/C4/r803, w17-cov/cb/results/raw/S3/C4/r804, w17-cov/cb/results/raw/S3/C4/r805, w17-cov/cb/results/raw/S3/C4/r806, w17-cov/cb/results/raw/S5/C3/r801, w17-cov/cb/results/raw/S5/C3/r802, w17-cov/cb/results/raw/S5/C3/r803, w17-cov/cb/results/raw/S5/C3/r804, w17-cov/cb/results/raw/S5/C3/r805, w17-cov/cb/results/raw/S5/C3/r806, w17-cov/cb/results/raw/S5/C4/r801, w17-cov/cb/results/raw/S5/C4/r802, w17-cov/cb/results/raw/S5/C4/r803, w17-cov/cb/results/raw/S5/C4/r804, w17-cov/cb/results/raw/S5/C4/r805, w17-cov/cb/results/raw/S5/C4/r806 | PARTIAL | The classifier has offline evidence. Registered M5 C2 rate cells report EST10 pass, EST20 pass, EST50 pass, EST100 pass. |
| CS3-DL-02 | mandatory | p. 3 · Dynamic QoS policy engine and enforcement module. | — | `halo/controller.py`, `halo/enforcer.py`, `halo/policy.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412, confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412, confirm2-c1/cb/results/raw/S6/C3/r401, confirm2-c1/cb/results/raw/S6/C3/r402, confirm2-c1/cb/results/raw/S6/C3/r403, confirm2-c2/cb/results/raw/S6/C3/r404, confirm2-c2/cb/results/raw/S6/C3/r405, confirm2-c2/cb/results/raw/S6/C3/r406, confirm2-c3/cb/results/raw/S6/C3/r407, confirm2-c3/cb/results/raw/S6/C3/r408, confirm2-c3/cb/results/raw/S6/C3/r409, confirm2-c4/cb/results/raw/S6/C3/r410, confirm2-c4/cb/results/raw/S6/C3/r411, confirm2-c4/cb/results/raw/S6/C3/r412 | VERIFIED (emulation) | The gateway exercises dynamic policy and Linux enforcement under guest workloads. |
| CS3-DL-03 | mandatory | p. 3 · Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | — | `analysis/analyze.py`, `halo/api.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py` | integ4-v1/out/dashboard_check.txt, integ4-v1/out/dashboard/metrics1.json, integ4-v1/out/dashboard/metrics2.json, integ4-v1/out/dashboard/metrics3.json, integ4-v1/out/dashboard/metrics4.json, integ4-v1/out/dashboard/metrics5.json | VERIFIED (emulation) | The guest served the dashboard and exported the live metric families. |
| CS3-DL-03.1 | mandatory | p. 3 · Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | latency | `halo/api.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py` | integ4-v1/out/dashboard/metrics1.json, integ4-v1/out/dashboard/metrics2.json, integ4-v1/out/dashboard/metrics3.json, integ4-v1/out/dashboard/metrics4.json, integ4-v1/out/dashboard/metrics5.json, integ4-v1/out/dashboard_check.txt | VERIFIED (emulation) | The guest served the dashboard and exported probe RTT percentiles. |
| CS3-DL-03.2 | mandatory | p. 3 · Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | jitter | `halo/api.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py` | integ4-v1/out/dashboard/metrics1.json, integ4-v1/out/dashboard/metrics2.json, integ4-v1/out/dashboard/metrics3.json, integ4-v1/out/dashboard/metrics4.json, integ4-v1/out/dashboard/metrics5.json, integ4-v1/out/dashboard_check.txt | VERIFIED (emulation) | The guest served the dashboard and exported probe jitter. |
| CS3-DL-03.3 | mandatory | p. 3 · Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | loss | `halo/api.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py` | integ4-v1/out/dashboard/metrics1.json, integ4-v1/out/dashboard/metrics2.json, integ4-v1/out/dashboard/metrics3.json, integ4-v1/out/dashboard/metrics4.json, integ4-v1/out/dashboard/metrics5.json, integ4-v1/out/dashboard_check.txt | VERIFIED (emulation) | The guest served the dashboard and exported probe loss. |
| CS3-DL-03.4 | mandatory | p. 3 · Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | throughput | `halo/api.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py` | integ4-v1/out/dashboard/metrics2.json, integ4-v1/out/dashboard/metrics3.json, integ4-v1/out/dashboard/metrics4.json, integ4-v1/out/dashboard/metrics5.json, integ4-v1/out/dashboard_check.txt | VERIFIED (emulation) | The guest served the dashboard and exported per-tin download throughput. |
| CS3-DL-03.5 | mandatory | p. 3 · Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | queue depth | `halo/api.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py` | integ4-v1/out/dashboard/metrics1.json, integ4-v1/out/dashboard/metrics2.json, integ4-v1/out/dashboard/metrics3.json, integ4-v1/out/dashboard/metrics4.json, integ4-v1/out/dashboard/metrics5.json, integ4-v1/out/dashboard_check.txt | VERIFIED (emulation) | The guest served the dashboard and exported CAKE queue backlog. |
| CS3-DL-03.6 | mandatory | p. 3 · Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | fairness | `halo/api.py`, `halo/dashboard.html`, `halo/dashboard_metrics.py` | integ4-v1/out/dashboard/metrics3.json, integ4-v1/out/dashboard/metrics4.json, integ4-v1/out/dashboard/metrics5.json, integ4-v1/out/dashboard_check.txt | VERIFIED (emulation) | The guest served the dashboard and exported Jain index of raw device rates. |
| CS3-DL-04 | mandatory | p. 3 · Automated baseline-versus-optimized experiments. | — | `analysis/analyze.py`, `analysis/score_packet.py`, `scenarios/batch.sh`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | VERIFIED (emulation) | The scripts automate baseline and optimized arms and collect raw endpoints. |
| CS3-DL-05 | mandatory | p. 3 · API or user interface for temporary service intent. | — | `halo/api.py`, `halo/dashboard.html`, `halo/enforcer.py`, `halo/policy.py` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412 | VERIFIED (emulation) | The temporary intent API is exercised by S4. |
| CS3-DL-06 | mandatory | p. 3 · Architecture diagram showing device, edge, network, data, analytics and user-interface components. | — | `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The requested diagram shows devices, edge, network, data, analytics and the browser UI. |
| CS3-DL-06.1 | mandatory | p. 3 · Architecture diagram showing device, edge, network, data, analytics and user-interface components. | device | `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The requested diagram shows household clients and the LAN switch. |
| CS3-DL-06.2 | mandatory | p. 3 · Architecture diagram showing device, edge, network, data, analytics and user-interface components. | edge | `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The requested diagram shows the gateway controller and shapers. |
| CS3-DL-06.3 | mandatory | p. 3 · Architecture diagram showing device, edge, network, data, analytics and user-interface components. | network | `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The requested diagram shows the modem, ISP and WAN endpoints. |
| CS3-DL-06.4 | mandatory | p. 3 · Architecture diagram showing device, edge, network, data, analytics and user-interface components. | data | `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The requested diagram shows raw exports and live metric snapshots. |
| CS3-DL-06.5 | mandatory | p. 3 · Architecture diagram showing device, edge, network, data, analytics and user-interface components. | analytics | `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The requested diagram shows the offline analysis pipeline. |
| CS3-DL-06.6 | mandatory | p. 3 · Architecture diagram showing device, edge, network, data, analytics and user-interface components. | user-interface | `docs/ARCHITECTURE_V2.md` | docs/ARCHITECTURE_V2.md, analysis/plans/documented_audit.json | DOCUMENTED | The requested diagram shows the browser dashboard and its API. |
| CS3-DL-07 | mandatory | p. 3 · Setup guide containing prerequisites, exact versions, commands, configuration and verification steps. | — | `VERSIONS.lock`, `docs/SETUP.md`, `docs/SETUP_HALO.md`, `requirements-halo.txt` | docs/SETUP.md, VERSIONS.lock, requirements-halo.txt, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the setup guide to cover prerequisites, versions, commands, configuration and verification. |
| CS3-DL-07.1 | mandatory | p. 3 · Setup guide containing prerequisites, exact versions, commands, configuration and verification steps. | prerequisites | `docs/SETUP.md` | docs/SETUP.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the setup guide to cover Linux, kernel modules and Python prerequisites. |
| CS3-DL-07.2 | mandatory | p. 3 · Setup guide containing prerequisites, exact versions, commands, configuration and verification steps. | exact versions | `VERSIONS.lock`, `docs/SETUP.md`, `requirements-halo.txt` | docs/SETUP.md, VERSIONS.lock, requirements-halo.txt, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the setup guide to cover exact versions of the recorded guest tooling and Python dependencies. |
| CS3-DL-07.3 | mandatory | p. 3 · Setup guide containing prerequisites, exact versions, commands, configuration and verification steps. | commands | `docs/SETUP.md` | docs/SETUP.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the setup guide to cover setup, build, run and demonstration commands. |
| CS3-DL-07.4 | mandatory | p. 3 · Setup guide containing prerequisites, exact versions, commands, configuration and verification steps. | configuration | `docs/SETUP.md` | docs/SETUP.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the setup guide to cover link, API and controller configuration. |
| CS3-DL-07.5 | mandatory | p. 3 · Setup guide containing prerequisites, exact versions, commands, configuration and verification steps. | verification steps | `docs/SETUP.md` | docs/SETUP.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the setup guide to cover tests and expected verification results. |
| CS3-DL-08 | mandatory | p. 3 · Automated or scripted demonstration that can reset the environment, introduce the selected condition, collect evidence and generate a result report. | — | `analysis/analyze.py`, `scenarios/run.py`, `scripts/demo.sh`, `scripts/demo_report.py` | integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | VERIFIED (emulation) | Guest demo reports cover reset, scenario runs, collection and reporting. |
| CS3-DL-08.1 | mandatory | p. 3 · Automated or scripted demonstration that can reset the environment, introduce the selected condition, collect evidence and generate a result report. | reset the environment | `scripts/demo.sh`, `scripts/demo_report.py` | integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | VERIFIED (emulation) | Guest demo reports cover the scoped reset step. |
| CS3-DL-08.2 | mandatory | p. 3 · Automated or scripted demonstration that can reset the environment, introduce the selected condition, collect evidence and generate a result report. | introduce the selected condition | `scripts/demo.sh`, `scripts/demo_report.py` | integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | VERIFIED (emulation) | Guest demo reports cover the scripted traffic conditions. |
| CS3-DL-08.3 | mandatory | p. 3 · Automated or scripted demonstration that can reset the environment, introduce the selected condition, collect evidence and generate a result report. | collect evidence | `scripts/demo.sh`, `scripts/demo_report.py` | integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | VERIFIED (emulation) | Guest demo reports cover the raw run collection. |
| CS3-DL-08.4 | mandatory | p. 3 · Automated or scripted demonstration that can reset the environment, introduce the selected condition, collect evidence and generate a result report. | generate a result report | `scripts/demo.sh`, `scripts/demo_report.py` | integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | VERIFIED (emulation) | Guest demo reports cover the generated summary and result tables. |
| CS3-DL-09 | mandatory | p. 3 · Known-limitations section explaining where real product hardware, certification, scale testing or proprietary integration would be required. | — | `docs/LIMITATIONS.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json, docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt | DOCUMENTED | The PDF asks the limitations section to explain hardware, certification, deployment scale and proprietary integration. physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether). 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. |
| CS3-DL-09.1 | mandatory | p. 3 · Known-limitations section explaining where real product hardware, certification, scale testing or proprietary integration would be required. | real product hardware | `docs/LIMITATIONS.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json, docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt | DOCUMENTED | The PDF asks the limitations section to explain OpenWrt targets, physical access links and Wi-Fi hardware. physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether). 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only. |
| CS3-DL-09.2 | mandatory | p. 3 · Known-limitations section explaining where real product hardware, certification, scale testing or proprietary integration would be required. | certification | `docs/LIMITATIONS.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the limitations section to explain device certification and product qualification. |
| CS3-DL-09.3 | mandatory | p. 3 · Known-limitations section explaining where real product hardware, certification, scale testing or proprietary integration would be required. | scale testing | `docs/LIMITATIONS.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the limitations section to explain flow-churn, saturation and household scale testing. |
| CS3-DL-09.4 | mandatory | p. 3 · Known-limitations section explaining where real product hardware, certification, scale testing or proprietary integration would be required. | proprietary integration | `docs/LIMITATIONS.md` | docs/LIMITATIONS.md, analysis/plans/documented_audit.json | DOCUMENTED | The PDF asks the limitations section to explain ISP provisioning and operational integration. |
| CS3-EV-01 | evaluation | p. 3 · Accuracy of classification and link estimation. | — | `analysis/train_classifier.py`, `halo/classifier.py`, `halo/controller.py`, `halo/estimator.py` | results/classifier/eval.json, confirm2-c1/cb/results/raw/EST20/C2/r401, confirm2-c1/cb/results/raw/EST20/C2/r402, confirm2-c1/cb/results/raw/EST20/C2/r403, confirm2-c2/cb/results/raw/EST20/C2/r404, confirm2-c2/cb/results/raw/EST20/C2/r405, confirm2-c2/cb/results/raw/EST20/C2/r406, confirm2-c1/cb/results/raw/EST100/C2/r401, confirm2-c1/cb/results/raw/EST100/C2/r402, confirm2-c1/cb/results/raw/EST100/C2/r403, confirm2-c2/cb/results/raw/EST100/C2/r404, confirm2-c2/cb/results/raw/EST100/C2/r405, confirm2-c2/cb/results/raw/EST100/C2/r406, w17-cov/cb/results/raw/EST10/C2/r801, w17-cov/cb/results/raw/EST10/C2/r802, w17-cov/cb/results/raw/EST10/C2/r803, w17-cov/cb/results/raw/EST10/C2/r804, w17-cov/cb/results/raw/EST10/C2/r805, w17-cov/cb/results/raw/EST10/C2/r806, w17-cov/cb/results/raw/EST100/C2/r801, w17-cov/cb/results/raw/EST100/C2/r802, w17-cov/cb/results/raw/EST100/C2/r803, w17-cov/cb/results/raw/EST100/C2/r804, w17-cov/cb/results/raw/EST100/C2/r805, w17-cov/cb/results/raw/EST100/C2/r806, w17-cov/cb/results/raw/EST20/C2/r801, w17-cov/cb/results/raw/EST20/C2/r802, w17-cov/cb/results/raw/EST20/C2/r803, w17-cov/cb/results/raw/EST20/C2/r804, w17-cov/cb/results/raw/EST20/C2/r805, w17-cov/cb/results/raw/EST20/C2/r806, w17-cov/cb/results/raw/EST50/C2/r801, w17-cov/cb/results/raw/EST50/C2/r802, w17-cov/cb/results/raw/EST50/C2/r803, w17-cov/cb/results/raw/EST50/C2/r804, w17-cov/cb/results/raw/EST50/C2/r805, w17-cov/cb/results/raw/EST50/C2/r806 | PARTIAL | Offline synthetic classification and fixed-rate estimates cover only part of the accuracy evaluation. |
| CS3-EV-01.1 | evaluation | p. 3 · Accuracy of classification and link estimation. | classification | `analysis/train_classifier.py`, `halo/classifier.py` | results/classifier/eval.json | PARTIAL | The archive reports macro F1 and calibration on synthetic data. |
| CS3-EV-01.2 | evaluation | p. 3 · Accuracy of classification and link estimation. | link estimation | `analysis/coverage_evidence.py`, `analysis/plans/cov_v1.json`, `halo/controller.py`, `halo/estimator.py`, `scenarios/cov_guest.jobs` | confirm2-c1/cb/results/raw/EST20/C2/r401, confirm2-c1/cb/results/raw/EST20/C2/r402, confirm2-c1/cb/results/raw/EST20/C2/r403, confirm2-c2/cb/results/raw/EST20/C2/r404, confirm2-c2/cb/results/raw/EST20/C2/r405, confirm2-c2/cb/results/raw/EST20/C2/r406, confirm2-c1/cb/results/raw/EST100/C2/r401, confirm2-c1/cb/results/raw/EST100/C2/r402, confirm2-c1/cb/results/raw/EST100/C2/r403, confirm2-c2/cb/results/raw/EST100/C2/r404, confirm2-c2/cb/results/raw/EST100/C2/r405, confirm2-c2/cb/results/raw/EST100/C2/r406, w17-cov/cb/results/raw/EST10/C2/r801, w17-cov/cb/results/raw/EST10/C2/r802, w17-cov/cb/results/raw/EST10/C2/r803, w17-cov/cb/results/raw/EST10/C2/r804, w17-cov/cb/results/raw/EST10/C2/r805, w17-cov/cb/results/raw/EST10/C2/r806, w17-cov/cb/results/raw/EST100/C2/r801, w17-cov/cb/results/raw/EST100/C2/r802, w17-cov/cb/results/raw/EST100/C2/r803, w17-cov/cb/results/raw/EST100/C2/r804, w17-cov/cb/results/raw/EST100/C2/r805, w17-cov/cb/results/raw/EST100/C2/r806, w17-cov/cb/results/raw/EST20/C2/r801, w17-cov/cb/results/raw/EST20/C2/r802, w17-cov/cb/results/raw/EST20/C2/r803, w17-cov/cb/results/raw/EST20/C2/r804, w17-cov/cb/results/raw/EST20/C2/r805, w17-cov/cb/results/raw/EST20/C2/r806, w17-cov/cb/results/raw/EST50/C2/r801, w17-cov/cb/results/raw/EST50/C2/r802, w17-cov/cb/results/raw/EST50/C2/r803, w17-cov/cb/results/raw/EST50/C2/r804, w17-cov/cb/results/raw/EST50/C2/r805, w17-cov/cb/results/raw/EST50/C2/r806 | VERIFIED (emulation) | Registered M5 C2 rate cells report EST10 pass, EST20 pass, EST50 pass, EST100 pass. |
| CS3-EV-02 | evaluation | p. 3 · Reduction in interactive latency, jitter and packet loss. | — | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S1/C0/r401, confirm2-c1/cb/results/raw/S1/C0/r402, confirm2-c1/cb/results/raw/S1/C0/r403, confirm2-c2/cb/results/raw/S1/C0/r404, confirm2-c2/cb/results/raw/S1/C0/r405, confirm2-c2/cb/results/raw/S1/C0/r406, confirm2-c3/cb/results/raw/S1/C0/r407, confirm2-c3/cb/results/raw/S1/C0/r408, confirm2-c3/cb/results/raw/S1/C0/r409, confirm2-c4/cb/results/raw/S1/C0/r410, confirm2-c4/cb/results/raw/S1/C0/r411, confirm2-c4/cb/results/raw/S1/C0/r412 | VERIFIED (emulation) | Call p99, jitter and loss have separate endpoints and decisions in the S1 comparison. |
| CS3-EV-02.1 | evaluation | p. 3 · Reduction in interactive latency, jitter and packet loss. | latency | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S1/C0/r401, confirm2-c1/cb/results/raw/S1/C0/r402, confirm2-c1/cb/results/raw/S1/C0/r403, confirm2-c2/cb/results/raw/S1/C0/r404, confirm2-c2/cb/results/raw/S1/C0/r405, confirm2-c2/cb/results/raw/S1/C0/r406, confirm2-c3/cb/results/raw/S1/C0/r407, confirm2-c3/cb/results/raw/S1/C0/r408, confirm2-c3/cb/results/raw/S1/C0/r409, confirm2-c4/cb/results/raw/S1/C0/r410, confirm2-c4/cb/results/raw/S1/C0/r411, confirm2-c4/cb/results/raw/S1/C0/r412 | VERIFIED (emulation) | S1 quantifies interactive latency versus the C0 baseline. |
| CS3-EV-02.2 | evaluation | p. 3 · Reduction in interactive latency, jitter and packet loss. | jitter | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S1/C0/r401, confirm2-c1/cb/results/raw/S1/C0/r402, confirm2-c1/cb/results/raw/S1/C0/r403, confirm2-c2/cb/results/raw/S1/C0/r404, confirm2-c2/cb/results/raw/S1/C0/r405, confirm2-c2/cb/results/raw/S1/C0/r406, confirm2-c3/cb/results/raw/S1/C0/r407, confirm2-c3/cb/results/raw/S1/C0/r408, confirm2-c3/cb/results/raw/S1/C0/r409, confirm2-c4/cb/results/raw/S1/C0/r410, confirm2-c4/cb/results/raw/S1/C0/r411, confirm2-c4/cb/results/raw/S1/C0/r412 | VERIFIED (emulation) | S1 measures and compares call jitter versus C0. |
| CS3-EV-02.3 | evaluation | p. 3 · Reduction in interactive latency, jitter and packet loss. | packet loss | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S1/C3/r401, confirm2-c1/cb/results/raw/S1/C3/r402, confirm2-c1/cb/results/raw/S1/C3/r403, confirm2-c2/cb/results/raw/S1/C3/r404, confirm2-c2/cb/results/raw/S1/C3/r405, confirm2-c2/cb/results/raw/S1/C3/r406, confirm2-c3/cb/results/raw/S1/C3/r407, confirm2-c3/cb/results/raw/S1/C3/r408, confirm2-c3/cb/results/raw/S1/C3/r409, confirm2-c4/cb/results/raw/S1/C3/r410, confirm2-c4/cb/results/raw/S1/C3/r411, confirm2-c4/cb/results/raw/S1/C3/r412, confirm2-c1/cb/results/raw/S1/C0/r401, confirm2-c1/cb/results/raw/S1/C0/r402, confirm2-c1/cb/results/raw/S1/C0/r403, confirm2-c2/cb/results/raw/S1/C0/r404, confirm2-c2/cb/results/raw/S1/C0/r405, confirm2-c2/cb/results/raw/S1/C0/r406, confirm2-c3/cb/results/raw/S1/C0/r407, confirm2-c3/cb/results/raw/S1/C0/r408, confirm2-c3/cb/results/raw/S1/C0/r409, confirm2-c4/cb/results/raw/S1/C0/r410, confirm2-c4/cb/results/raw/S1/C0/r411, confirm2-c4/cb/results/raw/S1/C0/r412 | VERIFIED (emulation) | S1 measures and compares call loss under load versus C0. |
| CS3-EV-03 | evaluation | p. 3 · Fairness and absence of starvation. | — | `analysis/score_packet.py`, `halo/api.py`, `halo/enforcer.py`, `halo/policy.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S3/C3/r401, confirm2-c1/cb/results/raw/S3/C3/r402, confirm2-c1/cb/results/raw/S3/C3/r403, confirm2-c2/cb/results/raw/S3/C3/r404, confirm2-c2/cb/results/raw/S3/C3/r405, confirm2-c2/cb/results/raw/S3/C3/r406, confirm2-c3/cb/results/raw/S3/C3/r407, confirm2-c3/cb/results/raw/S3/C3/r408, confirm2-c3/cb/results/raw/S3/C3/r409, confirm2-c4/cb/results/raw/S3/C3/r410, confirm2-c4/cb/results/raw/S3/C3/r411, confirm2-c4/cb/results/raw/S3/C3/r412, confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412 | PARTIAL | S3 tests TV goodput balance. CAKE host isolation and metered UDP leases support the measured S4 bulk floor for admitted leases. Authenticated device overrides have no application-level TTL ceiling or lease quota. Broader starvation prevention remains open. |
| CS3-EV-03.1 | evaluation | p. 3 · Fairness and absence of starvation. | Fairness | `analysis/score_packet.py`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/S3/C3/r401, confirm2-c1/cb/results/raw/S3/C3/r402, confirm2-c1/cb/results/raw/S3/C3/r403, confirm2-c2/cb/results/raw/S3/C3/r404, confirm2-c2/cb/results/raw/S3/C3/r405, confirm2-c2/cb/results/raw/S3/C3/r406, confirm2-c3/cb/results/raw/S3/C3/r407, confirm2-c3/cb/results/raw/S3/C3/r408, confirm2-c3/cb/results/raw/S3/C3/r409, confirm2-c4/cb/results/raw/S3/C3/r410, confirm2-c4/cb/results/raw/S3/C3/r411, confirm2-c4/cb/results/raw/S3/C3/r412 | VERIFIED (emulation) | S3 tests the registered TV Jain criterion. |
| CS3-EV-03.2 | evaluation | p. 3 · Fairness and absence of starvation. | absence of starvation | `halo/api.py`, `halo/enforcer.py`, `halo/policy.py` | confirm2-c1/cb/results/raw/S4/C3/r401, confirm2-c1/cb/results/raw/S4/C3/r402, confirm2-c1/cb/results/raw/S4/C3/r403, confirm2-c2/cb/results/raw/S4/C3/r404, confirm2-c2/cb/results/raw/S4/C3/r405, confirm2-c2/cb/results/raw/S4/C3/r406, confirm2-c3/cb/results/raw/S4/C3/r407, confirm2-c3/cb/results/raw/S4/C3/r408, confirm2-c3/cb/results/raw/S4/C3/r409, confirm2-c4/cb/results/raw/S4/C3/r410, confirm2-c4/cb/results/raw/S4/C3/r411, confirm2-c4/cb/results/raw/S4/C3/r412 | PARTIAL | CAKE host isolation and metered UDP leases support the measured S4 bulk floor for admitted leases. Authenticated device overrides have no application-level TTL ceiling or lease quota. Broader starvation prevention remains open. |
| CS3-EV-04 | evaluation | p. 3 · Adaptation speed and policy stability. | — | `analysis/packet_acceptance.py`, `halo/controller.py`, `halo/estimator.py` | confirm2-c1/cb/results/raw/S2/C3/r401, confirm2-c1/cb/results/raw/S2/C3/r402, confirm2-c1/cb/results/raw/S2/C3/r403, confirm2-c2/cb/results/raw/S2/C3/r404, confirm2-c2/cb/results/raw/S2/C3/r405, confirm2-c2/cb/results/raw/S2/C3/r406, confirm2-c3/cb/results/raw/S2/C3/r407, confirm2-c3/cb/results/raw/S2/C3/r408, confirm2-c3/cb/results/raw/S2/C3/r409, confirm2-c4/cb/results/raw/S2/C3/r410, confirm2-c4/cb/results/raw/S2/C3/r411, confirm2-c4/cb/results/raw/S2/C3/r412, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412 | PARTIAL | M4 reports adaptation, recovery and stability by profile. The 2 s adaptation criterion is profile-dependent. |
| CS3-EV-04.1 | evaluation | p. 3 · Adaptation speed and policy stability. | Adaptation speed | `halo/controller.py`, `halo/estimator.py` | confirm2-c1/cb/results/raw/S2/C3/r401, confirm2-c1/cb/results/raw/S2/C3/r402, confirm2-c1/cb/results/raw/S2/C3/r403, confirm2-c2/cb/results/raw/S2/C3/r404, confirm2-c2/cb/results/raw/S2/C3/r405, confirm2-c2/cb/results/raw/S2/C3/r406, confirm2-c3/cb/results/raw/S2/C3/r407, confirm2-c3/cb/results/raw/S2/C3/r408, confirm2-c3/cb/results/raw/S2/C3/r409, confirm2-c4/cb/results/raw/S2/C3/r410, confirm2-c4/cb/results/raw/S2/C3/r411, confirm2-c4/cb/results/raw/S2/C3/r412, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412 | PARTIAL | The measured adaptation times and unreached outcomes remain subject to the frozen 2 s criterion. |
| CS3-EV-04.2 | evaluation | p. 3 · Adaptation speed and policy stability. | policy stability | `halo/controller.py`, `halo/estimator.py` | confirm2-c1/cb/results/raw/S2/C3/r401, confirm2-c1/cb/results/raw/S2/C3/r402, confirm2-c1/cb/results/raw/S2/C3/r403, confirm2-c2/cb/results/raw/S2/C3/r404, confirm2-c2/cb/results/raw/S2/C3/r405, confirm2-c2/cb/results/raw/S2/C3/r406, confirm2-c3/cb/results/raw/S2/C3/r407, confirm2-c3/cb/results/raw/S2/C3/r408, confirm2-c3/cb/results/raw/S2/C3/r409, confirm2-c4/cb/results/raw/S2/C3/r410, confirm2-c4/cb/results/raw/S2/C3/r411, confirm2-c4/cb/results/raw/S2/C3/r412, confirm2-c1/cb/results/raw/S2X/C3/r401, confirm2-c1/cb/results/raw/S2X/C3/r402, confirm2-c1/cb/results/raw/S2X/C3/r403, confirm2-c2/cb/results/raw/S2X/C3/r404, confirm2-c2/cb/results/raw/S2X/C3/r405, confirm2-c2/cb/results/raw/S2X/C3/r406, confirm2-c3/cb/results/raw/S2X/C3/r407, confirm2-c3/cb/results/raw/S2X/C3/r408, confirm2-c3/cb/results/raw/S2X/C3/r409, confirm2-c4/cb/results/raw/S2X/C3/r410, confirm2-c4/cb/results/raw/S2X/C3/r411, confirm2-c4/cb/results/raw/S2X/C3/r412 | PARTIAL | M4 measures changes per minute during stepped capacity, with longer-term stability unmeasured. |
| CS3-EV-05 | evaluation | p. 3 · CPU overhead, reproducibility and clarity of results. | — | `analysis/score_packet.py`, `docs/SETUP.md`, `scenarios/matrix.py`, `scenarios/run.py` | confirm2-c1/cb/results/raw/CPU/C3/r401, confirm2-c1/cb/results/raw/CPU/C3/r402, confirm2-c1/cb/results/raw/CPU/C3/r403, confirm2-c2/cb/results/raw/CPU/C3/r404, confirm2-c2/cb/results/raw/CPU/C3/r405, confirm2-c2/cb/results/raw/CPU/C3/r406, confirm2-c3/cb/results/raw/CPU/C3/r407, confirm2-c3/cb/results/raw/CPU/C3/r408, confirm2-c3/cb/results/raw/CPU/C3/r409, confirm2-c4/cb/results/raw/CPU/C3/r410, confirm2-c4/cb/results/raw/CPU/C3/r411, confirm2-c4/cb/results/raw/CPU/C3/r412, confirm2-c1/cb/results/raw/CPU/C1/r401, confirm2-c1/cb/results/raw/CPU/C1/r402, confirm2-c1/cb/results/raw/CPU/C1/r403, confirm2-c2/cb/results/raw/CPU/C1/r404, confirm2-c2/cb/results/raw/CPU/C1/r405, confirm2-c2/cb/results/raw/CPU/C1/r406, confirm2-c3/cb/results/raw/CPU/C1/r407, confirm2-c3/cb/results/raw/CPU/C1/r408, confirm2-c3/cb/results/raw/CPU/C1/r409, confirm2-c4/cb/results/raw/CPU/C1/r410, confirm2-c4/cb/results/raw/CPU/C1/r411, confirm2-c4/cb/results/raw/CPU/C1/r412, integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | PARTIAL | The matrix measures guest CPU and the demo documents replay. Physical CPU and independent replication remain open. |
| CS3-EV-05.1 | evaluation | p. 3 · CPU overhead, reproducibility and clarity of results. | CPU overhead | `analysis/packet_acceptance.py`, `halo/probe_gov.py`, `halo/sentinel.py` | confirm2-c1/cb/results/raw/CPU/C3/r401, confirm2-c1/cb/results/raw/CPU/C3/r402, confirm2-c1/cb/results/raw/CPU/C3/r403, confirm2-c2/cb/results/raw/CPU/C3/r404, confirm2-c2/cb/results/raw/CPU/C3/r405, confirm2-c2/cb/results/raw/CPU/C3/r406, confirm2-c3/cb/results/raw/CPU/C3/r407, confirm2-c3/cb/results/raw/CPU/C3/r408, confirm2-c3/cb/results/raw/CPU/C3/r409, confirm2-c4/cb/results/raw/CPU/C3/r410, confirm2-c4/cb/results/raw/CPU/C3/r411, confirm2-c4/cb/results/raw/CPU/C3/r412, confirm2-c1/cb/results/raw/CPU/C1/r401, confirm2-c1/cb/results/raw/CPU/C1/r402, confirm2-c1/cb/results/raw/CPU/C1/r403, confirm2-c2/cb/results/raw/CPU/C1/r404, confirm2-c2/cb/results/raw/CPU/C1/r405, confirm2-c2/cb/results/raw/CPU/C1/r406, confirm2-c3/cb/results/raw/CPU/C1/r407, confirm2-c3/cb/results/raw/CPU/C1/r408, confirm2-c3/cb/results/raw/CPU/C1/r409, confirm2-c4/cb/results/raw/CPU/C1/r410, confirm2-c4/cb/results/raw/CPU/C1/r411, confirm2-c4/cb/results/raw/CPU/C1/r412 | PARTIAL | M12 reports the guest CPU difference against C1. Physical CPE overhead and the C4 confirmatory result are unavailable. |
| CS3-EV-05.2 | evaluation | p. 3 · CPU overhead, reproducibility and clarity of results. | reproducibility | `analysis/score_packet.py`, `docs/SETUP.md`, `scenarios/matrix.py`, `scenarios/run.py`, `scripts/demo.sh`, `scripts/demo_report.py` | integ3-v1/out/demo-runs-1/20261202T035435Z-9mX7KC/summary.md, integ3-v1/out/demo-runs-2/20261202T040244Z-HLTy55/summary.md, integ4-v1/out/demo-runs/20261202T043527Z-4xaUxy/summary.md | PARTIAL | Scripted guest demos have reproducible inputs and reports. An independent replication is unavailable. |
| CS3-EV-05.3 | evaluation | p. 3 · CPU overhead, reproducibility and clarity of results. | clarity of results | `analysis/build_evidence.py`, `analysis/evidence_markdown.py` | analysis/build_evidence.py, analysis/evidence_markdown.py | DOCUMENTED | The report includes endpoints, uncertainty, verdicts, missing runs and requirement-level provenance. |
