# HALO-Walk

HALO-Walk is an intent-aware Linux gateway prototype for mixed home broadband traffic. It observes traffic and link conditions, adjusts CAKE shapers and nftables marks, and verifies explicit policy changes before promoting a new recovery checkpoint.

The preregistered KVM matrix scored 228 of 228 runs. Under the S1 workload, median added call p99 fell from 599.57 ms with FIFO to 1.09 ms with HALO. The registered comparison with static CAKE established equivalence within its stated band. Physical IPv4 testing established traversal and enforcement on the tested topology.

## Quick start

Use Linux for the controller and a disposable Linux guest with the required kernel modules for live networking. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-halo.txt httpx2
make
.venv/bin/python -m pytest tests_halo -q
scripts/demo.sh --dry-run
python3 scripts/check_links.py
```

The live dashboard is served by the HALO API at `/ui`. Start with the setup guide for the guest, rig and API. The separate visualizer is a simulation-based explainer. [Setup](docs/setup/SETUP.md) · [Visualizer](visualizer/README.md)

[Master index](INDEX.md) · [Evidence and release replay](docs/setup/REPLAY.md) · [Requirement status](research/requirements/REQUIREMENT_STATUS.md) · [Offline presentation](docs/presentation/index.html) · [Provenance](PROVENANCE.md)
