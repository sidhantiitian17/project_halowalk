# W32 implementation report · post-hoc

## Fix E · Deterministic classifier

The post-hoc DATAGEN replay reproduced the historical offline heuristic's 0.4798 macro-F1. C3 rose from 0.4855 to 0.5701 across 628 flows. It made zero wrongful Voice requests and zero wrongful Voice marks among the 436 non-interactive flows, before and after. C3 abstention fell from 73.09% to 67.36%. The replay uses the original corpus and reconstructed conntrack timing. [Method, limits and per-class results](RESULTS.md)

The TCP rules require three sampled packets of at least 700 bytes in the dominant direction within 250 ms, at least an 8:1 directional byte ratio and an average dominant-direction packet size of at least 700 bytes. Streaming requires a downstream rate dip to at most 45% of the weaker flanking rate, with both flanks at or above 0.75 Mbit/s. Bulk requires three consecutive windows covering at least six seconds, with each window at or above 1 Mbit/s and the fastest at most 2.5 times the slowest. Unclear shapes abstain to Best Effort. Streaming can use Video, while inferred Bulk stays in Best Effort under `AUTO_BULK_TIN=False`. TCP transfer shape has no Voice verdict. C3 uses its existing conntrack polling cadence, so coarse observations can miss segment gaps.

Touched files for Fix E are `halo/classifier.py`, `halo/controller.py`, `tests_halo/test_w32_classifier.py`, `experiments/w32/eval_classifier.py`, `experiments/w32/before.json`, `experiments/w32/after.json` and `experiments/w32/RESULTS.md`.

## Fix F · S3B household contention

S3B is an exploratory post-hoc scenario alongside registered S3. The 20/4 Mbit/s rig runs one bidirectional game flow with six seconds of lead-in, then three TVs and two sustained single-stream reverse TCP transfers for 60 seconds. The top TV rungs alone call for 24 Mbit/s downstream. Each TV fetches two-second segments over a persistent socket and selects from 1.5, 3, 5 and 8 Mbit/s with an eight-second playback buffer. It logs the selected rate, payload bytes, playback buffer and rebuffer duration per request, plus delivered bytes in five-second service windows.

The scorer reports the measured overlap of all workload intervals and requires at least 45 seconds of shared contention, or 75% of the nominal 60-second load. It reports downstream game one-way delay p95/p99 and the number of samples received in that overlap. TV goodput and five-second service windows use timestamped receives inside the overlap. ABR rates use segment completions in the overlap, and rebuffer duration uses the in-window portion of each stall after initial startup. For bulk, receiver interval bytes at the overlap boundaries are prorated for mean goodput. The minimum bulk progress uses three consecutive roughly one-second receiver intervals wholly inside the overlap. A minimum below 0.1 Mbit/s flags starvation. These are exploratory definitions.

Touched files for Fix F are `halo/gen.py`, `scenarios/matrix.py`, `scenarios/run.py`, `analysis/s3b_posthoc.py`, `tests_halo/test_s3b_posthoc.py` and `experiments/w32/s3b.jobs`. This report covers both fixes.

### vmlab jobs

`~/halowalk/.orchestra/vmlab/vmlab.sh` reads one `SCENARIO CONFIG REP` job per line. The six repetitions for each of C0 FIFO, C1 static CAKE and C3 HALO use distinct IDs. [Job file](s3b.jobs)

```text
S3B C0 980
S3B C1 981
S3B C3 982
S3B C1 983
S3B C3 984
S3B C0 985
S3B C3 986
S3B C0 987
S3B C1 988
S3B C0 989
S3B C3 990
S3B C1 991
S3B C3 992
S3B C1 993
S3B C0 994
S3B C1 995
S3B C0 996
S3B C3 997
```

After a guest run, point the scorer at the fetched S3B run directories.

```sh
w32_vm_run="$HOME/halowalk/.orchestra/runs/vmlab/w32-s3b"
~/halowalk/Codebase/.venv/bin/python3 analysis/s3b_posthoc.py \
  "$w32_vm_run"/cb/results/raw/S3B/{C0,C1,C3}/r* \
  --out experiments/w32/s3b-scores.json
```

The supplied vmlab driver packages tracked worktree files. The modified scenario and generator are tracked paths. Run the new scorer from this workspace against the returned logs.

## Verification

- The pre-W32 replay reproduced `before.json` byte for byte with the final evaluator. The offline score and corpus checksum matched the historical artifact. The before and after runs used identical held-out sessions.
- All 15 new tests passed. The focused classifier, policy and scenario regression selection reported **130 passed, 1 skipped, 8 deselected**. The S3B tests dry-ran each arm and checked the scorer on fixture logs. The 18 guest jobs were not launched.
- The requested `~/halowalk/Codebase/.venv/bin/python3 -m pytest tests_halo -q` stalled in Starlette TestClient's AnyIO portal during the existing controller override test and was stopped by the timeout. Direct socket checks returned `EPERM` for both an AF_UNIX socketpair send and opening an AF_INET datagram socket.
- `git diff --check` passed. Changes are uncommitted.
