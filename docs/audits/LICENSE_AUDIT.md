# Third-party license audit

Scope covers the tracked HALO-Walk worktree, the pinned Python requirements and the distribution metadata of the inspected project environment. Python packages and system tools are installed separately.

## Pinned Python dependencies

Every pin in [requirements-halo.txt](../../requirements-halo.txt) has a license entry in [THIRD_PARTY_LICENSES.md](../../THIRD_PARTY_LICENSES.md). Wheel metadata can list additional licenses for components bundled with a distribution.

| Dependency | Pinned version | Project license in notices | Installed distribution and version |
|---|---|---|---|
| fastapi | 0.163.1 | MIT | fastapi 0.163.1 |
| hypothesis | 6.170.15 | MPL-2.0 | hypothesis 6.170.15 |
| matplotlib | 3.11.2 | Matplotlib License (PSF-based, BSD-compatible) | matplotlib 3.11.2 |
| numpy | 2.5.3 | BSD-3-Clause | numpy 2.5.3 |
| pandas | 3.0.5 | BSD-3-Clause | pandas 3.0.5 |
| pydantic | 2.13.5 | MIT | pydantic 2.13.5 |
| pytest | 9.1.1 | MIT | pytest 9.1.1 |
| scikit-learn | 1.9.1 | BSD-3-Clause | scikit-learn 1.9.1 |
| scipy | 1.18.1 | BSD-3-Clause | scipy 1.18.1 |
| starlette | 1.7.0 | BSD-3-Clause | starlette 1.7.0 |
| uvicorn | 0.54.0 | BSD-3-Clause | uvicorn 0.54.0 |
| xgboost | 3.4.1 | Apache-2.0 | xgboost-cpu 3.4.1 |

## Project environment

The inventory includes transitive dependencies and tooling. License names come from the installed distribution metadata or the accompanying license files for legacy metadata.

| Distribution | Version | License |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| cloudpickle | 3.1.3 | BSD-3-Clause |
| contourpy | 1.4.0 | BSD-3-Clause |
| cycler | 0.12.1 | BSD-3-Clause |
| fastapi | 0.163.1 | MIT |
| fonttools | 4.69.1 | MIT |
| h11 | 0.16.0 | MIT |
| httpcore2 | 2.16.2 | BSD-3-Clause |
| httpx2 | 2.16.2 | BSD-3-Clause |
| hypothesis | 6.170.15 | MPL-2.0 |
| idna | 3.20 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| joblib | 1.6.0 | BSD-3-Clause |
| kiwisolver | 1.5.1 | BSD-3-Clause |
| matplotlib | 3.11.2 | Matplotlib License (PSF-based, BSD-compatible) |
| narwhals | 2.29.0 | MIT |
| numpy | 2.5.3 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| opentelemetry-api | 1.45.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pandas | 3.0.5 | BSD-3-Clause |
| pillow | 13.0.0 | MIT-CMU |
| pip | 24.0 | MIT |
| pluggy | 1.7.0 | MIT |
| pydantic | 2.13.5 | MIT |
| pydantic-core | 2.46.5 | MIT |
| pygments | 2.21.0 | BSD-2-Clause |
| pyparsing | 3.3.3 | MIT |
| pytest | 9.1.1 | MIT |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| scikit-learn | 1.9.1 | BSD-3-Clause |
| scipy | 1.18.1 | BSD-3-Clause |
| sortedcontainers | 2.4.0 | Apache-2.0 |
| starlette | 1.7.0 | BSD-3-Clause |
| threadpoolctl | 3.8.0 | BSD-3-Clause |
| truststore | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| tzdata | 2026.6 | Apache-2.0 |
| uvicorn | 0.54.0 | BSD-3-Clause |
| xgboost-cpu | 3.4.1 | Apache-2.0 |

## Vendored cake-autorate

The repository redistributes the unmodified v3.2.2 source at upstream revision `495038f` as the C2U baseline. The upstream attribution and version are recorded in [VENDORED_FROM.txt](../../rig/vendor/cake-autorate/VENDORED_FROM.txt). The [GPL-2.0 license text](../../rig/vendor/cake-autorate/LICENCE.md), copyright notices, [shell source](../../rig/vendor/cake-autorate/cake-autorate.sh), and accompanying configuration and installation files ship together. This source distribution preserves the notices and GPL terms and supplies the source directly. The repository distributes this baseline as source.

## Classifier and data provenance

- [The active HALO-Walk bundle](../../halo/model.pkl) is produced by [train_classifier.py](../../analysis/train_classifier.py). Its [training record](../../results/classifier/README.md) identifies 628 labeled flows from 24 synthetic DATAGEN batches. The generator emits synthetic bytes. Training joins generator labels with flow metadata and uses packet sizes, timing and counters.
- The legacy model, its feature CSV without a per-capture manifest, and legacy packet captures are omitted. [Consolidation provenance](../../PROVENANCE.md)

## Fonts and media

The tracked media inventory contains 45 project images, 3 upstream baseline illustrations and 0 checked-in visualizer assets. The HALO-Walk dashboard and deck use system fonts. The dependency notices retain the historical IBM Plex Sans and Mono (OFL-1.1) and Chart.js (MIT) references.

| Project image | Generator or source |
|---|---|
| [docs/images/dashboard-guest-s6.png](../../docs/images/dashboard-guest-s6.png) | Chrome capture of the halo/ui_dist dashboard with the archived final-w28 S6/C3/r971 metrics |
| [docs/images/evidence-traceability.png](../../docs/images/evidence-traceability.png) | scripts/make_readme_figures.py: render_traceability_excerpt |
| [docs/images/halo-gateway-icon.png](../../docs/images/halo-gateway-icon.png) | Copy of packaging/icons/halo-gateway-256.png (team-supplied logo) |
| [docs/images/kvm-follow-ups.png](../../docs/images/kvm-follow-ups.png) | scripts/make_readme_figures.py: plot_follow_up |
| [docs/images/kvm-registered.png](../../docs/images/kvm-registered.png) | scripts/make_readme_figures.py: plot_registered |
| [docs/images/module-architecture.svg](../../docs/images/module-architecture.svg) | Direct SVG module and data-flow diagram of the emulated rig |
| [docs/images/presentation-title.png](../../docs/images/presentation-title.png) | Chrome capture of slide 1 in docs/presentation/index.html |
| [docs/images/readme-v4-architecture.svg](../../docs/images/readme-v4-architecture.svg) | Direct SVG redraw of docs/ARCHITECTURE_V2.md (e63251b) |
| [docs/images/readme-v4-follow-ups.svg](../../docs/images/readme-v4-follow-ups.svg) | Direct SVG chart from the per-run scores in experiments/w27/W27_REPORT.md (e63251b) |
| [docs/images/readme-v4-hybrid.svg](../../docs/images/readme-v4-hybrid.svg) | Direct SVG chart from docs/evidence/hardware/w23_hybrid_summary.txt (e63251b) |
| [docs/images/readme-v4-kvm.svg](../../docs/images/readme-v4-kvm.svg) | Direct SVG chart from the registered S1 and M4 evidence in docs/evidence/EVIDENCE.md (e63251b) |
| [docs/images/readme-v4-physical.svg](../../docs/images/readme-v4-physical.svg) | Direct SVG chart from docs/evidence/hardware/w23_physical_summary.txt (e63251b) |
| [docs/images/setup-check.png](../../docs/images/setup-check.png) | Chrome capture of halo_gateway/wizard_static step 1 with this laptop's real doctor report |
| [docs/images/setup-running.png](../../docs/images/setup-running.png) | Chrome capture of halo_gateway/wizard_static step 5 with sample ready-line text |
| [docs/images/visualizer.png](../../docs/images/visualizer.png) | Chrome capture of the 3D scene in the ui/ explainer site build |
| [docs/images/w23-hybrid.png](../../docs/images/w23-hybrid.png) | scripts/make_readme_figures.py: plot_hardware (hybrid) |
| [docs/images/w23-physical.png](../../docs/images/w23-physical.png) | scripts/make_readme_figures.py: plot_hardware (physical) |
| [halo/ui_dist/assets/01-outer-frame-DrJxrMVr.png](../../halo/ui_dist/assets/01-outer-frame-DrJxrMVr.png) | Vite copy of ui/src/assets/loading/01-outer-frame.png |
| [halo/ui_dist/assets/02-internal-elements-DmfyEInT.png](../../halo/ui_dist/assets/02-internal-elements-DmfyEInT.png) | Vite copy of ui/src/assets/loading/02-internal-elements.png |
| [halo/ui_dist/assets/03-secondary-circles-DJQMkss5.png](../../halo/ui_dist/assets/03-secondary-circles-DJQMkss5.png) | Vite copy of ui/src/assets/loading/03-secondary-circles.png |
| [halo/ui_dist/assets/04-central-module-lzow_Iod.png](../../halo/ui_dist/assets/04-central-module-lzow_Iod.png) | Vite copy of ui/src/assets/loading/04-central-module.png |
| [halo/ui_dist/assets/earth-bg-BXKXtHPs.jpg](../../halo/ui_dist/assets/earth-bg-BXKXtHPs.jpg) | Vite copy of ui/src/assets/earth-bg.jpg |
| [packaging/icons/halo-gateway-128.png](../../packaging/icons/halo-gateway-128.png) | Halo Gateway logo supplied by the team, resized to 128 px with Pillow |
| [packaging/icons/halo-gateway-256.png](../../packaging/icons/halo-gateway-256.png) | Halo Gateway logo supplied by the team, resized to 256 px with Pillow |
| [packaging/icons/halo-gateway-48.png](../../packaging/icons/halo-gateway-48.png) | Halo Gateway logo supplied by the team, resized to 48 px with Pillow |
| [packaging/icons/halo-gateway-512.png](../../packaging/icons/halo-gateway-512.png) | Halo Gateway logo supplied by the team, resized to 512 px with Pillow |
| [packaging/icons/halo-gateway-64.png](../../packaging/icons/halo-gateway-64.png) | Halo Gateway logo supplied by the team, resized to 64 px with Pillow |
| [ui/public-site/media/architecture.jpg](../../ui/public-site/media/architecture.jpg) | Team-drawn system architecture diagram (Eraser), supplied by the team |
| [ui/public-site/media/assembly-end.jpg](../../ui/public-site/media/assembly-end.jpg) | Poster frame (end) extracted with ffmpeg from ui/public-site/media/assembly.mp4 |
| [ui/public-site/media/assembly-start.jpg](../../ui/public-site/media/assembly-start.jpg) | Poster frame (start) extracted with ffmpeg from ui/public-site/media/assembly.mp4 |
| [ui/public-site/media/assembly.mp4](../../ui/public-site/media/assembly.mp4) | AI-generated illustration (router assembly) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence |
| [ui/public-site/media/bufferbloat-end.jpg](../../ui/public-site/media/bufferbloat-end.jpg) | Poster frame (end) extracted with ffmpeg from ui/public-site/media/bufferbloat.mp4 |
| [ui/public-site/media/bufferbloat-start.jpg](../../ui/public-site/media/bufferbloat-start.jpg) | Poster frame (start) extracted with ffmpeg from ui/public-site/media/bufferbloat.mp4 |
| [ui/public-site/media/bufferbloat.mp4](../../ui/public-site/media/bufferbloat.mp4) | AI-generated illustration (bufferbloat) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence |
| [ui/public-site/media/household-end.jpg](../../ui/public-site/media/household-end.jpg) | Poster frame (end) extracted with ffmpeg from ui/public-site/media/household.mp4 |
| [ui/public-site/media/household-start.jpg](../../ui/public-site/media/household-start.jpg) | Poster frame (start) extracted with ffmpeg from ui/public-site/media/household.mp4 |
| [ui/public-site/media/household.mp4](../../ui/public-site/media/household.mp4) | AI-generated illustration (household) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence |
| [ui/public-site/media/static-rules-end.jpg](../../ui/public-site/media/static-rules-end.jpg) | Poster frame (end) extracted with ffmpeg from ui/public-site/media/static-rules.mp4 |
| [ui/public-site/media/static-rules-start.jpg](../../ui/public-site/media/static-rules-start.jpg) | Poster frame (start) extracted with ffmpeg from ui/public-site/media/static-rules.mp4 |
| [ui/public-site/media/static-rules.mp4](../../ui/public-site/media/static-rules.mp4) | AI-generated illustration (static rules) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence |
| [ui/src/assets/earth-bg.jpg](../../ui/src/assets/earth-bg.jpg) | Artwork supplied in the unified frontend handoff (8d005c2) |
| [ui/src/assets/loading/01-outer-frame.png](../../ui/src/assets/loading/01-outer-frame.png) | Artwork supplied in the unified frontend handoff (8d005c2) |
| [ui/src/assets/loading/02-internal-elements.png](../../ui/src/assets/loading/02-internal-elements.png) | Artwork supplied in the unified frontend handoff (8d005c2) |
| [ui/src/assets/loading/03-secondary-circles.png](../../ui/src/assets/loading/03-secondary-circles.png) | Artwork supplied in the unified frontend handoff (8d005c2) |
| [ui/src/assets/loading/04-central-module.png](../../ui/src/assets/loading/04-central-module.png) | Artwork supplied in the unified frontend handoff (8d005c2) |

To regenerate with the inspected environment, run `python3 scripts/license_audit.py --venv /path/to/Codebase/.venv` from the worktree root.
