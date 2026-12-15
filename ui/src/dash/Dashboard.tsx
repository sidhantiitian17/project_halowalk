import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type MouseEvent } from "react"
import { apiAvailable, autoConnect, connect, disconnect, type GatewayStatus, usePolled, useSession } from "../lib/api"
import { dashHref, type Page } from "../lib/route"
import { EnvironmentBanner, GatewayPage } from "./GatewayPage"
import { ClassifierPage, DevicesPage, ExperimentsPage, IntentsPage, LinkPage, OverviewPage, QueuesPage, RequirementsPage, SafetyPage } from "./pages"

export type Mode = "live" | "recorded"

const NAV: { id: Page; label: string; icon: string; ps: string }[] = [
  { id: "gateway", label: "Gateway", icon: "M12 20h.01M8.5 16.5a5 5 0 017 0M5 13a10 10 0 0114 0M2 9.5a15 15 0 0120 0", ps: "live AP · plan rate · export" },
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
    setAuto("no")
    setToken("")
    setMode("live")
  }
  if (!apiAvailable) {
    // The explainer is static: Live opens the same page on the HALO gateway dashboard, which signs in by itself.
    return (
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <div role="radiogroup" className="inline-flex rounded-full bg-slate-100 p-1 text-[12.5px] font-semibold">
          <a role="radio" aria-checked={false} href={`${GATEWAY_URL}#/${page}`} title="Open the live gateway dashboard (HALO must be running)"
             className="rounded-full px-3 py-1 text-slate-500 hover:text-slate-800">Live ↗</a>
          <span role="radio" aria-checked={true} className="rounded-full bg-white px-3 py-1 text-slate-800 shadow">Recorded</span>
        </div>
        <span className="text-[12px] text-slate-500">Live needs HALO running: <code className="rounded bg-slate-100 px-1">{GATEWAY_URL}</code></span>
      </div>
    )
  }
  const onModeKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return
    event.preventDefault()
    event.currentTarget.querySelector<HTMLButtonElement>('[aria-checked="false"]')?.focus()
    setMode(mode === "live" ? "recorded" : "live")
  }
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-3">
      <div role="radiogroup" aria-label="Dashboard data" onKeyDown={onModeKeyDown}
           className="inline-flex rounded-full bg-slate-100 p-1 text-[12.5px] font-semibold">
        {(["live", "recorded"] as const).map(m => (
          <button key={m} type="button" role="radio" aria-checked={mode === m} tabIndex={mode === m ? 0 : -1}
                  onClick={() => setMode(m)}
                  className={`rounded-full px-3 py-1 ${mode === m ? "seg-on" : "seg-off"}`}>{m === "live" ? "Live" : "Recorded"}</button>
        ))}
      </div>
      {mode === "live" && (s.token && s.state !== "unauthorized" ? (
        <div className="flex min-w-0 flex-wrap items-center gap-2 text-[12.5px]">
          <span aria-hidden className={`h-2.5 w-2.5 shrink-0 rounded-full ${s.state === "ok" ? "bg-emerald-500" : s.state === "connecting" ? "bg-amber-400" : "bg-red-500"}`} />
          <span className="min-w-0 wrap-anywhere text-slate-600">{s.state === "ok" ? `Connected · sample ${new Date((s.metrics?.sampled_at ?? 0) * 1000).toLocaleTimeString()}` : s.error ?? "Connecting…"}</span>
          {auto !== "ok" && <button className="btn btn-ghost !py-1" onClick={() => disconnect("Disconnected.")}>Disconnect</button>}
        </div>
      ) : auto === "trying" ? (
        <span className="text-[12.5px] text-slate-500">Connecting to this gateway…</span>
      ) : (
        <form onSubmit={submit} className="flex w-full min-w-0 flex-wrap items-center gap-2 sm:w-auto">
          <label className="sr-only" htmlFor="token">API token</label>
          <input id="token" type="password" autoComplete="off" className="input w-56 max-w-full" placeholder="Gateway API token" required value={token} onChange={e => setToken(e.target.value)} />
          <button className="btn btn-primary !py-1.5">Connect</button>
          {s.error && <span role="status" className="w-full text-[12px] text-red-700">{s.error}</span>}
        </form>
      ))}
    </div>
  )
}

export default function Dashboard({ page }: { page: string }) {
  const [mode, setMode] = useState<Mode>(apiAvailable ? "live" : "recorded")
  const gw = usePolled<GatewayStatus>(mode === "live" && apiAvailable ? "/v1/gateway" : null, 5000)
  const [open, setOpen] = useState(false)
  const toggle = useRef<HTMLButtonElement>(null)
  const navigation = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const main = useRef<HTMLElement>(null)
  const moveFocus = useRef(false)
  const current = NAV.find(n => n.id === page) ?? NAV[0]
  useEffect(() => {
    document.title = `${current.label} · HALO-Walk dashboard`
    setOpen(false)
    if (moveFocus.current) {
      moveFocus.current = false
      heading.current?.focus()
    }
  }, [current.label])

  useEffect(() => {
    if (open) navigation.current?.querySelector("a")?.focus()
  }, [open])

  function navigate(event: MouseEvent<HTMLAnchorElement>, id: Page) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
    setOpen(false)
    if (id === current.id) heading.current?.focus()
    else moveFocus.current = true
  }

  function closeOnEscape(event: KeyboardEvent) {
    if (!open || event.key !== "Escape") return
    event.preventDefault()
    setOpen(false)
    toggle.current?.focus()
  }

  const navItems = mode === "live" ? NAV : NAV.filter(n => n.id !== "gateway")
  const PageComponent = { overview: OverviewPage, link: LinkPage, queues: QueuesPage, devices: DevicesPage, intents: IntentsPage, classifier: ClassifierPage, safety: SafetyPage, experiments: ExperimentsPage, requirements: RequirementsPage }[current.id === "gateway" ? "overview" : current.id]
  return (
    <div className="dash dash-glass min-h-screen">
      <div className="relative mx-auto grid max-w-[1500px] gap-4 p-3 md:p-5 lg:grid-cols-[16rem_minmax(0,1fr)] lg:grid-rows-[auto_1fr] lg:items-start lg:gap-5">
        <a href="#dashboard-content" onClick={event => {
          event.preventDefault()
          main.current?.focus()
        }}
           className="sr-only rounded-md bg-slate-100 p-2 text-slate-800 focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-40">Skip to content</a>
        <header className="card flex min-w-0 flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5 lg:col-start-2 lg:row-start-1">
          <div className="flex min-w-0 items-center gap-3">
            <button ref={toggle} type="button" className="btn btn-ghost shrink-0 lg:hidden" onClick={() => setOpen(o => !o)}
                    onKeyDown={closeOnEscape} aria-label="Menu" aria-expanded={open} aria-controls="dashboard-navigation">
              <Icon d={open ? "m6 6 12 12M18 6 6 18" : "M4 6h16M4 12h16M4 18h16"} />
            </button>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 id="dashboard-title" ref={heading} tabIndex={-1} className="text-[20px] leading-snug font-semibold text-slate-800">{current.label}</h1>
                {mode === "live" && <EnvironmentBanner status={gw.data} />}
              </div>
              <p className="text-[12px] text-slate-500">{current.ps}</p>
            </div>
          </div>
          <ConnectBar mode={mode} setMode={setMode} page={current.id} />
        </header>

        <aside id="dashboard-navigation" onKeyDown={closeOnEscape}
               className={`${open ? "block" : "hidden"} card min-w-0 p-4 lg:sticky lg:top-5 lg:col-start-1 lg:row-span-2 lg:row-start-1 lg:block lg:max-h-[calc(100dvh-2.5rem)] lg:overflow-y-auto`}>
          <a href={IS_SITE ? "#top" : dashHref()} className="flex items-center gap-2 px-2 py-2"
             onClick={IS_SITE ? undefined : event => navigate(event, "overview")}>
            <svg width="28" height="28" viewBox="0 0 26 26" aria-hidden><circle cx="13" cy="13" r="10" fill="none" stroke="#1e88e5" strokeWidth="2.5" /><circle cx="13" cy="13" r="3" fill="#1e88e5" /></svg>
            <span className="text-[18px] font-bold tracking-tight text-slate-800">HALO-Walk</span>
          </a>
          <nav ref={navigation} aria-label="Dashboard" className="mt-2 grid gap-1 sm:grid-cols-2 lg:grid-cols-1">
            {navItems.map(n => (
              <a key={n.id} href={dashHref(n.id)} aria-current={n.id === current.id ? "page" : undefined}
                 onClick={event => navigate(event, n.id)}
                 className={`flex min-h-10 items-center gap-3 rounded-lg px-3 py-2 text-[14px] ${n.id === current.id ? "bg-sky-100 font-semibold text-sky-700" : "text-slate-600 hover:bg-slate-50"}`}>
                <Icon d={n.icon} />{n.label}
              </a>
            ))}
          </nav>
          {IS_SITE ? (
            <a href="#top" className="mt-4 inline-flex items-center gap-2 rounded-lg bg-sky-100 px-4 py-2.5 text-[13px] font-semibold text-sky-700">← Explainer homepage</a>
          ) : (
            <a href="/" target="_blank" rel="noopener noreferrer"
               className="mt-3 flex min-h-10 items-center gap-3 rounded-lg border border-sky-200 px-3 py-2 text-[14px] font-semibold text-sky-700 hover:bg-sky-50">
              <Icon d="M12 21a9 9 0 110-18 9 9 0 010 18zM12 16v-4M12 8h.01" />How Halo works (3D)
            </a>
          )}
        </aside>

        <main id="dashboard-content" ref={main} tabIndex={-1} aria-labelledby="dashboard-title" className="min-w-0 space-y-5 lg:col-start-2 lg:row-start-2">
          {current.id === "gateway"
            ? <GatewayPage mode={mode} gateway={gw.data} reloadGateway={gw.reload} />
            : <PageComponent mode={mode} />}
        </main>
      </div>
    </div>
  )
}
