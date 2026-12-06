# W17 production-socket capture canary

Source is `3ac238bc8dc5acf31adace219bc84d4c2a394c15`. Run only in the disposable vmlab guest after the other measurement has started, using an available vmlab port. This job sends four synthetic UDP datagrams inside the existing rig. It uses only the rig's private addresses and reports observed lengths without packet dumps.

From the HALO-Walk repository root, invoke the existing host driver as a normal user. Use an unused run ID and change the port if necessary.

```bash
packet="$PWD/.orchestra/runs/impl/w17-capture"
EXTRA_DIR="$packet/extra" bash .orchestra/vmlab/vmlab.sh \
  w17-capture-3ac238b 3ac238bc8dc5acf31adace219bc84d4c2a394c15 "$packet/jobs.txt" 2222
```

Pass the commit ref so vmlab creates a git-archive payload. The guest job uses the vmlab KVM/QEMU gate and repeats it in the canary. Before launching the rig, it verifies the archive's tracked `halo/`, `rig/` and `Makefile` bytes against the SHA-256 list generated directly from the exact commit. The comparison needs no guest Git metadata. The guest interpreter is `/opt/halo-venv/bin/python`. The rig uses a private mount and PID namespace with a private `/run`.

## Acceptance and returned evidence

- `host/source_commit.txt` matches the exact commit and `out/w17-capture/archive_sha256_check.txt` reports all manifest entries as OK.
- `out/w17-capture/canary.log` reports NFLOG lengths of 24, 28 and 64 bytes for IPv4 IHL 5, 6 and 15. It reports 58 bytes for the IPv6 AF_PACKET mirror. The tests require the expected tuple and IP-declared length for each canary and reject receive-buffer truncation.
- Both `rig_restore=CLEAN` and `guest_restore=CLEAN` appear in the canary log. Both structural diffs are empty. The exported before/after pairs cover namespaces, links, addresses, routes, rules, qdiscs, stateless nftables, forwarding sysctls and the rig manifest.
- `host/jobs_rc.txt` reports `rc=0` for the canary job, and the host driver reports no host diff or fetch failure. The host driver's final exit status alone is insufficient. Dirty or unverifiable guest restoration returns code 3.

The structural snapshots and capture log are exported under `out/w17-capture/`. A missing sample, archive mismatch, timeout or restoration failure leaves privacy acceptance pending. This canary covers the selected IPv4 NFLOG and IPv6 mirror fixtures. The release suite provides additional IPv4/IPv6 socket-filter coverage.
