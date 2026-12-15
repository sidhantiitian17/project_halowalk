import { useEffect, useMemo, useRef, useState } from "react"
import { claim, evidence, fact, fmt } from "../lib/evidence"
import { ArmToggle, FactLine } from "./parts"
import { ClaimValue } from "../components/Badges"
import { useInView } from "./hooks"
import { formatDuration } from "../lib/intentPure.js"

/* ------------------------------------------------------------------ own the queue (use case 1 + hybrid) */
type Arm = "fifo" | "cake" | "halo"
const ARMS = ["fifo", "cake", "halo"] as const
const ARM_LABEL: Record<Arm, string> = { fifo: "FIFO (no QoS)", cake: "Static CAKE", halo: "HALO" }

const SCENARIOS = {
  s1: {
    title: "Stable link, call during a big download (S1)",
    claims: { fifo: "s1_fifo", cake: "s1_cake", halo: "s1_halo" } as Record<Arm, string>,
    // where the waiting line forms: modem (outside the gateway's control) or gateway (scheduled fairly)
    queueAt: { fifo: "modem", cake: "gateway", halo: "gateway" } as Record<Arm, "modem" | "gateway">,
    note: "On a stable link the rate is known, so static CAKE already owns the queue. HALO matches it.",
  },
  hybrid: {
    title: "Real capacity below the plan rate (real phone, real Wi-Fi)",
    claims: { fifo: "hyb2_off", cake: "hyb2_cake", halo: "hyb2_halo" } as Record<Arm, string>,
    queueAt: { fifo: "modem", cake: "modem", halo: "gateway" } as Record<Arm, "modem" | "gateway">,
    note: "Static CAKE was set at the 20 Mbit/s plan rate but the path delivered about 10 Mbit/s, so the queue stayed in front of the gateway. HALO estimated the real capacity and shaped just below it.",
  },
} as const

export function OwnTheQueue() {
  const [arm, setArm] = useState<Arm>("halo")
  const [sc, setSc] = useState<keyof typeof SCENARIOS>("hybrid")
  const s = SCENARIOS[sc]
  const c = claim(s.claims[arm])
  const atModem = s.queueAt[arm] === "modem"
  const fill = atModem ? 0.92 : 0.12
  return (
    <div className="glass p-5 md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap gap-2">
          {(Object.keys(SCENARIOS) as (keyof typeof SCENARIOS)[]).map(k => (
            <button key={k} onClick={() => setSc(k)}
                    className={`rounded-full border px-3 py-1 text-[12px] ${k === sc ? "border-halo bg-halo/10 text-halo" : "border-white/15 text-white/60 hover:text-white"}`}>
              {SCENARIOS[k].title}
            </button>
          ))}
        </div>
        <ArmToggle arms={ARMS} value={arm} onChange={setArm} labels={ARM_LABEL} />
      </div>

      <svg viewBox="0 0 900 260" className="mt-6 w-full" role="img"
           aria-label={`${ARM_LABEL[arm]}: the waiting line forms at the ${atModem ? "ISP modem, outside the gateway" : "gateway, where CAKE schedules it"}`}>
        <defs>
          <linearGradient id="cable" x1="0" x2="1"><stop offset="0" stopColor="#94a3b8" stopOpacity=".5" /><stop offset="1" stopColor="#2ee6d6" stopOpacity=".6" /></linearGradient>
        </defs>
        <text x="20" y="34" fill="#94a3b8" fontSize="13">Internet</text>
        {/* ISP box */}
        <rect x="70" y="80" width="120" height="110" rx="12" fill="#e5e7eb" />
        <circle cx="168" cy="98" r="4" fill="#22c55e" className="blink" />
        <text x="130" y="215" textAnchor="middle" fill="#cbd5e1" fontSize="13">ISP modem</text>
        {/* modem queue jar */}
        <rect x="215" y="70" width="70" height="130" rx="10" fill="none" stroke="#94a3b8" strokeOpacity=".6" />
        <rect x="219" y={196 - 122 * (atModem ? fill : 0.05)} width="62" height={122 * (atModem ? fill : 0.05)} rx="6"
              fill="#f59e0b" fillOpacity=".75" style={{ transition: "all .9s cubic-bezier(.2,.7,.2,1)" }} />
        <text x="250" y="230" textAnchor="middle" fill={atModem ? "#f59e0b" : "#64748b"} fontSize="12">
          {atModem ? "queue here: not controllable" : "almost empty"}
        </text>
        {/* cable to router */}
        <line x1="285" y1="135" x2="560" y2="135" stroke="url(#cable)" strokeWidth="10" strokeLinecap="round" />
        <line x1="285" y1="135" x2="560" y2="135" stroke="#a78bfa" strokeWidth="4" strokeDasharray="4 22"
              className={atModem ? "flow-slow" : "flow-fast"} />
        {/* gateway */}
        <rect x="560" y="95" width="180" height="80" rx="16" fill="#0f172a" stroke="#2ee6d6" strokeWidth="2" />
        {[0, 1, 2, 3].map(i => <rect key={i} x={590 + i * 40} y="45" width="6" height="52" rx="3" fill="#1f2937" />)}
        <text x="650" y="141" textAnchor="middle" fill="#e2e8f0" fontSize="14" fontWeight="600">HALO gateway</text>
        <rect x="575" y="160" width={atModem ? 20 : 150} height="8" rx="4" fill="#2ee6d6" fillOpacity=".8" style={{ transition: "width .9s" }} />
        <text x="650" y="200" textAnchor="middle" fill={atModem ? "#64748b" : "#2ee6d6"} fontSize="12">
          {arm === "fifo" ? "no scheduling" : atModem ? "shaper above real capacity" : "short queue, scheduled fairly"}
        </text>
        {/* home side */}
        <line x1="740" y1="135" x2="860" y2="135" stroke="#2ee6d6" strokeOpacity=".5" strokeWidth="6" />
        <line x1="740" y1="135" x2="860" y2="135" stroke="#a78bfa" strokeWidth="4" strokeDasharray="4 18" className={atModem ? "flow-slow" : "flow-fast"} />
        <text x="860" y="118" textAnchor="end" fill="#cbd5e1" fontSize="13">call</text>
      </svg>

      <div className="mt-4 grid gap-6 md:grid-cols-[1fr_1.4fr] md:items-end">
        <div className="text-white">
          <p className="text-[13px] text-white/60">{c.label}</p>
          <ClaimValue c={c} dark big />
        </div>
        <p className="text-[14px] leading-relaxed text-white/65">{s.note}</p>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ CAKE tins */
const TINS = [
  { name: "Voice", color: "#a78bfa", what: "calls, voice, gaming", cls: "flow-fast", gap: "3 14" },
  { name: "Video", color: "#22d3ee", what: "adaptive video, TVs", cls: "flow-mid", gap: "14 12" },
  { name: "Best Effort", color: "#e2e8f0", what: "web, unknown, uncertain", cls: "flow-mid", gap: "8 16" },
  { name: "Bulk", color: "#f59e0b", what: "downloads, updates, backup", cls: "flow-slow", gap: "26 10" },
]

export function Tins() {
  const [ref, inView] = useInView<HTMLDivElement>()
  return (
    <div ref={ref} className="glass p-5 md:p-8">
      <svg viewBox="0 0 900 300" className="w-full" role="img" aria-label="Four CAKE tins: Voice, Video, Best Effort, Bulk. Every lane keeps moving.">
        <rect x="20" y="105" width="150" height="90" rx="16" fill="#0f172a" stroke="#2ee6d6" strokeWidth="2" />
        <text x="95" y="155" textAnchor="middle" fill="#e2e8f0" fontSize="14" fontWeight="600">CAKE</text>
        {TINS.map((t, i) => {
          const y = 45 + i * 70
          return (
            <g key={t.name}>
              <path d={`M170 150 C 260 150, 260 ${y}, 360 ${y} L 860 ${y}`} fill="none" stroke={t.color} strokeOpacity=".18" strokeWidth="22" strokeLinecap="round" />
              <path d={`M170 150 C 260 150, 260 ${y}, 360 ${y} L 860 ${y}`} fill="none" stroke={t.color} strokeWidth={i === 3 ? 12 : 6}
                    strokeDasharray={t.gap} strokeLinecap="round" className={inView ? t.cls : ""} />
              <text x="380" y={y - 18} fill={t.color} fontSize="14" fontWeight="600">{t.name}</text>
              <text x="470" y={y - 18} fill="#94a3b8" fontSize="12">{t.what}</text>
            </g>
          )
        })}
      </svg>
      <p className="mt-3 text-[13px] text-white/55">
        Diagram, not data. Bulk moves slower but never stops; per-device fairness stops one device with many flows from taking the link.
      </p>
    </div>
  )
}

/* ------------------------------------------------------------------ privacy: what the kernel copies */
export function HeaderOnly() {
  const [fam, setFam] = useState<"v4" | "v6">("v4")
  // Byte layout (RFC 791 / RFC 8200 / RFC 768). The copy stops after the destination port.
  const v4 = [
    { b: 20, label: "IPv4 header (20 B)", tone: "#2ee6d6" },
    { b: 4, label: "ports", tone: "#22d3ee" },
  ]
  const v6 = [
    { b: 40, label: "IPv6 header (40 B)", tone: "#2ee6d6" },
    { b: 14, label: "ext. headers", tone: "#0ea5b7" },
    { b: 4, label: "ports", tone: "#22d3ee" },
  ]
  const segs = fam === "v4" ? v4 : v6
  const copy = segs.reduce((a, s) => a + s.b, 0)
  const total = 150
  const W = 840
  let x = 30
  return (
    <div className="glass p-5 md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[15px] text-white/80">What the classifier is allowed to see of one packet</p>
        <ArmToggle arms={["v4", "v6"] as const} value={fam} onChange={setFam} labels={{ v4: "IPv4", v6: "IPv6" }} />
      </div>
      <svg viewBox="0 0 900 170" className="mt-5 w-full" role="img" aria-label="Only the header bytes up to the destination port are copied; the payload is never copied or decrypted.">
        {segs.map(s => {
          const w = (s.b / total) * W
          const el = (
            <g key={s.label}>
              <rect x={x} y="40" width={w - 2} height="56" rx="6" fill={s.tone} fillOpacity=".85" />
              <text x={x + w / 2} y="118" textAnchor="middle" fill="#cbd5e1" fontSize="11">{s.label}</text>
            </g>
          )
          x += w
          return el
        })}
        <rect x={x} y="40" width={W + 30 - x} height="56" rx="6" fill="url(#hatch)" stroke="#475569" />
        <defs>
          <pattern id="hatch" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="10" height="10" fill="#0b1220" /><line x1="0" y1="0" x2="0" y2="10" stroke="#334155" strokeWidth="4" />
          </pattern>
        </defs>
        <text x={(x + W + 30) / 2} y="74" textAnchor="middle" fill="#94a3b8" fontSize="14">payload · sealed · never copied, never decrypted</text>
        <line x1={x} y1="26" x2={x} y2="110" stroke="#f8fafc" strokeWidth="2" strokeDasharray="4 4" />
        <text x={x} y="20" textAnchor="middle" fill="#f8fafc" fontSize="12">copy ends here</text>
        <text x="30" y="150" fill="#64748b" fontSize="11">Schematic. Field sizes from the IP/UDP/TCP specifications; extension-header size varies.</text>
      </svg>
      <FactLine f={fact("capture")} prefix={`${copy}-byte view shown. Audited capture sizes:`} />
    </div>
  )
}

/* ------------------------------------------------------------------ recorded flow table (S7 IPv6 run) */
const CLS_COLOR: Record<string, string> = { call: "#a78bfa", gaming: "#a3e635", video: "#22d3ee", bulk: "#f59e0b", other: "#cbd5e1" }

export function FlowReplay() {
  const r = evidence.replays.flows
  return (
    <div className="glass overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-5 py-3">
        <p className="text-[14px] text-white/80">Archived classifier output · run {r.run}</p>
        <a className="text-[12px] text-white/50 underline" href={evidence.repo + r.source} target="_blank" rel="noreferrer">recorded · {r.environment} · source</a>
      </div>
      <table className="w-full text-left text-[13px]">
        <thead className="text-white/50">
          <tr><th className="px-5 py-2 font-medium">proto</th><th className="px-2 py-2 font-medium">class</th><th className="px-2 py-2 font-medium">confidence</th><th className="px-2 py-2 font-medium">tin</th><th className="px-2 py-2 font-medium">Mbit/s</th></tr>
        </thead>
        <tbody>
          {r.rows.slice(0, 7).map((f, i) => (
            <tr key={i} className="border-t border-white/5">
              <td className="px-5 py-2 font-mono text-white/60">{f.proto}</td>
              <td className="px-2 py-2">
                <span className="inline-flex items-center gap-2"><span className="h-2 w-2 rounded-full" style={{ background: CLS_COLOR[f.cls ?? "other"] ?? "#cbd5e1" }} />
                  {f.abstain ? <span className="text-white/50">abstained → Best Effort</span> : f.cls}</span>
              </td>
              <td className="px-2 py-2">
                <span className="inline-block h-1.5 w-20 overflow-hidden rounded-full bg-white/10 align-middle"><span className="block h-full bg-halo" style={{ width: `${(f.p ?? 0) * 100}%` }} /></span>
                <span className="ml-2 tabular-nums text-white/70">{fmt(f.p)}</span>
              </td>
              <td className="px-2 py-2 text-white/70">{f.tin}</td>
              <td className="px-2 py-2 tabular-nums text-white/70">{fmt(f.rate_dn)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="px-5 py-3 text-[11px] text-white/40">Remote addresses are not shown. Device addresses are lab IPv6 addresses.</p>
    </div>
  )
}

/* ------------------------------------------------------------------ capacity: recorded 20-minute run */
export function CapacityReplay() {
  const rates = evidence.replays.rates
  const cap = evidence.replays.capacity
  const [ref, inView] = useInView<HTMLDivElement>()
  const W = 880, H = 260, P = 36
  const tMax = 1220, yMax = 55
  const sx = (t: number) => P + (t / tMax) * (W - P * 2)
  const sy = (v: number) => H - P - (v / yMax) * (H - P * 2)
  const capPath = useMemo(() => {
    let d = ""
    cap.rows.forEach((c, i) => {
      const next = cap.rows[i + 1]?.t ?? tMax
      d += `${i ? "L" : "M"}${sx(c.t)},${sy(c.down)} L${sx(next)},${sy(c.down)} `
    })
    return d
  }, [cap.rows])
  const ratePath = useMemo(() => {
    let d = ""
    let last: number | null = null
    rates.rows.forEach((r, i) => {
      if (r.new == null) return
      if (i === 0) d += `M${sx(0)},${sy(r.old ?? r.new)} L${sx(r.t)},${sy(r.old ?? r.new)} `
      else if (last != null) d += `L${sx(r.t)},${sy(last)} `
      d += `L${sx(r.t)},${sy(r.new)} `
      last = r.new
    })
    return d + (last != null ? `L${sx(tMax)},${sy(last)}` : "")
  }, [rates.rows])
  const pathRef = useRef<SVGPathElement>(null)
  const [len, setLen] = useState(0)
  useEffect(() => {
    if (pathRef.current) setLen(pathRef.current.getTotalLength())
  }, [ratePath])
  return (
    <div ref={ref} className="glass p-5 md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[15px] text-white/80">20 minutes of capacity steps: true capacity vs HALO's download shaper</p>
        <a className="text-[12px] text-white/50 underline" href={evidence.repo + rates.source} target="_blank" rel="noreferrer">
          recorded · {rates.environment} · {rates.status} · run {rates.run}
        </a>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-4 w-full" role="img" aria-label="Archived run: the shaper rate follows each capacity step, slightly below it.">
        {[0, 10, 20, 30, 40, 50].map(v => (
          <g key={v}><line x1={P} x2={W - P} y1={sy(v)} y2={sy(v)} stroke="#ffffff" strokeOpacity=".06" />
            <text x={P - 8} y={sy(v) + 4} textAnchor="end" fill="#64748b" fontSize="10">{v}</text></g>
        ))}
        {[0, 300, 600, 900, 1200].map(t => <text key={t} x={sx(t)} y={H - 12} textAnchor="middle" fill="#64748b" fontSize="10">{t / 60} min</text>)}
        <path d={capPath} fill="none" stroke="#94a3b8" strokeWidth="2" strokeDasharray="6 5" />
        <path ref={pathRef} d={ratePath} fill="none" stroke="#2ee6d6" strokeWidth="1.6"
              style={{ strokeDasharray: len || undefined, strokeDashoffset: inView ? 0 : len, transition: "stroke-dashoffset 4s ease-out" }} />
        <g transform={`translate(${W - 250}, 20)`}>
          <line x1="0" x2="22" y1="6" y2="6" stroke="#94a3b8" strokeDasharray="6 5" strokeWidth="2" /><text x="30" y="10" fill="#cbd5e1" fontSize="11">true capacity (Mbit/s)</text>
          <line x1="0" x2="22" y1="24" y2="24" stroke="#2ee6d6" strokeWidth="2" /><text x="30" y="28" fill="#cbd5e1" fontSize="11">HALO download shaper</text>
        </g>
      </svg>
      <p className="mt-2 text-[12px] text-white/45">
        {rates.rows.length} archived rate changes. Below the plan rate the estimator keeps probing (the small saw-tooth): that is why the
        post-hoc stability test G6 did not meet its team-defined changes-per-minute bound. The 50 Mbit/s phases sit at the plan cap.
      </p>
    </div>
  )
}

/* ------------------------------------------------------------------ capacity drop numbers (S2X) */
export function CapacityDrop() {
  const [arm, setArm] = useState<"cake" | "autorate" | "halo">("halo")
  const ids = { cake: ["s2x_cake", "s2x_bulk_cake"], autorate: ["s2x_autorate", "s2x_bulk_autorate"], halo: ["s2x_halo", "s2x_bulk_halo"] } as const
  const [lat, bulk] = ids[arm].map(claim)
  return (
    <div className="glass p-5 md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[15px] text-white/80">WAN drops 100 → 20 Mbit/s (S2X, pre-registered, N = 12)</p>
        <ArmToggle arms={["cake", "autorate", "halo"] as const} value={arm} onChange={setArm}
                   labels={{ cake: "Static CAKE", autorate: "cake-autorate", halo: "HALO" }} />
      </div>
      <div className="mt-6 grid gap-6 sm:grid-cols-2">
        <div className="text-white"><p className="text-[13px] text-white/60">Call p99 in the low phase</p><ClaimValue c={lat} dark big /></div>
        <div className="text-white"><p className="text-[13px] text-white/60">Bulk goodput (the price)</p><ClaimValue c={bulk} dark big /></div>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ intent lease (interactive illustration) */
export function LeaseDemo() {
  const [ttl, setTtl] = useState(30)
  const [left, setLeft] = useState<number | null>(null)
  useEffect(() => {
    if (left === null || left <= 0) return
    const id = window.setTimeout(() => setLeft(l => (l === null ? null : l - 1)), 1000)
    return () => window.clearTimeout(id)
  }, [left])
  const active = left !== null && left > 0
  const frac = active ? left! / ttl : 0
  return (
    <div className="glass p-5 md:p-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[15px] text-white/80">“Prioritise my work call” — try it</p>
          <p className="text-[12px] text-white/45">Illustration in your browser. On the gateway the same request is <code>POST /v1/intents</code>.</p>
        </div>
        <div className="flex items-center gap-2">
          {[10, 30, 60].map(s => (
            <button key={s} onClick={() => setTtl(s)} disabled={active}
                    className={`rounded-full border px-3 py-1 text-[12px] ${s === ttl ? "border-halo text-halo" : "border-white/15 text-white/60"}`}>{s} s</button>
          ))}
          <button onClick={() => setLeft(active ? 0 : ttl)}
                  className={`rounded-full px-4 py-1.5 text-[13px] font-semibold ${active ? "bg-white/10 text-white" : "bg-voice text-ink"}`}>
            {active ? "Cancel" : "Prioritise laptop"}
          </button>
        </div>
      </div>
      <svg viewBox="0 0 900 200" className="mt-6 w-full" role="img" aria-label={active ? `Lease active, ${left} seconds left; bulk keeps moving` : "No lease active"}>
        <rect x="30" y="60" width="150" height="80" rx="14" fill="#111827" stroke={active ? "#a78bfa" : "#334155"} strokeWidth="2" />
        <text x="105" y="105" textAnchor="middle" fill="#e2e8f0" fontSize="14">laptop · call</text>
        <rect x="30" y="150" width="150" height="40" rx="10" fill="#111827" stroke="#334155" />
        <text x="105" y="175" textAnchor="middle" fill="#94a3b8" fontSize="12">PC · cloud backup</text>
        <line x1="180" y1="100" x2="640" y2="100" stroke="#a78bfa" strokeOpacity=".25" strokeWidth="14" strokeLinecap="round" />
        <line x1="180" y1="100" x2={180 + 460 * frac} y2="100" stroke="#a78bfa" strokeWidth="14" strokeLinecap="round" style={{ transition: "x2 1s linear" }} />
        <line x1="180" y1="170" x2="640" y2="170" stroke="#f59e0b" strokeWidth="8" strokeDasharray="22 10" className="flow-slow" />
        <rect x="640" y="70" width="200" height="120" rx="16" fill="#0f172a" stroke="#2ee6d6" strokeWidth="2" />
        <text x="740" y="118" textAnchor="middle" fill="#e2e8f0" fontSize="14" fontWeight="600">HALO gateway</text>
        <text x="740" y="146" textAnchor="middle" fill={active ? "#a78bfa" : "#64748b"} fontSize="13">
          {active ? `lease · ${formatDuration(left!)} left` : "no lease"}
        </text>
        <text x="410" y="40" textAnchor="middle" fill="#94a3b8" fontSize="12">{active ? "the kernel timer counts down by itself" : left === 0 ? "lease ended on its own; bulk never stopped" : "bulk keeps moving either way"}</text>
      </svg>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <FactLine f={fact("lease_timeout")} prefix="Timing contract:" />
        <FactLine f={fact("s8")} prefix="Measured benefit (S8):" />
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ verify, rollback, SAFE */
const STEPS = [
  { id: "propose", label: "propose", x: 70 },
  { id: "shadow", label: "shadow check", x: 220 },
  { id: "tentative", label: "apply tentatively", x: 390 },
  { id: "verify", label: "measure before/after", x: 570 },
  { id: "commit", label: "commit as last-known-good", x: 760 },
]

export function SafetyMachine() {
  const [step, setStep] = useState(-1)
  const [bad, setBad] = useState(false)
  const timer = useRef<number | undefined>(undefined)
  const run = (isBad: boolean) => {
    window.clearInterval(timer.current)
    setBad(isBad)
    setStep(0)
    let i = 0
    timer.current = window.setInterval(() => {
      i += 1
      setStep(i)
      if (i >= 6) window.clearInterval(timer.current)
    }, 900)
  }
  useEffect(() => () => window.clearInterval(timer.current), [])
  const outcome = step >= 4 ? (bad ? "rollback" : "commit") : null
  return (
    <div className="glass p-5 md:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[15px] text-white/80">Every policy change is verified before it counts</p>
        <div className="flex gap-2">
          <button onClick={() => run(false)} className="rounded-full bg-halo px-4 py-1.5 text-[13px] font-semibold text-ink">Play a good change</button>
          <button onClick={() => run(true)} className="rounded-full bg-red-500/90 px-4 py-1.5 text-[13px] font-semibold text-white">Play a bad change</button>
        </div>
      </div>
      <svg viewBox="0 0 900 260" className="mt-6 w-full" role="img" aria-label="State machine: propose, shadow check, apply tentatively, measure, commit or roll back; watchdog moves to SAFE.">
        {STEPS.map((s, i) => {
          const isLast = i === 4
          const lit = step >= i && !(isLast && bad)
          const label = isLast && bad ? "roll back to last-known-good" : s.label
          const color = isLast && bad && step >= 4 ? "#ef4444" : lit ? "#2ee6d6" : "#334155"
          return (
            <g key={s.id}>
              {i > 0 && <line x1={STEPS[i - 1].x + 55} y1="90" x2={s.x - 55} y2="90" stroke={step >= i ? "#2ee6d6" : "#334155"} strokeWidth="2" />}
              <rect x={s.x - 55} y="62" width="110" height="56" rx="12" fill="#0b1220" stroke={color} strokeWidth="2" style={{ transition: "stroke .4s" }} />
              <foreignObject x={s.x - 52} y="66" width="104" height="48">
                <div style={{ color: "#e2e8f0", fontSize: 12, textAlign: "center", lineHeight: "1.2", display: "flex", alignItems: "center", justifyContent: "center", height: "100%" }}>{label}</div>
              </foreignObject>
            </g>
          )
        })}
        <rect x="290" y="170" width="320" height="64" rx="14" fill="#0b1220" stroke={bad && step >= 5 ? "#2ee6d6" : "#334155"} strokeWidth="2" strokeDasharray="6 4" />
        <text x="450" y="198" textAnchor="middle" fill="#e2e8f0" fontSize="13">watchdog: heartbeat stale or restore failed</text>
        <text x="450" y="218" textAnchor="middle" fill={bad && step >= 5 ? "#2ee6d6" : "#64748b"} fontSize="13">→ SAFE: fallback shapers, marking gate closed</text>
      </svg>
      <p className="mt-1 min-h-6 text-[14px] text-white/75">
        {outcome === "commit" && "Measured NEUTRAL or IMPROVED → committed as the new last-known-good."}
        {outcome === "rollback" && "Regression measured → previous checkpoint restored and read back. If that restore failed, the watchdog would enter SAFE."}
      </p>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div className="text-white"><p className="text-[13px] text-white/60">{claim("rollback_detect").label}</p><ClaimValue c={claim("rollback_detect")} dark /></div>
        <div className="text-white"><p className="text-[13px] text-white/60">{claim("safe_reach").label}</p><ClaimValue c={claim("safe_reach")} dark /></div>
      </div>
      <div className="mt-4 space-y-2">
        <FactLine f={fact("verify_rule")} prefix="Rule:" />
        <FactLine f={fact("slew")} prefix="Bounded:" />
      </div>
    </div>
  )
}
