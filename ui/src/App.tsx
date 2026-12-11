import { lazy, Suspense, useEffect, useState } from "react"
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
  const reveal = () => setPhase(current => current === "playing" ? "revealing" : current)

  useEffect(() => {
    if (phase === "done") return
    const timer = window.setTimeout(() => setPhase(phase === "playing" ? "revealing" : "done"),
      phase === "playing" ? 8500 : 750)
    return () => window.clearTimeout(timer)
  }, [phase])

  return (
    <>
      <div ref={node => { if (node) node.inert = phase === "playing" }}>
        <Dashboard page={page} />
      </div>
      {phase !== "done" && (
        <div className={`fixed inset-0 z-50 grid place-items-center bg-[#030b14]/45 backdrop-blur-md transition-opacity duration-700 ${phase === "revealing" ? "pointer-events-none opacity-0" : ""}`}>
          <div className="w-full max-w-6xl px-4">
            <HaloWalkLoading onReadyToReveal={reveal} onComplete={reveal} />
          </div>
          {phase === "playing" && <button type="button" onClick={reveal} className="absolute right-6 bottom-6 rounded-lg border border-cyan-400/30 bg-[#081928] px-4 py-2 text-sm font-semibold text-cyan-200">Skip intro</button>}
        </div>
      )}
    </>
  )
}
