# W24 — make the integrated candidate's full unit suite pass (HALO-Walk). Codex worker, sandboxed. Leave edits uncommitted.
Workspace ~/halowalk/work/wt-w22 (branch impl/w22-wifi at c661358 = 6c947ea + W20 + hardware tooling). Guest unit run (disposable VM,
no wlo1, root): ~/halowalk/.orchestra/runs/vmlab/final-w22/out/unit.log -> 6 failed, 643 passed, 2 xfailed. All scenario jobs passed.
HARD RULES: do NOT edit tests that existed before 2026-12-04 (e.g. tests_halo/test_dashboard.py) or analysis/analyze.py,
analysis/stats_core.py. Never weaken assertions. No scenario-name branching in halo/.
1. tests_halo/test_dashboard.py::test_intent_write_and_revoke_reflected_in_metrics (accepted contract, expires_in_s == ttl) fails because
   W20 changed halo/api.py to report expires_at = granted_at + lease_timeout(ttl) (ttl-1). DECISION (orchestrator): restore the accepted
   contract — the API reports the REQUESTED deadline (granted_at + ttl); the kernel element timeout stays lease_timeout(ttl) (ends up to
   1 s early, never late). Keep/clarify the docstring/comments and the Field description to state exactly that. Adjust only W20's own
   new tests (tests_halo/test_w20.py etc., added 2026-12-05/06) to this contract.
2. tests_halo/test_w20.py::test_w19_live_counters_install_before_controller_and_roll_back[...] (2 params): expected first call
   ('ip','link',...,'dummy') but got ('nft','-e','-a','-f','-') after W23b changed hw/run.py to journal the nft handle via `nft -e -a`.
   Decide from the code which order is correct (counters must still install before the controller and roll back); fix code or the W20/W23
   test expectation accordingly (these tests are from this campaign, editable), keeping the safety property asserted.
3. tests_halo/test_hw.py::test_hw_wifi_guard_on_uplink_loss_removes_ap_and_owned_cake: hw/wifi_ap.py reads /sys/class/net/wlo1/address
   directly (orchestrator patch) — make it go through the runner (e.g. run.call("cat", ...) or an injectable reader) so fake runners are
   hermetic; the test must not depend on the host's interfaces.
4. tests_halo/test_hw_w23.py::test_usb_aborts_before_load_and_restores[both] pass on the host venv but fail in the guest (abort.json
   missing): find the environment dependency (e.g. shutil.which for iw/curl/getent, /sys, uid/SUDO_USER, runuser) and make the test
   hermetic without weakening it.
Verify: `python3 -m pytest tests_halo -q` (full suite) in the project venv; also run with `env -u SUDO_USER` and with PATH lacking iw to
mimic the guest. Write W24_REPORT.md.
