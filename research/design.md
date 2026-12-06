# Presentation, visualizer, dashboard and demo memory

The official PDF requires a dashboard (CS3-DL-03), architecture diagram (DL-06), setup guide (DL-07), scripted demo (DL-08) and limitations (DL-09). It does not mention slides, video or 3D.

## Approved decisions
None recorded. No design system, brand constraints, visual references or narrative have been approved by the user.

## Rules
- Label every visual as **live telemetry**, **recorded replay** or **illustrative**.
- Every number on a slide or screen cites a record or evidence file; label emulation.
- Tata Elxsi / TELIPORT assets: usage permission not established (CS3-CN-06.2).

## Current assets (2026-11-29, not visually reviewed in this setup)
- Deck: the earlier project deck (Teliport S4 Case Study 3 pptx, not included in this repository), 18 slides (10 main, 7 annexures plus cover); text in `sources/deck_text.txt`. Feedback notes report truncated text on slides (not re-checked).
- Visualizer: `halowalk-visualizer/` (React 19, three, react-three-fiber), single `src/App.tsx`, procedural animation, no fetch/WebSocket found. Not a Git repository. Treat as illustrative.
- Figures: `Codebase/results/figs/`, `docs/architecture.*` (v1).

## Narrative, slide plan, 3D interactions, dashboard telemetry contract, rejected design alternatives
Not yet defined.

## Telemetry available today
`/metrics`: `halo_shaper_rate_mbit`, per-tin `sent_bytes, backlog_bytes, drops, ecn_mark, peak_delay_us, avg_delay_us`. No jitter, loss or fairness series. Controller `telemetry.csv`: 10 Hz rates, capacity, delay, state.
