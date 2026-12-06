# Recover an interrupted hardware campaign

Use this procedure when the campaign process is gone and its in-memory rollback cannot run. Run it on the dedicated testbed during an authorized maintenance window.

1. Preserve the failed result directory. Use `hw/results/<timestamp>/host` as the checkpoint for a campaign, or `hw/results/<timestamp>/<stage>/host` for a standalone stage. Keep its original `before/`, all `after-*/` snapshots, and the stage and arm journals. If the original snapshot is missing or incomplete, exact recovery verification is unavailable. Have the testbed owner re-establish the approved configuration before testing again.
2. Confirm the launcher and its workers are stopped. If the original launcher is still running, send it SIGTERM through its supervisor and let it finish cleanup. After a hard kill, workers can survive and the results lock can be free. Check the supervisor and process tree, and confirm any survivor's command line, start time and run-directory association before stopping it. Ask the testbed owner to resolve uncertain process identities. Check any phone-side workload with the phone operator.
3. From the worktree, run `sudo hw/restore.sh hw/results/<timestamp>/host` using the checkpoint selected in step 1. This reads host state under the results lock and writes a new numbered `after-*/restore.diff`. A clean diff verifies the original configuration. If it differs, retain that output and pause workloads.
4. Have the testbed owner restore the approved configuration through its normal management tools. A journal can guide inspection. Names, interface indices, qdisc handles and old PIDs alone are insufficient grounds to delete a resource. Leave ambiguous resources in place. If residue prevents recovery, arrange an orderly reboot of the dedicated testbed through its normal maintenance procedure, then restore its approved network configuration, including the hotspot if required.
5. Repeat step 3 against the same original snapshot. Resolve any remaining differences with the testbed owner before resuming the campaign. Keep the failed result directory and start a new campaign in a fresh directory.

The `marking_table` journal entry records a unique counter name created atomically with `inet halo` and, once read back, the table handle. Live rollback verifies both when available. The interrupted-process restore command uses the original baseline for comparison and never replays journal entries.

## Recover a positively identified STATIC root

After step 2, keep network management, other test runners, and any manual `tc` changes quiescent until recovery finishes. Use the **interrupted STATIC arm's** checkpoint, for example:

```sh
sudo hw/restore.sh --recover-static-cake hw/results/<timestamp>/physical/static/host
```

The command validates every candidate against the original arm snapshot before deleting any root. STATIC requires a default root at installation, uses exclusive `tc qdisc add` with a fresh handle, and durably journals the handle before the add. Recovery requires the same boot and network namespace, the original interface identity and snapshot, and an exact CAKE configuration readback recorded after a successful install. It removes only matched roots by handle and checks that their baseline traffic control returned. It leaves nft tables, namespaces, modules, and other resources for the operator. Repeat the campaign-level verification in step 5 afterward.

If the process died before saving the readback, the handle or configuration changed, or the interrupted arm was adaptive HALO, the surviving root lacks a sufficient identity for automated removal. Linux traffic control does not expose an immutable owner token for a root qdisc. If another process could have recreated a matching root, use the operator procedure even when the journal and readback agree. Save `tc -j -d qdisc show dev <device>`, compare it with the original arm's `before/tc-<device>.json`, and have the testbed owner restore the approved interface configuration through its network manager. If ownership is still uncertain or the interface manager cannot restore it, schedule the maintenance reboot in step 4 and compare against the original campaign snapshot before resuming.

The `path_table` and `product_path_table` entries record unique counters created in the same exclusive nft transactions as `inet halo_hw` and `inet halo_w19_path`, respectively. Live rollback can use the ownership counter if the initial handle readback failed. The interrupted STATIC recovery command leaves nft ownership journals untouched.

During live rollback, the running campaign can use its in-memory acknowledgment of a successful exclusive add if the first readback was lost. Cleanup still requires the intended handle and CAKE settings on the same interface. An incomplete disk receipt grants no interrupted-process recovery authority.
