# W31 implementation report

## Fix A · License audit

Registered 18 project images by exact path with their generator or source. The five README
SVGs introduced in `e63251b` contain inline project chart or schematic geometry and labels.
The original architecture SVG contains inline project diagram geometry and labels. I checked
all six for embedded or externally referenced assets and matched their content to the design
and evidence sources. The raster attributions come from the figure generator and the image
source ledger. The audit still rejects unregistered media, including a tracked SVG in the
new regression test. [Image sources](../docs/images/SOURCES.md)

Touched files are `scripts/license_audit.py` and `tests_halo/test_w14_evidence.py`.

## Fix B · Submission ZIP

The script checks Git status for staged, unstaged and untracked changes. It archives the
current commit under `halo-walk/` and writes the archive and its SHA-256 file in `dist/`.
The checkout uses the root `INDEX.md` as its submission index.

Touched files are `scripts/make_submission_zip.sh`, `docs/setup/SETUP.md` and the archive
entry in `INDEX.md`.

## Fix C · Override and policy authorization

- Override TTL is 1–7200 seconds. Renewal replaces the expiry with a new TTL interval.
  Successful override renewals share the existing 0.5-second action gap per principal.
- Leases and priority overrides share a lock and the default limits of one grant per
  principal and two concurrent grants overall. Call, gaming and streaming overrides
  consume a priority slot. In named mode, admission involving a priority override
  reserves the existing lease-meter rates per grant and checks the sum against each
  current CAKE Voice threshold. Tests check equality and rejection just below the
  boundary in both directions. The reservation is evaluated at admission. CAKE
  continues to schedule the tins and the existing meters continue to apply to lease boosts.
- Named callers get HTTP 409 when a target device or flow is covered by a different
  principal's active lease. Device-wide Bulk demotion requires the caller's own lease or
  an admin principal. Only admins can submit global policy when multiple distinct
  principals are configured. Single-token operator access and the synchronous override
  path are preserved. [Configuration and limits](../docs/ARCHITECTURE_V2.md#override-and-policy-authorization)
- Device mark replacement uses one atomic nftables batch. A failed registry write
  removes a new mark or restores the previous mark with its remaining TTL.

Touched files are `halo/api.py`, `halo/policy.py`, `halo/enforcer.py`,
`tests_halo/test_m4_api.py`, `.env.example`, `docs/ARCHITECTURE_V2.md`,
`docs/limitations/LIMITATIONS.md`, `README.md` and the limitations paragraph in `INDEX.md`.

## Fix D · Probe reply parsing

The Python prober drops datagrams whose length differs from the 24-byte reply format.
It catches `struct.error` during reply and ancillary timestamp decoding before removing
a pending probe. A socket-free unit test checks that three malformed replies are
discarded and that the subsequent valid reply consumes the pending probe.

Touched files are `halo/controller.py` and `tests_halo/test_probe_gov.py`.

## Verification

- `make`, `git diff --check`, shell syntax validation, the license audit with the requested
  Codebase virtualenv, and the local link check passed. The direct policy, media audit and
  probe parser test selection passed all 51 tests.
- A temporary Git repository verified ZIP contents, prefix, filename, checksum,
  reproducibility, and rejection of untracked, unstaged and staged changes. The script
  also refused the dirty submission checkout.
- The requested `~/halowalk/Codebase/.venv/bin/python3 -m pytest tests_halo -q` was interrupted
  after stalling in Starlette TestClient's AnyIO thread portal. A focused trace showed
  the test thread waiting for the portal while the event loop sat in the selector.
  A direct check confirmed that an AF_UNIX
  socketpair send returns `EPERM` in this sandbox.
- A diagnostic suite run used an in-process ASGI transport with inline sync dispatch
  for HTTP tests. It reported **662 passed, 1 skipped, 1 xfailed, 6 failed and 26 setup
  errors** after building the native library. An untouched `292ff9f` checkout with the
  same adapter reported **644 passed, 1 skipped, 1 xfailed, 7 failed and 26 setup
  errors**. The only removed failure was the specified license audit. All 32 remaining
  failure and error IDs matched the baseline.

| Sandbox denial | Affected tests |
| --- | --- |
| `setsockopt(SO_ATTACH_FILTER)` returns `EPERM` | 14 capture-privacy cases fail during setup |
| `socket(AF_INET, ...)` returns `EPERM` | 3 collection tests, 2 HTTP override-client tests, 1 UDP prober wire test, and 12 sentinel reflector setup cases |

Changes are uncommitted.
