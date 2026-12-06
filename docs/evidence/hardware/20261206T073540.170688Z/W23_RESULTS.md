# W23 hardware campaign

Goodput uses application bytes. Latency percentiles use received probes within the transfer window.
The USB matrix schedules 36 MB of application data per arm and direction.

## hybrid (physical phone over venue Wi-Fi, emulated WAN)

Stage evidence INCOMPLETE. host restoration is unverified: $HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/host

| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Stage checks |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
| hybrid/off/r01 | off | download | UDP echo RTT | 738.26 | 825.20 | 924.78 | 2.16 | 181/185 | 10.29 | stage unverified |
| hybrid/off/r01 | off | upload | UDP echo RTT | 820.22 | 917.47 | 943.89 | 6.77 | 179/192 | 3.67 | stage unverified |
| hybrid/static/r01 | static | download | UDP echo RTT | 196.13 | 846.25 | 885.29 | 0.55 | 180/181 | 9.53 | stage unverified |
| hybrid/static/r01 | static | upload | UDP echo RTT | 26.85 | 39.19 | 53.30 | 0.00 | 184/184 | 3.42 | stage unverified |
| hybrid/halo/r01 | halo | download | UDP echo RTT | 28.20 | 77.80 | 135.71 | 0.00 | 182/182 | 8.86 | stage unverified |
| hybrid/halo/r01 | halo | upload | UDP echo RTT | 26.65 | 29.23 | 32.86 | 0.00 | 184/184 | 3.43 | stage unverified |
| hybrid/off/r02 | off | download | UDP echo RTT | 739.71 | 867.88 | 882.44 | 0.55 | 182/183 | 10.34 | stage unverified |
| hybrid/off/r02 | off | upload | UDP echo RTT | 729.03 | 833.36 | 887.19 | 7.41 | 175/189 | 3.70 | stage unverified |
| hybrid/static/r02 | static |  | Incomplete. host restoration is unverified: $HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/static/r02/host |  |  |  |  |  |  | stage unverified |
| hybrid/halo/r02 | halo |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/halo/r02/run.json' |  |  |  |  |  |  | stage unverified |
| hybrid/off/r03 | off |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/off/r03/run.json' |  |  |  |  |  |  | stage unverified |
| hybrid/static/r03 | static |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/static/r03/run.json' |  |  |  |  |  |  | stage unverified |
| hybrid/halo/r03 | halo |  | Incomplete. [Errno 2] No such file or directory: '$HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/halo/r03/run.json' |  |  |  |  |  |  | stage unverified |

Verified trials 4/9.

- Failure in `hybrid/failure.json`. host restore differs from snapshot. See $HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/host/after-00/restore.diff
- Failure in `hybrid/static/r02/failure.json`. host restore differs from snapshot. See $HOME/halowalk/work/wt-w22/hw/results/20261206T073540.170688Z/hybrid/static/r02/host/after-00/restore.diff

Campaign evidence INCOMPLETE.
