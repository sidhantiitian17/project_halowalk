# 30→6 queue diagnostic

Run three matched S2X/C3 pairs at 30→6 Mbit/s, with the upload ratio at 0.2. Reps 901–903 use seeds 901221, 902221 and 903221 on both sides. Both job files run `8bc8afbf5ed6ff8d6a25a00ad9bf2a65dc3a5969`. The only workload-setting difference is `HALO_QUEUE_DIAG=0` versus `1`. This panel is for queue attribution and instrumentation overhead, with the frozen scorer used to check whether instrumentation perturbs the result.

## Launch

From the workspace root, run these commands using the existing disposable KVM runner:

```bash
plan=.orchestra/runs/impl/w15-m4-tail-diag
revision=8bc8afbf5ed6ff8d6a25a00ad9bf2a65dc3a5969
bash .orchestra/vmlab/vmlab.sh w15-tail-control "$revision" "$plan/control.jobs"
bash .orchestra/vmlab/vmlab.sh w15-tail-diag "$revision" "$plan/diagnostic.jobs"
```

The controller and mark barrier are byte-identical to `57cc3d3`. The normal modem sampler keeps its 100 ms cadence and class reads. The diagnostic mode asks the same sampler for a modem FIFO dump and then a LAN root CAKE dump every 20 ms, omitting the optional HTB class dumps to reduce overhead. Each read has its own wall-clock bracket. The new `lan_cake_tc.jsonl` keeps the CAKE root and per-tin statistics, the paired modem timestamp, cumulative sampler CPU, and cumulative child-command CPU. Missing CAKE or per-tin fields produce a timestamped error, including when the LAN qdisc has yet to be installed. Probe telemetry uses the existing controller output.

## Review fetched data

```bash
Codebase/.venv/bin/python -B .orchestra/vmlab/score_s2.py \
  .orchestra/runs/vmlab/{w15-tail-control,w15-tail-diag}

for rep in 901 902 903; do
  python3 -B "$plan/timeline.py" \
    ".orchestra/runs/vmlab/w15-tail-diag/cb/results/raw/S2X/C3/r$rep" \
    > "$plan/r$rep.timeline.jsonl" 2> "$plan/r$rep.sampler.txt"
done
```

1. Verify both source revisions, matching metadata seeds and clean guest restoration. Check the LAN error rows around the capacity step and compare maximum sample gap and modem-to-LAN read skew with the length of the bad-arrival tail. Each read is an interval. A sampled zero leaves open the possibility of a refill between reads.
2. The joined timeline includes call sequence, arrival and reconstructed sender timestamp, modem queue counters, LAN tin residency indicators, and controller rate and delay observations. Compare the initial bad-arrival tail with the bracketed modem drain and the LAN tins' `backlog_bytes`, `sent_packets` and delay estimates. Use mark transitions to identify the applicable call tin. A positive tin backlog is aggregate evidence and cannot identify the specific packets in the call.
3. Report sampler and child CPU as a percentage of one guest core in the step window, achieved cadence, and read duration and skew. Compare paired frozen adaptation, first cut, low-phase bulk throughput and initial call-tail timing against control. Treat visible shifts as instrumentation effects or run variation that limit interpretation. Diagnostic sampler CPU is separate from controller CPU and this panel does not measure M12.
4. If the tail persists while both queues repeatedly sample empty, retain the bounds and uncertainty. Per-tin counters cannot rule out brief bursts or individual packet sojourn. Per-probe or per-packet tracing is a separate follow-up only if this panel leaves a specific ambiguity.

## Separate controller checkpoint

`31f77db2e748158368d5fd40bf52318163774d29` on `impl/m4-rebound` starts from the same `57cc3d3` parent. It can undo the most recent reopen step when delay returns while delivery still supports the applied rate. Sustained or severe congestion retains the deep-drain path. It targets the second deep cut observed in r805. It is excluded from both diagnostic arms so the queue evidence reflects the original controller. See the [paired floor-only trial report](../w15-m4-floor/DIAGNOSTICS.md) for its offline verification and remaining limits.
