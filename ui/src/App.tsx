import { lazy, Suspense } from "react"
import { useRoute } from "./lib/route"
import Dashboard from "./dash/Dashboard"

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
  return <Dashboard page={route.view === "dashboard" ? route.page : "overview"} />
}
