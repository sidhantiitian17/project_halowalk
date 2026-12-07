# Consistency check (polish/final, 2026-12-07)

Every claim changed during the final polish, with its source. Historical records (`experiments/w*/`, `docs/audits/`,
generated `docs/evidence/EVIDENCE.md`, per-campaign `W23_RESULTS.md`) are dated and frozen and were **not** edited.

| File | Old text | New text | Source |
| --- | --- | --- | --- |
| FINAL_REPORT.md §6.2 | "Final unit suite: 677 passed, 1 skipped, 1 expected failure." | v4-submission host re-run 661 passed, 17 skipped, 1 xfailed; W26 guest 667 passed, 2 xfailed | [v4-unit-host.txt](evidence/polish/v4-unit-host.txt) (re-run; no file recorded 677), [W27](../experiments/w27/W27_REPORT.md) |
| FINAL_REPORT.md §9 | "Overrides and /v1/policy are not principal-scoped: overrides bypass lease admission and have no TTL ceiling." | W31 code: admin-only policy, lease-backed owner checks for non-admins, foreign overrides rejected, TTL 1–7200 s capped at lease deadline; shared-bearer mode stays operator-level; v4-submission lacked this | `halo/api.py` (`_require_owner`, `_foreign_override`, `Override.ttl le=lim.max_lease_ttl`), `halo/policy.py` (`max_lease_ttl = 7200`), [ARCHITECTURE_V2](ARCHITECTURE_V2.md#override-and-policy-authorization), [LIMITATIONS](limitations/LIMITATIONS.md#starvation-and-device-overrides) |
| FINAL_REPORT.md §9 | "the Laya parser was not run. The S8 sudden-call scenario is wired and dry-run only." | S8 ran N = 6/arm, no meaningful latency benefit (≤ 0.1 ms); rules 0.749 vs Laya 0.405 action accuracy on 227 utterances | [S8 RESULTS](../experiments/s8-posthoc/RESULTS.md), [nl_bench_rules.json / nl_bench_laya.json](../client/laya_intent/data) |
| README.md "Intent layer" | "the Laya parser was not run. No live run of this layer exists yet (S8 is wired, dry-run only)." | Same post-hoc S8 and 227-utterance results | same as above |
| README.md "Testing and replay" | only W24 649 / W26 667 counts | adds host run at `340bf57`: 880 passed, 1 skipped, 1 xfailed | pytest run on 2026-12-07 (this branch's base) |
| docs/INTENT_LAYER.md §11 table | "Laya: not run (package not installed; no weights downloaded)" | "not run on this 39-utterance demo; see the 227-utterance benchmark below" | same section, extended benchmark table |
| docs/INTENT_LAYER.md §11 | "S8 sudden call: wired and dry-run only … Not run." | ran post-hoc, N = 6/arm, link to results | [S8 RESULTS](../experiments/s8-posthoc/RESULTS.md) |
| docs/INTENT_LAYER.md §11 | "A post-hoc scorer … is still to be written" | scorer is `analysis/s8_posthoc.py` | file exists in repo |
| INDEX.md, LIMITATIONS.md, README.md (detailed limitations), FINAL_REPORT.md §6.3 and §9 | hybrid stage INCOMPLETE (only) | INCOMPLETE kept for the submitted campaign; added post-hoc re-run 9/9, stage verified, COMPLETE, download p95 70.88 / 842.67 / 847.38 ms | [20261207T112945.008092Z](evidence/hardware/20261207T112945.008092Z/W23_RESULTS.md) |
| FINAL_REPORT.md §6A (new block) | none | total-CPU increment HALO over static CAKE: +1.0 (S1) / +3.9 (S9) % of a core | [cpu-total](evidence/cpu-total/README.md) |

Claims checked and left as they are (already dated or still true): "INCOMPLETE" hybrid verdict (still true for campaign
`20261206T082959.527331Z`; see T3), 740 passed (labelled revision `adaa3f1`), 875 passed (labelled "S8 wiring state"),
CPU 0.3748 % (registered), 0.45 % (labelled post-hoc `adaa3f1`).
