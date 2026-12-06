# W23 hardware campaign

Goodput uses application bytes. Latency percentiles use received probes within the transfer window.
The USB matrix schedules 30 MB of application data per arm and direction.

## hybrid (physical phone over venue Wi-Fi, emulated WAN)

Stage evidence INCOMPLETE. host restoration is unverified: $HOME/halowalk/work/wt-w22/hw/results/20261206T082959.527331Z/hybrid/network-host

| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Stage checks |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
| hybrid/off/r01 | off | download | UDP echo RTT | 727.10 | 848.33 | 870.31 | 2.20 | 178/182 | 10.49 | stage unverified |
| hybrid/off/r01 | off | upload | UDP echo RTT | 709.79 | 792.81 | 854.60 | 7.41 | 175/189 | 3.69 | stage unverified |
| hybrid/static/r01 | static | download | UDP echo RTT | 199.54 | 835.53 | 868.77 | 1.10 | 180/182 | 9.48 | stage unverified |
| hybrid/static/r01 | static | upload | UDP echo RTT | 27.09 | 47.75 | 106.81 | 0.00 | 183/183 | 3.36 | stage unverified |
| hybrid/halo/r01 | halo | download | UDP echo RTT | 26.24 | 81.22 | 130.04 | 0.00 | 183/183 | 8.91 | stage unverified |
| hybrid/halo/r01 | halo | upload | UDP echo RTT | 25.73 | 39.65 | 64.66 | 0.00 | 186/186 | 3.42 | stage unverified |
| hybrid/off/r02 | off | download | UDP echo RTT | 725.79 | 862.42 | 868.09 | 0.00 | 181/181 | 9.77 | stage unverified |
| hybrid/off/r02 | off | upload | UDP echo RTT | 652.80 | 838.95 | 897.68 | 8.47 | 173/189 | 3.70 | stage unverified |
| hybrid/static/r02 | static | download | UDP echo RTT | 201.23 | 860.21 | 894.31 | 1.63 | 181/184 | 9.63 | stage unverified |
| hybrid/static/r02 | static | upload | UDP echo RTT | 26.43 | 33.81 | 120.11 | 0.00 | 184/184 | 3.43 | stage unverified |
| hybrid/halo/r02 | halo | download | UDP echo RTT | 27.65 | 77.31 | 127.34 | 0.00 | 181/181 | 8.96 | stage unverified |
| hybrid/halo/r02 | halo | upload | UDP echo RTT | 26.38 | 31.64 | 90.37 | 0.00 | 185/185 | 3.42 | stage unverified |
| hybrid/off/r03 | off | download | UDP echo RTT | 696.79 | 884.00 | 924.25 | 1.64 | 180/183 | 10.39 | stage unverified |
| hybrid/off/r03 | off | upload | UDP echo RTT | 719.69 | 767.56 | 780.58 | 5.29 | 179/189 | 3.68 | stage unverified |
| hybrid/static/r03 | static | download | UDP echo RTT | 201.23 | 840.23 | 900.96 | 0.00 | 182/182 | 9.48 | stage unverified |
| hybrid/static/r03 | static | upload | UDP echo RTT | 27.60 | 60.96 | 88.48 | 0.00 | 183/183 | 3.32 | stage unverified |
| hybrid/halo/r03 | halo | download | UDP echo RTT | 27.62 | 91.82 | 145.20 | 0.00 | 182/182 | 8.96 | stage unverified |
| hybrid/halo/r03 | halo | upload | UDP echo RTT | 26.68 | 64.07 | 115.33 | 0.00 | 183/183 | 3.33 | stage unverified |

Verified trials 9/9.

- Failure in `hybrid/failure.json`. host restore differs from snapshot. See $HOME/halowalk/work/wt-w22/hw/results/20261206T082959.527331Z/hybrid/network-host/after-00/restore.diff

Campaign evidence INCOMPLETE.
