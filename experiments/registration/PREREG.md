# Confirmatory matrix v2 — pre-registered before any run (2026-12-02)

Code under test: the final integration commit that passes integ4-v1 (recorded in run host/source_commit.txt).
Platform: KVM guest (4 vCPU, 4 GiB, Ubuntu 24.04, kernel 6.8), network-namespace emulation. EMULATION ONLY.
Fresh replicate numbers 401-412 (never used before); arm order randomised per block by scenarios/matrix.py (seed 20261203).
Scenarios x arms x 12: S1 {C0,C1,C3}; S2 {C1,C1L,C2U,C3}; S2X 100->20 (official UC-02) {C1,C2U,C3}; S3 {C1,C3}; S4 {C3};
S6 {C3}; S7 IPv6 {C1,C3}; CPU {C1,C3}; plus EST20/EST100 {C2} x6 (M5).
Analysis: analysis/score_packet.py (exact paired Wilcoxon, Walsh bounds, Bonferroni within scenario, margins/bands as in
confirm_v2.json) and the frozen analysis/analyze.py M1-M12 criteria. All targets unchanged. Every run is reported; INVALID only
for harness failure (rc!=0 with missing data), listed. No re-running to improve results. Negative results are reported.
Primary questions: (Q1) C3 vs C0 on S1 call p99 (UC-01); (Q2) C3 vs C1 and C2U on S2X low-phase call p99 (UC-02) and bulk;
(Q3) S3 game p99 and TV fairness (UC-03); (Q4) M4/M7/M11/M12 absolute criteria.
