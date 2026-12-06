# W17 coverage handoff

W17 adds rollback telemetry, a registered guest panel and source and repository audits. The held-out panel has 114 jobs with six repetitions per cell at 801–806. Guest results are pending. The existing benchmark results remain in the archived confirmatory matrix. [Frozen plan](../../analysis/plans/cov_v1.json) · [Guest job list](../../scenarios/cov_guest.jobs)

## Records previously marked PARTIAL

| Record | Change and evidence | Scope or remaining gap |
| --- | --- | --- |
| CS3-BG-04 | S4/S4N C3 compares work-call protection under load and checks the leased bulk floor. S1 and S9 contribute call and transfer endpoints. | Scenario coverage remains limited to the registered workloads. |
| CS3-CH-01 | S1/S3/S9 C3 versus C1 application panel, S6 recovery and the four-rate estimator panel. | Header-only capture remains open. |
| CS3-CH-01.2 | The offline classifier archive and S1/S3/S5 C4 versus C3 call and gaming QoE evidence. | The live gate covers call and game outcomes. Broad live class accuracy remains open. |
| CS3-CH-01.3 | Generated capture audit inspects NFLOG, the mirror, the classifier parser and the C sentinel. | Fixed bounds can copy beyond short headers. The classifier uses metadata. |
| CS3-CH-01.4 | EST10/20/50/100 C2 uses the registered M5 error calculation and the 10% median limit. | All four current rate cells require measurements. |
| CS3-CH-01.7 | S1/S3/S9 C3 versus C1 has per-application endpoints and signed paired intervals. S6 checks rollback. | The application panel measures the combined policy effect. |
| CS3-CH-02 | S4/S4N C3 uses the same pre-kill call window. S4 checks admission, expiry and the bulk floor. | Household-wide fairness remains open. |
| CS3-CH-02.2 | S4/S4N C3 separates lease contribution from the active heuristic using paired p99 and loss. | Pending a complete paired guest panel. |
| CS3-CH-02.3 | S4/S4V6 C3 tests the M7 bulk floor during a lease. | Broader household allocation is unmeasured. |
| CS3-CH-05 | S1/S3/S5 C4 versus C3 scores the original three-scenario M9 gate. | The claim of live ML benefit requires the gate to select ML. |
| CS3-CH-05.1 | The same M9 panel gives C4 a deterministic C3 control in every scenario. | A complete gate evaluates the comparison regardless of which arm it selects. |
| CS3-CH-05.2 | M9 compares added p99 across the registered call and game workloads. | Model improvement remains pending. |
| CS3-CN-03 | S4/S5 and S4V6/S5V6 exercise matching control families alongside the IPv4 and routed IPv6 traffic archives. | Other control paths have narrower parity evidence. |
| CS3-CN-03.2 | S4V6 records IPv6 admission, kernel presence, expiry and traffic. S5V6 records IPv6 override timing and the device mark. | Pending verification in the routed IPv6 guest. |
| CS3-CN-04 | S6 and S4 guest paths plus mocked shaper and marking failures from existing unit tests. | Additional fault evidence is unit-level. |
| CS3-CN-04.2 | S4/S4V6 keeps the M7 bulk progress check during the lease. S9 applies its registered transfer guardrails. | Other sustained low-priority workloads remain open. |
| CS3-CN-05 | Archived confidence snapshots plus current S5 C3 override evidence. | The current timing and prior classification must be observed. |
| CS3-CN-05.2 | S5 C3 measures synchronized POST-to-kernel-write latency with the enforcing receipt, device map and prior call confidence. | A timing result alone cannot establish that the flow was misclassified. |
| CS3-CN-07 | One command rebuilds both evidence files from raw exports and compares SHA-256 digests. | Local evidence replay covers the archived inputs. Independent guest replay remains pending. |
| CS3-CN-09 | Added a generated credential scan report for the worktree, index and locally available history. | Detection is bounded by the documented patterns. |
| CS3-CN-09.1 | The scanner enumerates all locally available commit trees, including dangling commits, and scans index, commit and tag metadata. | External repositories and encoded credentials are outside the demonstrated scope. |
| CS3-CN-10 | S4 lease bounds, S6 rollback and watchdog SAFE, plus existing mocked enforcement fault tests. | No new guest fault modes are claimed. |
| CS3-CN-10.1 | Existing SAFE deadline, hung nftables and shaper repair fixtures supplement S4 and S6. | Fixture evidence covers only the injected faults. |
| CS3-CN-10.2 | The controller emits detection, rollback, verified destination and timing. The dashboard presents the outcome. S6 exports the authenticated API response before controller kill and the scorer matches the complete event. | Pending all six registered S6 C3 runs. |
| CS3-DL-01 | Offline classification evidence and the four-rate M5 C2 panel. | Live estimation coverage is pending. |

## Records previously marked DOCUMENTED

The decisions below refer to the official PDF page and subclause recorded in the [audit registry](../../analysis/plans/documented_audit.json). The evidence generator checks the PDF digest and consumes those decisions. A static audit can support a source or artifact constraint. CH-03 requires implemented modules and executed tests.

| Record | PDF form | Change or evidence |
| --- | --- | --- |
| CS3-BG-05.1 | Documentation | The subclause calls for openly documented interfaces. The architecture and setup describe Linux CAKE, nftables and the HTTP API. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) · [SETUP.md](../../docs/setup/SETUP.md) |
| CS3-BG-06 | Documentation | The PDF asks for a description of the security, performance, hardware and operational boundaries. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-BG-06.1 | Documentation | The PDF asks for a description of the LAN API, authorization and deployment security boundary. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-BG-06.2 | Documentation | The PDF asks for a description of the CPU, overhead, latency and throughput measurement scope. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-BG-06.3 | Documentation | The PDF asks for a description of the hardware, Wi-Fi and access-link boundary. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-BG-06.4 | Documentation | The PDF asks for a description of provisioning, recovery and operational responsibilities. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-CH-03 | Implementation and tests | The PDF requires independently testable modules. Separate module suites exercise the controller, estimator, classifier, enforcement, API and watchdog with stubs. Isolated tests demonstrate module behavior within the stated fixtures, with broader coverage tracked by the module and guest evidence. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) · `tests_halo` |
| CS3-CH-04 | Documentation | The PDF asks the team to define the contracts of each module. The module contract table records them. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-CH-04.1 | Documentation | The PDF asks the team to define module inputs. The module contract table records them. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-CH-04.2 | Documentation | The PDF asks the team to define module outputs. The module contract table records them. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-CH-04.3 | Documentation | The PDF asks the team to define states and transitions. The module contract table records them. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-CH-04.4 | Documentation | The PDF asks the team to define failure handling. The module contract table records them. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-CH-04.5 | Documentation | The PDF asks the team to define success conditions and links to measured criteria. The module contract table records them. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-CN-01 | Static audit | The prohibition calls for implementation inspection. The active HALO observation path parses headers and metadata and contains no application decryption. The bounded-copy privacy gap is tracked under CH-01.3. [CAPTURE_AUDIT.md](../../docs/audits/CAPTURE_AUDIT.md) · [capture_audit.py](../../scripts/capture_audit.py) |
| CS3-CN-06 | Static audit | The PDF requires notices and redistribution compliance. The redistribution inventory records licenses and provenance for the checked artifacts. The legacy training CSV lacks a per-capture provenance manifest. `THIRD_PARTY_LICENSES.md` · [LICENSE_AUDIT.md](../../docs/audits/LICENSE_AUDIT.md) |
| CS3-CN-06.1 | Documentation | The subclause explicitly asks for published third-party license notices. `THIRD_PARTY_LICENSES.md` |
| CS3-CN-06.2 | Static audit | The license and provenance audit is the evidence for the redistribution constraint. It records the missing per-capture provenance for the legacy training CSV. [LICENSE_AUDIT.md](../../docs/audits/LICENSE_AUDIT.md) · [license_audit.py](../../scripts/license_audit.py) |
| CS3-CN-08 | Documentation | The PDF asks the report to label and explain the emulation and describe the hardware boundary. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) · [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-CN-09.2 | Static audit | This requires inspecting the distributed example. The token values are explicitly marked as fictitious in the file. `.env.example` |
| CS3-DL-06 | Documentation | The requested diagram shows devices, edge, network, data, analytics and the browser UI. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-DL-06.1 | Documentation | The requested diagram shows household clients and the LAN switch. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-DL-06.2 | Documentation | The requested diagram shows the gateway controller and shapers. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-DL-06.3 | Documentation | The requested diagram shows the modem, ISP and WAN endpoints. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-DL-06.4 | Documentation | The requested diagram shows raw exports and live metric snapshots. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-DL-06.5 | Documentation | The requested diagram shows the offline analysis pipeline. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-DL-06.6 | Documentation | The requested diagram shows the browser dashboard and its API. [ARCHITECTURE_V2.md](../../docs/ARCHITECTURE_V2.md) |
| CS3-DL-07 | Documentation | The PDF asks the setup guide to cover prerequisites, versions, commands, configuration and verification. [SETUP.md](../../docs/setup/SETUP.md) · `VERSIONS.lock` · `requirements-halo.txt` |
| CS3-DL-07.1 | Documentation | The PDF asks the setup guide to cover Linux, kernel modules and Python prerequisites. [SETUP.md](../../docs/setup/SETUP.md) |
| CS3-DL-07.2 | Documentation | The PDF asks the setup guide to cover exact versions of the recorded guest tooling and Python dependencies. [SETUP.md](../../docs/setup/SETUP.md) · `VERSIONS.lock` · `requirements-halo.txt` |
| CS3-DL-07.3 | Documentation | The PDF asks the setup guide to cover setup, build, run and demonstration commands. [SETUP.md](../../docs/setup/SETUP.md) |
| CS3-DL-07.4 | Documentation | The PDF asks the setup guide to cover link, API and controller configuration. [SETUP.md](../../docs/setup/SETUP.md) |
| CS3-DL-07.5 | Documentation | The PDF asks the setup guide to cover tests and expected verification results. [SETUP.md](../../docs/setup/SETUP.md) |
| CS3-DL-09 | Documentation | The PDF asks the limitations section to explain hardware, certification, deployment scale and proprietary integration. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-DL-09.1 | Documentation | The PDF asks the limitations section to explain OpenWrt targets, physical access links and Wi-Fi hardware. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-DL-09.2 | Documentation | The PDF asks the limitations section to explain device certification and product qualification. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-DL-09.3 | Documentation | The PDF asks the limitations section to explain flow-churn, saturation and household scale testing. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |
| CS3-DL-09.4 | Documentation | The PDF asks the limitations section to explain ISP provisioning and operational integration. [LIMITATIONS.md](../../docs/limitations/LIMITATIONS.md) |

## Evidence and verification

- The [credential audit](../../docs/audits/CREDENTIAL_AUDIT.md) has counts and redacted results. The [packet observation audit](../../docs/audits/CAPTURE_AUDIT.md) records where fixed-length copies can include payload bytes.
- The reused unit cases exercise rollback read-back and rollback exceptions, a failed CAKE replacement, failed gate verification, a hung nftables command and an exhausted SAFE attempt deadline. They use simulated command results. [Enforcement tests](../../tests_halo/test_m6_enforcer.py) · [SAFE tests](../../tests_halo/test_safe_state.py)
- The existing `vmlab.sh` packages Git-listed paths. Include the new W17 files when preparing the guest payload. Keep the W17 guest export under `<runs>/w17-cov/cb/results/raw` with the runner's return codes and source receipt. The evidence build reads it separately from the archived confirmatory chunks.
- Run the command below from the worktree root using the HALO analysis environment. The reference [digests](../../docs/evidence/w17_digests.json) correspond to the archive available before W17 guest collection. The same command accepts `--digests` for another reference manifest and `--record` to write a manifest for a new export. Both digests must match for the command to exit zero.

```sh
python3 -m analysis.reproduce_evidence --runs "$HOME/halowalk/.orchestra/runs/vmlab"
```

## Test results

- `make` rebuilt the native sentinel. Dashboard JavaScript syntax, job-list regeneration and the 62-record handoff mapping checks passed.
- The sandbox-compatible pytest selection passed 337 tests with one expected failure. The selection omitted nine modules containing socket or TestClient calls and three TestClient cases in the realtime suite. It includes the W17 regressions and the existing mocked enforcement and SAFE cases.
- The full `python3 -m pytest tests_halo -q` run used the existing Codebase virtual environment. Loopback socket operations returned `EPERM` and the run stalled in the TestClient portal. The full suite remains unverified in this sandbox.
- Both rebuilt evidence files matched the reference digests. The archived rebuild reports 37 mandatory records verified in emulation, 26 partial and 36 documented. CH-03 moved from documented to partial after reviewing the PDF clause. The W17 guest panel and independent review are pending.
