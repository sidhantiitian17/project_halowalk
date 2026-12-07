# W32 classifier replay · post-hoc

## Data and method

The source is the original DATAGEN/C2 r01–r24 export in `~/halowalk/Codebase/results/raw/DATAGEN/C2`. The input checksum matches the historical evaluation. It contains 628 joined flows from 24 capture sessions, each with at least two conntrack deltas. The historical ML result of 0.9333 is a published comparator. The offline heuristic result of 0.4798 was reproduced using the historical loader, port/protocol/elephant rules and sum of all recorded deltas for the elephant test. [Historical evaluation](../../results/classifier/README.md)

The original `data_sha256` identifies the flow and label corpus. The `replay_sha256` also covers each included batch's downlink and uplink rates loaded from `meta.json`, which configure the Voice shield in each replay.

Five-fold GroupKFold holds out whole DATAGEN sessions. The deterministic rules have no fitted parameters. C3 replays each session together so its flows share the controller's Voice budget. Both paths use the historical request-size mask, which replaces the first qualifying short upstream TCP payload sample with 63 bytes for IPv4 or 83 for IPv6. Conntrack counters are aggregates. The new rules use them for coarse rate and direction checks and exclude small packets from their packet-train timing check.

The export contains only the earliest sampled packet headers and up to eight conntrack deltas. No full DATAGEN packet traces or absolute conntrack poll timestamps were found. Replay places the initial conntrack baseline one second after each flow's first sample and advances by the recorded delta durations. It runs `Ctl.classify` with the port rules, elephant handling, rolling UDP `realtime_step()`, behaviour guard, Voice-share shield and mark bookkeeping. The nft backend records successful mark decisions in memory at 95% of the recorded link plan in each direction, with no overrides or drain events. Recorded windows came from C2 collection, so the replay cannot establish live C3 poll timing or CAKE scheduling outcomes.

Classification is the last decision within each flow's observed window. The five-class scores map abstentions to Other. Voice counts flag any request or successful mark through each flow's last observation. The offline heuristic applies the policy once to its single decision. Fold-level and pooled outputs are available in [before.json](before.json) and [after.json](after.json).

## Post-hoc summary

| Metric | Offline before | Offline after | C3 before | C3 after |
| --- | ---: | ---: | ---: | ---: |
| Flows | 628 | 628 | 628 | 628 |
| Macro-F1 | 0.4798 | 0.4798 | 0.4855 | 0.5701 |
| Accuracy | 67.04% | 67.04% | 71.34% | 74.36% |
| Abstention | 83.28% (523) | 83.28% (523) | 73.09% (459) | 67.36% (423) |
| Wrongful Voice requests | 0 / 436 | 0 / 436 | 0 / 436 | 0 / 436 |
| Wrongful Voice marks | 0 / 436 | 0 / 436 | 0 / 436 | 0 / 436 |
| Interactive flows marked Voice at least once | 93 | 93 | 162 | 162 |

## Post-hoc precision, recall and F1

| Class (support) | Offline before | Offline after | C3 before | C3 after |
| --- | ---: | ---: | ---: | ---: |
| call (96) | 1.000 / 0.562 / 0.720 | 1.000 / 0.562 / 0.720 | 0.683 / 0.875 / 0.767 | 0.683 / 0.875 / 0.767 |
| gaming (96) | 1.000 / 0.406 / 0.578 | 1.000 / 0.406 / 0.578 | 1.000 / 0.406 / 0.578 | 1.000 / 0.406 / 0.578 |
| streaming (72) | 0.000 / 0.000 / 0.000 | 0.000 / 0.000 / 0.000 | 0.000 / 0.000 / 0.000 | 0.682 / 0.208 / 0.319 |
| bulk (46) | 0.833 / 0.217 / 0.345 | 0.833 / 0.217 / 0.345 | 1.000 / 0.152 / 0.264 | 0.524 / 0.239 / 0.328 |
| other (318) | 0.608 / 1.000 / 0.756 | 0.608 / 1.000 / 0.756 | 0.693 / 1.000 / 0.819 | 0.752 / 1.000 / 0.858 |

## Post-hoc confusion matrices

The row and column order is call, gaming, streaming, bulk, other. Rows are labels and columns are predictions.

**Offline before and after**

```text
 54   0   0   0  42
  0  39   0   0  57
  0   0   0   2  70
  0   0   0  10  36
  0   0   0   0 318
```

**C3 before**

```text
 84   0   0   0  12
 39  39   0   0  18
  0   0   0   0  72
  0   0   0   7  39
  0   0   0   0 318
```

**C3 after**

```text
 84   0   0   0  12
 39  39   0   0  18
  0   0  15  10  47
  0   0   7  11  28
  0   0   0   0 318
```

Ten streaming flows landed in the Bulk class and seven bulk flows in Streaming. Policy keeps inferred Bulk in Best Effort and places Streaming in Video. DATAGEN uses synthetic generators on one rig, so household classification accuracy and the effect on latency under load remain unmeasured.

## Reproduce

Place the same evaluator under `experiments/w32/` in the pre-W32 source at `f51bbf12dba79bb5307cd0459b4187581abc59d9` and in the W32 source. Run from each source tree with its corresponding output name.

```sh
~/halowalk/Codebase/.venv/bin/python3 experiments/w32/eval_classifier.py \
  --corpus-root ~/halowalk/Codebase --out experiments/w32/after.json
```

Use `--out experiments/w32/before.json` with the pre-W32 source.
