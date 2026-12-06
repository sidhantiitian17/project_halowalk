# W30 README and requirement mapping

The [README](README.md) covers the problem, controller loop, results, testing, replay, limitations and provenance. [INDEX.md](../INDEX.md) links the new documentation.

The [full mapping](../docs/REQUIREMENTS_MAPPING.md) covers all 134 official IDs, with 55 VERIFIED, 36 PARTIAL, 42 DOCUMENTED and 1 N/A. The generator reads the final verdicts, scope and evidence classes from the [reconciled ledger](../research/requirements/REQUIREMENT_STATUS.json). It uses the official registry for requirement text and listed tests, and finds additional component-level test pointers by parsing direct imports in `tests_halo`. Every displayed requirement verdict is substantiated by the ledger. A blank evidence pointer appears as a dash.

The [image ledger](../docs/images/SOURCES.md) lists every source, run or campaign and generating function. The registered and follow-up figures use the scored JSON and per-run ledger. W23 figures use the checked-in physical and hybrid summaries. The frozen figures in the inspected registered and final guest exports matched the historical Codebase copies, so the two copied analyzer panels are labeled historical.

## Browser capture

The visualizer's pinned dependency install and production build succeeded. Vite preview failed to bind loopback with `EPERM`. Google Chrome failed during crash handler initialization and, with its test crash handler disabled, during sandbox host initialization. Playwright's Chromium headless shell failed at the same sandbox host step. The deck is linked at its title and three key slides. The evidence table has a static rendered excerpt. The visualizer uses an archived screenshot dated 2026-11-28. Live dashboard capture from the available `final-w26 S6/C3/r961` metrics and new browser screenshots of the deck, evidence report and visualizer remain unavailable in this environment.

## Verification

- `python3 scripts/check_links.py` checked 2,947 local destinations across 156 pages, including image links, with zero broken.
- The requested `python3 -m pytest tests_halo -q -k "hygiene or doc or link"` selection ran using the existing Codebase virtual environment. It reported 35 passed and 644 deselected.
- `python3 scripts/make_requirement_mapping.py --check` passed. An independent comparison matched all 134 generated IDs, statuses and evidence classes against the ledger. The five generated PNGs were byte-identical across consecutive runs. The eight PNGs and their source ledger use 884,176 bytes.
- The visualizer's generated `node_modules` and `dist` directories were removed. The worktree changes are left uncommitted.
