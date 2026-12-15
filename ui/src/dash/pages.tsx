import { useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { apiAvailable, MARKING_OFF_MESSAGE, type HeartbeatStatus, usePolled, useSession, writeJson, type DevicesResponse, type LanDevice, type MetricsSnapshot, type TinRow } from "../lib/api"
import { claim, evidence, fact, fmt, repoUrl, type Claim, type Environment } from "../lib/evidence"
import { EnvBadge, SourceBadge, StatusBadge } from "../components/Badges"
import { formatDuration, parseDuration, plainReason, remainingSeconds } from "../lib/intentPure.js"
import { Bar, Card, CLS_COLOR, CORRECTION_CLASSES, Empty, Kpi, LineChart, LiveTable, LiveCell, TIN_COLOR } from "./ui"
import type { Mode } from "./Dashboard"
import { LayaPrompt } from "./laya"
import { NetworkTopology } from "./NetworkTopology"
import { ExperimentStatus } from "./ExperimentStatus"
import { AdminCredential } from "./AdminCredential"

type PageProps = { mode: Mode }

/* ------------------------------------------------------------------ shared pieces */
// Set VITE_HALO_ENV when the deployment environment is known at build time.
const liveEnv = import.meta.env.VITE_HALO_ENV as Environment | undefined
const LiveBadge = () => (
  <span className="flex gap-1"><SourceBadge source="live" />{liveEnv && <EnvBadge env={liveEnv} />}</span>
)

function RecBadge({ c }: { c: Claim }) {
  return (
    <span className="contents">
      <SourceBadge source="recorded" />
      <EnvBadge env={c.environment} />
      <StatusBadge status={c.status} />
    </span>
  )
}

function RecordedKpi({ id, label, hint }: { id: string; label?: string; hint?: string }) {
  const c = claim(id)
  return (
    <Kpi label={label ?? c.label} value={c.value} unit={c.unit} digits={4} badge={<RecBadge c={c} />}
         hint={<>{hint ? hint + " · " : ""}n {c.n} · <a className="underline" href={c.url} target="_blank" rel="noreferrer">source</a></>} />
  )
}

function SourceLink({ path, children }: { path: string; children: ReactNode }) {
  return <a className="text-sky-700 underline underline-offset-2" href={evidence.repo + path} target="_blank" rel="noreferrer">{children}</a>
}

function FactNote({ id, prefix }: { id: string; prefix?: string }) {
  const f = fact(id)
  return (
    <p className="text-[12.5px] leading-relaxed text-slate-600">
      {prefix && <b className="text-slate-700">{prefix} </b>}“{f.text}” <a className="text-sky-700 underline" href={f.url} target="_blank" rel="noreferrer">source</a>
    </p>
  )
}

/** Live pages need a connected gateway; otherwise they say so and show nothing else (no archived stand-ins). */
function GatewayAccess({ children }: { children: ReactNode }) {
  const s = useSession()
  if (!apiAvailable) return <Empty>Open the gateway dashboard to use Live.</Empty>
  if (s.state === "unauthorized") return <Empty>The gateway rejected the token. Enter a valid API token above.</Empty>
  if (!s.token) return <Empty>Sign in to the gateway to use this page.</Empty>
  return <>{children}</>
}

function NeedLive({ children }: { children: (m: MetricsSnapshot) => ReactNode }) {
  const s = useSession()
  return <GatewayAccess>
    {s.state === "error" ? <Empty>Live metrics unavailable. {s.error} The dashboard will retry.</Empty>
      : !s.metrics ? <Empty>Waiting for the first metrics sample…</Empty> : children(s.metrics)}
  </GatewayAccess>
}

function measurement(value: number | null | undefined, unit = "") {
  return value == null ? "No sample" : `${fmt(value)}${unit ? ` ${unit}` : ""}`
}

const sumThroughput = (rows: TinRow[] | null | undefined) => {
  if (!rows?.length) return null
  let total = 0
  for (const row of rows) {
    if (row.throughput_mbit == null) return null
    total += row.throughput_mbit
  }
  return total
}
const maxQueueMs = (rows: TinRow[] | null | undefined) => {
  if (!rows?.length) return null
  let worst = 0
  for (const row of rows) {
    if (row.backlog_ms == null) return null
    worst = Math.max(worst, row.backlog_ms)
  }
  return worst
}
const PROBE_HINT = "Gateway probes over the last 60 seconds."

/* ------------------------------------------------------------------ Overview */
export function OverviewPage({ mode }: PageProps) {
  const s = useSession()
  const devices = usePolled<DevicesResponse>(mode === "live" ? "/v1/devices" : null)
  if (mode === "recorded") {
    return (
      <div className="space-y-5">
        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          <RecordedKpi id="s1_halo" label="Latency · call p99 added (S1)" hint="FIFO 599.57 ms, static CAKE 1.16 ms" />
          <RecordedKpi id="s1_jitter_halo" label="Jitter · call (S1)" hint="FIFO 0.7434 ms" />
          <RecordedKpi id="s1_loss_halo" label="Loss under load (S1)" hint="FIFO 0.594 %" />
          <RecordedKpi id="s2x_bulk_halo" label="Throughput · bulk during 100→20 (S2X)" hint="static CAKE 66.2, autorate 60.5" />
          <Kpi label="Queue depth" value={null} badge={<SourceBadge source="recorded" />}
               hint="Per-tin backlog counters were not archived in the repository; see it live on the gateway." />
          <RecordedKpi id="g5_min" label="Fairness · lowest victim bulk (G5)" hint="floor 2.0 Mbit/s; PASS 6/6" />
        </div>
        <div className="grid gap-5 xl:grid-cols-2">
          <Card title="When capacity is below the plan rate" sub="Real phone on real Wi-Fi, emulated WAN bottleneck">
            <ArmTable rows={[["Unshaped", "hyb2_off"], ["Static CAKE at plan rate", "hyb2_cake"], ["HALO", "hyb2_halo"], ["HALO (earlier cohort)", "hyb_halo"]]} />
          </Card>
          <Card title="Capacity drop 100 → 20 Mbit/s (S2X)" sub="Low-phase call p99 and the bulk cost">
            <ArmTable rows={[["Static CAKE", "s2x_cake"], ["cake-autorate", "s2x_autorate"], ["HALO", "s2x_halo"], ["HALO bulk goodput", "s2x_bulk_halo"]]} />
          </Card>
        </div>
      </div>
    )
  }
  return (
    <NeedLive>
      {m => {
        return (
          <div className="space-y-5">
            <StatusStrip m={m} />
            <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
              <Kpi live label="Latency · RTT p95" value={m.latency?.rtt_p95_ms} unit="ms" badge={<LiveBadge />} hint={PROBE_HINT} />
              <Kpi live label="Jitter" value={m.latency?.rtt_jitter_ms} unit="ms" badge={<LiveBadge />} hint="Average change between consecutive probes." />
              <Kpi live label="Loss" value={m.latency?.loss_pct} unit="%" badge={<LiveBadge />} hint={PROBE_HINT} />
              <Kpi live label="Throughput · download" value={sumThroughput(m.tins?.dl)} unit="Mbit/s" badge={<LiveBadge />} hint="Combined throughput across all download queues." />
              <Kpi live label="Queue depth · download (worst tin)" value={maxQueueMs(m.tins?.dl)} unit="ms" badge={<LiveBadge />} hint="Estimated wait at the current shaper rate." />
              <Kpi live label="Fairness · Jain index" value={m.fairness?.jain_index} badge={<LiveBadge />} hint={m.fairness?.active_hosts == null ? "Waiting for device rate samples." : `${m.fairness.active_hosts} active devices · 1.0 means equal shares.`} />
            </div>
            <NetworkTopology metrics={m} devices={devices.data} error={devices.error} receivedAt={devices.at} />
            <Card title="Live session history" sub="Samples stay in this browser until reload. Gaps mean no sample.">
              <div className="grid gap-5 lg:grid-cols-2">
                <LineChart live yLabel="ms" series={[
                  { name: "RTT p95", color: "#8b5cf6", points: s.history.map(h => ({ x: h.t, y: h.rtt95 })) },
                  { name: "queue (worst tin)", color: "#64748b", points: s.history.map(h => ({ x: h.t, y: h.queueMs })) },
                ]} />
                <LineChart live yLabel="Mbit/s" series={[
                  { name: "capacity estimate", color: "#94a3b8", dashed: true, points: s.history.map(h => ({ x: h.t, y: h.capDl })) },
                  { name: "download shaper", color: "#1e88e5", points: s.history.map(h => ({ x: h.t, y: h.shaperDl })) },
                ]} />
              </div>
            </Card>
          </div>
        )
      }}
    </NeedLive>
  )
}

function ArmTable({ rows }: { rows: [string, string][] }) {
  return (
    <table className="w-full">
      <tbody>
        {rows.map(([label, id]) => {
          const c = claim(id)
          return (
            <tr key={id}>
              <td className="td text-slate-600">{label}</td>
              <td className="td text-right text-[15px] font-semibold tabular-nums text-slate-800">{fmt(c.value, 4)} <span className="text-[12px] font-normal text-slate-400">{c.unit}</span></td>
              <td className="td"><RecBadge c={c} /></td>
              <td className="td text-right"><a className="text-[12px] text-sky-700 underline" href={c.url} target="_blank" rel="noreferrer">source</a></td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function StatusStrip({ m }: { m: MetricsSnapshot }) {
  const fsm = m.link?.fsm
  const heartbeat = m.link?.heartbeat_status ?? "missing"
  const items = [
    ["Controller state", fsm ?? "Unavailable", fsm === "SAFE" ? "text-red-600" : fsm ? "text-emerald-700" : "text-amber-600"],
    ["Controller heartbeat", heartbeat === "missing" ? "No valid heartbeat reported" :
      heartbeat === "stale" ? `Stale · ${measurement(m.link.heartbeat_age_s, "s")}` : measurement(m.link.heartbeat_age_s, "s"),
      heartbeat === "fresh" ? "" : "text-amber-600"],
    ["Marking gate", m.link?.enforcing == null ? "unknown" : m.link.enforcing ? "enforcing" : "closed", m.link?.enforcing === false ? "text-red-600" : ""],
    ["Shaper ↓ / ↑", [m.link?.dl?.shaper_mbit, m.link?.ul?.shaper_mbit].map(rate => measurement(rate, "Mbit/s")).join(" / "), ""],
    ["Active leases", m.leases?.length ?? "No lease data", ""],
  ]
  return (
    <div className="card grid gap-4 p-4 sm:grid-cols-3 lg:grid-cols-5">
      {items.map(([k, v, cls]) => (
        <div key={k}><p className="text-[11.5px] text-slate-500">{k}</p><p className={`text-[15px] font-semibold ${cls || "text-slate-800"}`}>{v}</p></div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ Link & capacity */
export function LinkPage({ mode }: PageProps) {
  const s = useSession()
  if (mode === "recorded") {
    const rates = evidence.replays.rates, cap = evidence.replays.capacity
    return (
      <div className="space-y-5">
        <Card title="20-minute capacity-step run: true capacity vs download shaper"
              sub={<>Archived controller events, run {rates.run} · <SourceLink path={rates.source}>events</SourceLink> · <SourceLink path={cap.source}>capacity schedule</SourceLink></>}
              right={<span className="flex gap-1"><SourceBadge source="recorded" /><EnvBadge env={rates.environment} /><StatusBadge status={rates.status} /></span>}>
          <LineChart height={240} yLabel="Mbit/s" xLabel="seconds since controller start" series={[
            { name: "true capacity", color: "#94a3b8", dashed: true, step: true, points: [...cap.rows.map(c => ({ x: c.t, y: c.down })), { x: 1220, y: cap.rows[cap.rows.length - 1].down }] },
            { name: "download shaper", color: "#1e88e5", step: true, points: [{ x: 0, y: rates.rows[0]?.old ?? null }, ...rates.rows.map(r => ({ x: r.t, y: r.new }))] },
          ]} />
          <div className="mt-3"><FactNote id="g6" prefix="G6 stability:" /></div>
        </Card>
        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
          {["est_10", "est_20", "est_50", "est_100"].map(id => <RecordedKpi key={id} id={id} />)}
        </div>
        <div className="grid gap-5 sm:grid-cols-3">
          <RecordedKpi id="m4_100_20" />
          <RecordedKpi id="m4_50_10" hint="follow-ups 1.7–1.9 s in 5/6" />
          <RecordedKpi id="m4_recovery" />
        </div>
      </div>
    )
  }
  return (
    <NeedLive>
      {m => {
        const dir = (k: "dl" | "ul") => m.latency?.[k]
        return (
          <div className="space-y-5">
            <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
              <Kpi live label="Download shaper" value={m.link?.dl?.shaper_mbit} unit="Mbit/s" badge={<LiveBadge />} />
              <Kpi live label="Download capacity estimate" value={m.link?.dl?.capacity_mbit} unit="Mbit/s" badge={<LiveBadge />} hint={m.link?.dl?.estimator_state ? `Estimator: ${m.link.dl.estimator_state}` : "The gateway has not reported an estimate."} />
              <Kpi live label="Upload shaper" value={m.link?.ul?.shaper_mbit} unit="Mbit/s" badge={<LiveBadge />} />
              <Kpi live label="Upload capacity estimate" value={m.link?.ul?.capacity_mbit} unit="Mbit/s" badge={<LiveBadge />} hint={m.link?.ul?.estimator_state ? `Estimator: ${m.link.ul.estimator_state}` : "The gateway has not reported an estimate."} />
            </div>
            <Card title="Shaper and capacity during this session" right={<LiveBadge />}>
              <LineChart live yLabel="Mbit/s" series={[
                { name: "capacity estimate", color: "#94a3b8", dashed: true, points: s.history.map(h => ({ x: h.t, y: h.capDl })) },
                { name: "download shaper", color: "#1e88e5", points: s.history.map(h => ({ x: h.t, y: h.shaperDl })) },
              ]} />
            </Card>
            <Card title="One-way delay per direction" sub={PROBE_HINT} right={<LiveBadge />}>
              <LiveTable label="One-way delay per direction" columns={["Direction", "Median", "95th percentile", "99th percentile", "Excess p95", "Jitter"]}>
                {(["dl", "ul"] as const).map(k => (
                  <tr key={k}>
                    <LiveCell label="Direction" className="font-semibold">{k === "dl" ? "Download" : "Upload"}</LiveCell>
                    <LiveCell label="Median">{measurement(dir(k)?.owd_p50_ms, "ms")}</LiveCell>
                    <LiveCell label="95th percentile">{measurement(dir(k)?.owd_p95_ms, "ms")}</LiveCell>
                    <LiveCell label="99th percentile">{measurement(dir(k)?.owd_p99_ms, "ms")}</LiveCell>
                    <LiveCell label="Excess p95">{measurement(dir(k)?.excess_owd_p95_ms, "ms")}</LiveCell>
                    <LiveCell label="Jitter">{measurement(dir(k)?.jitter_ms, "ms")}</LiveCell>
                  </tr>
                ))}
              </LiveTable>
            </Card>
          </div>
        )
      }}
    </NeedLive>
  )
}

/* ------------------------------------------------------------------ Queues */
export function QueuesPage({ mode }: PageProps) {
  if (mode === "recorded") {
    return (
      <div className="space-y-5">
        <Empty>Per-tin queue counters from the experiment runs are not archived in the repository, so no recorded queue depth is shown here. Connect live on the gateway to see them.</Empty>
        <Card title="What the queue looked like, by its effect on a call (S1)">
          <ArmTable rows={[["FIFO: queue in the modem", "s1_fifo"], ["Static CAKE", "s1_cake"], ["HALO", "s1_halo"]]} />
        </Card>
      </div>
    )
  }
  return (
    <NeedLive>
      {m => (
        <div className="grid gap-5 xl:grid-cols-2">
          {(["dl", "ul"] as const).map(k => {
            const rows = m.tins?.[k]
            const maxT = Math.max(1, ...(rows ?? []).map(r => r.throughput_mbit ?? 0))
            return (
              <Card key={k} title={k === "dl" ? "Download CAKE tins" : "Upload CAKE tins"}
                sub={m.link?.[k]?.shaper_mbit == null ? "No shaper rate reported." : `Shaper rate: ${measurement(m.link[k].shaper_mbit, "Mbit/s")}`} right={<LiveBadge />}>
                {!rows ? <Empty>The kernel has not reported CAKE statistics for this direction.</Empty>
                  : !rows.length ? <Empty>The kernel reported no CAKE tins for this direction.</Empty> : (
                    <LiveTable label={k === "dl" ? "Download CAKE tins" : "Upload CAKE tins"} columns={["Tin", "Throughput", "Queue", "Delay avg / peak", "Drops"]}>
                      {rows.map(r => (
                        <tr key={r.tin}>
                          <LiveCell label="Tin" className="font-semibold">{r.tin}</LiveCell>
                          <LiveCell label="Throughput">
                            {r.throughput_mbit != null && <Bar value={r.throughput_mbit} max={maxT} color={TIN_COLOR[r.tin] ?? "#64748b"} />}
                            {measurement(r.throughput_mbit, "Mbit/s")}
                          </LiveCell>
                          <LiveCell label="Queue">{measurement(r.backlog_bytes, "B")}<br />{measurement(r.backlog_ms, "ms")}</LiveCell>
                          <LiveCell label="Delay avg / peak">{measurement(r.avg_delay_ms, "ms")} / {measurement(r.peak_delay_ms, "ms")}</LiveCell>
                          <LiveCell label="Drops">{measurement(r.drops)}</LiveCell>
                        </tr>
                      ))}
                    </LiveTable>
                  )}
              </Card>
            )
          })}
        </div>
      )}
    </NeedLive>
  )
}

/* ------------------------------------------------------------------ Devices & fairness */
export function DevicesPage({ mode }: PageProps) {
  if (mode === "recorded") {
    return (
      <div className="space-y-5">
        <div className="grid gap-5 sm:grid-cols-2">
          <RecordedKpi id="g5_min" hint="two devices held the whole priority budget" />
          <Kpi label="G5 starvation test" value="PASS 6/6" badge={<span className="flex gap-1"><SourceBadge source="recorded" /><EnvBadge env="emulation" /><StatusBadge status="post-hoc" /></span>}
               hint={<>IPv4 and IPv6 · <SourceLink path="docs/evidence/g5-starvation/README.md">source</SourceLink></>} />
        </div>
        <Card title="Three TVs + gaming (S3B)" sub="Game latency with three video streams and a download">
          <ArmTable rows={[["FIFO", "s3b_fifo"], ["Static CAKE", "s3b_cake"], ["HALO", "s3b_halo"]]} />
          <div className="mt-3 space-y-1"><FactNote id="s3_tv" prefix="Registered S3:" /><FactNote id="s9" prefix="S9 household:" /></div>
        </Card>
      </div>
    )
  }
  return (
    <NeedLive>
      {m => {
        const max = Math.max(1, ...(m.devices ?? []).map(d => d.download_mbit))
        return (
          <div className="space-y-5">
            <div className="grid gap-5 sm:grid-cols-2">
              <Kpi live label="Jain fairness index (download)" value={m.fairness?.jain_index} badge={<LiveBadge />} hint="1.0 means active devices had equal download rates." />
              <Kpi live label="Active devices" value={m.fairness?.active_hosts} badge={<LiveBadge />} />
            </div>
            <Card title="Devices by download rate (top 10)" right={<LiveBadge />}>
              {!m.devices ? <Empty>No fresh flow table (older than 10 s or missing).</Empty> : m.devices.length === 0 ? <Empty>No active devices.</Empty> : (
                <LiveTable label="Devices by download rate" columns={["Device", "Download rate", "Main class", "Bytes down / up"]}>
                  {m.devices.slice(0, 10).map(d => (
                    <tr key={d.device}>
                      <LiveCell label="Device" className="font-mono text-[12px]">{d.device}</LiveCell>
                      <LiveCell label="Download rate"><Bar value={d.download_mbit} max={max} color="#1e88e5" />{measurement(d.download_mbit, "Mbit/s")}</LiveCell>
                      <LiveCell label="Main class">{d.top_flow_class ?? "No classification"}</LiveCell>
                      <LiveCell label="Bytes down / up">{measurement(d.download_bytes)} / {measurement(d.upload_bytes)}</LiveCell>
                    </tr>
                  ))}
                </LiveTable>
              )}
            </Card>
          </div>
        )
      }}
    </NeedLive>
  )
}

/* ------------------------------------------------------------------ Intents */
const CLASSES = [["call", "Call"], ["gaming", "Gaming"]] as const

function DeviceRow({ d, t0, received, limits, owner, onChange }: { d: LanDevice; t0: number; received: number; limits: DevicesResponse["limits"]; owner: string; onChange: (msg: string) => void }) {
  const [, tick] = useState(0)
  useEffect(() => {
    const id = window.setInterval(() => tick(x => x + 1), 1000)
    return () => window.clearInterval(id)
  }, [])
  const left = d.lease ? remainingSeconds(d.lease.expires_at, t0, Date.now() - received) : 0
  const [h, setH] = useState(""), [mi, setMi] = useState("30"), [se, setSe] = useState("")
  const [cls, setCls] = useState<string>("call")
  const [label, setLabel] = useState(d.label ?? "")
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)
  const ip = d.now_running?.ip ?? d.ipv4[0] ?? d.ipv6[0]
  const act = async (method: string, path: string, body?: unknown) => {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    try {
      const r = await writeJson(method, path, body)
      const reasons: string[] = r.json?.reasons ?? []
      const result = method === "PUT" ? "Device label saved." :
        path.startsWith("/v1/overrides") ? method === "DELETE" ? "Correction removed." : "Device class corrected." :
        method === "DELETE" ? "Priority cancelled." : method === "PATCH" ? "Priority timer updated." : "Priority started."
      const saved = method === "PATCH" ? "Priority timer update saved." : path.startsWith("/v1/overrides") ? "Device correction saved." : "Priority timer saved."
      onChange(r.ok ? r.json?.enforcing === false ? `${saved} ${MARKING_OFF_MESSAGE}` : result : reasons.length ? reasons.map(plainReason).join(" ") : `The gateway refused the request (HTTP ${r.status}).`)
    } catch {
      onChange("The request failed. The list below is re-read from the gateway.")
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  const who = () => owner.trim() || d.lease?.owner || ""
  const grant = (seconds?: number) => {
    let ttl = seconds
    if (ttl === undefined) {
      const p = parseDuration(h, mi, se, limits.ttl_max)
      if (!p.ok) return onChange(p.error)
      ttl = p.seconds
    }
    if (!owner.trim()) return onChange("Enter your name first.")
    act("POST", "/v1/intents", { device: ip, cls, ttl, owner: owner.trim(), source: "ui" })
  }
  const overrideDevice = d.override?.device
  const saveLabel = () => {
    if ((d.label ?? "") !== label.trim()) act("PUT", `/v1/devices/${d.mac}/label`, { label: label.trim() })
  }
  return (
    <tr>
      <LiveCell label="Device">
        <input className="input w-40 !py-1 font-semibold" value={label} maxLength={limits.label_max} placeholder="Name this device" aria-label={`Label for ${d.mac}`}
               onChange={e => setLabel(e.target.value)} onBlur={saveLabel} onKeyDown={e => { if (e.key === "Enter") (e.target as HTMLInputElement).blur() }} />
        <p className="mt-1 font-mono text-[11px] text-slate-500">{d.mac}<br />{[...d.ipv4, ...d.ipv6].join(" · ")}</p>
      </LiveCell>
      <LiveCell label="Traffic" className="text-[12.5px]">
        {d.now_running ? (
          d.now_running.abstained ? <span className="text-slate-500">Uncertain classification · {d.now_running.tin ?? "Queue not reported"} · {measurement(d.now_running.rate_mbit, "Mbit/s")}</span> :
            <span>{d.now_running.cls ?? "No classification"} · {d.now_running.p == null ? "Confidence not reported" : `${Math.round(d.now_running.p * 100)}% confidence`} · {d.now_running.tin ?? "Queue not reported"}<br /><span className="text-slate-500">{measurement(d.now_running.rate_mbit, "Mbit/s")}</span></span>
        ) : <span className="text-slate-400">No recent traffic sample</span>}
        {ip && <div className="mt-1 flex flex-wrap items-center gap-1">
          <span className="text-[11px] text-slate-500">Correct class</span>
          {CORRECTION_CLASSES.map(c => (
            <button key={c} disabled={busy} className="btn btn-ghost !px-1.5 !py-0.5 !text-[11px]"
                    onClick={() => act("POST", "/v1/overrides", { device: ip, cls: c, ttl: 1800, source: "ui", reason: "dashboard correction" })}>{c}</button>
          ))}
        </div>}
        {d.override && (
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <span className="text-[11px] text-violet-700">corrected to {d.override.cls}</span>
            {overrideDevice && <button type="button" disabled={busy} className="btn btn-ghost !px-2 !py-0.5"
              onClick={() => act("DELETE", `/v1/overrides/${encodeURIComponent(overrideDevice)}?source=ui`)}>Undo correction</button>}
          </div>
        )}
      </LiveCell>
      <LiveCell label="Priority timer">
        {d.lease ? (
          <div className="space-y-1">
            <p className="font-semibold text-violet-700">{d.lease.cls} · {formatDuration(left)} left</p>
            <p className="text-[11.5px] text-slate-500">by {d.lease.owner} ({d.lease.source})</p>
            <div className="flex flex-wrap gap-1">
              <button type="button" disabled={busy || left <= 300} className="btn btn-ghost !px-2 !py-1" onClick={() => act("PATCH", `/v1/intents/${d.mac}`, { owner: who(), delta_s: -300, source: "ui" })}>−5 min</button>
              <button type="button" disabled={busy || left === 0 || left + 300 > limits.ttl_max} className="btn btn-ghost !px-2 !py-1" onClick={() => act("PATCH", `/v1/intents/${d.mac}`, { owner: who(), delta_s: 300, source: "ui" })}>+5 min</button>
              <button type="button" disabled={busy || left === 0} className="btn btn-ghost !px-2 !py-1 text-red-700" onClick={() => act("DELETE", `/v1/intents/${d.mac}?source=ui`)}>Cancel</button>
            </div>
            {left === 0 ? <p className="text-xs text-slate-500">Timer elapsed. Waiting for the gateway to clear it.</p> :
              <>{left <= 300 && <p className="text-xs text-slate-500">More than five minutes must remain to subtract five minutes.</p>}
              {left + 300 > limits.ttl_max && <p className="text-xs text-slate-500">Adding five minutes would exceed the gateway limit.</p>}</>}
          </div>
        ) : ip ? (
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-1">
              <select className="input !py-1" value={cls} onChange={e => setCls(e.target.value)} aria-label="Class">{CLASSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              {limits.presets.filter(s => s <= limits.ttl_max).map(s => (
                <button key={s} disabled={busy} className="btn btn-ghost !px-2 !py-1" onClick={() => grant(s)}>{formatDuration(s)}</button>
              ))}
            </div>
            <form onSubmit={e => { e.preventDefault(); grant() }} className="flex flex-wrap items-center gap-1">
              <input className="input w-12 !py-1" inputMode="numeric" value={h} onChange={e => setH(e.target.value)} placeholder="h" aria-label="hours" />
              <input className="input w-12 !py-1" inputMode="numeric" value={mi} onChange={e => setMi(e.target.value)} placeholder="min" aria-label="minutes" />
              <input className="input w-12 !py-1" inputMode="numeric" value={se} onChange={e => setSe(e.target.value)} placeholder="s" aria-label="seconds" />
              <button disabled={busy} className="btn btn-primary !py-1">Prioritise</button>
              <span className="text-[11px] text-slate-500">max {formatDuration(limits.ttl_max)}</span>
            </form>
          </div>
        ) : <span className="text-slate-400">A device address is required.</span>}
        {busy && <p role="status" className="mt-1 text-xs text-slate-500">Saving device changes…</p>}
        {d.suppressed_until && <p className="mt-1 text-[11px] text-amber-700">Automatic priority paused by a user.</p>}
      </LiveCell>
    </tr>
  )
}

export function IntentsPage({ mode }: PageProps) {
  const live = mode === "live"
  const devs = usePolled<DevicesResponse>(live ? "/v1/devices" : null, 3000)
  const events = usePolled<{ t: number; events: { t: number; summary?: string; result?: string; device?: string; cls?: string; source?: string; reasons_plain?: string[] }[] }>(live ? "/v1/intent-events?limit=20" : null, 5000)
  const [owner, setOwner] = useState("")
  const [msg, setMsg] = useState<string | null>(null)
  if (!live) {
    return (
      <div className="space-y-5">
        <Card title="Does the intent layer help? (S8 sudden call, N = 6 per arm)">
          <ArmTable rows={[["No intent", "s8_none"], ["Auto-detected intent", "s8_auto"]]} />
          <div className="mt-3"><FactNote id="s8" prefix="Result:" /></div>
        </Card>
        <Card title="Ask in your own words (Laya)">
          <p className="text-[13px] text-slate-600">Switch to Live and connect to a gateway to type a request such as “Prioritise my Zoom call for 45 minutes” or “Gaming ko 1 ghanta priority do”. The gateway proposes the action, class, device and timer; nothing is applied until you confirm.</p>
        </Card>
        <Card title="Natural-language requests: rules vs on-device model">
          <ArmTable rows={[["Rule parser (deterministic)", "laya_rules"], ["Laya 0.5.12", "laya_llm"]]} />
          <div className="mt-3"><FactNote id="laya" /></div>
        </Card>
        <Card title="Lease rules">
          <div className="space-y-2"><FactNote id="lease_timeout" prefix="Timing:" /><FactNote id="g5" prefix="Budget under maximum use:" /></div>
        </Card>
      </div>
    )
  }
  return (
    <GatewayAccess>
        <div className="space-y-5">
          <Card title="Devices on the LAN" sub="Set a temporary priority, change its timer, or cancel it."
                right={<div className="flex flex-wrap items-center gap-2"><label className="text-[12px] text-slate-500" htmlFor="owner">Your name</label><input id="owner" className="input w-36" value={owner} onChange={e => setOwner(e.target.value)} /><LiveBadge /></div>}>
            {!owner.trim() && <p className="mb-3 text-sm text-slate-500">Enter your name before starting a priority timer.</p>}
            {msg && <p role="status" className="mb-3 rounded-lg bg-sky-50 px-3 py-2 text-[13px] text-sky-800">{msg}</p>}
            {!devs.data ? <Empty>{devs.error ? `Could not read devices (${devs.error}).` : "Loading devices…"}</Empty>
              : !devs.data.devices.length ? <Empty>The gateway has not reported any LAN devices.</Empty> : (
              <LiveTable label="Devices on the LAN" columns={["Device", "Traffic", "Priority timer"]}>
                {devs.data.devices.map(d => (
                  <DeviceRow key={d.mac} d={d} t0={devs.data!.t} received={devs.at ?? Date.now()} limits={devs.data!.limits} owner={owner} onChange={m => { setMsg(m); devs.reload(); events.reload() }} />
                ))}
              </LiveTable>
            )}
          </Card>
          <LayaPrompt owner={owner} devices={devs.data?.devices ?? null} deviceError={devs.error} onApplied={() => { devs.reload(); events.reload() }} />
          <Card title="Intent activity" right={<LiveBadge />}>
            {!events.data ? <Empty>{events.error ? `Could not read intent activity (${events.error}).` : "Loading intent activity…"}</Empty> : events.data.events.length === 0 ? <Empty>No intent activity yet.</Empty> : (
              <ul className="space-y-1.5 text-[13px]">{events.data.events.map((e, i) => (
                <li key={i} className="flex flex-wrap gap-x-3 gap-y-1"><span className="w-24 shrink-0 whitespace-nowrap tabular-nums text-slate-400">{new Date(e.t * 1000).toLocaleTimeString()}</span><span className="min-w-0 break-words">{e.summary ?? `${e.result ?? ""} ${e.cls ?? ""} ${e.device ?? ""}`}{e.reasons_plain?.length ? <span className="text-slate-500"> — {e.reasons_plain.join(" ")}</span> : null}</span></li>
              ))}</ul>
            )}
          </Card>
        </div>
    </GatewayAccess>
  )
}

/* ------------------------------------------------------------------ Classifier */
interface FlowsResponse { t?: number; flows: { key: [string, string, number, string, number]; cls: string | null; p: number | null; abstain: boolean | null; tin: string | number | null; override: string | null; rate_dn: number | null }[] }

export function ClassifierPage({ mode }: PageProps) {
  const live = mode === "live"
  const flows = usePolled<FlowsResponse>(live ? "/v1/flows" : null, 3000)
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (!live) {
    const r = evidence.replays.flows
    return (
      <div className="space-y-5">
        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
          <RecordedKpi id="cls_heur" label="Heuristic macro-F1 (shipped)" />
          <RecordedKpi id="cls_heur_old" label="Heuristic macro-F1 (before)" />
          <RecordedKpi id="cls_ml" label="ML macro-F1 (offline only)" />
          <RecordedKpi id="cls_correct" label="Correction → Voice tin" />
        </div>
        <FactNote id="ml_no_gain" />
        <Card title={`Archived flow table · run ${r.run} (IPv6)`} sub={<>Remote addresses removed · <SourceLink path={r.source}>source</SourceLink></>}
              right={<span className="flex gap-1"><SourceBadge source="recorded" /><EnvBadge env={r.environment} /><StatusBadge status={r.status} /></span>}>
          <FlowTable rows={r.rows.map(f => ({ device: f.device, proto: f.proto, cls: f.cls, p: f.p, abstain: f.abstain, tin: f.tin, override: f.override, rate: f.rate_dn }))} />
        </Card>
      </div>
    )
  }
  const sampleReceived = flows.at ?? Date.now()
  const now = ((flows.serverAt ?? sampleReceived) + Date.now() - sampleReceived) / 1000
  const age = flows.data?.t != null ? now - flows.data.t : null
  // HTTP Date has one-second precision, so a fresh flow can be newer by a fraction of a second.
  const stale = age === null || age < -1 || age > 10
  const correct = async (device: string, cls: string) => {
    if (busy) return
    setBusy(true)
    setMsg(null)
    try {
      const r = await writeJson("POST", "/v1/overrides", { device, cls, ttl: 600, source: "ui", reason: "dashboard correction" })
      const reasons: string[] = r.json?.reasons ?? (typeof r.json?.detail === "string" ? [r.json.detail] : [])
      const result = r.json?.enforcing === false
        ? `Correction of ${device} to ${cls} saved for 10 minutes. ${MARKING_OFF_MESSAGE}`
        : `Corrected ${device} to ${cls} for 10 minutes.`
      setMsg(r.ok ? result : reasons.length ? reasons.map(plainReason).join(" ") : `Correction refused (HTTP ${r.status}).`)
    } catch {
      setMsg("The gateway did not confirm the correction. Check the refreshed flow list.")
    } finally {
      flows.reload()
      setBusy(false)
    }
  }
  return (
    <GatewayAccess>
      <Card title="Live flow classification" sub="Corrections apply to the whole device for 10 minutes." right={<LiveBadge />}>
        {msg && <p role="status" className="mb-3 rounded-lg bg-sky-50 px-3 py-2 text-[13px] text-sky-800">{msg}</p>}
        {busy && <p role="status" className="mb-3 text-sm">Saving correction…</p>}
        {!flows.data ? <Empty>{flows.error ? `Could not read classifications (${flows.error}).` : "Loading classifications…"}</Empty>
          : stale ? <Empty>The gateway has no fresh classification snapshot.</Empty> : (
            <FlowTable rows={flows.data.flows.map(f => ({ device: f.key[1], proto: f.key[0], cls: f.cls, p: f.p, abstain: f.abstain, tin: f.tin == null ? null : String(f.tin), override: f.override, rate: f.rate_dn }))}
                       onCorrect={correct} busy={busy} />
          )}
      </Card>
    </GatewayAccess>
  )
}

const FLOW_COLUMNS = ["Device", "Protocol", "Class", "Confidence", "Tin", "Download rate", "Correct to"]
type FlowRow = { device: string; proto: string; cls: string | null; p: number | null; abstain: boolean | null; tin: string | null; override: string | null; rate: number | null }

function FlowTable({ rows, onCorrect, busy = false }: {
  rows: FlowRow[]
  onCorrect?: (device: string, cls: string) => void
  busy?: boolean
}) {
  if (!rows.length) return <Empty>{onCorrect ? "The gateway reported no classified flows." : "No flows."}</Empty>
  if (onCorrect) return (
    <LiveTable columns={FLOW_COLUMNS} label="Live flow classification">
      {rows.slice(0, 40).map((f, i) => (
        <tr key={i}>
          <LiveCell label="Device" className="font-mono text-[12px]">{f.device}</LiveCell>
          <LiveCell label="Protocol">{f.proto}</LiveCell>
          <LiveCell label="Class">
            {f.abstain ? "Uncertain" : f.cls ?? "No classification"}
            {f.override && <span className="badge ml-1 bg-violet-100 text-violet-700">override {f.override}</span>}
          </LiveCell>
          <LiveCell label="Confidence">{f.p == null ? "Not reported" : `${Math.round(f.p * 100)}%`}</LiveCell>
          <LiveCell label="Tin">{f.tin ?? "Not reported"}</LiveCell>
          <LiveCell label="Download rate">{f.rate == null ? "Not measured yet" : measurement(f.rate, "Mbit/s")}</LiveCell>
          <LiveCell label="Correct to"><div className="flex flex-wrap gap-1">
            {CORRECTION_CLASSES.map(c => (
              <button key={c} type="button" disabled={busy} className="btn btn-ghost !px-2 !py-0.5 !text-[11.5px]"
                aria-label={`Correct ${f.device} to ${c}`} onClick={() => onCorrect(f.device, c)}>{c}</button>
            ))}
          </div></LiveCell>
        </tr>
      ))}
    </LiveTable>
  )
  return (
    <table className="w-full">
      <thead><tr><th className="th">Device</th><th className="th">Proto</th><th className="th">Class</th><th className="th w-40">Confidence</th><th className="th">Tin</th><th className="th">Mbit/s ↓</th></tr></thead>
      <tbody>{rows.slice(0, 40).map((f, i) => (
        <tr key={i}>
          <td className="td font-mono text-[12px]">{f.device}</td>
          <td className="td">{f.proto}</td>
          <td className="td"><span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: CLS_COLOR[f.cls ?? "other"] ?? "#94a3b8" }} />
            {f.abstain ? <span className="text-slate-500">abstained</span> : f.cls}{f.override && <span className="badge ml-1 bg-violet-100 text-violet-700">override {f.override}</span>}</span></td>
          <td className="td"><Bar value={f.p} max={1} color="#1e88e5" /><span className="text-[12px] text-slate-500">{fmt(f.p)}</span></td>
          <td className="td">{f.tin}</td>
          <td className="td tabular-nums">{fmt(f.rate)}</td>
        </tr>
      ))}</tbody>
    </table>
  )
}

/* ------------------------------------------------------------------ Safety & events */
const SAFE_RESTART_MESSAGE = "Gateway is in SAFE. Restart the controller to leave SAFE."

function RecoveryControls() {
  const state = usePolled<{ lkg: string | null; fsm: string | null; heartbeat_status: HeartbeatStatus; enforcer_available: boolean; can_administer: boolean }>("/v1/state", 5000)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [credential, setCredential] = useState("")
  const disabledReason = busy ? "Sending recovery request…" : state.error ? "Gateway state unavailable."
    : !state.data ? "Waiting for gateway state…"
    : state.data.heartbeat_status === "stale" ? "Controller heartbeat is stale."
    : state.data.heartbeat_status !== "fresh" ? "No valid controller heartbeat reported."
    : !state.data.can_administer && !credential.trim() ? "Enter the admin credential to enable recovery." : null
  const rollbackReason = state.data?.fsm === "SAFE" ? SAFE_RESTART_MESSAGE
    : disabledReason ?? (state.data?.lkg ? null : "No last-known-good checkpoint recorded.")
  const separateRollbackReason = rollbackReason && rollbackReason !== disabledReason
  const request = async (action: "rollback" | "safe-reset") => {
    if (action === "rollback" ? rollbackReason : disabledReason) return
    setBusy(true)
    setMessage("")
    try {
      const r = await writeJson("POST", `/v1/${action}`, undefined, state.data?.can_administer ? undefined : credential.trim())
      setMessage(r.ok ? "Recovery queued. Check controller events for the verified outcome."
        : r.status === 403 || r.status === 401 ? "Admin credential required or invalid."
        : r.json?.detail === "controller_safe_restart_required" ? SAFE_RESTART_MESSAGE
        : r.json?.detail === "controller_unavailable" ? "Recovery refused because the controller is not responding."
        : r.json?.detail === "no_lkg_policy_recorded" ? "No last-known-good checkpoint recorded."
        : r.json?.detail === "recovery_already_queued" ? "A recovery request is already queued."
        : `The gateway could not queue recovery (HTTP ${r.status}).`)
      state.reload()
    } catch {
      setMessage("The gateway did not answer.")
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card title="Recovery controls" sub="Administrator actions. SAFE closes marking and latches conservative shaping." right={<LiveBadge />}>
      {state.error ? <p role="status" className="mb-3 text-sm">Could not read gateway state ({state.error}).</p>
        : !state.data ? <p role="status" className="mb-3 text-sm">Loading gateway state…</p>
        : <p className="mb-3 text-sm text-slate-600">
          {state.data.lkg ? <>Checkpoint <span className="break-all">{state.data.lkg}</span></> : "No last-known-good checkpoint recorded"} · CAKE {state.data.enforcer_available ? "available" : "unavailable"}
        </p>}
      {state.data && !state.data.can_administer && <AdminCredential value={credential} onChange={setCredential} />}
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-ghost" disabled={Boolean(rollbackReason)} aria-describedby={separateRollbackReason ? "rollback-reason" : disabledReason ? "recovery-reason" : undefined} onClick={() => request("rollback")}>Rollback to LKG</button>
        <button className="btn btn-primary" disabled={Boolean(disabledReason)} aria-describedby={disabledReason ? "recovery-reason" : undefined} onClick={() => request("safe-reset")}>Restore SAFE defaults</button>
      </div>
      {separateRollbackReason && <p id="rollback-reason" className="mt-2 text-xs text-slate-500">{rollbackReason}</p>}
      {disabledReason && <p id="recovery-reason" className="mt-2 text-xs text-slate-500">{disabledReason}</p>}
      {message && message !== rollbackReason && <p role="status" className="mt-3 text-sm">{message}</p>}
    </Card>
  )
}

export function SafetyPage({ mode }: PageProps) {
  if (mode === "recorded") {
    const ev = evidence.replays.events
    return (
      <div className="space-y-5">
        <div className="grid gap-5 sm:grid-cols-2">
          <RecordedKpi id="rollback_detect" />
          <RecordedKpi id="safe_reach" hint="0.04–0.05 s; registered median 0.077 s" />
        </div>
        <Card title="Rules" ><div className="space-y-2"><FactNote id="verify_rule" /><FactNote id="slew" /></div></Card>
        <Card title={`Archived controller events · run ${ev.run}`} sub={<>last {ev.rows.length} events · <SourceLink path={ev.source}>source</SourceLink></>}
              right={<span className="flex gap-1"><SourceBadge source="recorded" /><EnvBadge env={ev.environment} /><StatusBadge status={ev.status} /></span>}>
          <EventList rows={ev.rows.map(e => ({ t: `${fmt(e.t, 1)} s`, kind: e.kind, text: [e.dir, e.why, e.new != null ? `→ ${fmt(e.new)} Mbit/s` : null].filter(Boolean).join(" · ") }))} />
        </Card>
      </div>
    )
  }
  return (
    <GatewayAccess>
      <div className="space-y-5">
        <RecoveryControls />
        <NeedLive>{m => <>
          <StatusStrip m={m} />
          <Card title="Controller events" sub="Since the last start, newest first." right={<LiveBadge />}>
            {!m.events ? <Empty>The gateway did not report a controller event log.</Empty> : m.events.length === 0 ? <Empty>No events yet.</Empty> : (
              <EventList live rows={m.events.map(e => ({
                t: new Date(e.t * 1000).toLocaleTimeString(), kind: e.kind,
                text: e.kind === "rollback"
                  ? [e.verdict ?? "No verdict reported", e.detect_s != null && `Detected in ${fmt(e.detect_s)} s`,
                    e.rollback_s != null && `Restored in ${fmt(e.rollback_s)} s`].filter(Boolean).join(" · ")
                  : [e.direction, e.why, e.verified == null ? null : e.verified ? "verified" : "verification failed",
                    e.new_rate_mbit != null ? `${e.old_rate_mbit != null ? `${fmt(e.old_rate_mbit)} → ` : ""}${fmt(e.new_rate_mbit)} Mbit/s` : null].filter(Boolean).join(" · "),
              }))} />
            )}
          </Card>
        </>}</NeedLive>
      </div>
    </GatewayAccess>
  )
}

const KIND_STYLE: Record<string, string> = { rollback: "bg-red-100 text-red-700", safe_state: "bg-red-100 text-red-700", degraded: "bg-amber-100 text-amber-700", commit: "bg-emerald-100 text-emerald-700", rate: "bg-sky-100 text-sky-700" }
function EventList({ rows, live = false }: { live?: boolean; rows: { t: string; kind: string; text: string }[] }) {
  return (
    <ul className="max-h-[480px] space-y-1.5 overflow-y-auto pr-2 text-[13px]">
      {rows.map((r, i) => (
        <li key={i} className={live ? "flex flex-wrap items-start gap-x-3 gap-y-1" : "flex items-start gap-3"}>
          <span className="w-24 shrink-0 whitespace-nowrap tabular-nums text-slate-400">{r.t}</span>
          <span className={`badge ${KIND_STYLE[r.kind] ?? "bg-slate-100 text-slate-600"}`}>{r.kind}</span>
          <span className={live ? "min-w-0 break-words text-slate-700" : "text-slate-700"}>{r.text}</span>
        </li>
      ))}
    </ul>
  )
}

/* ------------------------------------------------------------------ Experiments (all recorded numbers) */
export function ExperimentsPage({ mode }: PageProps) {
  if (mode === "live") return <ExperimentStatus />
  return <RecordedExperiments />
}

function RecordedExperiments() {
  const [env, setEnv] = useState<"all" | Environment>("all")
  const [status, setStatus] = useState<"all" | "registered" | "post-hoc">("all")
  const rows = useMemo(() => Object.entries(evidence.claims).filter(([, c]) => (env === "all" || c.environment === env) && (status === "all" || c.status === status)), [env, status])
  return (
    <Card title="Every recorded number on this site" sub="Generated from the repository by scripts/build_ui_evidence.py; each value's quoted text is checked against its source file at build time."
          right={<div className="flex gap-2">
            <select className="input" value={env} onChange={e => setEnv(e.target.value as typeof env)} aria-label="Environment">{["all", "emulation", "native", "hybrid", "physical"].map(x => <option key={x}>{x}</option>)}</select>
            <select className="input" value={status} onChange={e => setStatus(e.target.value as typeof status)} aria-label="Status">{["all", "registered", "post-hoc"].map(x => <option key={x}>{x}</option>)}</select>
          </div>}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px]">
          <thead><tr><th className="th">Measurement</th><th className="th text-right">Value</th><th className="th">Labels</th><th className="th">n</th><th className="th">Revision</th><th className="th">Source</th></tr></thead>
          <tbody>{rows.map(([id, c]) => (
            <tr key={id}>
              <td className="td">{c.label}</td>
              <td className="td text-right font-semibold tabular-nums">{fmt(c.value, 4)} <span className="font-normal text-slate-400">{c.unit}</span></td>
              <td className="td"><span className="flex gap-1"><EnvBadge env={c.environment} /><StatusBadge status={c.status} /></span></td>
              <td className="td text-[12px] text-slate-500">{c.n}</td>
              <td className="td font-mono text-[11.5px] text-slate-500">{c.revision}</td>
              <td className="td"><a className="text-[12px] text-sky-700 underline" href={c.url} target="_blank" rel="noreferrer" title={c.quote}>{c.source.split("/").pop()}</a></td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </Card>
  )
}

/* ------------------------------------------------------------------ Requirements (every clause of the Case Study 3 brief) */
const REQ_STYLE: Record<string, string> = { VERIFIED: "bg-emerald-100 text-emerald-800", PARTIAL: "bg-amber-100 text-amber-800", DOCUMENTED: "bg-sky-100 text-sky-800", MEASURED: "bg-violet-100 text-violet-800", "N/A": "bg-slate-100 text-slate-600" }

export function RequirementsPage({ mode }: PageProps) {
  const req = evidence.requirements
  const [status, setStatus] = useState("all")
  const [section, setSection] = useState("all")
  const [q, setQ] = useState("")
  const sections = useMemo(() => [...new Set(req.rows.map(r => r.section))], [req])
  const rows = useMemo(() => req.rows.filter(r => (status === "all" || r.status === status) && (section === "all" || r.section === section)
    && (!q.trim() || (r.id + " " + r.text + " " + r.scope).toLowerCase().includes(q.trim().toLowerCase()))), [req, status, section, q])
  const total = req.rows.length
  const columns = ["ID", "Requirement (PDF)", "Status", "Evidence and scope", "Implementation"]
  const cells = (r: (typeof rows)[number]) => [
    <a className="underline decoration-dotted" href={repoUrl(r.mapping)} target="_blank" rel="noreferrer">{r.id}</a>,
    <>{r.text}<div className="mt-0.5 text-[11px] text-slate-400">{r.section}{r.page ? ` · p. ${r.page}` : ""} · {r.modality}</div></>,
    <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${REQ_STYLE[r.status] ?? ""}`}>{r.status}</span>,
    <>{r.scope}<div className="mt-0.5 text-[11px] text-slate-400">{r.evidence_class}</div></>,
    <>{r.implementation.slice(0, 4).map(f => <div key={f}><a className="font-mono text-sky-700 underline" href={repoUrl(f)} target="_blank" rel="noreferrer">{f}</a></div>)}{r.implementation.length > 4 && <div className="text-slate-400">+{r.implementation.length - 4} more</div>}</>,
  ]
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {Object.entries(req.counts).map(([k, v]) => (
          <button key={k} aria-pressed={status === k} onClick={() => setStatus(status === k ? "all" : k)} className={`rounded-2xl border p-4 text-left ${status === k ? "border-sky-500" : "border-slate-200"} bg-white`}>
            <p className="text-[12px] font-semibold uppercase tracking-wide text-slate-500">{k}</p>
            <p className="mt-1 text-[26px] font-semibold tabular-nums text-slate-800">{v}<span className="text-[14px] font-normal text-slate-400"> / {total}</span></p>
          </button>
        ))}
      </div>
      <Card title="Every clause of the Case Study 3 brief" sub={<>The brief decomposed into 134 traceable clauses (team-assigned IDs), with wording and status from the clause registry and reconciled ledger ({req.source}). VERIFIED needs measured evidence in the stated environment; DOCUMENTED lines are descriptive and answered by design and documentation; PARTIAL lines state what is still open; MEASURED marks evaluation criteria, which have no pass line in the brief and report the measured result.</>}
            right={<div className="flex flex-wrap gap-2">
              <input className="input w-44" placeholder="Search" aria-label="Search requirements" value={q} onChange={e => setQ(e.target.value)} />
              <select className="input" aria-label="Section" value={section} onChange={e => setSection(e.target.value)}><option value="all">all sections</option>{sections.map(s => <option key={s}>{s}</option>)}</select>
              <select className="input" aria-label="Status" value={status} onChange={e => setStatus(e.target.value)}><option value="all">all statuses</option>{Object.keys(req.counts).map(s => <option key={s}>{s}</option>)}</select>
            </div>}>
        <p className="mb-2 text-[12px] text-slate-500" role="status">{rows.length} of {total} requirements</p>
        {mode === "live" ? rows.length === 0 ? <Empty>No requirements match these filters.</Empty> : (
          <LiveTable columns={columns} label="Case Study 3 requirements">
            {rows.map(r => <tr key={r.id} className="align-top">{cells(r).map((cell, i) =>
              <LiveCell key={columns[i]} label={columns[i]}>{cell}</LiveCell>)}</tr>)}
          </LiveTable>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px]">
              <thead><tr>{columns.map(column => <th className="th" key={column}>{column}</th>)}</tr></thead>
              <tbody>{rows.map(r => {
                const styles = [
                  `whitespace-nowrap font-mono text-[12px] ${r.parent ? "pl-6 text-slate-500" : "font-semibold"}`,
                  "text-[13px]", "", "text-[12px] text-slate-600", "text-[11.5px]",
                ]
                return <tr key={r.id} className="align-top">{cells(r).map((cell, i) =>
                  <td key={columns[i]} className={`td ${styles[i]}`}>{cell}</td>)}</tr>
              })}</tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
