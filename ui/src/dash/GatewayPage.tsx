import { useEffect, useMemo, useState, type FormEvent, type ReactElement } from "react"
import qrcode from "qrcode-generator"
import { apiAvailable, apiFetch, type GatewayStatus, useSession, writeJson } from "../lib/api"
import { dashHref } from "../lib/route"
import { wifiQrPayload } from "../lib/wifiQr"
import { Card, Empty } from "./ui"
import type { Mode } from "./Dashboard"

export function EnvironmentBanner({ status }: { status: GatewayStatus | null }) {
  const env = status?.environment ?? "none"
  const style = env === "live"
    ? "bg-emerald-500/15 text-emerald-700 ring-emerald-500/40"
    : env === "emulated"
      ? "bg-amber-500/15 text-amber-700 ring-amber-500/40"
      : "bg-slate-500/15 text-slate-600 ring-slate-500/30"
  const text = env === "live"
    ? `LIVE · real devices on ${status?.ssid ?? "HALO-Walk-WiFi"}`
    : env === "emulated"
      ? "EMULATED · simulated household"
      : "No gateway attached"
  return (
    <span role="status" className={`badge ring-1 ${style}`}>
      {text}
    </span>
  )
}

function WifiQrSvg({ payload, ssid }: { payload: string; ssid: string }) {
  const { count, cells } = useMemo(() => {
    const qr = qrcode(0, "M")
    qr.addData(payload)
    qr.make()
    const n = qr.getModuleCount()
    const rects: ReactElement[] = []
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (qr.isDark(r, c)) {
          rects.push(<rect key={`${r}-${c}`} x={c} y={r} width={1} height={1} />)
        }
      }
    }
    return { count: n, cells: rects }
  }, [payload])

  return (
    <svg
      viewBox={`-2 -2 ${count + 4} ${count + 4}`}
      className="h-44 w-44 shrink-0 rounded-xl border border-slate-200"
      shapeRendering="crispEdges"
      role="img"
      aria-label={`Wi-Fi QR code for ${ssid}`}
    >
      <rect x={-2} y={-2} width={count + 4} height={count + 4} fill="#ffffff" />
      <g fill="#0f172a">{cells}</g>
    </svg>
  )
}

function formatElapsed(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const rem = s % 60
  if (h > 0) return `${h}h ${m}m ${rem}s`
  if (m > 0) return `${m}m ${rem}s`
  return `${rem}s`
}

function parseFilename(disposition: string | null): string {
  const match = disposition?.match(/filename="([^"]+)"/)
  return match?.[1] || "halo-gateway-results.zip"
}

export function GatewayPage({ mode, gateway, reloadGateway }: {
  mode: Mode
  gateway: GatewayStatus | null
  reloadGateway: () => void
}) {
  const s = useSession()
  const [wifi, setWifi] = useState<{ ssid: string; passphrase: string } | null>(null)
  const [wifiError, setWifiError] = useState("")
  const [showPass, setShowPass] = useState(false)

  const [rateInput, setRateInput] = useState(() => String(gateway?.rate_mbit ?? 100))
  const [confirmMode, setConfirmMode] = useState<"halo" | "static" | null>(null)
  const [confirmStop, setConfirmStop] = useState(false)
  const [busy, setBusy] = useState(false)
  const [restarting, setRestarting] = useState(false)
  const [message, setMessage] = useState("")

  const [sinceMs, setSinceMs] = useState(() => Date.now())
  const [nowMs, setNowMs] = useState(() => Date.now())

  useEffect(() => {
    if (gateway?.rate_mbit != null) {
      setRateInput(String(gateway.rate_mbit))
    }
  }, [gateway?.rate_mbit])

  useEffect(() => {
    setSinceMs(Date.now())
  }, [gateway?.mode, gateway?.rate_mbit])

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  useEffect(() => {
    if (mode !== "live" || !s.token || s.state === "unauthorized" || gateway?.environment !== "live" || !gateway.can_operate) {
      setWifi(null)
      setWifiError("")
      return
    }
    let active = true
    apiFetch("/v1/gateway/wifi")
      .then(async r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        return (await r.json()) as { ssid: string; passphrase: string }
      })
      .then(data => {
        if (active) {
          setWifi(data)
          setWifiError("")
        }
      })
      .catch(err => {
        if (active) setWifiError(err instanceof Error ? err.message : "Could not load Wi-Fi credentials.")
      })
    return () => { active = false }
  }, [mode, s.token, s.state, gateway?.environment, gateway?.can_operate, gateway?.mode, gateway?.rate_mbit])

  if (mode === "recorded") {
    return <Empty>Switch to Live mode to view and control the running gateway.</Empty>
  }
  if (!apiAvailable) return <Empty>Open the gateway dashboard to use Live.</Empty>
  if (s.state === "unauthorized") return <Empty>The gateway rejected the token. Enter a valid API token above.</Empty>
  if (!s.token) return <Empty>Sign in to the gateway to use this page.</Empty>
  if (!gateway) return <Empty>Loading gateway status…</Empty>

  if (gateway.environment !== "live") {
    return (
      <div className="space-y-5">
        <Card title="Gateway environment" right={<EnvironmentBanner status={gateway} />}>
          <p className="text-[13px] text-slate-600">
            {gateway.environment === "emulated"
              ? "Running in the emulated network-namespace rig. Live AP, plan-rate controls, and result export apply only when running hw/gateway.py."
              : "No live gateway control directory is attached to this API process."}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <a className="btn btn-ghost" href={dashHref("devices")}>Devices &amp; Fairness</a>
            <a className="btn btn-ghost" href={dashHref("queues")}>Queues (CAKE)</a>
          </div>
        </Card>
      </div>
    )
  }

  const waitForReconnect = (target: { mode?: "halo" | "static"; rate?: number }) => {
    setRestarting(true)
    const deadline = Date.now() + 45000
    const poll = async () => {
      if (Date.now() > deadline) {
        setRestarting(false)
        setMessage("Gateway restart timed out; check gateway status.")
        return
      }
      try {
        const h = await fetch("/v1/health", { cache: "no-store", credentials: "omit" })
        if (h.ok) {
          const g = await apiFetch("/v1/gateway")
          if (g.ok) {
            const next = (await g.json()) as GatewayStatus
            const modeMatch = !target.mode || next.mode === target.mode
            const rateMatch = !target.rate || next.rate_mbit === target.rate
            if (modeMatch && rateMatch) {
              setRestarting(false)
              reloadGateway()
              setMessage("Gateway reconnected with the updated setting.")
              return
            }
          }
        }
      } catch {
        // Expected briefly while the previous arm's API restarts.
      }
      window.setTimeout(poll, 1000)
    }
    window.setTimeout(poll, 1500)
  }

  const applyMode = async (nextMode: "halo" | "static") => {
    setConfirmMode(null)
    setBusy(true)
    setMessage("")
    try {
      const r = await writeJson("POST", "/v1/gateway/mode", { mode: nextMode })
      if (r.ok) {
        setMessage(`Switching to ${nextMode === "halo" ? "HALO" : "Static CAKE"}…`)
        waitForReconnect({ mode: nextMode })
      } else {
        setMessage(r.json?.detail || `Mode change failed (HTTP ${r.status}).`)
      }
    } catch {
      setMessage("Could not reach the gateway.")
    } finally {
      setBusy(false)
    }
  }

  const applyRate = async (mbit: number) => {
    if (!Number.isInteger(mbit) || mbit < 1 || mbit > 1000) {
      setMessage("Plan rate must be a whole number from 1 to 1000 Mbit/s.")
      return
    }
    setBusy(true)
    setMessage("")
    try {
      const r = await writeJson("POST", "/v1/gateway/rate", { mbit })
      if (r.ok) {
        setRateInput(String(mbit))
        setMessage(`Applying ${mbit} Mbit/s plan rate…`)
        waitForReconnect({ rate: mbit })
      } else {
        setMessage(r.json?.detail || `Rate change failed (HTTP ${r.status}).`)
      }
    } catch {
      setMessage("Could not reach the gateway.")
    } finally {
      setBusy(false)
    }
  }

  const onRateSubmit = (event: FormEvent) => {
    event.preventDefault()
    applyRate(Number(rateInput.trim()))
  }

  const stopGateway = async () => {
    setConfirmStop(false)
    setBusy(true)
    setMessage("")
    try {
      const r = await writeJson("POST", "/v1/gateway/stop")
      setMessage(r.ok
        ? "Stop requested. The gateway is tearing down and restoring host networking."
        : r.json?.detail || `Stop failed (HTTP ${r.status}).`)
    } catch {
      setMessage("Could not reach the gateway.")
    } finally {
      setBusy(false)
    }
  }

  const exportResults = async () => {
    setBusy(true)
    setMessage("")
    try {
      const r = await apiFetch("/v1/gateway/export")
      if (!r.ok) {
        setMessage(`Export failed (HTTP ${r.status}).`)
        return
      }
      const blob = await r.blob()
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = parseFilename(r.headers.get("content-disposition"))
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      setMessage("Downloaded gateway results archive.")
    } catch {
      setMessage("Could not download results archive.")
    } finally {
      setBusy(false)
    }
  }

  const controlsDisabled = busy || restarting

  return (
    <div className="space-y-5">
      <p className="text-[13px] text-slate-600">
        New to Halo Gateway?{" "}
        <a href="/" target="_blank" rel="noopener noreferrer" className="font-semibold text-sky-700 underline">
          See how it works, with an interactive 3D home
        </a>{" "}
        (opens the explainer in a new tab).
      </p>
      {gateway.capacity_estimation === "plan_rate_only" && (
        <div role="note" className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-[13px] text-amber-800">
          Shaping at the plan rate you set: automatic capacity estimation is off (Static mode, or HALO_RTT_REFLECTORS=off).
        </div>
      )}
      {gateway.capacity_estimation === "rtt_probing" && (
        <div role="note" className="rounded-xl border border-sky-500/35 bg-sky-500/10 px-4 py-3 text-[13px] text-sky-800">
          Capacity is estimated from round-trip delay to public hosts, with the plan rate as the ceiling. This method passed
          the emulated capacity-drop test; it has not yet been validated on a real ISP connection.
        </div>
      )}

      {restarting && (
        <div role="status" className="rounded-xl border border-sky-500/40 bg-sky-500/15 px-4 py-3 text-[13px] font-semibold text-sky-800">
          Gateway restarting… reconnecting
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="A/B comparison helper" sub="Current arm timing for live Static vs HALO evaluation">
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <p className="text-[11.5px] text-slate-500">Current mode</p>
              <p className="text-[16px] font-semibold text-slate-800">
                {gateway.mode === "static" ? "Static CAKE (baseline)" : gateway.mode === "halo" ? "HALO (classification + priority, CAKE)" : "Unknown"}
              </p>
            </div>
            <div>
              <p className="text-[11.5px] text-slate-500">Plan rate</p>
              <p className="text-[16px] font-semibold tabular-nums text-slate-800">
                {gateway.rate_mbit != null ? `${gateway.rate_mbit} Mbit/s` : "—"}
              </p>
            </div>
            <div>
              <p className="text-[11.5px] text-slate-500">Since {new Date(sinceMs).toLocaleTimeString()}</p>
              <p className="text-[16px] font-semibold tabular-nums text-slate-800">
                {formatElapsed((nowMs - sinceMs) / 1000)}
              </p>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <a className="btn btn-ghost" href={dashHref("devices")}>Devices &amp; Fairness</a>
            <a className="btn btn-ghost" href={dashHref("queues")}>Queues (CAKE)</a>
          </div>
        </Card>

        <Card title="Join HALO-Walk Wi-Fi" sub="Connect client devices to route traffic through HALO">
          {!gateway.can_operate ? (
            <p className="text-[13px] text-slate-600">
              Wi-Fi credentials and gateway controls are only available from the gateway host or with an admin credential.
            </p>
          ) : wifiError ? (
            <p className="text-[13px] text-red-700">Could not read Wi-Fi credentials ({wifiError}).</p>
          ) : !wifi ? (
            <p className="text-[13px] text-slate-500">Loading Wi-Fi credentials…</p>
          ) : (
            <div className="flex flex-wrap items-center gap-5">
              <WifiQrSvg payload={wifiQrPayload(wifi.ssid, wifi.passphrase)} ssid={wifi.ssid} />
              <div className="min-w-0 flex-1 space-y-2">
                <div>
                  <p className="text-[11.5px] text-slate-500">Network (SSID)</p>
                  <p className="font-mono text-[14px] font-semibold text-slate-800">{wifi.ssid}</p>
                </div>
                <div>
                  <p className="text-[11.5px] text-slate-500">Passphrase</p>
                  <div className="mt-0.5 flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[14px] text-slate-800">
                      {showPass ? wifi.passphrase : "••••••••••"}
                    </span>
                    <button type="button" className="btn btn-ghost !py-1" onClick={() => setShowPass(v => !v)}>
                      {showPass ? "Hide" : "Show"}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>

      {gateway.can_operate && (
        <Card title="Gateway controls" sub="Changing mode or plan rate restarts the active arm and reconnects the dashboard for a few seconds.">
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-[13px] font-medium text-slate-600">Shaping mode:</span>
              <div
                role="radiogroup"
                aria-label="Shaping mode"
                onKeyDown={event => {
                  if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key) || controlsDisabled) return
                  event.preventDefault()
                  const next: "halo" | "static" = gateway.mode?.toLowerCase() === "halo" ? "static" : "halo"
                  event.currentTarget.querySelector<HTMLButtonElement>('[aria-checked="false"]')?.focus()
                  setConfirmMode(next)
                }}
                className="inline-flex rounded-full bg-slate-100 p-1 text-[12.5px] font-semibold"
              >
                {([["halo", "HALO"], ["static", "Static CAKE (baseline)"]] as const).map(([value, label]) => {
                  const active = gateway.mode?.toLowerCase() === value
                  return (
                    <button
                      key={value}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      tabIndex={active ? 0 : -1}
                      disabled={controlsDisabled}
                      className={`rounded-full px-3 py-1 ${active ? "seg-on" : "seg-off"}`}
                      onClick={() => !active && setConfirmMode(value)}
                    >
                      {label}
                    </button>
                  )
                })}
              </div>
              {confirmMode && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-[12.5px]">
                  <span>Switch to {confirmMode === "halo" ? "HALO" : "Static CAKE (baseline)"}? This restarts the active arm.</span>
                  <button type="button" className="btn btn-primary !py-1" onClick={() => applyMode(confirmMode)}>Confirm</button>
                  <button type="button" className="btn btn-ghost !py-1" onClick={() => setConfirmMode(null)}>Cancel</button>
                </div>
              )}
            </div>

            <form onSubmit={onRateSubmit} className="flex flex-wrap items-center gap-2">
              <label htmlFor="gw-rate" className="text-[13px] font-medium text-slate-600">Plan rate (1–1000 Mbit/s):</label>
              <input
                id="gw-rate"
                type="number"
                min={1}
                max={1000}
                step={1}
                disabled={controlsDisabled}
                className="input w-28 tabular-nums"
                value={rateInput}
                onChange={e => setRateInput(e.target.value)}
              />
              <button type="submit" disabled={controlsDisabled} className="btn btn-primary">Apply</button>
              <button type="button" disabled={controlsDisabled} className="btn btn-ghost" onClick={() => applyRate(100)}>100</button>
              <button type="button" disabled={controlsDisabled} className="btn btn-ghost" onClick={() => applyRate(20)}>20</button>
            </form>

            <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 pt-4">
              <button type="button" disabled={controlsDisabled} className="btn btn-ghost" onClick={exportResults}>
                Export results (.zip)
              </button>
              <button type="button" disabled={controlsDisabled} className="btn btn-ghost text-red-700" onClick={() => setConfirmStop(true)}>
                Stop gateway
              </button>
              {confirmStop && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-[12.5px]">
                  <span>Stop the live gateway? The AP will shut down and host networking will be restored and verified.</span>
                  <button type="button" className="btn btn-primary !py-1" onClick={stopGateway}>Confirm stop</button>
                  <button type="button" className="btn btn-ghost !py-1" onClick={() => setConfirmStop(false)}>Cancel</button>
                </div>
              )}
            </div>

            {message && <p role="status" className="text-[13px] text-slate-700">{message}</p>}
          </div>
        </Card>
      )}
    </div>
  )
}
