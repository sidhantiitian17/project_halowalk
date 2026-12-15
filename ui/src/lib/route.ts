import { useSyncExternalStore } from "react"

// Hash routing: works on static hosting and keeps the in-memory token across page changes.
export type Route = { view: "home" } | { view: "dashboard"; page: string }

export const PAGES = ["gateway", "overview", "link", "queues", "devices", "intents", "classifier", "safety", "experiments", "requirements"] as const
export type Page = (typeof PAGES)[number]

const isSite = import.meta.env.MODE !== "router"

function parse(): Route {
  const h = window.location.hash.replace(/^#\/?/, "")
  const [first, second] = h.split("/")
  if (first === "dashboard" || !isSite) {
    const page = (PAGES as readonly string[]).includes(second ?? "") ? second! : (PAGES as readonly string[]).includes(first) ? first : "overview"
    return { view: "dashboard", page }
  }
  return { view: "home" }
}

let current = parse()
const listeners = new Set<() => void>()
window.addEventListener("hashchange", () => {
  current = parse()
  listeners.forEach(l => l())
})

export function useRoute(): Route {
  return useSyncExternalStore(
    cb => {
      listeners.add(cb)
      return () => listeners.delete(cb)
    },
    () => current,
  )
}

export const dashHref = (page: string = "overview") => `#/dashboard/${page}`
