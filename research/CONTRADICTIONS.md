# Contradictions, missing evidence and priority leads

Written 2026-11-29 at `d62c403`. Never delete an entry; add a dated resolution line under it.

## Contradictions

- **C1** M7 PASS (S4 lease abuse) while the same S4 C3 runs show call p99 one-way delay 1066.7 ms and 12.22 % loss; C4 22.9 ms, 0 %. M7 does not judge call quality. (`results/tables.md`) → CS3-CH-02.2
- **C2** Deck says "0 payload bytes parsed" (true of parsing); `Ctl.sniffer` does `recvmsg(96)`, which can copy payload bytes into memory. Official wording is "without reading private payloads". → CS3-CH-01.3
- **C3** `results/CODE_FREEZE.md5` (2026-11-17) fails on 6 of the `halo/` files; `Codebase/CODE_FREEZE.md5` (2026-11-22) matches 22/22. The first is the superseded v1-campaign freeze left in place.
- **C4** `.orchestra/results/native_baseline_user_reported.json` says 421 passed, 2 live-kernel tests; this checkout gives 319 passed, 1 xfailed. User-reported, not rerun, commit unrecorded: not usable as evidence.
- **C5** `docs/known_limitations.md` says WSL2; v2 evidence is QEMU TCG. `docs/architecture.*`, `setup_guide.md`, `demo_guide.md`, `demo_all.sh` describe v1.
- **C6** `results/m2/` and `docs/case_study_analysis/*FINAL*`, `PS3_*` are v1 claims, withdrawn by README and deck slide 16. Do not cite.
- **C7** Official use case is 100→20 Mbit/s; S2 evidence is 50→10 (scaled 2:1).
- **C8** M3 PASS comes with lower bulk goodput: S1x32 C3 11.62 vs static CAKE 14.50 Mbit/s. No criterion judges throughput there, although CLAUDE.md says throughput requirements are preserved.
- **C9** M1 passes the adopted fidelity rule and fails the strict one.
- **C10** M10 passes after a post-hoc harness fix; start-up-inclusive figure was 0.76–1.22 s against a 1 s limit.
- **C11** M8: ML F1 0.933 vs heuristic 0.480 offline; M9: no live latency gain; S4: ML far better, but confounded and outside the AI gate. → CS3-CH-05

## Missing evidence

- No physical Wi-Fi, real broadband, real traffic or native-hardware measurement of any kind. Native kernel integration: only the unusable record in C4.
- No held-out scenario set. N = 2–6.
- No upload-saturation or voice-only evaluation scenario.
- No clean-machine reproduction of setup or experiments.
- No third-party redistribution audit.
- Deck module success targets without a measurement found (for example features within 2 s for 99 % of flows).
- No official submission document (format, rounds, deadline, video, slide limit) found in the project folder. **Ask the user.**
- The PDF carries coloured highlighting on page 2. Its origin is unknown; no emphasis was inferred from it.
- No official numeric thresholds exist in the PDF; M1–M12 are team criteria.

## Priority leads given by the user (2026-11-29), reconciled

| Lead | Evidence state | Records |
|---|---|---|
| S4 heuristic call degradation | observed N=3, cause unknown | CS3-CH-02.2, BG-04.1 |
| M12 controller CPU | FAIL 9.07 % vs 2 % (TCG) | CS3-EV-05.1 |
| M4 adaptation and recovery | PASS thin, 1.9 s, 14.0 s | CS3-UC-02, EV-04.1 |
| Throughput acceptance | no explicit criterion (C8) | CS3-BG-04.2 |
| Override safety | from source: no ttl bound, no share limit; untested | CS3-CN-04.2, CN-10.1 |
| Legacy TTL leakage | xfail test: `classifier/xgb_model.pkl` uses ttl; v1 path only | not an official record; legacy archive (P0) |
| Native hardware verification | none | CS3-CN-08, EV-05.1 |
| Physical Wi-Fi testbed | none; not named in the PDF | no record |
| Interactive 3D visualizer | prototype, no data connection found; not named in the PDF | see `design.md` |
| Final evidence-backed presentation | 18-slide deck exists, not revalidated | see `design.md` |

## Resolutions and additions (dated, append-only)
- 2026-11-29, C1: not a conflict in the data. S4 C3 call p99 was 21.8-32.1 ms while leased; the 1066.7 ms comes from after lease expiry (`reports/S4_investigation_2026-11-29.md`). M7 still does not judge call quality.
- 2026-11-29, priority lead "S4": cause now has a supported explanation, not experimentally verified.
- 2026-11-29, C12: `Codebase/README.md` says the S4 cause "has not been investigated", and its wording does not say the degradation follows lease expiry. Not edited yet (investigation was read-only).
- 2026-11-29, C12 resolved: README now separates observations, hypothesis and verified root cause (none).
- 2026-11-29, C13: S4 split design: X1-X5 in `experiments/s4_split/DESIGN.md` (synchronous override vs no-Voice-during-drain; device override vs cap marker; no-demotion-while-draining vs download-only drain; H1/H6 not attributable to one branch; SAFE flush vs lease registry). Resolutions PROPOSED; design review rejected. → CS3-CH-02.2
- 2026-11-29, C14: SAFE state flushes marks, but API and controller can write after the flush (read from source, not reproduced). → CS3-CH-02.2
- 2026-11-29, C15: `safe.json` records SAFE even if every flush and rate command failed (`enforcer.safe_state`, main; read from source, not reproduced). → CS3-CN-10.4
- 2026-11-29, C13 update: second design review also REJECTED DESIGN2; reconsideration in `experiments/s4_split/ARCH.md` (proposed).

## 2026-11-29: controller CPU (CS3-EV-05.1)
Recorded FAILED: 9.07 % heur / 9.10 % ML, N=2, TCG (software emulation). New: 0.25-0.35 % median (C3, C4), N=3, KVM guest
4 vCPU, same CPU scenario, base 2ccd61c and candidate a5607da (experiments/safe_state/results/r1_cpu.json). Different
environment, not a code improvement (base shows it too). Native hardware still unmeasured; status NOT changed.
