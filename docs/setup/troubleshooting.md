# Troubleshoot HALO-Walk

| Symptom | Check |
| --- | --- |
| Missing CAKE, netem, IFB or nftables feature | In the test guest, match the running kernel and extra modules package. Follow the setup guide’s load and version checks before attempting the demo. [Prerequisites](SETUP.md#prerequisites) |
| Namespace or qdisc operation is denied | Run the live demo inside the dedicated guest with root. Use `scripts/demo.sh --dry-run` to inspect the staged commands without networking changes. [Demo](SETUP.md#run-the-full-demonstration) |
| Demo stopped with the rig still present | Keep the run outputs. In the same disposable guest, inspect the rig namespaces and use the scoped teardown from the repository root. [Rig teardown](../../rig/rig_down.sh) |
| Dashboard returns HTTP 401 or live metrics are missing | Confirm the client has the same bearer token as the API, and check that the API reads the controller’s state and output directories. [Configuration](SETUP.md#configuration) · [Runtime paths](../ARCHITECTURE_V2.md#runtime-data-dashboard-and-offline-evidence) |
| Hardware stage is aborted or restoration has a nonempty diff | Preserve the stage snapshot and compare the recorded baseline using the harness recovery procedures. [Recovery](../../hw/RECOVERY.md) · [Known failed attempts](../evidence/hardware/FAILURE_RESTORATION.md) |
| Frozen evidence digest differs | Verify the Release asset and its member checksums, the exact Git revision, and the pinned Python dependencies. [Replay](REPLAY.md) |
