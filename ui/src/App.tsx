import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react"
import { useRoute } from "./lib/route"
import Dashboard from "./dash/Dashboard"
import HaloWalkLoading from "./components/HaloWalkLoading"

// The homepage (videos, three.js) exists only in the static-site build; the router bundle never includes it.
const Home = import.meta.env.MODE !== "router" ? lazy(() => import("./home/Home")) : null

export default function App() {
  const route = useRoute()
  if (route.view === "home" && Home) {
    return (
      <Suspense fallback={<div className="home min-h-screen" />}>
        <Home />
      </Suspense>
    )
  }
  return <DashboardIntro page={route.view === "dashboard" ? route.page : "overview"} />
}

function DashboardIntro({ page }: { page: string }) {
  const [phase, setPhase] = useState<"playing" | "revealing" | "done">(() =>
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "done" : "playing")
  const dashboard = useRef<HTMLDivElement | null>(null)
  const skip = useRef<HTMLButtonElement>(null)
  const focusHeading = useRef(false)
  const reveal = useCallback(() => {
    if (skip.current && document.activeElement === skip.current) focusHeading.current = true
    setPhase(current => current === "playing" ? "revealing" : current)
  }, [])

  useEffect(() => {
    if (phase === "done") return
    const timer = window.setTimeout(phase === "playing" ? reveal : () => setPhase("done"),
      phase === "playing" ? 8500 : 750)
    return () => window.clearTimeout(timer)
  }, [phase, reveal])

  useEffect(() => {
    if (phase === "playing" || !focusHeading.current) return
    focusHeading.current = false
    dashboard.current?.querySelector<HTMLElement>("#dashboard-title")?.focus()
  }, [phase])

  useEffect(() => {
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)")
    const onChange = (event: MediaQueryListEvent) => {
      if (!event.matches) return
      if (skip.current && document.activeElement === skip.current) focusHeading.current = true
      setPhase("done")
    }
    preference.addEventListener("change", onChange)
    return () => preference.removeEventListener("change", onChange)
  }, [])

  return (
    <>
      <div ref={node => {
        dashboard.current = node
        if (node) node.inert = phase === "playing"
      }}>
        <Dashboard page={page} />
      </div>
      {phase !== "done" && (
        <div role={phase === "playing" ? "dialog" : undefined} aria-modal={phase === "playing" || undefined}
             aria-label={phase === "playing" ? "Dashboard introduction" : undefined}
             aria-hidden={phase === "revealing" || undefined}
             onKeyDown={event => {
               if (event.key === "Escape") reveal()
               if (event.key === "Tab" && phase === "playing") event.preventDefault()
             }}
             className={`dashboard-intro fixed inset-0 z-50 grid place-items-center bg-[#030b14]/45 backdrop-blur-md transition-opacity duration-700 ${phase === "revealing" ? "pointer-events-none opacity-0" : ""}`}>
          <div className="w-full max-w-6xl px-4">
            <HaloWalkLoading onReadyToReveal={reveal} onComplete={reveal} />
          </div>
          {phase === "playing" && <button ref={skip} type="button" autoFocus onClick={reveal}
            className="absolute right-4 bottom-4 min-h-11 rounded-lg border border-cyan-400/50 bg-[#081928] px-4 py-2 text-sm font-semibold text-cyan-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300 sm:right-6 sm:bottom-6">Skip intro</button>}
        </div>
      )}
    </>
  )
}
