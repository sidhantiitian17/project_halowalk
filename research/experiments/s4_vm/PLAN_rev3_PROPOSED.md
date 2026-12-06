# S4 revision 3 (PROPOSED, not approved, not implemented, not run)

Written 2026-11-29 **after** seeing E0 reps 41-46. Revision 2 stands as FALSIFIED (P0 0/6); its data are never
rescored under revision 3. Revision 3 is judged only on new reps (51-56; E5: 51-53).

Why: `onset` and `clean` mix two episodes: a burst in the first second of the leased call, and the degradation at
lease expiry.

Changes (thresholds unchanged):
- `expiry_onset`, `clean_after_start`: as `onset` / `clean`, but only packets sent >= call start + 2 s.
- `start_bad`: bad packets sent in [call start, +2 s]; always reported. Revision 2 metrics are still reported.
- P0': protected_pre, degraded, |expiry_onset - expiry| <= 1.0 s in >= 5/6. Gate as before.
- P1-P5 as before, using expiry_onset / clean_after_start.
- P6 (new): E0 has start_bad >= 20 in >= 5/6, and E3 (no same-device bulk) has start_bad < 20 in >= 5/6.
- P7 (new, E7: bulk starts 5 s after the call): start_bad < 20, and >= 20 bad packets within 2 s of bulk start, >= 5/6.
- P8 (new, E8: lease non-UDP budget minimised in the experiment payload only): start_bad < 20 in >= 5/6.
- N=6 each for E7, E8. About 55 minutes in total.
