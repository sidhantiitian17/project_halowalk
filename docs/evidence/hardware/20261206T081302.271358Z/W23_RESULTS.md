# W23 hardware campaign

Goodput uses application bytes. Latency percentiles use received probes within the transfer window.
The USB matrix schedules 30 MB of application data per arm and direction.

## physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)

USB link traffic through restoration was 327,213,623 bytes.

| Trial | Arm | Load | Measure | p50 ms | p95 ms | p99 ms | Loss % | Samples | Mbit/s | Stage checks |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
| physical/off/r01 | off | download | ICMP RTT to 10.42.0.1 | 6.61 | 61.96 | 78.75 | 7.69 | 24/26 | 30.07 | verified |
| physical/off/r01 | off | download | ICMP RTT to 1.1.1.1 | 62.50 | 137.80 | 169.98 | 11.54 | 23/26 | 30.07 | verified |
| physical/off/r01 | off | upload | ICMP RTT to 10.42.0.1 | 43.50 | 145.60 | 152.32 | 0.00 | 15/15 | 50.89 | verified |
| physical/off/r01 | off | upload | ICMP RTT to 1.1.1.1 | 135.00 | 353.00 | 355.40 | 13.33 | 13/15 | 50.89 | verified |
| physical/static/r01 | static | download | ICMP RTT to 10.42.0.1 | 5.70 | 150.80 | 331.88 | 0.00 | 53/53 | 14.76 | verified |
| physical/static/r01 | static | download | ICMP RTT to 1.1.1.1 | 60.90 | 279.40 | 494.88 | 0.00 | 53/53 | 14.76 | verified |
| physical/static/r01 | static | upload | ICMP RTT to 10.42.0.1 | 3.93 | 177.00 | 210.00 | 0.00 | 325/325 | 2.43 | verified |
| physical/static/r01 | static | upload | ICMP RTT to 1.1.1.1 | 41.15 | 186.60 | 223.44 | 5.23 | 308/325 | 2.43 | verified |
| physical/halo/r01 | halo | download | ICMP RTT to 10.42.0.1 | 4.20 | 68.24 | 141.52 | 0.00 | 49/49 | 16.20 | verified |
| physical/halo/r01 | halo | download | ICMP RTT to 1.1.1.1 | 53.80 | 119.32 | 159.12 | 2.04 | 48/49 | 16.20 | verified |
| physical/halo/r01 | halo | upload | ICMP RTT to 10.42.0.1 | 3.95 | 165.75 | 218.25 | 0.00 | 326/326 | 2.42 | verified |
| physical/halo/r01 | halo | upload | ICMP RTT to 1.1.1.1 | 40.50 | 188.40 | 238.70 | 5.83 | 307/326 | 2.42 | verified |
| physical/off/r02 | off | download | ICMP RTT to 10.42.0.1 | 27.65 | 66.37 | 75.51 | 0.00 | 10/10 | 76.97 | verified |
| physical/off/r02 | off | download | ICMP RTT to 1.1.1.1 | 74.95 | 149.85 | 159.57 | 0.00 | 10/10 | 76.97 | verified |
| physical/off/r02 | off | upload | ICMP RTT to 10.42.0.1 | 82.70 | 271.85 | 345.92 | 0.00 | 24/24 | 32.99 | verified |
| physical/off/r02 | off | upload | ICMP RTT to 1.1.1.1 | 181.00 | 450.30 | 533.88 | 4.17 | 23/24 | 32.99 | verified |
| physical/static/r02 | static | download | ICMP RTT to 10.42.0.1 | 3.33 | 65.00 | 82.59 | 0.00 | 49/49 | 15.96 | verified |
| physical/static/r02 | static | download | ICMP RTT to 1.1.1.1 | 37.90 | 99.86 | 127.16 | 0.00 | 49/49 | 15.96 | verified |
| physical/static/r02 | static | upload | ICMP RTT to 10.42.0.1 | 8.42 | 184.20 | 222.36 | 0.00 | 333/333 | 2.37 | verified |
| physical/static/r02 | static | upload | ICMP RTT to 1.1.1.1 | 39.90 | 203.00 | 380.80 | 6.01 | 313/333 | 2.37 | verified |
| physical/halo/r02 | halo | download | ICMP RTT to 10.42.0.1 | 4.98 | 61.12 | 81.86 | 0.00 | 47/47 | 16.62 | verified |
| physical/halo/r02 | halo | download | ICMP RTT to 1.1.1.1 | 47.70 | 103.40 | 140.24 | 0.00 | 47/47 | 16.62 | verified |
| physical/halo/r02 | halo | upload | ICMP RTT to 10.42.0.1 | 12.40 | 188.70 | 219.00 | 0.00 | 342/342 | 2.31 | verified |
| physical/halo/r02 | halo | upload | ICMP RTT to 1.1.1.1 | 39.30 | 209.25 | 245.75 | 4.68 | 326/342 | 2.31 | verified |
| physical/off/r03 | off | download | ICMP RTT to 10.42.0.1 | 13.90 | 36.60 | 40.60 | 0.00 | 10/10 | 80.84 | verified |
| physical/off/r03 | off | download | ICMP RTT to 1.1.1.1 | 46.00 | 61.84 | 63.57 | 0.00 | 10/10 | 80.84 | verified |
| physical/off/r03 | off | upload | ICMP RTT to 10.42.0.1 | 5.59 | 39.08 | 41.82 | 0.00 | 13/13 | 64.25 | verified |
| physical/off/r03 | off | upload | ICMP RTT to 1.1.1.1 | 50.90 | 138.40 | 165.28 | 0.00 | 13/13 | 64.25 | verified |
| physical/static/r03 | static | download | ICMP RTT to 10.42.0.1 | 3.65 | 148.00 | 154.40 | 0.00 | 56/56 | 14.17 | verified |
| physical/static/r03 | static | download | ICMP RTT to 1.1.1.1 | 47.60 | 158.20 | 166.84 | 1.79 | 55/56 | 14.17 | verified |
| physical/static/r03 | static | upload | ICMP RTT to 10.42.0.1 | 21.30 | 174.00 | 219.00 | 0.00 | 351/351 | 2.25 | verified |
| physical/static/r03 | static | upload | ICMP RTT to 1.1.1.1 | 47.40 | 191.20 | 238.00 | 5.13 | 333/351 | 2.25 | verified |
| physical/halo/r03 | halo | download | ICMP RTT to 10.42.0.1 | 6.44 | 160.10 | 300.68 | 0.00 | 55/55 | 14.27 | verified |
| physical/halo/r03 | halo | download | ICMP RTT to 1.1.1.1 | 63.60 | 202.00 | 361.76 | 0.00 | 55/55 | 14.27 | verified |
| physical/halo/r03 | halo | upload | ICMP RTT to 10.42.0.1 | 4.00 | 160.25 | 207.00 | 0.00 | 336/336 | 2.35 | verified |
| physical/halo/r03 | halo | upload | ICMP RTT to 1.1.1.1 | 42.00 | 192.00 | 228.84 | 5.65 | 317/336 | 2.35 | verified |

Verified trials 9/9.


Campaign evidence COMPLETE.
