# W23b — fix the two live hybrid failures (HALO-Walk). Codex worker, sandboxed; orchestrator runs root. Leave edits uncommitted.
Workspace: ~/halowalk/work/wt-w22 (branch impl/w22-wifi at e0b3253). Evidence (read): hw/results/20261206T072741.794899Z/
(W23_RESULTS.md, hybrid/failure.json, hybrid/halo/r01/failure.json, */host/after-*/restore.diff), root log ~/halowalk/.orchestra/runs/hw/w23_hybrid.log.
1. HALO arm r01: hw/run.py create_marking_table -> state.marked_table_handle raised "nft table ownership unverified: inet halo"; the
   empty `table inet halo {}` was left behind and both the trial and stage restore failed (orchestrator removed it manually afterwards).
   Find why the ownership marker is not visible on this host (kernel 7.0, nft v1.0.9: check the exact nft syntax/JSON field used for the
   marker, e.g. table comment vs userdata, `nft -j` output shape) and fix it so creation and verified deletion both work; if creation
   fails after the table exists, the cleanup must still delete a table it created in this process (record ownership BEFORE the check, by
   the handle returned from the creating transaction, e.g. `nft -e -a`/echo). Add a fake-runner test reproducing this JSON shape.
2. Stage restore module unload order: `rmmod nf_nat` ran before `nft_nat` ("in use by: nft_nat"). Unload in dependency order
   (use `modprobe -r` of the top module or a reverse-dependency sort from /proc/modules), only modules that were absent in the snapshot.
3. Scoring: when stage-level evidence is incomplete, per-trial rows must still be scored and shown (marked "stage unverified"),
   not collapsed into "identity mismatch"; keep the stage verdict INCOMPLETE. Never relabel.
Tests: `python3 -m pytest tests_halo -q -k hw` (+ a dry run of hw/run_venue_hybrid.sh). Write W23b_REPORT.md.
