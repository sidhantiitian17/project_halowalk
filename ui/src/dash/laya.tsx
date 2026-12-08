import { useState } from "react"
import { usePolled, writeJson, type DevicesResponse, type LanDevice } from "../lib/api"
import { formatDuration, plainReason } from "../lib/intentPure.js"
import { Card } from "./ui"

// Natural-language intent: the gateway parses the sentence (POST /v1/intents/parse, read-only), the user checks the
// proposal, and only then is it applied through the same safety-checked endpoints as the buttons on the Devices page.
interface Parsed { action: string; cls: string | null; duration_s: number | null; target: string | null; confidence: number; parser: string; notes: string[]; requester: string | null; max_ttl: number }

const DEFAULT_TTL: Record<string, number> = { boost: 3600, extend: 900, deprioritize: 1800 }
const EXAMPLES = ["Prioritise my Zoom call for 45 minutes", "Gaming ko 1 ghanta priority do", "Slow down the TV downloads for 2 hours", "Stop the priority on my laptop", "Extend my call by 10 minutes"]
const addr = (d: LanDevice) => d.now_running?.ip ?? d.ipv4[0] ?? d.ipv6[0] ?? ""
const name = (d: LanDevice) => d.label || addr(d) || d.mac

function resolve(p: Parsed, devices: LanDevice[]): LanDevice | undefined {
  if (p.target && p.target !== "self" && !p.target.startsWith("unmatched:")) return devices.find(d => d.label === p.target)
  if (p.target === "self" && p.requester) return devices.find(d => [...d.ipv4, ...d.ipv6, d.now_running?.ip].includes(p.requester!))
  return undefined
}

export function LayaPrompt({ owner }: { owner: string }) {
  const devs = usePolled<DevicesResponse>("/v1/devices", 5000)
  const [text, setText] = useState("")
  const [parser, setParser] = useState<"auto" | "rules" | "laya">("auto")
  const [p, setP] = useState<Parsed | null>(null)
  const [mac, setMac] = useState("")
  const [cls, setCls] = useState("call")
  const [ttl, setTtl] = useState(0)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const devices = devs.data?.devices ?? []

  const understand = async () => {
    setMsg(null); setP(null)
    if (!text.trim()) return setMsg({ ok: false, text: "Type a request first." })
    setBusy(true)
    try {
      const r = await writeJson("POST", "/v1/intents/parse", { text: text.trim(), parser })
      if (!r.ok) return setMsg({ ok: false, text: r.status === 503 ? "Laya is not installed on the gateway. Choose the rule parser." : `The gateway could not parse this (HTTP ${r.status}).` })
      const parsed = r.json as Parsed
      if (parsed.action === "none") return setMsg({ ok: false, text: "I did not understand that as a request to change priority. Nothing was changed." })
      setP(parsed)
      setMac(resolve(parsed, devices)?.mac ?? "")
      setCls(parsed.action === "deprioritize" ? "bulk" : parsed.cls && ["call", "gaming"].includes(parsed.cls) ? parsed.cls : "call")
      setTtl(Math.min(parsed.duration_s ?? DEFAULT_TTL[parsed.action] ?? 3600, parsed.max_ttl))
    } catch {
      setMsg({ ok: false, text: "The request failed." })
    } finally {
      setBusy(false)
    }
  }

  const apply = async () => {
    if (!p) return
    const d = devices.find(x => x.mac === mac)
    if (!d) return setMsg({ ok: false, text: "Choose the device this is for." })
    if (!owner.trim() && p.action !== "deprioritize") return setMsg({ ok: false, text: "Enter your name at the top of this page first." })
    const reason = text.trim().slice(0, 200)
    let r
    setBusy(true)
    try {
      if (p.action === "boost") r = await writeJson("POST", "/v1/intents", { device: addr(d), cls, ttl, owner: owner.trim(), source: "laya", reason })
      else if (p.action === "stop") r = d.lease ? await writeJson("DELETE", `/v1/intents/${d.mac}?source=laya`) : null
      else if (p.action === "extend") r = d.lease ? await writeJson("PATCH", `/v1/intents/${d.mac}`, { owner: owner.trim(), delta_s: ttl, source: "laya", reason }) : null
      else r = await writeJson("POST", "/v1/overrides", { device: addr(d), cls: "bulk", ttl, source: "laya", reason })
      if (r === null) setMsg({ ok: false, text: `There is no priority running on ${name(d)}.` })
      else if (r.ok) { setMsg({ ok: true, text: `Done: ${summary(p.action, cls, name(d), ttl)}.` }); setP(null); devs.reload() }
      else {
        const reasons: string[] = r.json?.reasons ?? []
        setMsg({ ok: false, text: "Not done: " + (reasons.length ? reasons.map(plainReason).join(" ") : r.status === 403 ? "This needs an administrator token or a priority you own." : `HTTP ${r.status}.`) })
      }
    } catch {
      setMsg({ ok: false, text: "The request failed. Nothing is assumed to have changed." })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="Ask in your own words (Laya)" sub="Type what you need in English, Hindi or Hinglish. The gateway works out the action, traffic class, device and timer; you check it, then it is applied under the same budgets and expiry as every other priority.">
      <form className="flex flex-wrap gap-2" onSubmit={e => { e.preventDefault(); understand() }}>
        <label htmlFor="laya-text" className="sr-only">Request</label>
        <input id="laya-text" className="input min-w-[260px] flex-1" maxLength={300} placeholder="e.g. Prioritise my Zoom call for 45 minutes" value={text} onChange={e => setText(e.target.value)} />
        <select className="input" aria-label="Parser" value={parser} onChange={e => setParser(e.target.value as typeof parser)}>
          <option value="auto">rule parser (recommended)</option><option value="laya">Laya model (experimental, 41 % action accuracy)</option>
        </select>
        <button className="btn btn-primary" disabled={busy} type="submit">Understand</button>
      </form>
      <div className="mt-2 flex flex-wrap gap-1.5">{EXAMPLES.map(x => <button key={x} type="button" className="btn btn-ghost !px-2 !py-1 text-[12px]" onClick={() => setText(x)}>{x}</button>)}</div>
      {msg && <p role="status" className={`mt-3 rounded-lg px-3 py-2 text-[13px] ${msg.ok ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"}`}>{msg.text}</p>}
      {p && (
        <div className="mt-4 rounded-xl border border-slate-200 p-4 text-[13px]" data-testid="laya-proposal">
          <p className="font-semibold text-slate-700">Proposed: {p.action}{p.action === "boost" ? ` (${cls})` : ""} · parser {p.parser} · confidence {Math.round(p.confidence * 100)}%</p>
          {p.confidence < 0.6 && <p className="mt-1 text-amber-700">Low confidence: please check every field before applying.</p>}
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1">Device
              <select className="input" value={mac} onChange={e => setMac(e.target.value)}>
                <option value="">choose…</option>
                {devices.map(d => <option key={d.mac} value={d.mac}>{name(d)}{d.lease ? ` (priority: ${d.lease.cls})` : ""}</option>)}
              </select>
            </label>
            {p.action === "boost" && <label className="flex flex-col gap-1">Class
              <select className="input" value={cls} onChange={e => setCls(e.target.value)}><option>call</option><option>gaming</option></select></label>}
            {p.action !== "stop" && <label className="flex flex-col gap-1">{p.action === "extend" ? "Add" : "Timer"} (minutes)
              <input className="input w-24" type="number" min={1} max={Math.floor(p.max_ttl / 60)} value={Math.round(ttl / 60)} onChange={e => setTtl(Math.max(1, Math.min(Number(e.target.value) || 0, p.max_ttl / 60)) * 60)} /></label>}
            <button className="btn btn-primary" disabled={busy} onClick={apply}>Apply</button>
            <button className="btn btn-ghost" onClick={() => setP(null)}>Cancel</button>
          </div>
          {p.target?.startsWith("unmatched:") && <p className="mt-2 text-amber-700">No device is labelled “{p.target.slice(10)}”. Choose it above, or give it that label on the Devices page.</p>}
          {p.action !== "stop" && <p className="mt-2 text-slate-500">{p.duration_s ? `Timer from your words: ${formatDuration(p.duration_s)}.` : `No time given; default ${formatDuration(ttl)}.`} Maximum {formatDuration(p.max_ttl)}.</p>}
        </div>
      )}
    </Card>
  )
}

function summary(action: string, cls: string, who: string, ttl: number) {
  return { boost: `${cls} priority on ${who} for ${formatDuration(ttl)}`, stop: `priority on ${who} stopped`, extend: `priority on ${who} extended by ${formatDuration(ttl)}`, deprioritize: `traffic on ${who} set to low priority for ${formatDuration(ttl)}` }[action] ?? action
}
