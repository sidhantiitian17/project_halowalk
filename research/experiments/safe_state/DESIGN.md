# Phase 1: verified safe-state foundation (2026-11-29). Requirement CS3-CN-10.4 (also .1 .2 .3). Base: d62c403 / main 2ccd61c.

## Defects in the base (source)
D1 safe_state flushes elements once; controller threads, API and a resumed hung controller can write marks afterwards.
D2 Nothing fences rate writers; a resumed controller (or enter_safe inside many_flows_cap, whose caller then continues to
   the per-direction set_rate loop) writes shaper rates after SAFE.
D3 safe.json is written even if every command failed; no read-back; watchdog disarms regardless.
D4 sh() has no timeout.
D5 Watchdog arms only from memory (saw a fresh beat). Controller dying between install and first beat, or watchdog
   (re)starting after the controller died, never reaches SAFE.
D6 install() opens marking before the shapers are verified; table delete and create are two transactions.
D7 safe_state's tc fallback omits `fwmark 0x0f` (differs from the fast path, which keeps it).

## Approaches
A (chosen) kernel enable gate + verified, maintained SAFE + kernel flock ownership with fencing of a stale owner.
B gate + cooperative "SAFE latch" file each writer checks: check-then-write race remains for rates. Rejected.
C single writer daemon: removes races but moves override behind controller liveness; large rewrite. Rejected.

## Design
### 1 Gate
`map gate { type mark : verdict; }`; every mark rule moves to `chain marks`. Base chain: `meta mark set 0x2;
meta mark vmap @gate; ct mark set meta mark; <sample bit>`. Open = element `0x2 : jump marks`. Close =
`flush map inet halo gate`, its OWN transaction (a missing set elsewhere cannot abort it). Only Enforcer.install()
adds the element. install(): `destroy table` + create with EMPTY gate in one transaction -> shapers -> verify rates ->
open gate -> verify open; any failure raises (gate stays closed). rollback(restore_nft=True) refused unless gate open.
### 2 safe_state(dl, ul) -> SafeResult{gate_closed, shapers_ok, verified, errors}
Apply (each step attempted regardless of the others): rates (rtnetlink, else `tc -batch replace` with exactly
DL_OPTS/UL_OPTS), close gate, flush sets/maps (hygiene). Read back, from the kernel only:
 gate_closed: `nft -j list map inet halo gate` has no elements, or the table does not exist (ENOENT only; any other
   error or unparsable output = NOT closed).
 shapers_ok: `tc -j qdisc show`: root qdisc of both devices is cake, bandwidth within 1% + 0.01, diffserv4,
   dual-dsthost / dual-srchost, fwmark 0xf.
verified = gate_closed and shapers_ok. safe.json records the result including `verified`.
check_safe(dl, ul) = read-back only.
### 3 Bounded execution
sh() gets timeout (default 5 s; 2 s on the safe path) raising RuntimeError. In-process libnftables call on the safe path
runs in a helper thread joined with a deadline; on expiry the library is marked broken and the exec path is used.
rtnetlink socket already has a 2 s timeout. One safe attempt therefore has a finite worst case. NOT bounded: a task in
uninterruptible kernel sleep.
### 4 Ownership and fencing
STATE_DIR/owner.lock, flock exclusive, O_CLOEXEC, holds the owner pid.
 controller: acquires before install (retry 5 s, else exit), removes the old heartbeat file, holds for life.
 enforce_safe(dl, ul) (watchdog and `enforcer safe` CLI): if the lock is held and the recorded pid's cmdline is
   halo.controller: pidfd_open, re-check cmdline, SIGKILL via pidfd. Then safe_state() (applied whether or not the lock
   was obtained), taking the lock for the duration if free. fenced = lock obtained. success = verified and fenced.
 watchdog loop (100 ms) triggers enforce_safe when:
   (a) heartbeat stale after having been seen fresh (current rule), or
   (b) owner.lock exists, lock held, heartbeat file exists and is stale (hung, watchdog restarted), or
   (c) owner.lock exists, lock free, and no verified SAFE yet for this ownership (dead owner, even if never beat).
 After a trip it does not disarm: until success, retry with backoff 0, 0.2, 0.5, 1 s (then 1 s). After success,
 every 2 s: take the lock non-blocking; if obtained, check_safe and re-apply on drift (late orphan tc/nft children,
 external edits); release. If the lock is held by a controller with a fresh heartbeat, stop maintaining (new epoch).
 watchdog_trip.json: t_detect, t_safe (null until verified), verified, fenced, attempts, errors.
### 5 Controller-initiated SAFE (tc_failed, rollback_failed)
enter_safe(): fsm=SAFE, autorate=0, txn=None first; Enforcer latched (set_rate, commit, rollback, install refused);
safe_state(); every 2 s while in SAFE re-check and re-apply until verified and on drift. No rate write after
enter_safe on any path (explicit guard after many_flows_cap and in the direction loop). safe_state event carries
`verified`. SAFE is left only by restarting the controller (= new epoch: fresh table, empty maps).
### 6 API
Intent and override responses add `enforcing` = kernel gate open, read after the write (false in SAFE: the write is
inert). /v1/health returns safe.json with `verified`. Status codes unchanged.

## Invariants (to be tested)
I1 Gate closed => no flow/device/lease element, including ones written later by any process, changes a packet's mark.
I2 Only install() opens the gate; install() runs only while holding owner.lock, and opens it only after rates verify.
I3 SAFE is reported (verified=true) only after kernel read-back of gate and both shapers.
I4 While the watchdog holds a trip, either SAFE is verified or a retry is pending; a controller never writes rates
   after its own enter_safe.
I5 At most one controller process owns the data plane; a new epoch inherits no kernel mark state.

## Atomicity boundaries
Atomic: each nft transaction (gate open/close, table create); each single qdisc change. NOT atomic: gate together with
shapers; the two shapers together; read-back vs a concurrent external writer (hence maintenance). Packets already queued
in CAKE keep their tin.
## Not covered / limitations
Restarting a killed controller is the supervisor's job (systemd Restart= in production; the lab has none), so a false
watchdog trip now leaves SAFE in force until restart instead of letting the old controller overwrite it. Hostile root
processes; reboot/power loss; lease registry file vs kernel after restart (Phase 2).

## Test changes
Tests asserting the old chain layout, the exact two-spawn safe sequence, or no-fwmark in the fallback are updated to the
new behaviour; every old assertion that still describes intended behaviour is kept. The fake kernel learns the gate.

## Acceptance (fixed before implementation)
U: unit tests for I2-I5, D2-D7, each failing on the base.
K (disposable guest, real kernel, script written by the supervisor, not the implementer):
 K1 IPv4+IPv6: gate closed => marked call, device override and lease are Best Effort, including writes after closing.
 K2 8 s of concurrent nft element writes and tc changes while safe_state/enforce_safe runs: final read-back verified,
    still verified 5 s after the writers stop; call stays Best Effort.
 K3 SIGKILL controller -> verified SAFE <= 3 s (heartbeat timeout 2 s), N>=5. SIGSTOP controller -> same, and the
    controller is dead (fenced).
 K4 watchdog started AFTER controller death -> verified SAFE; controller killed before its first beat -> verified SAFE.
 K5 shaper qdisc deleted -> SAFE restores cake with the stated options. nft table deleted -> verified with
    gate_closed. nft unusable (failing binary and library) -> verified=false, retries continue, succeeds once restored.
 K6 a command that hangs returns within its timeout; the watchdog still reaches verified SAFE or reports unverified.
 K7 new controller after SAFE: gate open, maps empty, watchdog stops maintaining and does not re-close.
 Held out: K2 with a different seed/order and K3 on IPv6 call, run once after the implementation is frozen.
No new exception to existing criteria; S4/H5, AC7 and G1-G4 are untouched.

## Revision 1 (after review REVIEW_DESIGN.md: REJECT, F1-F10; all accepted). NOT re-reviewed. Overrides text above.
F1 Order in a new epoch: acquire lock -> publish owner record -> install with gate CLOSED -> all slow setup (model,
   sentinel) -> write first heartbeat -> open gate -> main loop. Invariant: gate open => this epoch has beaten.
   A heartbeat counts only if written after the epoch began. No beat within 60 s of acquisition => trip.
F2 Owner record {epoch, pid, start_ticks}. Kill only after: read record; pidfd_open(pid); /proc/pid/stat start time
   equals start_ticks; lock still held and record unchanged; then pidfd_send_signal. Otherwise retry.
F3 EVERY SAFE mutation (watchdog, `safe` CLI, `static` CLI) is made while holding owner.lock (controller: it already
   holds it). Lock not obtainable => no mutation, report unfenced, retry. After obtaining it, re-read the record; if a
   new owner with a fresh beat holds it, drop the trip. Replaces "applied whether or not the lock was obtained".
F4 rollback() restores shaper rates and params only; the nft replay (restore_nft, test-only user) is removed.
F5 gate_closed now means: table and base chain exist with the expected 4 rules (default mark 0x2 first, vmap @gate,
   ct mark, sample bit), forward hook, and the gate map exists and is empty. A missing table is NOT safe. If wiring is
   wrong, atomically load the canonical CLOSED ruleset (destroy + create). Replaces K5's "table deleted" expectation:
   SAFE recreates the closed table, then verifies.
F6 Per device, independently: rate-only change first; on any option/kind mismatch a full `tc qdisc replace` with all
   options; if the kind cannot be replaced, delete root and add. Read-back checks rate, cake, diffserv4, flow mode,
   fwmark, ingress (download), ack-filter (upload).
F7 No helper thread. Safe-path nft/tc are direct argv children (no shell) with timeouts, killed and reaped; netlink
   keeps an absolute deadline. Order: close gate, then shapers, then content flush. K3 measures the healthy path;
   if exec cost breaks K3 the result is a failure, not a relaxed bound.
F8 install(): first transaction is destroy + create closed (closes atomically); on any later failure or ambiguous
   open, issue an independent gate close, read back, and raise stating whether closure was confirmed.
F9 Any exception from rollback() goes to enter_safe("rollback_failed") after priority is restored.
F10 safe.json carries the epoch, is invalidated before install and before any repair; no reader or watchdog treats it
   as evidence: state is always re-read from the kernel. K7 adds: health no longer reports the old verified record.
