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
- The legacy model (`../classifier/xgb_model.pkl`) is produced by train_xgboost.py (`../classifier/train_xgboost.py`) from the tracked feature CSV (`../classifier/training_data.csv`). The [legacy limitations](../history/known_limitations.md) describe in-house synthetic traffic. The generators (`../classifier/traffic_generators.py`) use iperf3 and feature extraction (`../classifier/feature_extraction.py`) records packet lengths, TTLs, timing and labels. The legacy CSV has no per-capture training manifest.
- Legacy packet captures under `artifacts/` are emulated lab evidence, documented in the packet-path analysis (`../artifacts/02_virtual_datapath_verification/phase3_1_packet_path_analysis.json`). The legacy Laya integration downloads its weights separately.

## Fonts and media

The tracked media inventory contains 2 project architecture diagram files, 13 benchmark/dashboard figure files and 26 terminal evidence screenshots. The screenshot manifest (`evidence/screenshot_manifest.csv`) records the origin of the terminal captures.

The HALO-Walk dashboard and evidence deck use system fonts. The legacy dashboard and report link to IBM Plex Sans and Mono under OFL-1.1 through Google Fonts. The legacy dashboards fetch Chart.js (MIT) from a CDN. Font files, Chart.js, and third-party audio or video assets are absent from the tracked media inventory.

To regenerate with the inspected environment, run `python3 scripts/license_audit.py --venv /path/to/Codebase/.venv` from the worktree root.
