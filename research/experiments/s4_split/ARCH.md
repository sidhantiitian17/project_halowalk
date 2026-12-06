# Architecture reconsideration after two design rejections (2026-11-29). PROPOSAL: not reviewed, not approved, no code.
## Root cause (supervisor's reading of both reviews and R1-R6)
| Cause | Findings |
|---|---|
| Truth held twice (kernel and a file or a cached belief), kept in step by compensating code | R4 R5 R6; rev1 3 5; rev2 1 4 5 |
| Several writers, nothing stops a write after SAFE | rev1 1; SAFE-RACE |
| Success published without read-back | rev2 1 2 |
| Rules spread over per-flow rewrites and timers | R2 R3; rev1 2 4 6; rev2 6 |
Patching DESIGN2 would add more compensating code to the first three causes.
## Alternatives
| Option | Verdict |
|---|---|
| A Amend DESIGN2 again | Rejected: user instruction; same causes remain. |
| B Single writer process; API sends intents over a socket | Removes the races but moves override apply behind controller liveness and the M10 latency path; large rewrite. Not preferred. |
| C Kernel-authoritative state plus a kernel enable gate | Preferred. Mechanisms checked in the guest (poc2.log). |
| D eBPF classifier with generation counters | Rejected: new infrastructure. |
## C in four rules
1. Enable gate: all mark rules live in chain `marks`, reached only through `map gate { 0x2 : jump marks }`. SAFE empties
   the gate; only controller start creates it. Writes made after SAFE are inert (poc2, IPv4 and IPv6, flow, device,
   lease, hold). Does not cover shaper rates.
2. A lease IS the kernel element: owner stored as element comment with the timeout (poc2: survives atomic renewal).
   Ownership, overlap and quota checks read the kernel; one nft transaction per request, so no rollback path. Registry
   file becomes a descriptive record that decides nothing. Owner strings must be validated before entering nft text.
3. Download hold map as in DESIGN2 section 1 (poc.log); controller reads it back each tick and reports what it read.
4. SAFE and rate changes report success only after read-back (gate empty, both rates); otherwise stay armed and retry.
## Closes / does not close
Closes by construction: R4 R5 R6, SAFE-RACE for marks and leases, rev2 4. Still needs work: shaper apply/read-back
deadline (M4 path), SAFE retry design, separate cap timers, flows noted in rev2 6 and 8.
## Unverified
Comments on interval-free sets under many elements; watchdog fast path with the gate; override latency with the gate;
call quality of anything above. Existing tests that pin the flush list and chain layout would change.
## Proposed order
(1) safety foundation: gate + verified SAFE (brings the tracked SAFE-RACE first, because the rest rests on it);
(2) leases on kernel state; (3) policy and download hold. Each with repro tests, one implementation, fresh code review,
guest check. Both design review rounds for the old task are used.
