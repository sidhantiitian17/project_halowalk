# Third-Party Licenses

| Component | License | Notes |
|---|---|---|
| Linux kernel (CAKE, NetEm qdiscs) | GPLv2 | Used via `tc`/`iproute2` CLI; no kernel source modified beyond enabling existing config options |
| iproute2 | GPLv2 | System package, used as-is |
| cake-autorate v3.2.2 (495038f) | GPL-2.0 | Unmodified C2U baseline in `rig/vendor/cake-autorate/`. See [upstream licence](rig/vendor/cake-autorate/LICENCE.md) and [source provenance](rig/vendor/cake-autorate/VENDORED_FROM.txt). |
| XGBoost | Apache-2.0 | `pip install xgboost`. The inspected CPU-only wheel uses the same license. |
| scikit-learn | BSD-3-Clause | `pip install scikit-learn` |
| pandas | BSD-3-Clause | `pip install pandas` |
| numpy | BSD-3-Clause | `pip install numpy`. Its wheel metadata also lists licenses for bundled components. |
| FastAPI | MIT | `pip install fastapi` |
| Laya | Apache-2.0 | Client-side only (`client/laya_intent/`, pinned `laya==0.5.12` in `client/requirements-laya-client.txt`); never on the gateway. Code license from PyPI metadata (checked 2026-12-07). |
| Laya model weights (convaiinnovations/laya, laya-multilingual, laya-typed-decisions) | Apache-2.0 per Hugging Face model card metadata | Downloaded by laya at first use, never committed. Cards read via the Hugging Face API on 2026-12-07 (`license: apache-2.0`). The 0.8B reader checkpoint that `laya.Agent()` loads by default was not individually identified: unverified, check its model card (the Qwen/Qwen3.5-0.8B and nandakishorm/vega-U cards also read `apache-2.0`). |
| PyTorch | BSD-3-Clause | CPU-only build, dependency of Laya |
| scapy | GPLv2 | `pip install scapy`, used for packet feature extraction |
| Chart.js | MIT | Loaded via CDN in dashboard HTML |
| IBM Plex Sans and Mono | OFL-1.1 | The legacy dashboard and report fetch the fonts from Google Fonts at runtime. |
| iperf3 | BSD-3-Clause (variant) | System package, used as traffic generator/measurement tool |
| nftables (nft) | GPLv2 | System package, used as-is by `halo/enforcer.py` for flow/device marks and intent sets |
| Prometheus | Apache 2.0 | `/metrics` uses the Prometheus text exposition format; server is optional and not redistributed |
| Grafana | AGPLv3 | Optional dashboard for the Prometheus metrics; not redistributed |
| irtt | GPLv2 | Optional isochronous round-trip measurement tool; not redistributed |
| pytest | MIT | Test runner (`tests_halo/`) |
| Hypothesis | MPL-2.0 | Property-based tests (`tests_halo/`) |

## Added for HALO-Walk (analysis, API runtime, emulation platform)

| Component | License | Notes |
|---|---|---|
| matplotlib | Matplotlib License (PSF-based, BSD-compatible) | Figures in `analysis/analyze.py`; not redistributed |
| SciPy | BSD-3-Clause | Mann-Whitney U in `analysis/analyze.py` |
| Uvicorn | BSD-3-Clause | ASGI server for `halo/api.py` |
| pydantic | MIT | FastAPI dependency |
| Starlette | BSD-3-Clause | FastAPI dependency |
| qrcode-generator 1.4.4 | MIT | Kazuhiko Arase; Wi-Fi QR SVG generator in `ui/src/dash/GatewayPage.tsx` |
| QEMU | GPLv2 | Software-emulated VM used to run the evidence matrix; system package, not redistributed |
| conntrack-tools | GPLv2 | `conntrack -L` flow accounting in `halo/controller.py`; system package |
| Ubuntu linux-image / linux-modules-extra 6.8.0-149 | GPLv2 | Kernel with sch_cake / sch_netem / act_ctinfo used inside the VM; downloaded from the Ubuntu archive, not redistributed |

HALO-Walk DATAGEN traffic is generated synthetically by `halo/gen.py`. The
[license audit](docs/audits/LICENSE_AUDIT.md) records the dependency and media inventory and the
provenance available for lab evidence. The submission evidence archive excludes
`classifier/training_data.csv`, whose per-capture provenance is undocumented.

The [credential audit](docs/audits/CREDENTIAL_AUDIT.md) reports the matches and detection limits
of the repository pattern scan. The `HALO_API_TOKEN` value in `.env.example` is a fictitious example.

## Dashboard and explainer site (`ui/`)

The `ui/` app uses React, React DOM, Three.js, React Three Fiber and Drei (runtime) and Vite, Tailwind CSS, TypeScript
and Vitest (build only), all under the MIT license (TypeScript: Apache-2.0). The package lock records the exact
dependency tree. The gateway bundle in `halo/ui_dist/` contains React, React DOM and `qrcode-generator` 1.4.4 (MIT, Kazuhiko Arase); their license notices
are kept in the bundle by the build. No fonts are embedded (system fonts only).

Media used only by the explainer site (`ui/public-site/`):

- `media/*.mp4` and their poster frames: AI-generated illustrations made by the team with Google Flow (Gemini Omni).
  The generator's corner mark was covered with a background-coloured patch (ffmpeg overlay); every video is labelled on
  the page as an AI-generated illustration and is not
  evidence. Use is subject to Google's generative AI terms for the account that generated them.
- `models/router.glb`, `models/tv.glb`, `models/gaming-pc.glb`: AI-generated 3D models made by the team with Google
  Gemini. They are illustrations, not evidence. Use is subject to Google's generative AI terms for the account that
  generated them.

[UI package manifest](ui/package.json) · [Dependency lock](ui/package-lock.json)

### Unified dashboard artwork

The Earth background and the four holographic intro layers were supplied with the user's unified frontend handoff (`8d005c2`). The source files are under `ui/src/assets/`. The router build copies the same image bytes to `halo/ui_dist/assets/` using Vite's content-hashed names. The handoff did not identify an upstream creator or provide separate license metadata for these images.

| Asset | Redistribution record |
| --- | --- |
| `ui/src/assets/earth-bg.jpg` | source and licence pending user confirmation |
| `ui/src/assets/loading/01-outer-frame.png` | source and licence pending user confirmation |
| `ui/src/assets/loading/02-internal-elements.png` | source and licence pending user confirmation |
| `ui/src/assets/loading/03-secondary-circles.png` | source and licence pending user confirmation |
| `ui/src/assets/loading/04-central-module.png` | source and licence pending user confirmation |
