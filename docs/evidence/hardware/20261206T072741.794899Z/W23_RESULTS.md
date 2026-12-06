# W23 hardware campaign

Goodput uses application bytes. Latency percentiles use received probes within the transfer window.
The USB matrix schedules 36 MB of application data per arm and direction.

## hybrid (physical phone over venue Wi-Fi, emulated WAN)

Stage evidence incomplete. host restoration is unverified: $HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/host

| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| hybrid/off/r01 | off |  | Incomplete. W23 trial identity or stage evidence mismatch |  |  |  |  |  |  |
| hybrid/static/r01 | static |  | Incomplete. W23 trial identity or stage evidence mismatch |  |  |  |  |  |  |
| hybrid/halo/r01 | halo |  | Incomplete. W23 trial identity or stage evidence mismatch |  |  |  |  |  |  |
| hybrid/off/r02 | off |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/off/r02/run.json' |  |  |  |  |  |  |
| hybrid/static/r02 | static |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/static/r02/run.json' |  |  |  |  |  |  |
| hybrid/halo/r02 | halo |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/halo/r02/run.json' |  |  |  |  |  |  |
| hybrid/off/r03 | off |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/off/r03/run.json' |  |  |  |  |  |  |
| hybrid/static/r03 | static |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/static/r03/run.json' |  |  |  |  |  |  |
| hybrid/halo/r03 | halo |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/halo/r03/run.json' |  |  |  |  |  |  |

Verified trials 0/9.

- Failure in `hybrid/failure.json`. host restore differs from snapshot. See $HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/host/after-00/restore.diff
- Failure in `hybrid/halo/r01/failure.json`. host restore differs from snapshot. See $HOME/halowalk/work/wt-w22/hw/results/20261206T072741.794899Z/hybrid/halo/r01/host/after-00/restore.diff

Campaign evidence INCOMPLETE.
