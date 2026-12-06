# W23 hardware campaign

Goodput uses application bytes. Latency percentiles use received probes within the transfer window.
The USB matrix schedules 30 MB of application data per arm and direction.

## hybrid (physical phone over venue Wi-Fi, emulated WAN)

Stage evidence INCOMPLETE. host restoration is unverified: $HOME/halowalk/work/wt-w22/hw/results/20261206T082128.686073Z/hybrid/network-host

| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Stage checks |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
| hybrid/off/r01 | off | download | UDP echo RTT | 771.27 | 859.42 | 885.48 | 1.08 | 183/185 | 8.58 | stage unverified |
| hybrid/off/r01 | off | upload | UDP echo RTT | 694.77 | 782.34 | 821.83 | 3.16 | 184/190 | 3.78 | stage unverified |
| hybrid/static/r01 | static | download | UDP echo RTT | 188.04 | 864.94 | 890.19 | 1.10 | 179/181 | 8.96 | stage unverified |
| hybrid/static/r01 | static | upload | UDP echo RTT | 26.92 | 33.66 | 69.92 | 0.00 | 182/182 | 3.42 | stage unverified |
| hybrid/halo/r01 | halo | download | UDP echo RTT | 27.13 | 79.78 | 149.64 | 0.00 | 182/182 | 9.01 | stage unverified |
| hybrid/halo/r01 | halo | upload | UDP echo RTT | 26.63 | 30.18 | 49.72 | 0.00 | 183/183 | 3.43 | stage unverified |
| hybrid/off/r02 | off | download | UDP echo RTT | 758.87 | 867.25 | 905.53 | 0.55 | 181/182 | 10.10 | stage unverified |
| hybrid/off/r02 | off | upload | UDP echo RTT | 708.23 | 845.56 | 864.57 | 7.94 | 174/189 | 3.70 | stage unverified |
| hybrid/static/r02 | static | download | UDP echo RTT | 191.20 | 843.84 | 874.48 | 0.00 | 182/182 | 9.67 | stage unverified |
| hybrid/static/r02 | static | upload | UDP echo RTT | 27.28 | 67.67 | 123.90 | 0.00 | 182/182 | 3.24 | stage unverified |
| hybrid/halo/r02 | halo | download | UDP echo RTT | 27.76 | 98.66 | 128.25 | 0.58 | 170/171 | 7.96 | stage unverified |
| hybrid/halo/r02 | halo | upload | UDP echo RTT | 26.71 | 78.93 | 139.56 | 0.00 | 183/183 | 3.24 | stage unverified |
| hybrid/off/r03 | off | download | UDP echo RTT | 756.59 | 860.62 | 875.73 | 0.55 | 181/182 | 9.91 | stage unverified |
| hybrid/off/r03 | off | upload | UDP echo RTT | 704.83 | 825.70 | 869.79 | 7.33 | 177/191 | 3.72 | stage unverified |
| hybrid/static/r03 | static | download | UDP echo RTT | 203.40 | 846.04 | 872.97 | 0.00 | 183/183 | 9.77 | stage unverified |
| hybrid/static/r03 | static | upload | UDP echo RTT | 26.45 | 35.33 | 117.79 | 0.00 | 184/184 | 3.43 | stage unverified |
| hybrid/halo/r03 | halo | download | UDP echo RTT | 27.47 | 77.94 | 133.59 | 0.00 | 182/182 | 8.53 | stage unverified |
| hybrid/halo/r03 | halo | upload | UDP echo RTT | 26.77 | 72.90 | 116.95 | 0.00 | 183/183 | 3.22 | stage unverified |

Verified trials 9/9.

- Failure in `hybrid/failure.json`. host restore differs from snapshot. See $HOME/halowalk/work/wt-w22/hw/results/20261206T082128.686073Z/hybrid/network-host/after-00/restore.diff

Campaign evidence INCOMPLETE.
