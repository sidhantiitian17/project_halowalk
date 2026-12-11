import { useEffect, useRef, useState } from "react"
import { MARKING_OFF_MESSAGE, writeJson, type LanDevice } from "../lib/api"
import { formatDuration, parseDuration, plainReason } from "../lib/intentPure.js"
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

type Duration = { hours: string; minutes: string; seconds: string }

function durationFields(total: number): Duration {
  return {
    hours: String(Math.floor(total / 3600)),
    minutes: String(Math.floor((total % 3600) / 60)),
    seconds: String(total % 60),
  }
}

export function LayaPrompt({ owner, devices, deviceError, onApplied }: {
  owner: string
  devices: LanDevice[] | null
  deviceError: string | null
  onApplied: () => void
}) {
  const request = useRef<HTMLInputElement>(null)
  const proposalHeading = useRef<HTMLHeadingElement>(null)
  const [text, setText] = useState("")
  const [parser, setParser] = useState<"auto" | "laya">("auto")
  const [proposal, setProposal] = useState<Parsed | null>(null)
  const [mac, setMac] = useState<string | null>(null)
  const [cls, setCls] = useState("call")
  const [duration, setDuration] = useState(durationFields(0))
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState<"parse" | "apply" | null>(null)
  const choices = devices ?? []
  const selected = choices.find(device => device.mac === mac)
  const timer = proposal && proposal.action !== "stop" ? parseDuration(duration.hours, duration.minutes, duration.seconds, proposal.max_ttl) : null

  useEffect(() => {
    if (!proposal || !devices || mac !== null) return
    const target = resolve(proposal, devices)
    if (target) setMac(target.mac)
  }, [proposal, devices, mac])

  useEffect(() => {
    if (proposal) proposalHeading.current?.focus()
  }, [proposal])

  useEffect(() => {
    if (!busy && message?.ok) request.current?.focus()
  }, [busy, message])

  let deviceHint = ""
  if (deviceError) deviceHint = "Could not refresh devices. The gateway will retry."
  else if (!devices) deviceHint = "Loading devices from the gateway."
  else if (!choices.length) deviceHint = "The gateway has no devices to choose from yet."
  else if (!selected) deviceHint = mac ? "The selected device is no longer listed. Choose another device." : "Choose the device to apply this to."
  else if (proposal?.action === "stop" || proposal?.action === "extend") {
    if (!selected.lease) deviceHint = `There is no priority running on ${name(selected)}.`
  } else if (!addr(selected)) deviceHint = `${name(selected)} has no current IP address. Choose a connected device.`

  const ownerHint = proposal?.action !== "deprioritize" && !owner.trim() ? "Enter your name above before applying." : ""
  const requestHint = busy === "parse" ? "Preparing your proposal…" : busy === "apply" ? "Applying your proposal…" : !text.trim() ? "Enter a request or choose an example." : ""
  const applyHint = deviceHint || ownerHint || (timer && !timer.ok ? timer.error : "")

  const changeRequest = (next: string) => {
    setText(next)
    setProposal(null)
    setMessage(null)
  }

  const closeProposal = () => {
    setProposal(null)
    request.current?.focus()
  }

  const understand = async () => {
    if (busy || !text.trim()) return
    setMessage(null)
    setProposal(null)
    setBusy("parse")
    try {
      const r = await writeJson("POST", "/v1/intents/parse", { text: text.trim(), parser })
      if (!r.ok) {
        setMessage({ ok: false, text: r.status === 503 ? "The Laya model is unavailable on this gateway. Choose the rule parser." : `The gateway could not parse this request (HTTP ${r.status}).` })
        return
      }
      const parsed = r.json as Parsed
      if (!["boost", "stop", "extend", "deprioritize"].includes(parsed?.action)) {
        setMessage({ ok: false, text: "Try asking to start, extend, stop, or lower priority for a device." })
        return
      }
      setMac(resolve(parsed, choices)?.mac ?? null)
      setCls(parsed.cls === "gaming" ? "gaming" : "call")
      setDuration(durationFields(Math.min(parsed.duration_s ?? DEFAULT_TTL[parsed.action] ?? 3600, parsed.max_ttl)))
      setProposal(parsed)
    } catch {
      setMessage({ ok: false, text: "Could not reach the gateway. Try again." })
    } finally {
      setBusy(null)
    }
  }

  const apply = async () => {
    if (!proposal || !selected || busy || applyHint) return
    const ttl = timer?.ok ? timer.seconds : 0
    const reason = text.trim().slice(0, 200)
    const action = proposal.action
    setMessage(null)
    setBusy("apply")
    try {
      let r
      if (action === "boost") r = await writeJson("POST", "/v1/intents", { device: addr(selected), cls, ttl, owner: owner.trim(), source: "laya", reason })
      else if (action === "stop") r = await writeJson("DELETE", `/v1/intents/${selected.mac}?source=laya`)
      else if (action === "extend") r = await writeJson("PATCH", `/v1/intents/${selected.mac}`, { owner: owner.trim(), delta_s: ttl, source: "laya", reason })
      else r = await writeJson("POST", "/v1/overrides", { device: addr(selected), cls: "bulk", ttl, source: "laya", reason })
      if (r.ok) {
        const change = summary(action, cls, name(selected), ttl)
        setMessage({ ok: true, text: r.json?.enforcing === false
          ? `Saved: ${change}. ${MARKING_OFF_MESSAGE}` : `Done: ${change}.` })
        setProposal(null)
        onApplied()
      } else {
        const reasons: string[] = Array.isArray(r.json?.reasons) ? r.json.reasons : []
        const detail = reasons.length ? reasons.map(plainReason).join(" ") : r.status === 403 ? "This needs an administrator token or a priority you own." : `The gateway returned HTTP ${r.status}.`
        setMessage({ ok: false, text: detail })
      }
    } catch {
      setMessage({ ok: false, text: "The gateway did not confirm the change. Check the intent list before retrying." })
    } finally {
      setBusy(null)
    }
  }

  return (
    <Card title="Ask in your own words (Laya)" sub="Ask in English, Hindi or Hinglish. Review the action, device and timer before applying. The gateway enforces the same priority limits and expiry.">
      <form className="flex flex-wrap items-end gap-2" onSubmit={e => { e.preventDefault(); void understand() }}>
        <label htmlFor="laya-text" className="sr-only">Request</label>
        <input ref={request} id="laya-text" className="input min-w-0 flex-[1_1_16rem]" maxLength={300} placeholder="e.g. Prioritise my Zoom call for 45 minutes" value={text} onChange={e => changeRequest(e.target.value)} disabled={!!busy} />
        <div className="min-w-0 flex-[1_1_14rem] text-sm">
          <label htmlFor="laya-parser">Parser</label>
          <select id="laya-parser" className="input mt-1 w-full min-w-0" value={parser} onChange={e => { setParser(e.target.value === "laya" ? "laya" : "auto"); setProposal(null); setMessage(null) }} disabled={!!busy}>
            <option value="auto">Rule parser (recommended)</option><option value="laya">Laya model (experimental)</option>
          </select>
        </div>
        <button className="btn btn-primary" disabled={!!requestHint} aria-describedby={requestHint ? "laya-request-hint" : undefined} type="submit">Understand</button>
      </form>
      {parser === "laya" && <p className="mt-2 text-sm text-slate-600">Experimental model. It identified the correct action in 41% of the recorded evaluation.</p>}
      <p id="laya-request-hint" role="status" className={requestHint ? "mt-2 text-sm text-slate-600" : "sr-only"}>{requestHint}</p>
      <div className="mt-2 flex flex-wrap gap-1.5">{EXAMPLES.map(example => (
        <button key={example} type="button" className="btn btn-ghost max-w-full whitespace-normal text-left text-xs" onClick={() => changeRequest(example)} disabled={!!busy}>{example}</button>
      ))}</div>
      {message && <p role={message.ok ? "status" : "alert"} className={`mt-3 rounded-lg px-3 py-2 text-sm ${message.ok ? "bg-emerald-50 text-emerald-900" : "bg-amber-50 text-amber-900"}`}>{message.text}</p>}
      {proposal && (
        <div className="mt-4 min-w-0 rounded-xl border border-slate-300 p-3 text-sm sm:p-4" data-testid="laya-proposal">
          <h3 ref={proposalHeading} tabIndex={-1} className="break-words font-semibold text-slate-800">Proposed: {proposal.action}{proposal.action === "boost" ? ` (${cls})` : ""}</h3>
          <p className="text-slate-600">{proposal.parser} parser · {Math.round(proposal.confidence * 100)}% confidence</p>
          {proposal.confidence < 0.6 && <p className="mt-1 text-amber-800">Low confidence. Check every field before applying.</p>}
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <div className="min-w-0 flex-[1_1_12rem]">
              <label htmlFor="laya-device">Device</label>
              <select id="laya-device" className="input mt-1 w-full min-w-0" value={selected?.mac ?? ""} onChange={e => setMac(e.target.value)} disabled={!!busy || !choices.length}>
                <option value="">Choose a device</option>
                {choices.map(d => <option key={d.mac} value={d.mac}>{name(d)}{d.lease ? ` (priority: ${d.lease.cls})` : ""}</option>)}
              </select>
            </div>
            {proposal.action === "boost" && <div className="min-w-0 flex-[1_1_6rem]">
              <label htmlFor="laya-class">Class</label>
              <select id="laya-class" className="input mt-1 w-full min-w-0" value={cls} onChange={e => setCls(e.target.value)} disabled={!!busy}><option>call</option><option>gaming</option></select>
            </div>}
          </div>
          {proposal.target?.startsWith("unmatched:") && <p className="mt-2 break-words text-amber-800">No device is labelled “{proposal.target.slice(10)}”. Choose it above or give it that label on the Devices page.</p>}
          {proposal.action !== "stop" && (
            <fieldset className="mt-3 min-w-0" disabled={!!busy}>
              <legend>{proposal.action === "extend" ? "Time to add" : "Timer"}</legend>
              <div className="mt-1 grid max-w-xs grid-cols-3 gap-2">
                {(["hours", "minutes", "seconds"] as const).map(unit => (
                  <label key={unit} className="min-w-0 capitalize">{unit}
                    <input className="input mt-1 w-full min-w-0" aria-label={`Timer ${unit}`} type="text" inputMode="numeric" value={duration[unit]} onChange={e => setDuration({ ...duration, [unit]: e.target.value })} />
                  </label>
                ))}
              </div>
              <p className="mt-2 text-slate-600">
                {proposal.duration_s !== null ? `Requested ${formatDuration(proposal.duration_s)}.` : `Default ${formatDuration(Math.min(DEFAULT_TTL[proposal.action], proposal.max_ttl))}.`} Maximum {formatDuration(proposal.max_ttl)}.
              </p>
            </fieldset>
          )}
          {applyHint && <p id="laya-apply-hint" role="status" className="mt-3 break-words text-amber-800">{applyHint}</p>}
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className="btn btn-primary" disabled={!!busy || !!applyHint} aria-describedby={applyHint ? "laya-apply-hint" : busy ? "laya-request-hint" : undefined} onClick={() => void apply()}>Apply</button>
            <button type="button" className="btn btn-ghost" disabled={!!busy} onClick={closeProposal}>Cancel</button>
          </div>
        </div>
      )}
    </Card>
  )
}

function summary(action: string, cls: string, who: string, ttl: number) {
  return { boost: `${cls} priority on ${who} for ${formatDuration(ttl)}`, stop: `priority on ${who} stopped`, extend: `priority on ${who} extended by ${formatDuration(ttl)}`, deprioritize: `traffic on ${who} set to low priority for ${formatDuration(ttl)}` }[action] ?? action
}
