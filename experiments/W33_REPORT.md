# W33 override and lease ownership

Named non-admin callers need an active lease they own to apply a Bulk override to a device or flow. A Bulk override without a matching lease returns `403 admin_required`. Any override that targets another principal’s active lease still returns `409 device_already_leased` through the shared device and flow check. Admins can apply overrides across lease owners, subject to the existing admission limits.

Lease admission, same-owner reposts, and renewal return `409 override_owned_by_another_principal` if an active foreign override targets the lease. The check matches device keys against the MAC and its known addresses, and flow keys against the LAN IPs the lease would install. It runs under the existing lock before enforcement or registry writes. Existing quota and lease-conflict responses retain precedence. Own overrides remain subject to the existing quota checks. The new lease check exempts admins and shared-token callers.

The tests cover Bulk device and flow overrides with and without a matching lease, including the admin path. Lease tests cover device and flow keys, own overrides, and a newly learned IPv6 alias at renewal. The rejection cases check that no nftables update is attempted.

## Verification

The requested pytest command stalled in Starlette’s TestClient. A direct socket-pair send returned `EPERM` in the sandbox. The same selection completed with a process-local workaround that capped the asyncio selector wait at 10 ms, letting the event loop pick up callbacks even when the wakeup write failed. The workaround retained TestClient’s threaded request handling and did not modify project files or tests.

**144 passed, 1 xfailed, 571 deselected.** `git diff --check` passed. Changes are uncommitted.
