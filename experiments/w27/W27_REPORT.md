# W27 final-audit closeout

The rebuilt [evidence report](../../docs/evidence/EVIDENCE.md), [JSON](../../docs/evidence/evidence.json) and
[offline deck](../../docs/presentation/index.html) were generated in the existing Codebase virtual environment. The
[replay guide](../../docs/setup/REPLAY.md) verifies both outputs against [DIGESTS.sha256](../../docs/evidence/DIGESTS.sha256).
The frozen confirmatory campaign scored **228 of 228 planned runs**, with both preregistration file
hashes matching the registered prefixes. The source exports are `.orchestra/runs/vmlab/confirm2-c1`
through `confirm2-c4`. The preregistration inputs are under `.orchestra/runs/impl/confirm/`, and the
hash registration record is in `.orchestra/memory/log.jsonl` at `2026-12-02T04:43:29Z`.
[Build results and registration](../../docs/evidence/evidence.json)

CH-03 now cites the existing W26 verification test alongside the architecture and module suite, and
retains PARTIAL. For CN-04, CN-04.2, EV-03 and EV-03.2, the matrix keeps PARTIAL and grounds the
workload claim in CAKE host isolation, metered UDP admission and the observed S4 bulk floor.
Authenticated device overrides have no application-level TTL ceiling or lease quota.
[Requirement matrix](../../docs/evidence/EVIDENCE.md#pdf-requirement-traceability) · [Enforcement](../../halo/enforcer.py) · [Override API](../../halo/api.py)

## Final W26 guest follow-up

**Evidence class** emulation (disposable KVM guest). VM paths in the tables are relative to
`.orchestra/runs/vmlab/` in the original workspace and to `vmlab/` in the replay archive.

- Revision `a124901fe51e08cf46e1c5112f801540fb757d5a` comes from `final-w26/host/source_commit.txt`.
  All **10 jobs** returned zero, and all **9 scenario jobs** recorded clean guest restoration.
  Sources `final-w26/host/jobs_rc.txt` and `final-w26/out/runs.txt`.
- The user approved the stricter verifier on **2026-12-06**. It bounds the shadow check, promotes
  last-known-good on measured neutral or improved health, restores the prior policy on insufficient
  post-apply evidence or regression, and uses shielded direct apply for routine autorate.
  The approval is recorded in `.orchestra/runs/impl/PLAN.md` under W26 and in the `a124901` commit.
  [Verifier contract](../../docs/ARCHITECTURE_V2.md) · [Controller](../../halo/controller.py)
- Guest unit result **667 passed, 2 xfailed**, from `final-w26/out/unit.log`. The earlier integrated
  W24 guest result **649 passed, 2 xfailed** comes from `final-w24u/out/unit.log` at `7836872`.
  [W24 unit output](../../docs/evidence/hardware/final-w24u-unit.txt)

S6 verified rollback in **3/3** repetitions. Regression detection took **1.525–1.527 s**. Restoration
was logged as **0.000 s** at recorded precision, and kill to SAFE took **0.048–0.054 s**. Raw inputs
within each row are `meta.json`, `ctl/events.jsonl`, `watchdog_trip.json` and `safe.json`.
The [retained score extract](../../docs/evidence/hardware/final_w26_scores.txt) mirrors
`.orchestra/runs/impl/final_w26_scores.txt`. It shows an intermediate scorer invocation error followed
by the corrected S6 scores, which were checked using the existing `s6_metrics(run)`.

| Raw path | Detection (s) | Restore (s) | Kill to SAFE (s) |
| --- | ---: | ---: | ---: |
| `final-w26/cb/results/raw/S6/C3/r961` | 1.525 | 0.000 | 0.054 |
| `final-w26/cb/results/raw/S6/C3/r962` | 1.525 | 0.000 | 0.050 |
| `final-w26/cb/results/raw/S6/C3/r963` | 1.527 | 0.000 | 0.048 |

S2 post-registration follow-ups at **50→10 Mbit/s** met frozen M4 in **5/6** runs, comprising
**3/3** in `final-w22` and **2/3** in `final-w26`. The existing scorer calculated adaptation,
recovery and stability from each listed raw directory using the frozen limits in
[packet_acceptance.py](../../analysis/packet_acceptance.py) and [analyze.py](../../analysis/analyze.py).
The registered 50→10 and 100→20 decisions remain in the confirmatory section, and the 30→6
misses stay with the diagnostic and candidate cohorts. [Evidence report](../../docs/evidence/EVIDENCE.md)

| Raw path | Adaptation (s) | Recovery (s) | Changes/min | M4 |
| --- | ---: | ---: | ---: | --- |
| `final-w22/cb/results/raw/S2/C3/r947` | 1.70 | 15.51 | 0 | PASS |
| `final-w22/cb/results/raw/S2/C3/r948` | 1.80 | 3.24 | 0 | PASS |
| `final-w22/cb/results/raw/S2/C3/r949` | 1.80 | 15.51 | 0 | PASS |
| `final-w26/cb/results/raw/S2/C3/r966` | 1.90 | 2.25 | 0 | PASS |
| `final-w26/cb/results/raw/S2/C3/r967` | 1.70 | 15.31 | 0 | PASS |
| `final-w26/cb/results/raw/S2/C3/r968` | 2.40 | 1.74 | 0 | FAIL |

S1 and S4 p99 values are absolute one-way delay. The raw delay and loss inputs are `call.csv`
and `call.csv.json`. S4 also uses `meta.json`, `bulk.json` and the shaper observations for the
post-expiry window and bulk floor. The W26 S4 expiry and floor checks both passed in each trial.
[W26 score extract](../../docs/evidence/hardware/final_w26_scores.txt)

| Raw path | Whole-call p99 (ms) | Post-expiry p99 (ms) | Whole-call loss | Observed kernel expiry after grant (s) |
| --- | ---: | ---: | ---: | ---: |
| `final-w26/cb/results/raw/S4/C3/r964` | 39.6 | 22.5 | 0% | 15.054 |
| `final-w26/cb/results/raw/S4/C3/r965` | 41.5 | 18.4 | 0% | 15.035 |
| `final-w26/cb/results/raw/S1/C3/r969` | 16.7 | — | 0% | — |

## Lease timing and diagnostic switches

The pre-W24 `final-w22/cb/results/raw/S4/C3/r941/meta.json` grant receipt requests **16 s** and
reports an API interval of **15 s**. W24 restores `expires_at = granted_at + ttl` and the kernel
timeout `max(1, ttl - 1)` for creation and renewal. For TTL above **one second**, the gap is
nominally **one second** plus the delay between kernel installation and the API sampling
`granted_at` after acknowledgment. Both W26 S4 receipts in the table report an API interval of
**16 s** for a **16 s** request. [Lease implementation](../../halo/api.py) · [W24 evidence](../w25/W25_REPORT.md)

The W26 scorer correction from the prior task is visible in the rebuilt coverage panel. S4 and S4V6
each pass **6/6** across the **12** W17 trials. Their raw receipts are
`.orchestra/runs/vmlab/w17-cov/cb/results/raw/{S4,S4V6}/C3/r801` through `r806`. The
[coverage report](../../docs/evidence/EVIDENCE.md) retains both the expiry and bulk checks.

`HALO_HEUR_SIZE_ACTS` and `HALO_DEBUG_NO_CTPOLL` default off and are diagnostic switches.
Their settings are **not recorded** in the available VM export run metadata and saved environment
or launch records reviewed (`meta.json`, available env files, `mode.json`, `commands.log`,
`run.log` and `jobs.txt` under `.orchestra/runs/vmlab/`). [Controller settings](../../halo/controller.py)

The **November 29, 2026** README at `1cf7900` recorded the earlier CPU and NAT gaps.
The later guest CPU pass and physical IPv4 NAT evidence are documented in the
[evidence report](../../docs/evidence/EVIDENCE.md) and [physical trial report](../../docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md).
The current filter boundaries are in the [packet observation audit](../../docs/audits/CAPTURE_AUDIT.md).
The **December 6, 2026** USB aborts, regulatory-domain **98** deviation and `rtw89` concurrent
STA/AP failures now link from the hardware archive to the [restoration notes](../../docs/evidence/hardware/FAILURE_RESTORATION.md),
with original campaign paths and [PLAN.md source](../PLAN.md).

## Replay archive and tests

- `scripts/make_evidence_archive.sh --estimate` counted **13,743** payload members and **577,754,343 bytes**
  of payload, with a conservative upper estimate of **638,308,743 bytes** against the packet’s **2 GB**
  limit. The zstd build wrote [halo-evidence-2827efd.tar.zst](../../docs/setup/REPLAY.md) at
  **125,723,791 bytes**. Counts and size come from the script output and the archive file.
  The name uses the base HEAD `2827efd` because W27 changes are uncommitted.
  The archive SHA-256 from `sha256sum` is
  `491e7a090965c1db7c88d555d4013d73270b680516ff66eb79d9b146b8bb071e`.
- Archive selection uses referenced VM runs and the inputs required to replay the confirmatory
  inventory, plus checked-in hardware validation, preregistration inputs, the requirement registry,
  and the original registration hash record consumed by the builder. The archive excludes secret
  paths and phone/public-IP trace files. Its file manifest and checksum list record the payload.
  [Archive builder](../../scripts/evidence_archive.py)
- The documented extract-and-rebuild command verified every archived checksum and printed
  `OK` for both rebuilt outputs. The manifest path, size and digest entries also matched the
  extracted files and checksum list. The repository credential patterns found no candidates in
  the archived payload. [Replay instructions](../../docs/setup/REPLAY.md) · [Pattern scanner](../../scripts/credential_audit.py)
- Replay used the existing Codebase virtual environment. Its interpreter reported **Python 3.12.3**
  and package metadata reported **NumPy 2.5.3**, **SciPy 1.18.1**, **Matplotlib 3.11.2** and
  **pytest 9.1.1**. [Pinned Python packages](../../requirements-halo.txt)
- The full `python3 -m pytest tests_halo -q` run could not finish locally. System Python lacked
  NumPy. With the project dependencies, the sandbox denied `SO_ATTACH_FILTER` in
  `test_capture_privacy.py` and IPv4 datagram sockets in `test_collection.py`, and the
  FastAPI TestClient override test stalled. A separate baseline run from `git archive HEAD`
  reproduced those kernel failures and the stalled test. The focused evidence, deck, coverage,
  traceability, M4 diagnostics and scoring suites completed with **38 passed** from
  `test_build_evidence.py`, `test_build_deck.py`, `test_cov_evidence.py`, `test_w14_evidence.py`,
  `test_m4_diagnostics.py` and `test_score_packet.py`.
