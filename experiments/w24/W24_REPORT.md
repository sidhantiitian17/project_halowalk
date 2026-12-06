# W24 unit suite repair

Base revision `c661358` on `impl/w22-wifi`. The worktree edits are uncommitted.

## Changes

- Lease grants and renewals report and store `expires_at = granted_at + ttl`. The kernel still receives `lease_timeout(ttl)`, or `max(1, ttl - 1)` seconds for an integer TTL. The API field descriptions document both values. W20 covers requested deadlines, persisted renewal, and the effective timeout on the MAC, IPv4, and IPv6 elements.
- The live runner's order is monitor creation, marking table creation and ownership verification, product counter installation and ownership verification, then controller launch. The W20 fake now returns the W23b `nft -e -a` handle echo and checks both journaled handles at launch. It retains the forwarding rule assertions and verifies that rollback clears both tables and the journal.
- The Wi-Fi access point reads the station MAC from the runner's link data. The existing fake link data supplies the address during the uplink-loss test.
- Both USB abort cases in the supplied guest log stopped at `physical: missing required command iw` before reaching the abort checks. The W23 fake now supplies command discovery for `iw`, `ping`, `curl`, and `getent`, and clears `SUDO_USER` to fix the expected activation command. The assertions still cover the abort reason, absence of measured traffic, restoration order, regulatory-domain reset, and byte accounting.

## Verification

The guest baseline recorded 6 failures, 643 passes, and 2 expected failures. The W24 checks used `~/halowalk/Codebase/.venv` and kept temporary files inside the worktree.

| Check | Result |
| --- | --- |
| `python3 -m pytest tests_halo -q`, standard environment | Interrupted after socket permission errors and an asyncio stall |
| `python3 -m pytest tests_halo -q`, with `SUDO_USER` unset and `iw` absent from `PATH` | Interrupted with the same symptoms |
| Focused hardware and W20 tests, with `SUDO_USER` unset and `iw` absent | 11 passed directly |
| Focused checks including the original dashboard test, with `SUDO_USER` unset and `iw` absent | 12 passed with diagnostic event-loop polling |
| Full-suite diagnostic with `SUDO_USER` unset and `iw` absent | 613 passed, 16 skipped, 2 xfailed, 6 failed, 14 errors |
| `git diff --check` | Passed |

The sandbox returned `EPERM` on Unix socket sends, including the wakeup used by asyncio's test-client thread. The diagnostic invocation capped epoll waits at 10 ms within the pytest process so the event loop could process queued callbacks. All six packet regressions passed. The diagnostic's remaining failures and errors came from denied socket creation or `SO_ATTACH_FILTER`. Full-suite verification in the disposable guest and independent review are pending.
