# Second fresh Codex review (new ephemeral read-only session) of 3dbb6af. Static. Findings not yet verified.

- **Major** `halo/controller.py:_rate_step` — A download drain starts without setting `vid_on` when no promoted flow needs moving at the instant of the cut. A call promoted during that drain can then get Voice. Set the flag on drain entry even when the mark batch is empty.
- **Major** `halo/controller.py:_maybe_leave_drain` — A 1.5 Mbit/s call at a settled 5.5 Mbit/s download rate keeps the drain flag latched because the exit threshold is 1.375 Mbit/s before headroom. That also suspends cap demotion indefinitely. Clear the flag when the estimator exits `DRAIN` and let `decide_tins` enforce the cap.
- **Major** `halo/enforcer.py:NFT_TABLE` — An eligible UDP flow on a leased device can exceed the new uplink cap, get Best Effort from `decide_tins`, and immediately be boosted back to Voice by the lease rule. Carry a distinct cap-demotion mark through the later nftables rules, then normalize it to Best Effort before CAKE.
- **Major** `halo/controller.py:_update_tins` — A flow that has aged out can remain in `_promoted` while its kernel mark is live. A drain transition can reinsert that mark with a fresh timeout and keep counting the dead flow toward the cap. Remove aged-out entries from cap accounting and avoid refreshing their marks during transitions.
- **Major** `halo/api.py:_restore_lease` — If a registry write fails with less than a second left on the previous lease, rollback removes the kernel elements and reports only the registry failure even though the registry still shows a live lease. Report rollback failure whenever the previous grant remains active and its elements could not be restored.

VERDICT: reject

## Supervisor triage (by reading, not reproduced)
1 partly: design says flag set regardless; my repair instruction kept the old entry condition. 2 old 105 % exit gate, kept on purpose; pre-existing. 3 lease re-boost of a cap-demoted flow existed before, matters more with the uplink cap. 4 introduced by the rewrite. 5 narrow edge (<1 s remaining).
