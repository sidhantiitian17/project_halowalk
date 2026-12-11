import { useEffect, useState, type FormEvent } from "react"
import { apiAvailable, autoConnect, connect, disconnect, useSession } from "../lib/api"
import { dashHref, type Page } from "../lib/route"
import { ClassifierPage, DevicesPage, ExperimentsPage, IntentsPage, LinkPage, OverviewPage, QueuesPage, RequirementsPage, SafetyPage } from "./pages"

export type Mode = "live" | "recorded"

const NAV: { id: Page; label: string; icon: string; ps: string }[] = [
  { id: "overview", label: "Overview", icon: "M3 12l9-8 9 8M5 10v10h14V10", ps: "latency · jitter · loss · throughput · queue · fairness" },
  { id: "link", label: "Link & Capacity", icon: "M3 17l6-6 4 4 8-8M14 7h7v7", ps: "capacity estimator" },
  { id: "queues", label: "Queues (CAKE)", icon: "M4 6h16M4 10h12M4 14h8M4 18h4", ps: "queue depth per tin" },
  { id: "devices", label: "Devices & Fairness", icon: "M4 5h16v10H4zM8 19h8", ps: "fairness, starvation" },
  { id: "intents", label: "Intents & Laya", icon: "M12 6v6l4 2M12 21a9 9 0 110-18 9 9 0 010 18z", ps: "temporary service intent" },
  { id: "classifier", label: "Classifier", icon: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z", ps: "confidence, correction" },
  { id: "safety", label: "Safety & Events", icon: "M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7z", ps: "rollback, SAFE state" },
  { id: "experiments", label: "Experiments", icon: "M9 3v6L4 19h16L15 9V3M8 3h8", ps: "baseline vs optimised" },
  { id: "requirements", label: "Requirements", icon: "M9 5h10M9 12h10M9 19h10M4 5l1 1 2-2M4 12l1 1 2-2M4 19l1 1 2-2", ps: "every PDF line and its status" },
]

function Icon({ d }: { d: string }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={d} /></svg>
}

// Where the explainer's Live button points: the gateway dashboard from README Level 2 (override at build time).
const IS_SITE = import.meta.env.MODE !== "router"
const GATEWAY_URL: string = import.meta.env.VITE_HALO_GATEWAY_URL ?? "http://127.0.0.1:8080/ui/"

function ConnectBar({ mode, setMode, page }: { mode: Mode; setMode: (m: Mode) => void; page: string }) {
  const s = useSession()
  const [token, setToken] = useState("")
  const [auto, setAuto] = useState<"trying" | "ok" | "no">(apiAvailable ? "trying" : "no")
  useEffect(() => { if (apiAvailable) autoConnect().then(ok => setAuto(ok ? "ok" : "no")) }, [])
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!token.trim()) return
    connect(token.trim())
    setToken("")
    setMode("live")
  }
  if (!apiAvailable) {
    // The explainer is static: Live opens the same page on the HALO gateway dashboard, which signs in by itself.
    return (
      <div className="flex flex-wrap items-center gap-3">
        <div role="radiogroup" className="inline-flex rounded-full bg-slate-100 p-1 text-[12.5px] font-semibold">
          <a role="radio" aria-checked={false} href={`${GATEWAY_URL}#/${page}`} title="Open the live gateway dashboard (HALO must be running)"
             className="rounded-full px-3 py-1 text-slate-500 hover:text-slate-800">Live ↗</a>
          <span role="radio" aria-checked={true} className="rounded-full bg-white px-3 py-1 text-slate-800 shadow">Recorded</span>
        </div>
        <span className="text-[12px] text-slate-500">Live needs HALO running: <code className="rounded bg-slate-100 px-1">{GATEWAY_URL}</code></span>
      </div>
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-3">
      <div role="radiogroup" className="inline-flex rounded-full bg-slate-100 p-1 text-[12.5px] font-semibold">
        {(["live", "recorded"] as const).map(m => (
          <button key={m} role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
                  className={`rounded-full px-3 py-1 ${mode === m ? "bg-white text-slate-800 shadow" : "text-slate-500"}`}>{m === "live" ? "Live" : "Recorded"}</button>
        ))}
      </div>
      {mode === "live" && (s.token ? (
        <div className="flex items-center gap-2 text-[12.5px]">
          <span className={`h-2.5 w-2.5 rounded-full ${s.state === "ok" ? "bg-emerald-500" : s.state === "connecting" ? "bg-amber-400" : "bg-red-500"}`} />
          <span className="text-slate-600">{s.state === "ok" ? `Connected · sample ${new Date((s.metrics?.sampled_at ?? 0) * 1000).toLocaleTimeString()}` : s.error ?? "Connecting…"}</span>
          {auto !== "ok" && <button className="btn btn-ghost !py-1" onClick={() => disconnect("Disconnected.")}>Disconnect</button>}
        </div>
      ) : auto === "trying" ? (
        <span className="text-[12.5px] text-slate-500">Connecting to this gateway…</span>
      ) : (
        <form onSubmit={submit} className="flex items-center gap-2">
          <label className="sr-only" htmlFor="token">API token</label>
          <input id="token" type="password" autoComplete="off" className="input w-56" placeholder="API token (only needed from another device)" value={token} onChange={e => setToken(e.target.value)} />
          <button className="btn btn-primary !py-1.5">Connect</button>
          {s.error && <span className="text-[12px] text-red-600">{s.error}</span>}
        </form>
      ))}
    </div>
  )
}

export default function Dashboard({ page }: { page: string }) {
  const [mode, setMode] = useState<Mode>(apiAvailable ? "live" : "recorded")
  const [open, setOpen] = useState(false)
  const current = NAV.find(n => n.id === page) ?? NAV[0]
  useEffect(() => {
    document.title = `${current.label} · HALO-Walk dashboard`
    setOpen(false)
  }, [current.label])
  const Page = { overview: OverviewPage, link: LinkPage, queues: QueuesPage, devices: DevicesPage, intents: IntentsPage, classifier: ClassifierPage, safety: SafetyPage, experiments: ExperimentsPage, requirements: RequirementsPage }[current.id]
  return (
    <div className={`dash min-h-screen ${mode === "live" ? "dash-glass" : ""}`}>
      <div className="relative mx-auto flex max-w-[1500px] gap-5 p-3 md:p-5">
        <aside className={`${open ? "fixed inset-3 z-40 block" : "hidden"} card w-64 shrink-0 self-start p-4 lg:sticky lg:top-5 lg:block`}>
          <a href={IS_SITE ? "#top" : dashHref()} className="flex items-center gap-2 px-2 py-2">
            <svg width="28" height="28" viewBox="0 0 26 26" aria-hidden><circle cx="13" cy="13" r="10" fill="none" stroke="#1e88e5" strokeWidth="2.5" /><circle cx="13" cy="13" r="3" fill="#1e88e5" /></svg>
            <span className="text-[18px] font-bold tracking-tight text-slate-800">HALO-Walk</span>
          </a>
          <p className="mt-5 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Dashboard</p>
          <nav className="mt-2 space-y-1">
            {NAV.map(n => (
              <a key={n.id} href={dashHref(n.id)} aria-current={n.id === current.id ? "page" : undefined}
                 className={`flex items-center gap-3 rounded-full px-3 py-2.5 text-[14px] ${n.id === current.id ? "bg-sky-100 font-semibold text-sky-700" : "text-slate-600 hover:bg-slate-50"}`}>
                <Icon d={n.icon} />{n.label}
              </a>
            ))}
          </nav>
          {IS_SITE && (
            <a href="#top" className="mt-6 flex items-center gap-2 rounded-2xl bg-[#1e88e5] px-4 py-3 text-[13px] font-semibold text-white hover:bg-[#1565c0]">← Explainer homepage</a>
          )}
          <p className="mt-6 px-3 text-[11px] leading-snug text-slate-400">Every value is labelled live (from the gateway) or recorded (from the repository), with its test environment.</p>
        </aside>

        <main className="min-w-0 flex-1 space-y-5">
          <header className="card flex flex-wrap items-center justify-between gap-3 px-5 py-4">
            <div className="flex items-center gap-3">
              <button className="btn btn-ghost lg:hidden" onClick={() => setOpen(o => !o)} aria-label="Menu">☰</button>
              <div>
                <h1 className="text-[20px] font-semibold text-slate-800">{current.label}</h1>
                <p className="text-[12px] text-slate-500">Problem statement: {current.ps}</p>
              </div>
            </div>
            <ConnectBar mode={mode} setMode={setMode} page={current.id} />
          </header>
          <Page mode={mode} />
        </main>
      </div>
    </div>
  )
}
