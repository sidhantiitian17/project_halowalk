# HALO-Walk UI: explainer site and gateway dashboard

One React + TypeScript codebase, two builds:

| Build | Command | Output | What it contains |
| --- | --- | --- | --- |
| Gateway dashboard | `npm run build:router` | `../halo/ui_dist/` (committed) | The dashboard only. Served by the HALO API at `/ui/`. No videos, no 3D, no three.js (~80 KB gzipped). |
| Explainer site | `npm run build:site` | `$HALO_SITE_OUT` (default `../../halowalk-site`, outside the repository) | Scroll homepage that explains Case Study 3 end to end, plus the dashboard in recorded mode. For static hosting (e.g. GitHub Pages). |

```sh
cd ui
npm ci
python3 ../scripts/build_ui_evidence.py   # regenerate src/data/evidence.json from the repository
npm run typecheck
npm run build                             # both targets
npm run dev                               # local development (explainer + recorded dashboard)
```

## Data and honesty rules

- **Recorded numbers** (homepage and the dashboard's Recorded mode) come only from `src/data/evidence.json`, written by
  [`scripts/build_ui_evidence.py`](../scripts/build_ui_evidence.py). Every claim carries its value, unit, environment
  (emulation, native, hybrid, physical), status (registered or post-hoc), sample size, revision and source file, and the
  script fails if the quoted text is not found verbatim in that file. Recorded replays (flow table, controller events,
  capacity schedule) are copied from archived run files, with remote addresses removed.
- **Live numbers** come from the gateway API (`/v1/metrics`, plus `/v1/devices`, `/v1/flows`, `/v1/intent-events` while
  their page is open). Latency, jitter and loss are gateway-to-reflector probe values over the last 60 s, labelled as
  such. Charts cover only the time since the page was opened and draw missing samples as gaps.
- **No automatic fallback.** If the gateway does not answer, live values show n/a and the error. Recorded mode is a
  separate switch, and live and recorded values are never mixed in one card.
- Every value shows two badges: source (live or recorded) and environment. Set `VITE_HALO_ENV` at build time to label
  the live environment (default `emulation`).
- The videos are AI-generated illustrations and are labelled as such on the page; the 3D models are illustrations.

## Security

- The bearer token is kept in memory only (never in storage, URLs or cookies); reloading the page forgets it.
- The API serves the bundle with `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:;
  connect-src 'self'` and no inline script. Tests: `tests_halo/test_dashboard.py`.
- Network-supplied labels are rendered as React text only; a test rejects HTML sinks in `src/`.

## Layout

```
src/
  App.tsx            hash routing (#/ homepage, #/dashboard/<page>)
  lib/evidence.ts    typed access to the generated evidence
  lib/api.ts         live client (polling, token in memory)
  lib/intentPure.js  lease helpers shared with the Python tests
  home/              explainer homepage (chapters, interactive diagrams, 3D scenes)
  dash/              dashboard (8 pages: Overview, Link & Capacity, Queues, Devices & Fairness, Intents,
                     Classifier, Safety & Events, Experiments)
public-site/         media and models, copied only into the explainer site build
```
