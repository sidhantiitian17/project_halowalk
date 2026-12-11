import { useEffect, useState } from "react"
import type { DevicesResponse, LanDevice, MetricsSnapshot } from "../lib/api"
import { fmt } from "../lib/evidence"
import { remainingSeconds } from "../lib/intentPure.js"
import { SourceBadge } from "../components/Badges"
import { Card, CLS_COLOR, CORRECTION_CLASSES } from "./ui"

interface TopoDevice {
  id: string
  name: string
  ip: string
  cls: string | null
  throughputMbit: number | null
  confidence: number | null
  priority: string
  intentExpiresAt: number | null
}

function mapLiveDevices(devices: LanDevice[]): TopoDevice[] {
  return devices.map(d => {
    const cls = d.now_running?.cls ?? null
    return {
      id: d.mac,
      name: d.label || d.now_running?.ip || d.ipv4[0] || d.mac,
      ip: d.now_running?.ip || d.ipv4[0] || d.ipv6[0] || "No address reported",
      cls,
      throughputMbit: d.now_running?.rate_mbit ?? null,
      confidence: d.now_running?.p ?? null,
      priority: d.lease ? `Intent (${d.lease.cls})` : d.override ? `Override (${d.override.cls})` : d.now_running?.tin ? `Auto (${d.now_running.tin})` : "Not reported",
      intentExpiresAt: d.lease?.expires_at ?? null,
    }
  })
}

const PAGE_SIZE = 5

export function NetworkTopology({ metrics, devices, error, receivedAt }: {
  metrics: MetricsSnapshot
  devices: DevicesResponse | null
  error: string | null
  receivedAt: number | null
}) {
  const [page, setPage] = useState(0)
  const [selectedId, setSelectedId] = useState("")
  const [, tick] = useState(0)
  const count = devices?.devices.length ?? 0
  const lastPage = Math.max(0, Math.ceil(count / PAGE_SIZE) - 1)
  const visiblePage = Math.min(page, lastPage)
  const offset = visiblePage * PAGE_SIZE
  const nodes = mapLiveDevices(devices?.devices.slice(offset, offset + PAGE_SIZE) ?? [])
  const selected = nodes.find(n => n.id === selectedId) ?? nodes[0] ?? null
  const expiresAt = selected?.intentExpiresAt
  useEffect(() => {
    if (expiresAt == null) return
    const timer = window.setInterval(() => tick(value => value + 1), 1000)
    return () => window.clearInterval(timer)
  }, [expiresAt])
  const remaining = devices && receivedAt != null && expiresAt != null
    ? remainingSeconds(expiresAt, devices.t, Date.now() - receivedAt) : 0

  const dlRate = metrics?.link?.dl?.shaper_mbit
  const ulRate = metrics?.link?.ul?.shaper_mbit
  const fsm = metrics?.link?.fsm

  // SVG layout coordinates (viewBox 0 0 760 290)
  const internetPos = { x: 86, y: 145 }
  const gatewayPos = { x: 310, y: 145 }
  const nodeYPositions =
    nodes.length <= 1
      ? [145]
      : nodes.map((_, i) => 42 + (i * 206) / (nodes.length - 1))

  return (
    <Card
      title="Interactive Network Topology"
      sub="Live device classification. Select a device to inspect its telemetry."
      right={
        <div className="flex items-center gap-2">
          <SourceBadge source="live" />
          {fsm && (
            <span className="tabular-mono rounded-full border border-[rgba(148,220,255,0.2)] bg-[rgba(8,25,40,0.6)] px-2.5 py-0.5 text-[11px] font-semibold text-[#34D399]">
              FSM: {fsm}
            </span>
          )}
        </div>
      }
    >
      {devices && <div className="mb-3 flex flex-wrap items-center gap-2 text-sm text-slate-600">
        <span>{count > 0 ? `Devices ${offset + 1}–${Math.min(offset + PAGE_SIZE, count)} of ${count}` : "0 devices"}</span>
        {lastPage > 0 && <>
          <button className="btn btn-ghost" disabled={visiblePage === 0} onClick={() => setPage(visiblePage - 1)}>Previous devices</button>
          <button className="btn btn-ghost" disabled={visiblePage === lastPage} onClick={() => setPage(visiblePage + 1)}>Next devices</button>
        </>}
      </div>}
      <div className="grid gap-4 xl:grid-cols-12">
        {/* Topology Canvas */}
        <div className="relative overflow-hidden rounded-xl border border-[rgba(148,220,255,0.12)] bg-[rgba(4,14,26,0.38)] p-2 xl:col-span-8">
          {nodes.length === 0 ? (
            <div className="flex min-h-32 items-center justify-center p-4 text-center text-[13px] text-[#91A9BD]" role="status">
              {error ? `Device observations unavailable (${error}).` : !devices ? "Loading device observations…" : "No active LAN devices reported by the gateway yet."}
            </div>
          ) : (
            <>
            <label className="block p-2 text-sm text-slate-500 sm:hidden">
              Inspect device
              <select className="input mt-1 block w-full" value={selected?.id ?? ""} onChange={event => setSelectedId(event.target.value)}>
                {nodes.map(node => <option key={node.id} value={node.id}>{node.name}</option>)}
              </select>
            </label>
            <svg viewBox="0 0 760 290" className="hidden h-auto w-full select-none sm:block" role="group" aria-label="Interactive HALO-Walk network topology">
              <defs>
                <filter id="softCyan" x="-30%" y="-30%" width="160%" height="160%">
                  <feGaussianBlur stdDeviation="4" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              {/* WAN link: Internet <-> HALO Gateway */}
              <path
                id="wan-path"
                d={`M ${internetPos.x + 42} ${internetPos.y} L ${gatewayPos.x - 52} ${gatewayPos.y}`}
                stroke="rgba(34, 211, 238, 0.45)"
                strokeWidth="2.5"
                strokeDasharray="6 4"
                className="flow-fast"
                fill="none"
              />
              {/* WAN motion indicates a reported shaper. */}
              {dlRate != null && <>
              <circle className="motion-reduce:hidden" r="4" fill="#22D3EE" filter="url(#softCyan)">
                <animateMotion dur="1.8s" repeatCount="indefinite" path={`M ${internetPos.x + 42} ${internetPos.y} L ${gatewayPos.x - 52} ${gatewayPos.y}`} />
              </circle>
              <circle className="motion-reduce:hidden" r="3" fill="#38BDF8">
                <animateMotion dur="2.4s" repeatCount="indefinite" path={`M ${gatewayPos.x - 52} ${gatewayPos.y} L ${internetPos.x + 42} ${internetPos.y}`} />
              </circle>

              </>}
              {/* WAN Shaper Rate Pill */}
              <g transform={`translate(${(internetPos.x + gatewayPos.x) / 2 - 4}, ${internetPos.y - 22})`}>
                <rect x="-46" y="-12" width="92" height="20" rx="10" fill="rgba(6, 20, 34, 0.85)" stroke="rgba(148, 220, 255, 0.2)" />
                <text x="0" y="2" textAnchor="middle" fontSize="10" fontFamily="var(--font-mono)" fill="#BAE6FD">
                  {[dlRate != null && `↓${fmt(dlRate, 0)}`, ulRate != null && `↑${fmt(ulRate, 0)}`].filter(Boolean).join(" ") || "WAN LINK"}
                </text>
              </g>

              {/* Internet Node */}
              <g transform={`translate(${internetPos.x}, ${internetPos.y})`}>
                <circle r="36" fill="rgba(8, 25, 40, 0.72)" stroke="rgba(148, 220, 255, 0.25)" strokeWidth="1.5" />
                <circle r="24" fill="none" stroke="rgba(34, 211, 238, 0.35)" strokeWidth="1" strokeDasharray="3 3" />
                <text x="0" y="-2" textAnchor="middle" fontSize="11.5" fontWeight="600" fill="#F0F8FF">
                  INTERNET
                </text>
                <text x="0" y="13" textAnchor="middle" fontSize="9.5" fontFamily="var(--font-mono)" fill="#91A9BD">
                  WAN
                </text>
              </g>

              {/* HALO Gateway Node */}
              <g transform={`translate(${gatewayPos.x}, ${gatewayPos.y})`}>
                <circle r="48" fill="rgba(10, 34, 54, 0.82)" stroke="#22D3EE" strokeWidth="1.75" filter="url(#softCyan)" />
                <circle r="38" fill="none" stroke="rgba(56, 189, 248, 0.35)" strokeWidth="1" />
                <text x="0" y="-6" textAnchor="middle" fontSize="12" fontWeight="700" fill="#F0F8FF">
                  HALO
                </text>
                <text x="0" y="9" textAnchor="middle" fontSize="10" fontFamily="var(--font-mono)" fill="#22D3EE">
                  GATEWAY
                </text>
                <text x="0" y="23" textAnchor="middle" fontSize="9" fontFamily="var(--font-mono)" fill="#91A9BD">
                  CAKE + QoS
                </text>
              </g>

              {/* Gateway -> Device Curves & Animated Class Packets */}
              {nodes.map((node, i) => {
                const ny = nodeYPositions[i]
                const nx = 540
                const color = CLS_COLOR[node.cls ?? ""] ?? "#91A9BD"
                const isSel = selected?.id === node.id
                const pathD = `M ${gatewayPos.x + 48} ${gatewayPos.y} C ${gatewayPos.x + 120} ${gatewayPos.y}, ${nx - 95} ${ny}, ${nx} ${ny}`
                const dur = node.cls === "call" || node.cls === "gaming" ? "1.5s" : node.cls === "streaming" ? "2.1s" : "3.1s"

                return (
                  <g key={node.id}>
                    <path
                      d={pathD}
                      fill="none"
                      stroke={color}
                      strokeOpacity={isSel ? 0.85 : 0.38}
                      strokeWidth={isSel ? 2.4 : 1.5}
                      strokeDasharray={node.cls === "bulk" ? "5 5" : undefined}
                    />
                    {/* Packet dot */}
                    {node.throughputMbit != null && node.throughputMbit > 0 && <circle className="motion-reduce:hidden" r={isSel ? 4.2 : 3.2} fill={color}>
                      <animateMotion
                        dur={dur}
                        repeatCount="indefinite"
                        path={pathD}
                      />
                    </circle>}

                    {/* Clickable Device Node */}
                    <g
                      transform={`translate(${nx}, ${ny - 20})`}
                      className="cursor-pointer"
                      role="button"
                      tabIndex={0}
                      aria-label={node.name}
                      aria-pressed={isSel}
                      onClick={() => setSelectedId(node.id)}
                      onKeyDown={event => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault()
                          setSelectedId(node.id)
                        }
                      }}
                    >
                      <rect
                        width="206"
                        height="40"
                        rx="11"
                        fill={isSel ? "rgba(18, 52, 78, 0.88)" : "rgba(8, 25, 40, 0.72)"}
                        stroke={isSel ? "#22D3EE" : "rgba(148, 220, 255, 0.16)"}
                        strokeWidth={isSel ? 1.5 : 1}
                      />
                      <circle cx="16" cy="20" r="4.5" fill={color} />
                      <text x="28" y="17" fontSize="11.5" fontWeight="600" fill="#F0F8FF">
                        {node.name.length > 20 ? node.name.slice(0, 19) + "…" : node.name}
                      </text>
                      <text x="28" y="31" fontSize="10" fontFamily="var(--font-mono)" fill="#91A9BD">
                        {(node.cls ?? "Unclassified").toUpperCase()} · {node.throughputMbit != null ? `${fmt(node.throughputMbit, 1)}M` : "No rate sample"}
                      </text>
                    </g>
                  </g>
                )
              })}
            </svg>
            </>
          )}
        </div>

        {/* Selected Device Inspector */}
        <div className="flex flex-col justify-between rounded-xl border border-[rgba(148,220,255,0.14)] bg-[rgba(8,25,40,0.45)] p-4 xl:col-span-4">
          {selected ? (
            <>
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[#22D3EE]">
                    Device Inspector
                  </span>
                  <span
                    className="badge"
                    style={{
                      background: "rgba(34, 211, 238, 0.12)",
                      color: "#F0F8FF",
                      border: `1px solid ${CLS_COLOR[selected.cls ?? ""] ?? "rgba(148,220,255,0.2)"}`,
                    }}
                  >
                    {selected.cls ?? "Classification unavailable"}
                  </span>
                </div>
                <h4 className="mt-2 break-words text-[15px] font-semibold text-[#F0F8FF]">{selected.name}</h4>
                <p className="tabular-mono break-all text-[12px] text-[#91A9BD]">{selected.ip}</p>

                <dl className="mt-4 space-y-2.5 text-[12.5px]">
                  <div className="flex items-center justify-between border-b border-[rgba(148,220,255,0.08)] pb-2">
                    <dt className="text-[#91A9BD]">Throughput</dt>
                    <dd className="tabular-mono font-semibold text-[#F0F8FF]">
                      {selected.throughputMbit != null ? `${fmt(selected.throughputMbit, 2)} Mbit/s` : "No sample"}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between border-b border-[rgba(148,220,255,0.08)] pb-2">
                    <dt className="text-[#91A9BD]">Confidence</dt>
                    <dd className="tabular-mono font-semibold text-[#34D399]">
                      {selected.confidence != null ? `${Math.round(selected.confidence * 100)}%` : "No sample"}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between border-b border-[rgba(148,220,255,0.08)] pb-2">
                    <dt className="text-[#91A9BD]">Assigned Priority</dt>
                    <dd className="font-medium text-[#38BDF8]">{selected.priority}</dd>
                  </div>
                  <div className="flex items-center justify-between">
                    <dt className="text-[#91A9BD]">Active Intent</dt>
                    <dd className="tabular-mono text-[#F0F8FF]">
                      {remaining > 0
                        ? `${Math.floor(remaining / 60)}m ${remaining % 60}s left`
                        : "None"}
                    </dd>
                  </div>
                </dl>
              </div>

              <div className="mt-4 flex flex-wrap gap-1.5 pt-2 text-[11px] text-[#91A9BD]">
                {CORRECTION_CLASSES.map(cls => (
                  <span className="flex items-center gap-1 capitalize" key={cls}>
                    <span className="h-2 w-2 rounded-full" style={{ background: CLS_COLOR[cls] }} />{cls}
                  </span>
                ))}
              </div>
            </>
          ) : (
            <p className="text-[13px] text-[#91A9BD]">Device telemetry appears here once a device is reported.</p>
          )}
        </div>
      </div>
    </Card>
  )
}
