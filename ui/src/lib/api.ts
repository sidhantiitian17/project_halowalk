// Live client for the HALO gateway API. Same origin only (the router bundle is served by the API at /ui).
// The bearer token lives in memory only: it is never written to storage, the URL or a cookie.
// Live reads report their own failures and never substitute archived measurements.
import { useEffect, useState, useSyncExternalStore } from "react"

export interface TinRow {
  tin: string
  sent_bytes: number | null
  sent_packets: number | null
  throughput_mbit: number | null
  drops: number | null
  backlog_bytes: number | null
  backlog_ms: number | null
  peak_delay_ms: number | null
  avg_delay_ms: number | null
}
export interface DirLatency {
  owd_p50_ms?: number | null
  owd_p95_ms?: number | null
  owd_p99_ms?: number | null
  excess_owd_p50_ms?: number | null
  excess_owd_p95_ms?: number | null
  jitter_ms?: number | null
}
export type HeartbeatStatus = "missing" | "stale" | "fresh"

export interface MetricsSnapshot {
  sampled_at: number
  link: {
    fsm: string | null
    heartbeat_status: HeartbeatStatus
    heartbeat_age_s: number | null
    enforcing: boolean | null
    dl: { shaper_mbit: number | null; capacity_mbit?: number | null; estimator_state?: string | null }
    ul: { shaper_mbit: number | null; capacity_mbit?: number | null; estimator_state?: string | null }
  }
  latency: {
    window_s?: number
    source?: string
    rtt_p50_ms?: number | null
    rtt_p95_ms?: number | null
    rtt_p99_ms?: number | null
    rtt_jitter_ms?: number | null
    loss_pct?: number | null
    dl?: DirLatency
    ul?: DirLatency
  } | null
  tins: { dl: TinRow[] | null; ul: TinRow[] | null }
  devices: { device: string; download_mbit: number; top_flow_class: string | null; download_bytes: number | null; upload_bytes: number | null }[] | null
  fairness: { jain_index: number | null; active_hosts: number | null }
  leases: { lease_id: string; device: string | null; owner: string | null; cls: string | null; expires_in_s: number; enforcing: boolean | null }[] | null
  events: { t: number; kind: string; direction: string | null; why: string | null; old_rate_mbit: number | null; new_rate_mbit: number | null; detect_s?: number | null; rollback_s?: number | null; verdict?: string | null; verified?: boolean | null }[] | null
}

export interface LanDevice {
  mac: string
  label: string | null
  ipv4: string[]
  ipv6: string[]
  now_running: { flows: number; rate_mbit: number | null; cls: string | null; abstained: boolean; p: number | null; tin: string | null; ip: string } | null
  lease: { cls: string; owner: string; reason: string; granted_at: number; expires_at: number; source: string; lease_id: string } | null
  override: { cls: string; until: number; device?: string } | null
  suppressed_until: number | null
}
export interface DevicesResponse {
  t: number
  limits: { ttl_min: number; ttl_max: number; presets: number[]; label_max: number }
  devices: LanDevice[]
}

export interface GatewayStatus {
  environment: "live" | "emulated" | "none"
  mode: "halo" | "static" | null
  rate_mbit: number | null
  capacity_estimation: "plan_rate_only" | "rtt_probing" | "probing" | null
  ssid: string | null
  can_operate: boolean
}

export type ConnState = "disconnected" | "connecting" | "ok" | "error" | "unauthorized"

interface Session {
  token: string | null
  state: ConnState
  error: string | null
  metrics: MetricsSnapshot | null
  receivedAt: number | null
  history: { t: number; rtt95: number | null; jitter: number | null; loss: number | null; shaperDl: number | null; capDl: number | null; queueMs: number | null; jain: number | null }[]
}

const HISTORY_MAX = 300 // 10 minutes at 2 s
let connection = 0
let session: Session = { token: null, state: "disconnected", error: null, metrics: null, receivedAt: null, history: [] }
const listeners = new Set<() => void>()
const emit = () => listeners.forEach(l => l())
const set = (patch: Partial<Session>) => {
  session = { ...session, ...patch }
  emit()
}

// The gateway build always has the API. The explainer build has it only when the HALO server itself serves the site
// (same origin): detectGateway() checks once at start-up, before the first render.
export let apiAvailable = import.meta.env.MODE === "router"

export async function detectGateway(): Promise<void> {
  if (apiAvailable || window.location.hostname.endsWith(".vercel.app")) return
  try {
    const ctl = new AbortController()
    const t = window.setTimeout(() => ctl.abort(), 1500)
    const r = await fetch("/v1/health", { cache: "no-store", credentials: "omit", signal: ctl.signal })
    window.clearTimeout(t)
    const j = r.ok && r.headers.get("content-type")?.includes("application/json") ? await r.json() : null
    apiAvailable = !!j && typeof j === "object" && "controller_heartbeat_age_s" in j
  } catch {
    apiAvailable = false
  }
}

export async function apiFetch(path: string, init: RequestInit = {}, credential?: string): Promise<Response> {
  const requestConnection = connection
  const token = credential || session.token
  if (!token) throw new Error("not connected")
  const headers = new Headers(init.headers)
  headers.set("Authorization", "Bearer " + token)
  if (init.body !== undefined) headers.set("Content-Type", "application/json")
  const r = await fetch(path, { ...init, headers, cache: "no-store", redirect: "error", credentials: "omit" })
  if (r.status === 401 && !credential && requestConnection === connection) {
    set({ state: "unauthorized", error: "The gateway rejected the token.", metrics: null })
  }
  return r
}

function queueMs(m: MetricsSnapshot): number | null {
  const rows = m.tins?.dl
  if (!rows) return null
  const values = rows.map(r => r.backlog_ms)
  return values.length && values.every(v => v != null) ? Math.max(...values) : null
}

let timer: number | undefined
let metricsRequest: AbortController | undefined
async function poll() {
  if (!session.token || session.state === "unauthorized" || document.hidden || metricsRequest) return
  const ctl = new AbortController()
  metricsRequest = ctl
  const timeout = window.setTimeout(() => ctl.abort(), 8000)
  try {
    const r = await apiFetch("/v1/metrics", { signal: ctl.signal })
    if (metricsRequest !== ctl || !canReadSession()) return
    if (!r.ok) {
      if (r.status !== 401) set({ state: "error", error: `Metrics request failed (HTTP ${r.status}).`, metrics: null })
      return
    }
    const m = (await r.json()) as MetricsSnapshot
    if (metricsRequest !== ctl || !canReadSession()) return
    const point = {
      t: m.sampled_at,
      rtt95: m.latency?.rtt_p95_ms ?? null,
      jitter: m.latency?.rtt_jitter_ms ?? null,
      loss: m.latency?.loss_pct ?? null,
      shaperDl: m.link?.dl?.shaper_mbit ?? null,
      capDl: m.link?.dl?.capacity_mbit ?? null,
      queueMs: queueMs(m),
      jain: m.fairness?.jain_index ?? null,
    }
    set({ state: "ok", error: null, metrics: m, receivedAt: Date.now(), history: [...session.history, point].slice(-HISTORY_MAX) })
  } catch {
    if (metricsRequest === ctl && canReadSession()) set({ state: "error", error: "The gateway did not answer. Retrying…", metrics: null })
  } finally {
    window.clearTimeout(timeout)
    if (metricsRequest === ctl) metricsRequest = undefined
  }
}

function canReadSession() {
  return Boolean(session.token) && session.state !== "unauthorized"
}

function resetPolling() {
  connection++
  metricsRequest?.abort()
  metricsRequest = undefined
  window.clearInterval(timer)
}

export function connect(token: string) {
  resetPolling()
  set({ token, state: "connecting", error: null, metrics: null, history: [], receivedAt: null })
  poll()
  timer = window.setInterval(poll, 2000)
}

// On the gateway machine itself the server hands the dashboard its token (GET /v1/session, same-host only),
// so no one has to type it. Other LAN devices get 403 and fall back to the token box.
export async function autoConnect(): Promise<boolean> {
  if (!apiAvailable || session.token) return !!session.token
  const attempt = connection
  try {
    const r = await fetch("/v1/session", { cache: "no-store", credentials: "same-origin" })
    if (r.status === 401) {
      // On a router, Halo asks for the router password first: its /v1/session answers {"login": "/login"}
      const j = await r.json().catch(() => null)
      if (j && j.login === "/login") window.location.assign("/login")
      return false
    }
    if (!r.ok) return false
    const j = await r.json()
    if (attempt !== connection) return Boolean(session.token)
    if (typeof j.token !== "string" || !j.token) return false
    connect(j.token)
    return true
  } catch {
    return false
  }
}

export function disconnect(message: string | null = null) {
  resetPolling()
  set({ token: null, state: "disconnected", error: message, metrics: null, history: [], receivedAt: null })
}

export function useSession(): Session {
  return useSyncExternalStore(
    cb => {
      listeners.add(cb)
      return () => listeners.delete(cb)
    },
    () => session,
  )
}

/** Poll an extra endpoint only while the component that needs it is mounted and the tab is visible. */
export function usePolled<T>(path: string | null, everyMs = 3000): { data: T | null; error: string | null; at: number | null; serverAt: number | null; reload: () => void } {
  const { token, state } = useSession()
  const key = token && path && state !== "unauthorized" ? `${connection}:${path}` : null
  const [snapshot, setSnapshot] = useState<{ key: string; data: T | null; error: string | null; at: number | null; serverAt: number | null } | null>(null)
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    if (!key || !path) return
    let active = true
    let pending: AbortController | undefined
    const run = async () => {
      if (document.hidden || pending) return
      const ctl = new AbortController()
      pending = ctl
      const timeout = window.setTimeout(() => ctl.abort(), 8000)
      try {
        const r = await apiFetch(path, { signal: ctl.signal })
        const data = r.ok ? (await r.json()) as T : null
        if (active) {
          const serverTime = Date.parse(r.headers.get("date") ?? "")
          setSnapshot({ key, data, error: r.ok ? null : `HTTP ${r.status}`, at: r.ok ? Date.now() : null,
            serverAt: Number.isFinite(serverTime) ? serverTime : null })
        }
      } catch {
        if (active) setSnapshot({ key, data: null, error: "The gateway did not answer.", at: null, serverAt: null })
      } finally {
        window.clearTimeout(timeout)
        pending = undefined
      }
    }
    void run()
    const id = window.setInterval(run, everyMs)
    return () => {
      active = false
      pending?.abort()
      window.clearInterval(id)
    }
  }, [key, path, everyMs, refresh])
  const current = snapshot?.key === key ? snapshot : null
  return { data: current?.data ?? null, error: current?.error ?? null, at: current?.at ?? null, serverAt: current?.serverAt ?? null, reload: () => setRefresh(x => x + 1) }
}

export async function writeJson(method: string, path: string, body?: unknown, credential?: string): Promise<{ ok: boolean; status: number; json: any }> {
  const r = await apiFetch(path, { method, body: body === undefined ? undefined : JSON.stringify(body) }, credential)
  let json: any = null
  try {
    json = await r.json()
  } catch {
    json = null
  }
  return { ok: r.ok, status: r.status, json }
}

export const MARKING_OFF_MESSAGE = "Marking is currently off."
