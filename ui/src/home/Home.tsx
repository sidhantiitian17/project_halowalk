import { lazy, Suspense, type ComponentProps, useEffect, useRef, useState } from "react"
import { claim, fact } from "../lib/evidence"
import { dashHref } from "../lib/route"
import { useInView, useScrollProgress } from "./hooks"
import { Chapter, FactLine, IllustrationVideo, Reveal, Stat } from "./parts"
import type { Placement } from "./Scene3D"
import { CapacityDrop, CapacityReplay, FlowReplay, HeaderOnly, LeaseDemo, OwnTheQueue, SafetyMachine, Tins } from "./diagrams"
import { ArmToggle } from "./parts"
import { ClaimValue } from "../components/Badges"
import { Architecture, Checklist, Limits, Reproduce, Results } from "./closing"

const LazyScene = lazy(() => import("./Scene3D"))

function Scene3D(props: ComponentProps<typeof LazyScene>) {
  const [ref, nearby] = useInView<HTMLDivElement>({ rootMargin: "600px" })
  return (
    <div ref={ref} style={{ minHeight: props.height ?? 460 }}>
      {nearby && <Suspense fallback={null}><LazyScene {...props} /></Suspense>}
    </div>
  )
}

const NAV = [
  ["story", "Story"],
  ["results", "Results"],
  ["architecture", "Architecture"],
  ["limits", "Limits"],
  ["checklist", "PS checklist"],
] as const

function Nav() {
  const [solid, setSolid] = useState(false)
  useEffect(() => {
    const on = () => setSolid(window.scrollY > 40)
    on()
    window.addEventListener("scroll", on, { passive: true })
    return () => window.removeEventListener("scroll", on)
  }, [])
  return (
    <header className={`fixed inset-x-0 top-0 z-50 transition ${solid ? "border-b border-white/10 bg-black/70 backdrop-blur" : ""}`}>
      <nav className="mx-auto flex max-w-7xl items-center justify-between px-5 py-3 md:px-10">
        <a href="#top" className="flex items-center gap-2 text-white">
          <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden><circle cx="13" cy="13" r="10" fill="none" stroke="#2ee6d6" strokeWidth="2.5" /><circle cx="13" cy="13" r="3" fill="#2ee6d6" /></svg>
          <span className="text-[17px] font-semibold tracking-tight">HALO-Walk</span>
        </a>
        <div className="hidden items-center gap-6 md:flex">
          {NAV.map(([id, l]) => <a key={id} href={`#${id}`} className="text-[13px] text-white/65 hover:text-white">{l}</a>)}
        </div>
        <a href={dashHref()} className="rounded-full bg-halo px-4 py-2 text-[13px] font-semibold text-ink hover:brightness-110">Open dashboard →</a>
      </nav>
    </header>
  )
}

/** Hero: the router assembles as you scroll (the video is scrubbed by scroll position). */
function Hero() {
  const [ref, p] = useScrollProgress<HTMLDivElement>()
  const video = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    const v = video.current
    if (!v) return
    // Keep only the latest scroll target while a frame is being decoded.
    const sync = () => {
      if (v.seeking || !Number.isFinite(v.duration)) return
      const target = Math.max(0, Math.min(v.duration - 0.05, p * v.duration))
      if (Math.abs(v.currentTime - target) >= 1 / 60) v.currentTime = target
    }
    sync()
    v.addEventListener("loadedmetadata", sync)
    v.addEventListener("seeked", sync)
    return () => {
      v.removeEventListener("loadedmetadata", sync)
      v.removeEventListener("seeked", sync)
    }
  }, [p])
  const titleOut = Math.min(1, p * 2.2)
  return (
    <section id="top" ref={ref} className="relative" style={{ height: "240vh" }}>
      <div className="sticky top-0 flex h-screen items-center justify-center overflow-hidden">
        <video ref={video} className="absolute inset-0 h-full w-full object-cover opacity-90" src="./media/assembly.mp4" poster="./media/assembly-start.jpg"
               muted playsInline preload="auto" aria-label="AI-generated illustration: a router assembling" />
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,rgba(5,7,10,.72)_0%,rgba(5,7,10,.55)_45%,#05070a_100%)]" style={{ opacity: 1 - Math.min(1, p * 1.8) * 0.75 }} />
        <span className="ai-label" style={{ top: 72 }}>AI-generated illustration · not evidence</span>
        <div className="relative z-10 px-6 text-center [text-shadow:0_2px_24px_rgba(0,0,0,.85)]" style={{ opacity: 1 - titleOut, transform: `translateY(${-titleOut * 60}px)` }}>
          <p className="kicker">Tata Elxsi TELIPORT S4 · Case Study 3</p>
          <h1 className="mt-4 text-5xl font-semibold leading-[0.95] tracking-tight text-white md:text-8xl">Own the queue.</h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg text-white/75 md:text-xl">
            HALO-Walk is an adaptive, privacy-preserving QoS engine for the home gateway. Scroll to see how it keeps calls and
            games smooth while downloads, TVs and backups share one link.
          </p>
          <p className="mt-8 text-[12px] text-white/45">scroll ↓</p>
        </div>
        <div className="absolute bottom-10 left-1/2 z-10 w-[min(92%,900px)] -translate-x-1/2 transition-opacity" style={{ opacity: p > 0.65 ? 1 : 0 }}>
          <div className="glass grid gap-4 p-5 text-white sm:grid-cols-3">
            <div><p className="text-[12px] text-white/55">Real phone, real Wi-Fi: download echo p95</p><ClaimValue c={claim("hyb_halo")} dark /></div>
            <div><p className="text-[12px] text-white/55">Call p99 on a stable link (FIFO 599.57 ms)</p><ClaimValue c={claim("s1_halo")} dark /></div>
            <div><p className="text-[12px] text-white/55">Controller CPU, % of one core</p><ClaimValue c={claim("m12")} dark /></div>
          </div>
        </div>
      </div>
    </section>
  )
}

const HOUSE: Placement[] = [
  { id: "router", model: "router", position: [0, 0, 0], size: 1.5, label: "HALO gateway", color: "#2ee6d6",
    info: "Every device's traffic passes through the gateway. HALO observes headers and timing, estimates the link, and schedules one shared queue with Linux CAKE." },
  { id: "tv", model: "tv", position: [-2.8, 0, -0.6], rotationY: 0.5, size: 2.0, label: "TV · adaptive video", color: "#22d3ee",
    info: "Adaptive video fetches chunks in bursts. It needs steady throughput, not the lowest latency, so it goes to the Video tin and is shared fairly with the other TVs." },
  { id: "pc", model: "pc", position: [2.6, 0, -0.6], rotationY: -0.9, size: 3.3, label: "Gaming PC · game + update", color: "#a3e635",
    info: "One device, two needs: game packets are small and time-critical (Voice tin), while a game update is bulk. Per-flow classification separates them inside the same device." },
]

const TV3: Placement[] = [
  { id: "router", model: "router", position: [0, 0, 0.9], size: 1.2, label: "HALO gateway", color: "#2ee6d6",
    info: "Three video streams and a game share the link. CAKE gives each device a fair share and keeps the game's small packets ahead of the video bursts." },
  { id: "tv1", model: "tv", position: [-2.7, 0, -1.3], rotationY: 0.5, size: 1.7, label: "TV 1", color: "#22d3ee", info: "Video stream: steady share, no stalls recorded in S3B." },
  { id: "tv2", model: "tv", position: [0, 0, -2.2], size: 1.7, label: "TV 2", color: "#22d3ee", info: "Video stream: steady share, no stalls recorded in S3B." },
  { id: "tv3", model: "tv", position: [2.7, 0, -1.3], rotationY: -0.5, size: 1.7, label: "TV 3", color: "#22d3ee", info: "Video stream: steady share, no stalls recorded in S3B." },
  { id: "pc", model: "pc", position: [-2.3, 0, 1.6], rotationY: 0.9, size: 2.6, label: "Gaming PC", color: "#a3e635",
    info: "Game traffic: small, sparse packets that must not wait behind video chunks or downloads." },
]

function ThreeTvs() {
  const [arm, setArm] = useState<"fifo" | "cake" | "halo">("halo")
  const id = { fifo: "s3b_fifo", cake: "s3b_cake", halo: "s3b_halo" }[arm]
  return (
    <div className="space-y-6">
      <Scene3D placements={TV3} initialSelected="pc" height={480} camera={[0, 3.4, 8.3]}
               streams={[{ from: "tv1", color: "#22d3ee", speed: 0.18 }, { from: "tv2", color: "#22d3ee", speed: 0.18 }, { from: "tv3", color: "#22d3ee", speed: 0.18 },
                         { from: "pc", color: "#a3e635", speed: 0.45, size: 0.045 }]}
               caption="Models are illustrations. Numbers below are recorded results." />
      <div className="glass p-5 md:p-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[15px] text-white/80">S3B household contention: game latency with three video streams and a download</p>
          <ArmToggle arms={["fifo", "cake", "halo"] as const} value={arm} onChange={setArm} labels={{ fifo: "FIFO", cake: "Static CAKE", halo: "HALO" }} />
        </div>
        <div className="mt-6 grid gap-6 md:grid-cols-[1fr_1.3fr] md:items-end">
          <div className="text-white"><p className="text-[13px] text-white/60">{claim(id).label}</p><ClaimValue c={claim(id)} dark big /></div>
          <div className="space-y-2">
            <p className="text-[14px] text-white/70">Video stalls: 0 in every arm. Bulk starvation: none in every arm (n = 2 per arm, post-hoc).</p>
            <FactLine f={fact("s3_tv")} prefix="Registered S3:" />
          </div>
        </div>
      </div>
    </div>
  )
}

export default function Home() {
  useEffect(() => {
    document.title = "HALO-Walk — Adaptive QoS for the mixed home"
  }, [])
  return (
    <div className="home min-h-screen">
      <Nav />
      <Hero />

      <div id="story">
        <Chapter id="home" n={1} kicker="The mixed home" ps={["Background: concurrent conferencing, gaming, voice, adaptive video, downloads, updates, cloud backup"]}
                 title={<>One link. Seven kinds of traffic. <span className="text-halo">All at once.</span></>}
                 lead="A video call, a game, voice, three TVs, a large download, a software update and a cloud backup share a single broadband connection. They need different things: calls and games need low, steady delay; video needs steady throughput; bulk transfers need to keep making progress.">
          <div className="grid gap-6 lg:grid-cols-2">
            <IllustrationVideo name="household" className="aspect-video" />
            <div className="glass grid grid-cols-2 gap-3 p-6 text-[14px]">
              {[["#a78bfa", "Video call / voice", "low delay, low jitter"], ["#a3e635", "Gaming", "lowest delay"], ["#22d3ee", "Adaptive video (TVs)", "steady throughput"], ["#f59e0b", "Downloads, updates, backup", "must keep progressing"], ["#cbd5e1", "Unknown / uncertain", "treated fairly, never punished"]].map(([c, a, b]) => (
                <div key={a} className="flex items-start gap-3"><span className="mt-1.5 h-3 w-3 shrink-0 rounded-full" style={{ background: c }} />
                  <div><p className="font-semibold text-white">{a}</p><p className="text-white/55">{b}</p></div></div>
              ))}
            </div>
          </div>
          <div className="mt-6">
            <Scene3D placements={HOUSE} camera={[0, 2.7, 7.0]} streams={[{ from: "tv", color: "#22d3ee", speed: 0.18 }, { from: "pc", color: "#a3e635", speed: 0.45, size: 0.045 }, { from: "pc", color: "#f59e0b", speed: 0.1, size: 0.09 }]}
                     caption="Click a device to see what its traffic needs. Models are illustrations." />
          </div>
        </Chapter>

        <Chapter id="static" n={2} kicker="Why static rules fail" ps={["Background: static priority rules cannot always decide what matters now"]}
                 title="A fixed rule cannot know what matters right now."
                 lead="A port, DSCP or per-device priority is decided once. But one laptop can run a work call and a game, calls fall back to TCP/443, and the plan rate written into a rule can be wrong.">
          <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
            <IllustrationVideo name="static-rules" className="aspect-video" />
            <div className="glass space-y-4 p-6 text-[14px] text-white/75">
              <p><b className="text-white">Port rules</b> miss calls that use TCP/443 and games on unusual ports.</p>
              <p><b className="text-white">Device rules</b> cannot separate a call from a download on the same laptop.</p>
              <p><b className="text-white">A fixed shaping rate</b> is only right while the link delivers exactly that rate.</p>
              <p className="text-white/55">HALO replaces fixed rules with confident-or-abstain classification, short user intents with corrections, and a capacity-following shaper.</p>
            </div>
          </div>
        </Chapter>

        <Chapter id="bufferbloat" n={3} kicker="The real problem: bufferbloat" ps={["Background: high throughput alone is insufficient; large queues add delay and jitter", "Use case 1: ISO download during a video conference"]}
                 title={<>A fast link can still give a <span className="text-bulk">slow call.</span></>}
                 lead="When a big download fills the queue in the modem, every call packet waits behind it. The link stays busy, so throughput looks great, but the call stutters. Without QoS, a call's added delay reached about 600 ms in our pre-registered test.">
          <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
            <IllustrationVideo name="bufferbloat" className="aspect-video" />
            <div className="grid gap-4">
              <Stat c={claim("s1_fifo")} note="Call during an 8-flow download, plain FIFO queue." />
              <Stat c={claim("s1_loss_fifo")} />
              <Stat c={claim("s1_jitter_fifo")} />
            </div>
          </div>
        </Chapter>

        <Chapter id="own" n={4} kicker="The idea: own the queue" ps={["Challenge: apply queueing and shaping policies", "Use case 1: protect call latency", "Constraint: Linux traffic control (CAKE, nftables)"]}
                 title={<>Shape just below the <span className="text-halo">real</span> capacity.</>}
                 lead="If the gateway sends a little slower than the link can carry, the waiting line moves out of the modem and into the gateway, where Linux CAKE can schedule it. The catch: you must know the real capacity. Choose a scenario and compare.">
          <OwnTheQueue />
        </Chapter>

        <Chapter id="fair" n={5} kicker="Fair scheduling, no starvation" ps={["Background: protect interactive traffic, bulk keeps reasonable progress", "Constraint: prevent starvation of low-priority traffic", "Evaluation: fairness and absence of starvation"]}
                 title="Calls go first. Downloads never stop."
                 lead="CAKE's four tins give interactive traffic priority, and its per-device fairness stops one busy device from taking the link. HALO only grants priority within a budget, so bulk always keeps a share.">
          <Tins />
          <div className="mt-6 grid gap-4 md:grid-cols-2">
            <Stat c={claim("g5_min")} note="Two devices used the whole priority budget with 8 downloads each; a third device's bulk never fell below the floor. G5: PASS 6/6 (IPv4 and IPv6)." />
            <div className="glass space-y-3 p-5">
              <FactLine f={fact("g5")} prefix="G5 starvation test:" />
              <FactLine f={fact("s9")} prefix="Household day-in-the-life (S9):" />
            </div>
          </div>
        </Chapter>

        <Chapter id="privacy" n={6} kicker="Privacy-first classification" ps={["Challenge: classify broad categories without reading private payloads", "Constraint: do not decrypt", "Constraint: IPv4 and IPv6", "Constraint: classifiers expose confidence and allow correction", "Challenge: AI vs deterministic baseline"]}
                 title="Read the envelope, never the letter."
                 lead="The classifier sees only packet headers, sizes, timing and kernel counters. Each flow gets a class, a confidence and an abstain flag: when unsure, it abstains and the flow is treated as Best Effort, so a mistake can cost priority but never service.">
          <HeaderOnly />
          <div className="mt-6 grid gap-6 lg:grid-cols-[1.3fr_1fr]">
            <FlowReplay />
            <div className="grid gap-4">
              <Stat c={claim("cls_correct")} note="A call over TCP/443 was mislabelled bulk; a user correction moved it to the Voice tin, then expired by itself (G4, 3/3)." />
              <Stat c={claim("s7_halo")} note="Same call protection over routed IPv6 (S7): FIFO 599.53 ms, static CAKE 1.15 ms." />
            </div>
          </div>
          <div className="mt-6 glass p-5 md:p-8">
            <p className="kicker">AI vs a deterministic baseline</p>
            <div className="mt-4 grid gap-6 md:grid-cols-3">
              <div className="text-white"><p className="text-[13px] text-white/60">{claim("cls_ml").label}</p><ClaimValue c={claim("cls_ml")} dark /></div>
              <div className="text-white"><p className="text-[13px] text-white/60">{claim("cls_heur").label}</p><ClaimValue c={claim("cls_heur")} dark /></div>
              <div className="space-y-2"><FactLine f={fact("ml_no_gain")} /><FactLine f={fact("laya")} prefix="Language front end:" /></div>
            </div>
            <p className="mt-4 text-[13px] text-white/55">The model wins offline but did not improve a measured live outcome, so by the problem statement's own rule the deterministic heuristic ships and the model stays optional.</p>
          </div>
        </Chapter>

        <Chapter id="capacity" n={7} kicker="Estimating capacity, adapting fast" ps={["Challenge: estimate link capacity", "Use case 2: WAN 100 → 20 Mbps, recalculate shaping", "Evaluation: accuracy of link estimation; adaptation speed and policy stability"]}
                 title="When the link changes, the shaper follows."
                 lead="Directional one-way-delay probes show when a queue starts to build. On a collapse HALO drains below the estimate, measures what the link really delivers, reopens at a fraction of it and probes upward. On fixed-rate links the estimate is within half a percent.">
          <CapacityReplay />
          <div className="mt-6"><CapacityDrop /></div>
          <div className="mt-6 grid gap-4 md:grid-cols-4">
            {(["est_10", "est_20", "est_50", "est_100"] as const).map(id => <Stat key={id} c={claim(id)} />)}
          </div>
          <div className="mt-6 grid gap-4 md:grid-cols-3">
            <Stat c={claim("m4_100_20")} />
            <Stat c={claim("m4_50_10")} note="Pre-registered FAIL. Later follow-ups passed 5/6." />
            <Stat c={claim("g6_changes")} note="Post-hoc stability test G6: FAIL 0/3 on this bound; the centre of the saw-tooth tracks capacity." />
          </div>
          <div className="mt-4"><FactLine f={fact("m4_cause")} prefix="Why the deep low-rate drop is hard:" /></div>
        </Chapter>

        <Chapter id="household" n={8} kicker="Three TVs and a gaming device" ps={["Use case 3: three televisions + a gaming device, balance service across the household"]}
                 title="Balance the whole household, not one app."
                 lead="Three televisions stream video while a game needs low latency. The game's small packets stay in the fast tin; the TVs share the Video tin fairly by device.">
          <ThreeTvs />
        </Chapter>

        <Chapter id="intent" n={9} kicker="Temporary user intent" ps={["Challenge: temporary intent such as prioritising a work call, while retaining fairness", "Expected output: API or UI for temporary service intent"]}
                 title="“Prioritise my work call for 30 minutes.”"
                 lead="A user can ask for a short priority lease. It is admitted only within budget (at most two at once, at most 2 hours), it is enforced by a kernel timer that ends it on time even if the controller crashes, and bulk traffic keeps its share the whole time.">
          <LeaseDemo />
        </Chapter>

        <Chapter id="safety" n={10} kicker="Verify, roll back, stay safe" ps={["Challenge: verify whether the policy improved user experience", "Constraint: policy rollback", "Constraint: automated remediation bounded, observable, reversible; failure returns to a known safe state"]}
                 title="Every change is checked. Every failure has a way back."
                 lead="Policy changes are applied tentatively and measured before and after. Only a measured neutral or better result becomes the new last-known-good; a regression is rolled back and read back. If the controller stalls, a watchdog moves the gateway to a SAFE state.">
          <SafetyMachine />
        </Chapter>
      </div>

      <Results />
      <Architecture />
      <Limits />
      <Checklist />
      <Reproduce />

      <footer className="border-t border-white/10 px-5 py-12 text-center text-[12px] text-white/45 md:px-10">
        <p>HALO-Walk · Tata Elxsi TELIPORT Season 4 · Case Study 3. Videos and 3D scenes are illustrations; every number links to its source in the repository.</p>
        <Reveal className="mt-4"><a href={dashHref()} className="rounded-full bg-halo px-5 py-2 text-[13px] font-semibold text-ink">Open the dashboard →</a></Reveal>
      </footer>
    </div>
  )
}
