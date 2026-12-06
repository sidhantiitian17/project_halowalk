# S4 controlled experiments, revision 2 (disposable KVM guest), registered 2026-11-29 before any run

Replaces `../s4_20261129/PLAN.md` (never run). Requirement CS3-CH-02.2. Application code: commit `d62c403`
(identical in `2ccd61c`). Platform: **emulation** in network namespaces inside a KVM guest, Ubuntu 24.04 cloud
image, 4 vCPU, 4 GB, on a Ryzen 5 5600H. Not hardware, Wi-Fi or broadband evidence. Historical runs: QEMU TCG,
2 vCPU, Python 3.13. Self-written; not independently reviewed.

## Changes to the harness, applied to every configuration including E0
- The 0.1 s `nft` polling loop after the controller kill is removed (it ran longer in E1 than in E0). Lease expiry
  is observed by the 0.25 s sampler in all runs. Runs end at the same absolute time.
- The call's source port is fixed at 40443, so the exact flow can be matched.

## Configurations
| ID | Controller | One change against E0 | N |
|---|---|---|---|
| E0 | heur | none: TTL 16, controller killed, 8 same-device bulk flows, UDP/443, 20 s call | 6 + 2 drift checks |
| E1 | heur | lease TTL 60 | 6 |
| E2 | heur | controller not killed | 6 |
| E3 | heur | no same-device bulk flows | 6 |
| E4 | heur | call port 3478 | 6 |
| E4m | heur | same UDP/443 call, marked Voice by `POST /v1/overrides` (flow) before it starts | 6 |
| E5a | ml | long run (call 60 s, abuse 56, pc bulk 68, TV 80, end 74), controller kept | 3 |
| E5k | ml | as E5a, controller killed | 3 |

Reps 41-46 (drift 47, 48); E0 first, then E1-E4m and drift in a fixed shuffle, then E5 pairs in alternating order.

## Definitions (`score.py`)
- Bad packet: lost or one-way delay > 100 ms. Onset: first bad packet followed by 20 more within 0.5 s.
- Exposed window [t_grant+15, t_grant+20] by send time. degraded: loss >= 5 % or p99 >= 200 ms in it.
- clean: whole call loss < 1 % and p99 < 100 ms. protected_pre: [call start+1, t_grant+14] loss < 1 %, p99 < 100 ms.
- Expiry: first sample where 10.0.0.10 has left `intent_v4`. Mark: element for the exact call 5-tuple in `flow4`.
- Secondary (reported only): whole-call p99 minus median of last 3 s, <= 15 ms.
- Valid run: harness exit 0, `end` event, >= 80 % of expected samples, no sampler gap > 1.5 s, and the lease seen
  populated. Invalid runs are kept, listed and repeated once as rep+10. No run is dropped for its result.

## Predictions
- **P0 gate (E0 41-46):** protected_pre, degraded, |onset - expiry| <= 1.0 s in >= 5/6. Fail: stop, investigate.
- **P1 E1:** clean >= 5/6.  **P2 E2:** degraded and |onset - expiry| <= 1.0 s >= 5/6.
- **P3 E3:** clean >= 5/6.  **P4 E4:** clean and call mark 0x4 >= 5/6.
- **P4m E4m:** clean and call mark 0x4 >= 5/6.
- **P5a:** clean 3/3.  **P5k:** no bad packet earlier than 0.5 s before the mark disappears, and
  |onset - mark disappearance| <= 1.5 s, 3/3.

## What each result may support
- P0+P1+P2: the lease ending is the trigger; the controller kill is not.
- P3: the same device's bulk flows (including their budget-boosted TCP) are necessary.
- P4: a recognised port prevents it. This changes port and classification together.
- P4m: the missing Voice mark is necessary; with the mark, port 443 does not matter.
- "Experimentally verified cause for this scenario on this platform" needs P0, P1, P2, P3 and P4m.
- A failed prediction is reported as falsified. Thresholds are not re-tuned.

## Host amendment, 2026-11-29, before any run (no scientific change)
VM files on a dedicated 128 GB USB SSD (ext4 `HALO_VM`, `/mnt/halo-vm`, mount checked by UUID); disk 40 GB
(was 12 GB); runs start from an overlay on a clean provisioned baseline in `snapshots/`; image checksum file
now signature-verified. Configurations, N, metrics, predictions and thresholds are unchanged.
