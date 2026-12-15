# Post-hoc VM regression and S3B demo (emulation, disposable KVM guest), 2026-12-07

Not part of the pre-registered matrix. Scored with the frozen `analysis/analyze.py` (S1, S2/M4, S4, S6, CPU) and the separate
post-hoc `analysis/s3b_posthoc.py` (S3B). Raw guest exports: `~/halowalk/.orchestra/runs/vmlab/{fix-w31,fix-final,fix-w34}/`.

| Run | Revision | M4 50→10 | S1 p99 | S6 | CPU (% of a core) | Guest unit |
| --- | --- | --- | --- | --- | --- | --- |
| fix-w31 | f51bbf1 | 3/3 (1.7–1.9 s) | 14.1 / 15.2 ms | 2/2 rollback, detect 1.53 s | 0.40–0.45 | 694 passed |
| fix-final | 7813939 | 1/3 (2.3, 2.5 fail; 1.8 pass) | 16.7 / 12.9 ms | 2/2 rollback, detect 1.52 s | 0.40–0.45 | 714 passed |
| fix-w34 | adaa3f1 | 5/6 (median 1.80 s, max 2.30 s) | 12.2 ms | 1/1 rollback, detect 1.52 s | 0.45 | 740 passed |

M4 at 50→10 Mbit/s is borderline in every cohort (registered median 2.4 s against the Team-defined 2 s target; earlier follow-ups within it in 5/6); the 1/3 of `fix-final`
is consistent with run-to-run variance given the 5/6 on the next revision. Registered S3 on `fix-final`: game p99 HALO 10.7/11.2 ms,
static CAKE 11.3/12.2 ms. S3B (`fix-w34`, n = 2 per arm, ~60 s common overlap) is in `fix_w34_s3b.json`: FIFO game p95 ≈ 600 ms;
static CAKE and HALO 12–17 ms; no stalls; no bulk starvation; HALO and static CAKE are not distinguishable at n = 2.
