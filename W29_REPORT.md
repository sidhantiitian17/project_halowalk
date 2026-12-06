# W29 consolidation report

The standalone source and documentation are assembled in the submission workspace. The [master index](INDEX.md) maps the implementation, architecture, requirements, results, setup, replay and presentation. The [manifest](provenance/manifest.json) records packaged file hashes and sources, and [provenance](PROVENANCE.md) records the exclusions and redactions.

## Packaging

- The six implementation and test directories came from `v4-submission` at commit `f0749ea06d567d5335a787ddba547a3f2d8155bc`. A byte comparison verified the tagged files. The three supplemental cake-autorate diagrams came from the pinned upstream revision.
- The runtime uses `halo/`, `hw/`, `rig/`, `scenarios/` and `analysis/`. The current demo and audit entry points are in `scripts/`. The frozen code’s documentation citation still resolves at `docs/ARCHITECTURE_V2.md`. The license audit script now inventories the shipped model and assets, and uses the relocated audit path. The original v1 runner remains as a source-inspection fixture.
- The submission has two UIs. The live dashboard is served by the HALO API. The React/TypeScript visualizer ships as source with its lockfile. The current presentation is the offline HTML.
- The submission includes the final audits, requirement matrix, release checksums, score extracts, W15–W28 campaign material where available, and selected earlier design and failure records. The official PDF is cited by title and hash. The standalone repository omits legacy runtime/data, raw runs, generated dependencies, orchestrator internals and old binaries.

## Requirement reconciliation and privacy

The [requirement ledger](research/requirements/REQUIREMENT_STATUS.md) covers all **134 IDs**, with **55 VERIFIED, 36 PARTIAL, 42 DOCUMENTED and 1 N/A**. It explains **102 normalized changes** from the stored memory assessment and records differences between the two audits. Corrections at W28 were checked against the final code, scope and evidence. The source memory check returned zero integrity errors and three staleness messages, concerning the license notice, README and code changes since `d62c403`.

The [redaction inventory](PROVENANCE.md#redactions) gives the counts, including the personal device addresses and SSH path references removed from history. The frozen source retains one venue SSID occurrence, two Termux-account occurrences and older local path examples. Those are listed by file in provenance.

## Verification

- **Source and links.** All 144 tagged files under the six frozen directories matched byte for byte. The final checker reported **713 local links across 153 pages, 0 broken**. The manifest covers **359 shipped files**.
- **Build and demo.** The native sentinel compiled with `make`, the current demo dry run exited zero and the visualizer production build succeeded with its pinned local dependencies. Vite reported a large JavaScript chunk.
- **Replay.** The published commands verified the archive and its member checksums, reproduced both frozen output hashes, and rescored both W23 hardware campaigns without report diffs after the documented normalization. The physical stage was COMPLETE. The hybrid stage retained its expected INCOMPLETE verdict.
- **Full suite in the sandbox.** The specified Codebase venv collected 677 cases. Fourteen capture cases errored with `EPERM` on `SO_ATTACH_FILTER`. Three collection cases failed because the sandbox denied UDP socket creation, including in the eight generator subprocesses. The first FastAPI TestClient request then stalled in the AnyIO blocking portal. A minimal AnyIO program reproduced the hang, and direct socket probes confirmed `EPERM` on IPv4 UDP/TCP creation and on writing to an AF_UNIX socket pair.
- **Sandbox-compatible test pass.** A rerun in a clean copy produced **568 passed, 17 skipped, 1 failed and 91 deselected**. Deselections covered 14 BPF cases, seven UDP/TCP cases and 70 TestClient cases. The skips covered the absent legacy model and the optional native sentinel, which was compiled separately. The one failure was the frozen generic entropy scanner. Its 386 findings were 384 npm integrity matches and two references to the old deck filename. The visualizer lockfile matched its source byte for byte. The tagged credential pattern checks found zero candidate locations across the packaged files.

Hardware trial replays use the sanitized inputs in the Release archive. Exact report replay needs the existing W28 Release archive plus the original tagged Codebase inputs. The archive is ready for the orchestrator to attach. Git initialization, commit and push are the orchestrator’s steps.
