Independent implementation review (the only one). Read-only; do not edit; do not delegate; you did not write this code.
Files: ./halo.diff (base->candidate), ./src (candidate), ./DESIGN.md ("Revision 1" at the end overrides), ./REVIEW_DESIGN.md
(ten design findings F1-F10), ./tests, ./oldtests.diff (changes to pre-existing tests), ./ktest.py (real-kernel cases run in
a KVM guest). Home-gateway QoS: nftables marks -> CAKE fwmark tins; watchdog fences a stale controller and enforces SAFE.
Measured on the frozen candidate: 347 unit pass 1 xfail (host and guest); kernel 79/79 + held-out 18/18; kill-to-safe
<= 3 s; controller CPU 0.3 %. After repair 1: owner.lock 0600, health booleans only and rate limited, 4 s attempt deadline,
run() leaves shutdown to close().
Tasks: (1) for EACH of F1..F10 say CLOSED / PARTLY / OPEN with file:function evidence; (2) report concrete new defects the
change introduces (concurrency, kill safety, false SAFE success, stale success, unbounded execution, restart/recovery,
rollback, anything that disables protection or kills a healthy controller in normal operation); (3) say whether any changed
old test assertion was weakened, and whether any test or kernel check passes vacuously. For each defect: id, severity
(blocker/major/minor), failing interleaving or input, minimal fix. Do not report style. Lease/policy redesign is a later
phase. Under 1100 words. End with VERDICT: APPROVE, APPROVE_WITH_CHANGES or REJECT.
