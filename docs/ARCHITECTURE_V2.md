# HALO-Walk v2 architecture

![HALO-Walk module and data-flow view of the emulated test rig](images/module-architecture.svg)

*Module and data-flow view of the emulated test rig: user interface, analytics and control, emulated devices, gateway, emulated network, and data and evidence. Labels name modules, not the M1–M12 criteria.*

## Devices, gateway and network

```mermaid
flowchart LR
    subgraph Devices[Device: LAN clients]
        Hosts["laptop, gamer, tv1–tv3, pc"]
    end
    subgraph UI[User interface]
        Browser["Browser on a LAN client · /ui dashboard"]
    end
    Switch["sw namespace · br0 bridge"]
    subgraph Edge[Edge: gateway namespace gw]
        LAN["lan0 egress · download CAKE"]
        Forward["Forwarding · inet halo gate and marks"]
        WAN["wan0 egress · upload CAKE"]
        Control["Controller · estimator and classifier (edge analytics), policy and enforcer"]
        Watchdog["Watchdog · SAFE verification"]
        API["FastAPI · /ui, /v1/metrics, /v1/intents"]
    end
    subgraph Network[Network: access link and WAN namespaces]
        Modem["modem · HTB and byte FIFO"]
        ISP["isp · netem propagation delay"]
        WANHosts["wan · traffic endpoints and UDP reflectors"]
    end
    subgraph Data[Data: runtime state and evidence store]
        Runtime[("/run/halo and controller output")]
        Raw[("results/raw")]
    end
    subgraph Analytics[Analytics: offline scoring and statistics]
        Scoring["analyze.py and score_packet.py"]
    end

    Hosts <-->|traffic| Switch
    Switch -->|upload ingress| Forward
    Forward --> LAN --> Switch
    Modem -->|download ingress| Forward
    Forward --> WAN --> Modem
    Modem <--> ISP
    ISP <--> WANHosts
    Browser <-->|HTTP over LAN| API
    Control <-->|NFLOG, conntrack and mark updates| Forward
    Control -->|rate updates| LAN
    Control <-->|byte counters and rate updates| WAN
    Control -.->|probes over WAN path| WANHosts
    Control --> Runtime
    Runtime -->|heartbeat and owner epoch| Watchdog
    Watchdog -->|close marking gate| Forward
    Watchdog -->|restore safe rate| LAN
    Watchdog -->|restore safe rate| WAN
    Watchdog --> Runtime
    API <-->|snapshots and requests| Runtime
    API -->|lease set updates| Forward
    LAN -->|tin counters| API
    WAN -->|tin counters| API
    Runtime -->|scenario runner collects evidence| Raw
    Modem -->|queue samples| Raw
    Raw --> Scoring
```

Legend: **Device** = LAN clients; **Edge** = gateway namespace (controller, watchdog, API, CAKE and nftables);
**Network** = modem queue, ISP delay and WAN endpoints; **Data** = runtime state and the evidence store;
**Analytics** = the estimator and classifier at the edge plus offline scoring; **User interface** = the `/ui`
dashboard in a LAN browser, served by the edge API.

**Open interfaces used:** Linux `tc` CAKE, nftables (maps, meters, conntrack marks), NFLOG, conntrack netlink,
an HTTP/JSON API and the Prometheus text exposition format.

**Why HALO does not rely on static priority rules.** Fixed port, DSCP or device priority cannot know which activity
matters right now: the same laptop runs a work call and a game, calls fall back to TCP/443, and a device can carry
bulk and interactive flows at once. HALO therefore combines per-flow classification with confidence and abstention
(uncertain traffic goes to Best Effort), user-requested time-bounded leases and corrections (overrides), and a
capacity-following shaper. Evidence: static CAKE versus HALO under capacity change (S2X, hybrid), override
correction (S5) and the sudden-call intent scenario (S8); see the [final report](../FINAL_REPORT.md).

`rig/rig_up.sh` connects the LAN device namespaces through `sw` to `gw`. It applies HTB and byte FIFO at
the modem bottleneck, with `m-gw` egress for download and `m-isp` egress for upload. The `isp` namespace
adds propagation delay and can add jitter. `scenarios/run.py::setup_rig()` starts traffic services and
`halo/gen.py::reflector()` on WAN addresses. `scenarios/run.py::config()` starts the controller, API and
watchdog in `gw` for the HALO arms. The rig defaults to IPv4 masquerading, supports routed IPv4, and
routes IPv6. [Rig setup](../rig/rig_up.sh) · [Scenario runner](../scenarios/run.py) · [Traffic generators](../halo/gen.py)

In a deployment, home clients would attach through a switch or Wi-Fi access point to a Linux gateway.
The access modem or optical network terminal and ISP access link would supply the bottleneck, and remote
measurement endpoints would run the UDP reflector. Upload shaping precedes the access bottleneck.
Download traffic already crosses the modem queue before the gateway can shape it on LAN egress.

## Edge control and kernel enforcement

- **Observe and classify.** `Ctl.sniffer()` and `flow_sample()` consume bounded samples from early
  packets. IPv4 uploads use NFLOG before source NAT (`open_ipv4_samples()` and `ipv4_samples()`), and the
  other sampled paths mirror bounded egress frame prefixes to `mon0`. `Ctl.poll_conntrack()` adds directional byte and
  packet deltas. `Ctl.classify()` uses the header and flow-metadata heuristic, including `realtime_step()`
  for ambiguous UDP in heuristic mode. The optional `ml` and `hybrid` modes load the calibrated, two-stage
  XGBoost bundle `halo/model.pkl` through `Model`. Features come from headers, sizes, timing and counters.
  [Controller](../halo/controller.py) · [NFLOG](../halo/nflog.py) · [Classifier](../halo/classifier.py)
- **Estimate and decide.** `Ctl.prober()` and `Ctl._probe_reply()` feed direction-specific one-way delay
  to `DirEstimator`, which computes excess delay against a baseline per reflector. The rate loop reads
  WAN byte counters for achieved rates. `ProbeGovernor` switches between calm and fast sampling, with an optional native calm-mode
  `Sentinel`. `policy.shield_rate()` bounds rate changes. `policy.tin_for()` and `policy.decide_tins()` use
  classifier confidence, explicit overrides, behaviour and tin budgets. Uncertain flows fall back to Best
  Effort. `Ctl._update_tins()` writes the decisions via `Enforcer.nft_batch()`.
  [Estimator](../halo/estimator.py) · [Probe governor](../halo/probe_gov.py) · [Sentinel](../halo/sentinel.py) · [Policy](../halo/policy.py)
- **Enforce.** `Enforcer.install()` installs the gated `inet halo` ruleset and CAKE `diffserv4` on `lan0`
  egress (download, `ingress dual-dsthost`) and `wan0` egress (upload, `dual-srchost nat ack-filter`).
  `halo_forward` initializes packets to Best Effort and consults the `gate` map. `Enforcer.open_gate()`
  enables the jump to `chain marks`, which applies per-flow maps, device overrides and metered lease rules
  for IPv4 and IPv6. The chain saves the effective packet mark in conntrack and restores it to the packet
  on IPv4 SNAT replies before download CAKE. CAKE uses `fwmark 0x0f` to select Bulk, Best Effort, Video
  or Voice. A closed gate keeps the Best Effort path available with the priority rules inactive.
  [Enforcer](../halo/enforcer.py)
- **Verify explicit policy changes.** `push_policy()` queues a shielded request. `Ctl.start_txn()` runs a
  scratch-namespace CAKE check with a two-second deadline configurable via `--shadow-timeout-s`.
  A timeout kills the scratch process group. A timeout or check error retains the previous checkpoint
  and discards the unapplied candidate. On success, `Ctl.apply_txn()` applies the candidate and reads back kernel rates.
  `Ctl.finish_txn()` calls `verifier.verdict()` on pre-change and post-change delay, loss and throughput.
  It commits a new last-known-good checkpoint on measured `NEUTRAL` or `IMPROVED`.
  A regression, too few health samples or a verifier error after apply triggers `Enforcer.rollback()`.
  The event log and dashboard report the reason for insufficient evidence and the recovery outcome.
  A failed restore enters SAFE. Routine estimator updates use the shielded `Ctl._rate_step()` direct-apply path.
  [API](../halo/api.py) · [Controller](../halo/controller.py) · [Verifier](../halo/verifier.py)

## Capacity drop, drain and settle

```mermaid
sequenceDiagram
    participant Rig as rig/set_rate.sh
    participant Modem as Modem bottleneck
    participant Ctl as Ctl rate loop
    participant Est as DirEstimator
    participant Kernel as nftables and lan0 CAKE
    Rig->>Modem: Lower the HTB download rate
    Modem-->>Ctl: Delivery rate falls and reflector delays rise
    Ctl->>Est: on_probe or on_late, then tick with achieved rate
    Est-->>Ctl: Confirm congestion under load and propose bloat_fast_down
    Ctl->>Ctl: shield_rate and _try_drain
    Ctl->>Kernel: Move eligible Voice traffic to Video, then set_rate
    loop Drain while the queue clears
        Ctl->>Est: Update delay votes and delivered-rate evidence
        Est-->>Ctl: Hold or refine the drain rate
    end
    opt Severe collapse with a clear queue
        Est-->>Ctl: Propose drain_reopen at an intermediate rate
        Ctl->>Kernel: Apply the shielded reopen rate
    end
    Est-->>Ctl: Propose settle_at_margin after the clear interval
    Ctl->>Kernel: Apply the settled rate and restore Voice as budget permits
```

`scenarios/run.py::set_rate()` calls `rig/set_rate.sh` to change the access link. HALO detects the change
from probes and counters. `DirEstimator.tick()` uses delivery samples taken while the modem's download queue
is standing to estimate capacity, and the controller uses `policy.voice_floor()` to protect admitted
traffic during the drain. The settle proposal sets the shaper below the current capacity estimate to leave
headroom. The harness records `rate_down`, and `analysis/analyze.py::s2_metrics()` measures adaptation from
that event using both the shaper-rate band and a sustained call-delay condition.
[Rate step script](../rig/set_rate.sh) · [Estimator](../halo/estimator.py) · [Controller](../halo/controller.py) · [M4 analysis](../analysis/analyze.py)

## Intent request, lease and kernel expiry

```mermaid
sequenceDiagram
    participant UI as LAN browser or API client
    participant API as halo.api
    participant Neigh as LAN neighbor table
    participant NFT as inet halo intent sets
    participant State as leases.json
    UI->>API: POST /v1/intents with bearer token, device, class and TTL
    API->>API: auth and lease owner check
    API->>Neigh: device_addrs looks up MAC and learned IP addresses
    API->>API: shield_lease checks class, quota and TTL
    API->>NFT: Enforcer.add_lease installs timed MAC and IP entries
    API->>State: Save the admitted lease after kernel success
    API-->>UI: Return lease ID, expiry and gate enforcement status
    Note over NFT: Eligible bidirectional UDP can use metered Voice priority
    NFT->>NFT: Kernel timeout ends set membership and the lease boost
```

`add_intent()` resolves the LAN device, serializes lease changes and runs `shield_lease()`. Only call and
gaming intents are admitted. The MAC entry applies on upload and the IPv4/IPv6 address entries apply on
download. Eligible traffic is metered and excess traffic keeps its ordinary classification. For a requested
TTL of `ttl` seconds, the kernel installs each element with an effective timeout of `max(1, ttl - 1)` seconds.
On creation and renewal, the API timestamps `granted_at` when nft confirms the transaction and publishes
`expires_at = granted_at + ttl`. The kernel starts its timer at installation. For TTLs above one second,
the nominal expiry margin is one second and the ack delay can add to it. The kernel independently
expires the lease by the published deadline even if the controller and API have stopped.
The older `final-w22` S4 r941 receipt reports a 15 s API interval for a 16 s request. W24 restored
the full requested API interval and verified it in guest unit tests. W26 S4 includes later live receipts.
[Lease timing provenance](../experiments/w27/W27_REPORT.md#lease-timing-and-diagnostic-switches)

The lease scorer checks the configured timeout on the matching element in both active-set
snapshots. It separately checks that the first empty poll is after controller kill and at or
before the published deadline.

`renew_intent()` replaces timed entries, `del_intent()` removes them, and `list_intents()`
exposes both kernel and registry views. The dashboard displays the kernel-backed lease status alongside
registry information. CAKE host isolation and metered UDP admission support the S4 bulk floor observed
under admitted leases.
The broader CN-04 and EV-03 starvation requirements remain partial. [Intent API](../halo/api.py) · [Lease rules](../halo/enforcer.py) · [Dashboard metrics](../halo/dashboard_metrics.py)

### Override and policy authorization

Set `HALO_API_TOKENS` to comma-separated `name:token` bindings and `HALO_API_ADMINS` to comma-separated
principal names. Whenever named authentication is configured, only admins can submit
`POST /v1/policy`. A named non-admin needs an active lease covering the target device to
apply any device or flow override. Admins can apply overrides without a lease. Named grants
reject intersecting overrides held by another principal, including device MACs or known IP
aliases that match the LAN endpoint of a flow. With only `HALO_API_TOKEN`, the shared bearer
retains operator access and lease owner names are labels.

Overrides accept 1–7200 seconds. Replacing an active override on the same target resets its
expiry using the new TTL, capped at the authorizing lease's deadline when applicable.
Revoking a lease or shortening it past an override's deadline removes affected overrides.
Successful override renewals share a 0.5-second minimum gap per principal.
For both the controller and nftables, an active device IP override takes precedence over
an active exact flow override. The controller can apply the Voice shield's per-flow Video
downgrade within the selected override's lifetime. Controller mark timeouts use the
remaining lifetime of the selected override.
Call, gaming, and streaming overrides share the priority grant quota with leases, with one slot
per named principal and two total by default. In named mode, admission involving a priority
override reserves 4 Mbit/s download and 2 Mbit/s upload per grant, using the existing lease
meter rates as the reservation size. The total must fit within 25% of the current CAKE shaper
rate in each direction. This is an admission check. CAKE schedules traffic in each tin and
the existing nftables meters apply to lease boosts. [API implementation](../halo/api.py)

The intent sources, suppression, atomic adjust and auto-intent service are specified in [INTENT_LAYER.md](INTENT_LAYER.md).

## Controller kill, watchdog and verified SAFE

```mermaid
sequenceDiagram
    participant Ctl as Ctl.run
    participant State as Owner, heartbeat and SAFE files
    participant Rig as S6 harness
    participant WD as watchdog.main
    participant Enf as enforcer.enforce_safe
    participant Kernel as nftables and CAKE roots
    Ctl->>State: Take exclusive lock, publish epoch and update heartbeat
    Rig->>Ctl: SIGKILL
    Note over State: Controller exit releases the lock and stops heartbeats
    WD->>State: Check ownership and heartbeat
    WD->>Enf: Request SAFE for the observed epoch
    Enf->>State: Acquire lock and confirm epoch
    Enf->>Kernel: Close marking gate, restore configured CAKE rates and flush priority entries
    Enf->>Kernel: Read back closed forward-gate wiring and both CAKE roots
    Enf->>State: Write safe.json
    Enf-->>WD: Return verification result
    WD->>State: Record outcome in watchdog_trip.json
```

`owner.acquire()` serializes controller and SAFE writers. `owner.publish()` records the epoch, PID and
process start time. A dead controller releases ownership immediately. For a stale controller still holding
the lock, `owner.fence()` validates the process identity and lock holder and signals it through a pidfd
before takeover. `safe_state()` checks kernel state before recording success. `watchdog.main()` only records
`t_safe` after verified, fenced completion, retries failures and rechecks SAFE while the epoch is idle.
`GET /v1/health` checks an epoch-matched SAFE record against a fresh kernel read-back when the check is due.
[Owner lock](../halo/owner.py) · [Watchdog](../halo/watchdog.py) · [SAFE and verification](../halo/enforcer.py) · [Health endpoint](../halo/api.py)

## Runtime data, dashboard and offline evidence

| Location | Producer and contents |
| --- | --- |
| `/run/halo` (default `HALO_STATE`) | Controller `heartbeat`, `flows.json` with classification and per-flow counters, and `probe_metrics.json` with rolling RTT, one-way and excess delay, jitter and probe loss. `owner.lock`, `lkg.json`, `safe.json` and `watchdog_trip.json` record ownership and recovery. The API writes `leases.json`, `overrides.json` and `txn_request.json`. |
| Controller `--out` (default `/tmp/halo_ctl`) | `telemetry.csv` records shaped, achieved and estimated rates plus excess delay and control state. `events.jsonl` records decisions and recovery events. The `start` event records the effective Boolean settings for `HALO_HEUR_SIZE_ACTS` and `HALO_DEBUG_NO_CTPOLL` under `diagnostics`. The scored historical runs did not record those settings. Collection mode adds `raw_flows.jsonl` with flow keys, sample times, signed sizes, TTL and counter bins. Set `HALO_CTL_OUT` on the API to the same output directory. |
| `results/raw/<scenario>/<arm>/r<rep>` | The scenario runner records seeds, link configuration and phase events in `meta.json`, traffic-generator logs and latency/throughput observations, controller output under `ctl/`, modem queue samples from `rig/sample_modem.py`, CAKE/nftables snapshots and `flows.json` when available. S6 also copies SAFE and watchdog evidence. |

HALO does not decrypt or store user traffic payloads. The bounded NFLOG and mirrored packet prefixes can
include bytes past short headers. `flow_sample()` extracts only header metadata, and the controller stores
the derived features. Flow keys and lease records can contain device and IP identifiers.
[Sample parser and collection](../halo/controller.py) · [Probe metrics](../halo/probe_metrics.py) · [Modem sampler](../rig/sample_modem.py)

`GET /ui/` serves the dashboard bundle built from `ui/` into `halo/ui_dist/` (static files only, strict
`Content-Security-Policy` with `script-src 'self'` and `connect-src 'self'`; any other path under `/ui/` falls back to
`index.html` because the app routes with the URL hash). If the bundle is missing, `/ui/` answers 503 and the rest of the
API is unaffected. The app keeps the bearer token in memory only and sends it to `GET /v1/metrics`, `GET /v1/devices`,
`GET /v1/flows`, `GET /v1/intent-events` and the `/v1/intents` and `/v1/overrides` write endpoints; it polls only
`/v1/metrics` continuously and the others only while their page is open. A failed request shows n/a and the error; the
dashboard never substitutes archived numbers for live ones. `DashboardMetrics.snapshot()` caches live measurements collected from
CAKE, the marking gate, flow counters, leases and controller and probe output. The UI displays link state,
delay, jitter and loss, tin throughput and backlog, per-device bytes, Jain fairness, intent status and
recent events. `HALO_API_TOKEN` is a shared credential. `HALO_API_TOKENS` maps credentials to named
principals for lease ownership. `GET /ui`, `GET /v1/health` and Prometheus `GET /metrics` are public on the
API listener, which defaults to the gateway LAN address.
[Dashboard](../ui/src/dash/Dashboard.tsx) · [Metrics collector](../halo/dashboard_metrics.py) · [API](../halo/api.py)

`analysis/analyze.py` produces the M-series summaries, tables and figures from the raw scenario runs.
`analysis/score_packet.py::score_packet()` inventories runs against an optional frozen plan, pairs arms by
repetition and seed, and calls `analysis/stats_core.py` for exact signed-rank decisions, Hodges–Lehmann
estimates and Walsh intervals. Acceptance tables use exact sign-test intervals for the median. Output
includes `per_run.csv`, `report.json`, `report.md` and `report_digest.txt` with hashes for provenance.
[Analyzer](../analysis/analyze.py) · [Packet scorer](../analysis/score_packet.py) · [Exact statistics](../analysis/stats_core.py)

## Module contracts

| Module | Inputs | Outputs | States and transitions | Failure handling | Success condition |
| --- | --- | --- | --- | --- | --- |
| Observation and classification | Early packet prefixes, timestamps, conntrack tuples and counters, optional model and overrides | Flow class, confidence, abstention and requested tin | New flow, heuristic or model stage 1, model horizon updates, explicit override, expiry or idle eviction | Ignore unsupported headers and retain Best Effort on uncertainty or model failure | A flow has a LAN-first key, a broad class with confidence, and a tin consistent with the policy |
| Directional estimation and probe governor | Per-reflector delay, byte counters, advertised rates and recent samples | Capacity estimate, proposed rates and probe cadence | Calm sampling, fast sampling on alerts, drain, reopen and settle during a capacity drop | Treat missing probe replies as loss and use bounded controller decisions during degradation | Measure steady-state error, step response and stability against M4 and M5 |
| Policy and enforcement | Lease or override, flow decision, candidate rates and configured bounds | CAKE rates, nftables marks, leases and admission result | Closed gate during install, open after read-back, active lease until kernel timeout, closed in SAFE | Reject out-of-bounds requests, preserve a bulk path, and close the gate on failed installation | Read back the intended shapers and priority map, and observe the bulk floor in S4 under admitted leases |
| Transaction verifier | Candidate policy, shadow result, read-back, pre/post delay, loss and throughput | Rejection, commit, rollback or SAFE result | Bounded shadow check, tentative apply, health window, commit or rollback | Retain the checkpoint if the shadow check cannot finish. Restore and verify the checkpoint on regression or insufficient post-apply evidence, then enter SAFE if restoration fails | Commit on measured neutral or improved health, or verify recovery within the registered budget |
| Watchdog | Heartbeat, ownership epoch and configured fallback rates | Fencing and verified SAFE receipt | Initial grace, monitor, fence, apply and verify SAFE, recheck or repair | Abort stale epochs and retry bounded SAFE attempts | Current ownership is fenced, the gate is closed and both SAFE shaper rates read back |
| API and dashboard | Authenticated requests, lease registry, controller and kernel metrics | Admission and correction receipts, confidence, metrics and recovery events | Validate, apply or enqueue, return receipt, refresh dashboard snapshots | Reject invalid authentication, input or ownership and expose stale or unavailable measurements | Requests report the actual enforcing state and recovery observations agree with raw artifacts |

## Test topologies

The following topologies describe the current HALO-Walk validation campaign.
### No-Ethernet physical path

**physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)**

```text
Android workload bound to wlan0
  ↕ Wi-Fi LAN (HALO-Walk-Test)
Linux gateway (HALO marks, CAKE and forwarding/NAT)
  ↕ USB tether (gateway WAN)
Same handset's tether service
  ↕ mobile radio
Cellular ISP ↔ Internet test endpoint
```

The handset plays two roles. The workload uses the hotspot as its Wi-Fi LAN, while the handset's USB
tether service supplies cellular upstream to the gateway. The harness checks that the USB public path
differs from the venue path, then uses Wi-Fi-bound probes and gateway/USB counters to verify traversal.
The gateway returns to its original venue Wi-Fi profile during cleanup.
[Harness](../hw/run_w23.py) · [Physical trial report](evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md)

| Result class | Traffic path |
| --- | --- |
| hybrid (physical phone over venue Wi-Fi, emulated WAN) | Phone → venue access point → Linux gateway station interface → namespace link, modeled bottleneck and traffic endpoint. |
| native (host kernel netns) | Local workload namespaces → gateway namespace → modeled WAN and upstream service, all on the host kernel. |
| emulation (disposable KVM guest) | Workload, gateway, modeled modem and ISP namespaces inside a disposable guest. |

[Validation archive](evidence/hardware/README.md)
