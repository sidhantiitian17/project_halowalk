# W23 hardware campaign

Goodput uses application bytes. Latency percentiles use received probes within the transfer window.
The USB matrix schedules 30 MB of application data per arm and direction.

## hybrid (physical phone over venue Wi-Fi, emulated WAN)

| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Stage checks |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
| hybrid/off/r01 | off | download | UDP echo RTT | 707.13 | 865.14 | 911.75 | 1.10 | 180/182 | 10.68 | verified |
| hybrid/off/r01 | off | upload | UDP echo RTT | 708.29 | 810.80 | 903.14 | 7.85 | 176/191 | 3.73 | verified |
| hybrid/static/r01 | static | download | UDP echo RTT | 176.44 | 850.39 | 880.68 | 0.54 | 183/184 | 9.67 | verified |
| hybrid/static/r01 | static | upload | UDP echo RTT | 26.91 | 32.19 | 36.62 | 0.00 | 181/181 | 3.43 | verified |
| hybrid/halo/r01 | halo | download | UDP echo RTT | 26.76 | 79.11 | 128.17 | 0.00 | 181/181 | 9.25 | verified |
| hybrid/halo/r01 | halo | upload | UDP echo RTT | 26.55 | 31.58 | 41.37 | 0.00 | 182/182 | 3.43 | verified |
| hybrid/off/r02 | off | download | UDP echo RTT | 735.69 | 847.38 | 912.74 | 0.00 | 182/182 | 10.44 | verified |
| hybrid/off/r02 | off | upload | UDP echo RTT | 720.04 | 793.62 | 804.04 | 3.21 | 181/187 | 3.76 | verified |
| hybrid/static/r02 | static | download | UDP echo RTT | 179.76 | 806.48 | 858.37 | 0.55 | 182/183 | 9.91 | verified |
| hybrid/static/r02 | static | upload | UDP echo RTT | 26.53 | 32.44 | 36.88 | 0.00 | 182/182 | 3.47 | verified |
| hybrid/halo/r02 | halo | download | UDP echo RTT | 26.59 | 70.88 | 135.89 | 0.00 | 183/183 | 9.34 | verified |
| hybrid/halo/r02 | halo | upload | UDP echo RTT | 26.51 | 30.15 | 34.47 | 0.00 | 182/182 | 3.43 | verified |
| hybrid/off/r03 | off | download | UDP echo RTT | 697.59 | 827.70 | 900.73 | 1.64 | 180/183 | 10.68 | verified |
| hybrid/off/r03 | off | upload | UDP echo RTT | 738.10 | 823.65 | 829.06 | 4.79 | 179/188 | 3.69 | verified |
| hybrid/static/r03 | static | download | UDP echo RTT | 171.49 | 842.67 | 880.30 | 0.55 | 180/181 | 9.87 | verified |
| hybrid/static/r03 | static | upload | UDP echo RTT | 26.62 | 31.60 | 35.24 | 0.00 | 181/181 | 3.52 | verified |
| hybrid/halo/r03 | halo | download | UDP echo RTT | 27.00 | 64.95 | 120.84 | 0.00 | 182/182 | 9.39 | verified |
| hybrid/halo/r03 | halo | upload | UDP echo RTT | 26.37 | 30.87 | 34.86 | 0.00 | 182/182 | 3.43 | verified |

Verified trials 9/9.


Campaign evidence COMPLETE.
