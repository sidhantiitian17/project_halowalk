import { useEffect, useRef, type ReactNode } from "react"
import { useInView } from "./hooks"
import type { Claim, Fact } from "../lib/evidence"
import { ClaimValue } from "../components/Badges"

const media = (name: string) => `./media/${name}`

/** An AI-generated illustration: plays only while visible, always labelled as illustration, never as evidence. */
export function IllustrationVideo({ name, className = "" }: { name: string; className?: string }) {
  const [ref, inView] = useInView<HTMLDivElement>({ once: false, rootMargin: "0px" })
  const video = useRef<HTMLVideoElement | null>(null)
  useEffect(() => {
    const v = video.current
    if (!v) return
    if (inView && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) v.play().catch(error => {
      if (error.name !== "AbortError" && v.isConnected && v.paused && !v.error) v.controls = true
    })
    else {
      v.pause()
      if (inView) v.controls = true
    }
  }, [inView])
  return (
    <div ref={ref} className={`relative overflow-hidden rounded-[1.25rem] border border-white/10 bg-black ${className}`}>
      <video
        ref={video}
        className="block h-full w-full object-cover"
        src={media(`${name}.mp4`)}
        poster={media(`${name}-start.jpg`)}
        muted
        loop
        playsInline
        preload="none"
        aria-label="AI-generated illustration (no data)"
      />
      <span className="ai-label">AI-generated illustration · not evidence</span>
    </div>
  )
}

export function Reveal({ children, className = "", delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  const [ref, inView] = useInView<HTMLDivElement>()
  return (
    <div ref={ref} className={`reveal ${inView ? "in" : ""} ${className}`} style={{ transitionDelay: `${delay}ms` }}>
      {children}
    </div>
  )
}

export function Chapter({ id, n, kicker, title, lead, children, ps }: {
  id: string
  n: number
  kicker: string
  title: ReactNode
  lead: ReactNode
  children: ReactNode
  ps: string[]
}) {
  return (
    <section id={id} className="relative mx-auto max-w-7xl scroll-mt-20 px-5 py-24 md:px-10 md:py-32">
      <Reveal>
        <p className="kicker">{String(n).padStart(2, "0")} · {kicker}</p>
        <h2 className="mt-3 max-w-4xl text-4xl font-semibold leading-[1.05] tracking-tight text-white md:text-6xl">{title}</h2>
        <div className="mt-5 max-w-3xl text-lg leading-relaxed text-white/70">{lead}</div>
        <ul className="mt-4 flex flex-wrap gap-2" aria-label="Problem statement lines covered">
          {ps.map(p => (
            <li key={p} className="rounded-full border border-halo/30 bg-halo/5 px-3 py-1 text-[11px] text-halo/90">PS · {p}</li>
          ))}
        </ul>
      </Reveal>
      <div className="mt-12">{children}</div>
    </section>
  )
}

export function Stat({ c, note }: { c: Claim; note?: string }) {
  return (
    <div className="glass p-5">
      <p className="text-[13px] text-white/60">{c.label}</p>
      <div className="mt-2 text-white">
        <ClaimValue c={c} dark />
      </div>
      {note && <p className="mt-2 text-[12px] leading-snug text-white/50">{note}</p>}
    </div>
  )
}

export function FactLine({ f, prefix }: { f: Fact; prefix?: string }) {
  return (
    <p className="text-[13px] leading-relaxed text-white/60">
      {prefix && <span className="font-semibold text-white/80">{prefix} </span>}
      “{f.text}”{" "}
      <a className="underline underline-offset-2 hover:text-white" href={f.url} target="_blank" rel="noreferrer">source</a>
    </p>
  )
}

/** Three-way comparison used everywhere: FIFO / static CAKE / HALO. Never a two-state off/on. */
export function ArmToggle<T extends string>({ arms, value, onChange, labels }: {
  arms: readonly T[]
  value: T
  onChange: (v: T) => void
  labels: Record<T, string>
}) {
  return (
    <div role="radiogroup" className="inline-flex rounded-full border border-white/15 bg-white/5 p-1">
      {arms.map(a => (
        <button
          key={a}
          role="radio"
          aria-checked={a === value}
          onClick={() => onChange(a)}
          className={`rounded-full px-4 py-1.5 text-[13px] font-semibold transition ${a === value ? "bg-halo text-ink" : "text-white/70 hover:text-white"}`}
        >
          {labels[a]}
        </button>
      ))}
    </div>
  )
}
