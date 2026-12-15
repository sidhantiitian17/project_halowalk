# Intent layer: devices panel, auto-intent and natural-language front end

Status: implementation and unit-test evidence only (FastAPI TestClient, fake kernel). No live KVM or
Wi-Fi run of the new modules has been made. Measured results are limited to the labelled post-hoc demos at
the end of this file.

## 1. Mapping to the official problem statement

Wording comes from `research/requirements/requirements.json`. Status changes are recorded in
`research/requirements/REQUIREMENT_STATUS.json`, never above what the evidence supports.

| ID | Official wording (abridged) | What this layer adds | Evidence level now |
| --- | --- | --- | --- |
| CS3-CH-02.* | Temporary user intent, e.g. prioritising a work call, while retaining fairness | Devices panel (timer with custom h/m/s, chips, atomic adjust, cancel), auto-detected call leases, Laya front end. All through the one lease path and the same shield | unit tests; live S8 pending |
| CS3-DL-05 | API or user interface for temporary service intent | `/ui` Devices panel and Intent activity, `PATCH /v1/intents/{id}`, `GET /v1/devices`, `GET /v1/intent-events` | unit tests |
| CS3-CN-05.* | Classifiers expose confidence and allow correction | Per-device "Now running" with confidence or "abstained", "Fix class" via `/v1/overrides`; auto-intent never acts below its confidence floor, Laya confirms below 0.8 | unit tests |
| CS3-CN-10.* | Automated remediation bounded, observable, reversible; failure returns to a safe state | Auto leases: short TTL, hourly ceiling, 6 Mbit/s demotion guard, user cooldown, kernel-timed expiry, detector crash means no new leases. Every action is an event on the dashboard | unit tests |
| CS3-CH-05.* | AI compared with a deterministic baseline, must improve a measurable outcome | `client/laya_intent/rules.py` is the deterministic baseline of the same interface as the Laya parser; labelled utterance file and comparison script | post-hoc demo of the rule parser only; Laya parser not run |
| CS3-CH-04 | Inputs, outputs, state transitions, failure handling, success conditions per module | Sections 3 to 6 below | document |

Laya is pitched as a multilingual natural-language intent front end, evaluated against a rule parser. It is
not claimed to improve QoS: the QoS effect comes from the lease, which is identical whichever front end made
the request.

## 2. Invariants

1. One path. Every intent from the UI, from auto-detection or from Laya is `POST /v1/intents`, with
   `DELETE /v1/intents/{id}` and the atomic `PUT`/`PATCH /v1/intents/{id}` for change. No new module writes
   nft or tc. `shield_lease`, the per-principal quota, the 25 % Voice budget in named mode, the
   concurrency cap and the TTL maximum apply to every source. Shield decisions are a function of the request
   and the registry, never of `source`.
2. Every lease records `source` in `{ui, auto, laya, api}` and a human-readable `reason` (at most 200
   characters). Each admit, reject, renew, adjust, cancel and suppression is appended to `events.jsonl`
   (`kind = "intent"`) and shown on the dashboard.
3. Kernel-timed expiry stays authoritative. No module relies on a later delete. `expires_at` is
   `granted_at + ttl`; the kernel element timeout is `max(1, ttl - 1)` seconds.
4. User beats auto. A `DELETE` whose `source` is not `auto` records a suppression for that device MAC
   (`HALO_AUTO_COOLDOWN_S`, default 1800 s). While it lasts the API rejects `source=auto` requests for that
   device with `auto_suppressed_by_user`. The suppression is visible on the dashboard. An auto lease can never
   replace a lease owned by anyone else (`device_already_leased`).
5. Low confidence never applies silently: auto-intent needs p >= 0.9 for 3 s; Laya below 0.8 needs an explicit
   confirmation; an abstaining classifier flow is never a trigger.
6. No payload decryption. Auto-intent reads only the controller's `flows.json` (class, confidence, rate, tin).
   IPv4 and IPv6 are both handled (flows keyed by LAN address; the API resolves the MAC and every address).
7. No secrets in git. Tokens come from the environment (`HALO_API_TOKEN`, or the client's `--token`/env).

## 3. Server changes (`halo/api.py`, `halo/intent_log.py`)

### 3.1 Data contracts

`POST /v1/intents` body gains `source` (default `api`) and keeps `reason`. Response and registry record gain
`source`. Records without `source` read as `api`.

* Validation. For an explicit `source` of `ui`, `auto` or `laya`, a `ttl` outside `1..Limits.max_lease_ttl`
  returns 422 `ttl_invalid(1..7200)` before the shield runs. The default `api` source keeps the historic
  409 `ttl_out_of_bounds` so existing clients and tests are unchanged. For valid input the shield result is
  the same for every source (tested).
* `PATCH /v1/intents/{lease_id}`: `{owner, delta_s | remaining_s, reason?}`; exactly one of the two. The new
  remaining time must be in `1..max_lease_ttl`, else 422. It runs the same code as `PUT` (one
  `renew_lease` nft transaction: destroy and add in a single `nft -f -`, so there is no gap) and re-applies
  the shield. Cancel is `DELETE`.
* `DELETE /v1/intents/{lease_id}?source=ui|laya|api|auto`. An auto-sourced lease may be cancelled by any
  authenticated principal (the user acting on a system-created lease); other leases keep the owner rule.
* `GET /v1/devices` returns `{t, limits:{ttl_min, ttl_max, presets}, devices:[...]}` with per device: `mac`,
  `label`, `ipv4[]`, `ipv6[]`, `now_running` (`cls`, `p`, `abstained`, `tin`, `rate_mbit`, `ip`, `flows`;
  null when no fresh flow), `lease` (`source`, `reason`, `cls`, `owner`, `granted_at`, `expires_at`),
  `override`, `suppressed_until`. `t` is the server clock; the UI countdown is `expires_at - (t + elapsed)`
  and never a locally started timer.
* `PUT /v1/devices/{mac}/label` `{label}` stores a label (1..40 printable characters) in
  `<data>/device_labels.json` (`HALO_DATA_DIR`, default `data/`). Labels are cosmetic metadata, readable and
  writable by any authenticated principal.
* `GET /v1/intent-events?limit=50` returns the intent timeline, newest first, each with a one-line
  `summary`, plain-word `reasons_plain` and synthetic `expired` rows (section 3.3).
* `POST /v1/overrides` accepts optional `source` and `reason` (used by the Laya `deprioritize` action) and
  logs an intent event. Authorization is unchanged.

### 3.2 State machine of a device's lease (server view)

```
NONE --POST ok--> ACTIVE --PUT/PATCH ok--> ACTIVE (new expires_at, single nft transaction)
ACTIVE --DELETE--> NONE            (non-auto source also starts SUPPRESS(mac, now + cooldown))
ACTIVE --kernel timeout--> NONE    (registry row lapses at expires_at; shown as "expired")
any    --shield reject / enforcement error--> unchanged (409/503, event logged)
SUPPRESS --now > until--> auto allowed again
```

Failure handling: an nft failure leaves the previous state (the existing undo path); a registry write
failure rolls the kernel back; an event-log write failure is swallowed (observability must never block
enforcement) but counted in the process log.

Auto budget. For `source=auto` the API keeps a ledger of covered intervals per MAC
(`auto_ledger.json`). Admission adds the new coverage, `HALO_AUTO_CEILING_S` (default 1800 s) per rolling
hour per device; beyond it the request is rejected with `auto_hourly_ceiling`. Renewals count only the time
not already covered.

### 3.3 Timeline construction

`intent_log.build_timeline(events, now)` is a pure function. It walks the intent events in time order and,
per MAC, emits an `expired` row at `expires_at` for every lease-extending event (admit, renew, adjust) that is
not followed by a cancel or a later extension before that time. Expiry is therefore derived from the
registry deadline, which the kernel enforces independently; nothing writes an "expired" line at runtime.

Success: every action in the dashboard timeline has `source`, a time, a reason and either an applied
decision or plain-word reject reasons.

### 3.4 Who counts as auto

With named tokens (`HALO_API_TOKENS`), the detector is the principal(s) listed in `HALO_AUTO_PRINCIPALS`
(default `auto`). Every request from that principal gets the auto rules (user cooldown, hourly ceiling) and is
recorded as `source=auto` whatever the body says; any other principal sending `source=auto` gets 403
`auto_source_requires_auto_principal`. A lease keeps the `source` it was created with: `PUT`/`PATCH` log the
actor's declared source in the event but never change the stored one, and an auto lease keeps its limits on
renewal. With only the shared `HALO_API_TOKEN` there is no identity, so the declared source is used
(documented limitation; use named tokens for enforcement).

## 4. Devices panel (dashboard Intents page, `ui/src/dash/pages.tsx`)

React text-node rendering only (no HTML sinks; a unit test checks the source). Inputs: `/v1/metrics` every 2 s;
`/v1/devices` every 3 s and `/v1/intent-events` every 5 s while the Intents page is open. Per row: editable label (saved
on blur or Enter), MAC and addresses, "Now running" (class, confidence or "abstained", tin, Mbit/s), "Fix class" (calls
`/v1/overrides` for the dominant flow's address, 30 min), priority timer (preset chips from `limits.presets` and custom
h, m, s fields), live countdown, adjust buttons (−5 min, +5 min, cancel). Client validation:
total seconds >= 1 and <= `limits.ttl_max` (shown next to the fields). The server validates again.
1 h 35 m 50 s is 5750 s. Rejections are rendered with the plain-word table (section 7), keeping the
original code in a tooltip.

States: DISCONNECTED (no token), IDLE (no lease), LEASED (countdown), BUSY (request in flight, buttons
disabled), ERROR (plain-word message, state re-read from the server on the next poll). A failed request
never leaves the UI believing a lease exists: rows are redrawn from the server on every poll.

## 5. Auto-intent (`halo/autointent.py`)

A separate small service, `python3 -m halo.autointent` (env `HALO_API_TOKEN`, `HALO_AUTO_API`, default
`http://10.0.0.1:8080`). It runs beside the controller, not inside it, for two reasons: a detector crash
cannot affect rate control or enforcement, and it adds nothing to the M12 controller CPU budget.

Inputs: `flows.json` (class, p, abstain, override, rate_dn, tin per flow; at most 10 s old), the
`GET /v1/devices` MAC and label map, an optional `call_hints.json` list of device addresses (a client "call
active" hint is a signal only: it is added to the reason text and can never create a lease).
Output: only `POST /v1/intents` (source `auto`, cls `call`, ttl 600, owner `auto`) and `PUT /v1/intents/{mac}`
renewals. It never deletes and never writes nft or tc.

Configuration (defaults): `min_conf` 0.9, `min_s` 3.0, `gap_s` 0, `classes` {call} (gaming optional; bulk and
streaming are refused at construction), `ttl_s` 600, `renew_frac` 0.5, `persist_grace_s` 6.0,
`max_rate_mbit` 6.0 (the controller's `voice_envelope` demotion threshold), `backoff_s` 60.

Per device state machine (one tick per second):

```
IDLE      --qualifying flow--> CANDIDATE(since)
CANDIDATE --a tick without a qualifying flow--> IDLE      (no gap tolerated: p >= 0.9 on every tick)
CANDIDATE --qualifying for >= min_s--> REQUEST
REQUEST   --201--> ACTIVE(expires_at)         (one POST)
REQUEST   --409/404/503--> BACKOFF(until)     (log reason, do nothing else)
ACTIVE    --call persists and remaining <= ttl*renew_frac--> PUT renew --> ACTIVE
ACTIVE    --no qualifying flow for > persist_grace_s--> ENDED   (stop renewing, no delete)
ACTIVE/ENDED --now >= expires_at--> IDLE      (the kernel already removed the element)
BACKOFF   --now >= until--> IDLE
```

A flow qualifies when it is not abstaining, has no user override, its class is allowed, `p >= min_conf` and
its download rate is at most `max_rate_mbit`. A flow above the threshold is the same behaviour that the
controller demotes, so it never earns a boost. Server rejections that end in BACKOFF are logged with the
plain reasons (quota, concurrency, device already leased, `auto_suppressed_by_user`, `auto_hourly_ceiling`).

Failure handling: an exception inside a tick, a malformed `flows.json` or a missing API sets `faulted` (or
skips the tick for transient I/O); once faulted the detector issues no further request, existing leases
expire in the kernel, and the controller is untouched. Restart clears the state (leases from before the
restart are not tracked; they expire in the kernel).

Success conditions: exactly one lease for a call that starts; renewals while it lasts; no request after it
ends; no request while suppressed, over the ceiling, over 6 Mbit/s, for abstaining flows, or for bulk and
streaming; every request carries a one-line reason, for example
`call detected on Rahul's laptop (p=0.96 for 3 s, rule call>=0.90/3s) -> 10 min priority`.

## 6. Laya client (`client/laya_intent/`)

Runs on the user's device, never on the gateway. It talks to the same API with the user's bearer token.

Pipeline: text -> `Parser.parse(text, labels) -> ParsedIntent` -> confidence gate -> API calls.

`ParsedIntent`: `action` in `{boost, stop, extend, deprioritize}` (or `none`), `cls`, `duration_s`, `target`
(`self` or a label), `confidence`, `parser`. Parsers: `RulesParser` (keyword and regex baseline, English,
Hindi, Hinglish) and `LayaParser` (adapter over `laya.Agent.predict`). The duration always comes from the
deterministic number and unit parser (`duration.py`), which understands digits, English and Hindi number
words, hours, minutes and seconds; the model is asked only for action, class and target.
Target: default is the requesting device (its LAN address, found from the route to the gateway or
`--device-ip`); a named target must match a friendly label returned by `GET /v1/devices` (case-insensitive,
with a small synonym table such as kids or bachche), otherwise the request is refused with the list of known
labels.

Gate: confidence < 0.8 -> `confirm(plain-words question)` must return true before anything is sent;
>= 0.8 -> applied at once, then a 10 s undo window (`undo()` reverses it through the same API). The client always sends its own owner name (never the lease's); a refusal such as `not_lease_owner` is shown in
plain words and not retried. Undo of a
stop re-creates the lease with its previous remaining time; undo of an extend restores the previous remaining
time; undo of a boost cancels it (which, like any user cancel, starts the auto cooldown for that device).
API mapping: boost -> `POST /v1/intents` (source `laya`, reason = original text truncated to 120
characters); stop -> `DELETE`; extend -> `PATCH delta_s`; deprioritize -> `POST /v1/overrides` with
`cls=bulk` (leases only promote; this is the existing operator correction and needs a lease or an admin in
named mode). History is written to disk only with `--save-history PATH`.

Laya adapter status: written against the README of laya 0.5.12 (`laya.Agent().predict(text, questions)`
returns `answers[q]["choice"]`, `probabilities`, `abstain`). The adapter has not been executed here, so it is
marked UNVERIFIED in code and in the report. It is tested with a stub that returns the README output shape.
`client/requirements-laya-client.txt` pins `laya==0.5.12`. Weights are downloaded by laya at first use and are
never committed. Licences are in `THIRD_PARTY_LICENSES.md`.

## 7. Plain-word reasons

| Code | Shown as |
| --- | --- |
| `owner_quota` | You already have a priority running. Only one per person at a time. |
| `max_concurrent_leases(N)` | The network already has the maximum of N priorities running. |
| `only_interactive_boost` | Only calls and gaming can be prioritised. Downloads and video cannot. |
| `ttl_out_of_bounds(..)`, `ttl_invalid(..)` | The time must be between 1 second and the maximum shown. |
| `priority_budget_dl`, `priority_budget_ul` | Not enough protected bandwidth is left for another priority. |
| `device_already_leased` | Someone else already has a priority on this device. |
| `auto_suppressed_by_user` | Automatic priority is paused for this device because you cancelled it. |
| `auto_hourly_ceiling` | Automatic priority has used its limit for this device this hour. |
| `device_not_found_on_lan` | The gateway cannot see this device on the network right now. |
| `not_lease_owner` | This priority belongs to someone else. |

## 8. Tests (tests_halo/, no root, fake kernel)

`test_intent_layer_api.py` (timer 5750, 0 s, negative, over max, label store, devices view with server
`expires_at`, single nft transaction for adjust, source parity, suppression, ceiling, events and timeline,
kernel expiry independent of the controller), `test_autointent.py` (state machine on a fake clock),
`test_laya_intent.py` (parsers, duration, gate, target default, undo, stub adapter), plus the dashboard page
checks.

## 9. Limits and open items

* S8 ran in KVM with N = 6 per arm ([S8 results](../experiments/s8-posthoc/RESULTS.md)), and a plain-language lease ran live on real devices in the [2026-12-12 live gateway test](evidence/live-gateway-20261212/README.md).
* Auto-intent keeps one lease per principal (`leases_per_owner = 1`): two simultaneous calls on two devices
  need two auto principals. That is the existing shield, not changed here.
* Device identity for IPv6 privacy addresses relies on the neighbour table; a device that has not spoken
  recently is not listed.
* The NL benchmark has 227 labelled utterances. They were written by the implementer, so the set is not independent.
* Cancelling another principal's auto lease is allowed to any authenticated principal. Flagged for review.

## 10. S8 sudden-call plan (post-hoc, emulation, not part of the pre-registered matrix)

Wiring: `scenarios/s8.py` (job plan and dry-run) and the `S8N`, `S8A`, `S8U`, `S8L` branches in
`scenarios/run.py`. Link 20/4 Mbit/s, an 8-flow bulk download on `pc` for the whole run, then a 30 s call
on `laptop` (UDP 443, so port rules cannot help) starting at 10 s. Arms: `S8N` no intent, `S8A`
`halo.autointent` running in the gateway namespace, `S8U` a `source=ui` timer posted 15 s after the call
starts, `S8L` a `source=laya` request at +15 s with the text "next 1 hour meri call smooth rakho" (the parse is
simulated; no model is used in the rig). Config is always C3.

## 11. Demo results (post-hoc, demo, not experiments)

First NL benchmark demo (post-hoc, the first 39 hand-written utterances of `client/laya_intent/data/nl_utterances.jsonl`,
English, Hindi, Hinglish, misspellings, ambiguous and adversarial; the labels were written before the first run and the
rule parser was not tuned afterwards; the set is not independent). The set was later extended to 227 utterances; on the
full set the rule parser reached 0.749 action accuracy against 0.405 for Laya 0.5.12 ([FINAL_REPORT §6A](../FINAL_REPORT.md#6a-results-on-the-final-code-post-registration)).
Command: `python3 -m client.laya_intent.bench --parser rules`. Output: `client/laya_intent/data/nl_demo_rules.json`.

| Parser | action | exact (all fields) | class | duration | target | applied without confirm | silently wrong | applied on non-requests | sent to confirm |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rules.py | 30/39 (0.769) | 29/39 (0.744) | 0.818 | 0.903 | 0.968 | 23 | 0 | 0 | 8 |
| Laya | not run on this 39-utterance demo; see the 227-utterance benchmark below | | | | | | | | |

By category (action correct): english 10/12, hindi 6/6, hinglish 7/7, misspelling 1/4, ambiguous 3/4,
adversarial 3/6. The rule parser misses paraphrases without a keyword and misspelt keywords; those are the cases a
multilingual model could help with, and whether it does is not shown here. Exact command to compare once Laya is
installed in a throwaway client venv: `pip install -r client/requirements-laya-client.txt` then
`python3 -m client.laya_intent.bench --parser laya --out /tmp/laya_demo.json`.

Extended NL benchmark (POST-HOC, 227 labelled utterances: the 39 above plus 188 written before any parser run on them;
categories english 52, hindi 26, hinglish 31, misspelling 22, ambiguous 28, adversarial 28, non_request 40; 86 rows
have gold action none; not independent of the implementer; the rule parser was not tuned after the run). The extension
was committed before the run. Commands: `python3 -m client.laya_intent.bench --parser rules --out client/laya_intent/data/nl_bench_rules.json`
and the same with `--parser laya` in a throwaway venv with `laya==0.5.12` (CPU, weights in a temp cache, nothing committed).
Latency is parser.parse wall time per utterance on the benchmark host (rules in-process; Laya on CPU, includes no model load).

| Parser | action | exact | duration | applied on non-requests (confident) | silently wrong | wrong device (of acted) | wrong duration (of acted) | correct abstain (non-requests) | latency median / p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rules.py | 0.749 | 0.714 | 0.872 | 8 | 16 | 1 / 119 | 0 / 119 | 58/86 (0.674) | 0.057 / 0.073 |
| Laya 0.5.12 (laya-multilingual) | 0.405 | 0.304 | 0.851 | 1 | 21 | 39 / 122 | 6 / 122 | 38/86 (0.442) | 211.9 / 235.3 |

Reading: on these labels the Laya adapter, as written (zero-shot typed questions, no calibration, no tuning), is
less accurate than the rule baseline overall and in every category except misspelling (action 8/22 against 5/22); it applies
fewer non-requests without a confirm (1 against 8); it sends most inputs to the confirm path (135 against 34). Its latency is about 0.2 s per utterance on
this CPU host. The client runs off the gateway, so no gateway process is added by design; no gateway CPU was measured
for it. The rule parser's 8 confident applies on non-requests (for example "the internet is slow", "turn off the
firewall") are still bounded by the gateway: the intent API only admits calls and gaming, with TTL, quota and shield
checks. Adapter status: `VERIFIED = True` records only that the real laya 0.5.12 call shape matches the adapter.

S8 sudden call: *(updated 2026-12-07)* ran post-hoc in KVM with N = 6 per arm (reps 1201–1206, 24 runs); results in
[experiments/s8-posthoc/RESULTS.md](../experiments/s8-posthoc/RESULTS.md). The original run recipe, kept for replay:

```
python3 scenarios/s8.py --reps 1201 1202 1203 > /tmp/s8.jobs
~/halowalk/.orchestra/vmlab/vmlab.sh s8-posthoc-1 <repo> /tmp/s8.jobs
```

Job lines look like `S8A C3 1201` (arms `S8N`, `S8A`, `S8U`, `S8L`). The post-hoc scorer is `analysis/s8_posthoc.py`; `analysis/analyze.py` is untouched.
