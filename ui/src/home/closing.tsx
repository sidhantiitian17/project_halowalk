import { claim, evidence, fact } from "../lib/evidence"
import { dashHref } from "../lib/route"
import { useEffect, useState } from "react"
import { FactLine, Reveal, Stat } from "./parts"

function Section({ id, kicker, title, children, lead }: { id: string; kicker: string; title: string; lead?: string; children: React.ReactNode }) {
  return (
    <section id={id} className="mx-auto max-w-7xl scroll-mt-20 px-5 py-24 md:px-10">
      <Reveal>
        <p className="kicker">{kicker}</p>
        <h2 className="mt-3 text-4xl font-semibold tracking-tight text-white md:text-5xl">{title}</h2>
        {lead && <p className="mt-4 max-w-3xl text-lg text-white/65">{lead}</p>}
      </Reveal>
      <div className="mt-10">{children}</div>
    </section>
  )
}

/* ------------------------------------------------------------------ results by evaluation criterion of the brief */
const CRITERIA: { title: string; verdict: string; tone: "ok" | "mixed"; ids: string[]; notes: string[] }[] = [
  { title: "Accuracy of classification and link estimation", tone: "mixed", verdict: "Estimation strong · live classification modest",
    ids: ["est_20", "est_100", "cls_heur", "cls_ml"], notes: ["ml_no_gain"] },
  { title: "Reduction in interactive latency, jitter and packet loss", tone: "ok", verdict: "Large reduction vs FIFO; equal to static CAKE on a stable link; better when capacity differs from the plan",
    ids: ["s1_halo", "s1_jitter_halo", "s1_loss_halo", "hyb2_halo", "s2x_halo"], notes: [] },
  { title: "Fairness and absence of starvation", tone: "mixed", verdict: "No starvation under maximum priority use; TV fairness inconclusive",
    ids: ["g5_min"], notes: ["g5", "s3_tv"] },
  { title: "Adaptation speed and policy stability", tone: "mixed", verdict: "Median 1.6 s at 100→20 and 2.4 s at 50→10; frequent small rate changes below the plan rate",
    ids: ["m4_100_20", "m4_50_10", "g6_changes"], notes: ["g6"] },
  { title: "CPU overhead, reproducibility and clarity of results", tone: "ok", verdict: "Light controller; whole-gateway cost measured; evidence rebuilds byte for byte",
    ids: ["m12", "cpu_s1_inc", "cpu_s9_inc"], notes: [] },
]

export function Results() {
  return (
    <Section id="results" kicker="Results · by the five evaluation criteria of the brief" title="What we measured, including the limits."
             lead="Each number shows where it was measured (emulation, hybrid, physical), whether it was pre-registered or post-hoc, its sample size and a link to the exact file.">
      <div className="space-y-6">
        {CRITERIA.map(c => (
          <Reveal key={c.title}>
            <div className="glass p-6 md:p-8">
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <h3 className="text-xl font-semibold text-white">{c.title}</h3>
                <span className={`rounded-full px-3 py-1 text-[12px] font-semibold ${c.tone === "ok" ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/15 text-amber-300"}`}>{c.verdict}</span>
              </div>
              <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {c.ids.map(id => <Stat key={id} c={claim(id)} />)}
              </div>
              {c.notes.length > 0 && <div className="mt-4 space-y-1">{c.notes.map(n => <FactLine key={n} f={fact(n)} />)}</div>}
            </div>
          </Reveal>
        ))}
        <div className="glass grid gap-4 p-6 md:grid-cols-3">
          <FactLine f={fact("physical")} prefix="Physical run (real cellular ISP) proves enforcement only:" />
          <FactLine f={fact("hybrid_history")} prefix="Hybrid campaign:" />
          <Stat c={claim("hyb2_halo")} note="Latest hybrid cohort: campaign COMPLETE, 9/9 trials." />
        </div>
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ architecture: device, edge, network, data, analytics, UI */
const LAYERS = [
  { name: "Device", color: "#a78bfa", items: ["Phones, laptops, TVs, consoles", "No agent installed", "Optional intent client (UI / API / language front end)"] },
  { name: "Edge · the gateway", color: "#2ee6d6", items: ["Observer: header prefixes + conntrack counters", "Classifier: class, confidence, abstain", "Estimator: per-direction one-way delay", "Controller + policy shield", "Enforcer: atomic nft / tc batches, read-back", "Verifier, watchdog, ownership fencing"] },
  { name: "Network", color: "#22d3ee", items: ["Linux CAKE diffserv4 shapers (download and upload)", "nftables marks, conntrack, IPv4 + IPv6", "Kernel-timed lease sets", "ISP access link (the bottleneck)"] },
  { name: "Data", color: "#f59e0b", items: ["flows.json, events.jsonl, telemetry.csv", "Last-known-good checkpoint", "Lease and override registries", "Archived evidence + frozen scorer"] },
  { name: "Analytics", color: "#a3e635", items: ["Probe percentiles, jitter, loss", "Per-tin delay and backlog", "Jain fairness", "Bootstrapped before/after verdicts", "Pre-registered experiment scoring"] },
  { name: "User interface", color: "#e2e8f0", items: ["This site (explainer + recorded results)", "Gateway dashboard at /ui (live)", "REST API: /v1/metrics, /v1/intents, /v1/overrides, /v1/policy"] },
]

function ArchitectureFigure() {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false)
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open])
  const img = "./media/architecture.jpg"
  const alt = "HALO-Walk system architecture: emulated devices and LAN switch, edge gateway (flow observer, nftables, CAKE diffserv4, enforcer, watchdog), analytics (capacity estimator, classifier, policy FSM and shield, verifier), emulated network, data stores and user interface, joined by the control loop."
  return (
    <figure className="mt-8">
      <button type="button" onClick={() => setOpen(true)} aria-label="Open the architecture diagram full size"
              className="group block w-full overflow-hidden rounded-[1.25rem] border border-white/10 bg-white p-3 text-left transition hover:border-white/30 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#2ee6d6] md:p-5">
        <img src={img} alt={alt} width={1600} height={952} loading="lazy" className="h-auto w-full" />
      </button>
      <figcaption className="mt-3 text-[13px] text-white/50">Full system architecture. Click to enlarge.</figcaption>
      {open && (
        <div role="dialog" aria-modal="true" aria-label="Architecture diagram" onClick={() => setOpen(false)}
             className="fixed inset-0 z-[100] flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm">
          <img src={img} alt={alt} className="max-h-full max-w-full rounded-xl bg-white p-2 shadow-2xl" onClick={e => e.stopPropagation()} />
          <button type="button" onClick={() => setOpen(false)} autoFocus
                  className="absolute right-5 top-5 rounded-full bg-white px-4 py-2 text-sm font-semibold text-black">Close</button>
        </div>
      )}
    </figure>
  )
}

export function Architecture() {
  return (
    <Section id="architecture" kicker="Architecture" title="Device · edge · network · data · analytics · UI"
             lead="Each module is independently testable with defined inputs, outputs, states, failure handling and success conditions; the control loop runs observe → classify → estimate → decide → enforce → verify, with a watchdog beside it.">
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {LAYERS.map((l, i) => (
          <Reveal key={l.name} delay={i * 60}>
            <div className="glass h-full p-6" style={{ borderTop: `3px solid ${l.color}` }}>
              <p className="text-lg font-semibold text-white">{l.name}</p>
              <ul className="mt-3 space-y-1.5 text-[14px] text-white/70">{l.items.map(x => <li key={x}>· {x}</li>)}</ul>
            </div>
          </Reveal>
        ))}
      </div>
      <Reveal><ArchitectureFigure /></Reveal>
      <Reveal className="mt-8">
        <div className="glass overflow-x-auto p-6">
          <svg viewBox="0 0 1000 120" className="min-w-[760px]" role="img" aria-label="Control loop">
            {["Observe", "Classify", "Estimate", "Decide (shield)", "Enforce", "Verify"].map((s, i) => (
              <g key={s}>
                <rect x={10 + i * 165} y="30" width="140" height="50" rx="12" fill="#0b1220" stroke="#2ee6d6" />
                <text x={80 + i * 165} y="60" textAnchor="middle" fill="#e2e8f0" fontSize="14">{s}</text>
                {i < 5 && <path d={`M${150 + i * 165} 55 L${175 + i * 165} 55`} stroke="#2ee6d6" strokeWidth="2" markerEnd="url(#arr)" />}
              </g>
            ))}
            <path d="M920 82 C 920 112, 80 112, 80 82" fill="none" stroke="#2ee6d6" strokeOpacity=".5" strokeDasharray="5 5" />
            <text x="500" y="112" textAnchor="middle" fill="#64748b" fontSize="12">commit as last-known-good, or roll back · watchdog → SAFE</text>
            <defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#2ee6d6" /></marker></defs>
          </svg>
        </div>
      </Reveal>
    </Section>
  )
}

/* ------------------------------------------------------------------ prototype vs production + limitations */
const BOUNDARY = [
  { area: "Security", proto: "Bearer-token API on the LAN; named principals scope overrides and policy; secrets never in source.", prod: "Device identity, TLS, signed updates, audited admin roles, penetration testing." },
  { area: "Performance", proto: "Controller 0.37 % of one core; whole-gateway increment +1.0 to +3.9 % of a core measured in KVM.", prod: "Profiling on embedded CPE SoCs, hardware offload interaction, line-rate testing." },
  { area: "Hardware", proto: "KVM guests, host namespaces, a laptop gateway with a real phone; no ISP router tested.", prod: "Real CPE and access technologies (DSL, DOCSIS, PON), Wi-Fi airtime fairness, certification." },
  { area: "Operations", proto: "Scripted demo, watchdog SAFE state, last-known-good rollback, archived evidence.", prod: "Fleet management (e.g. TR-069/TR-369), remote telemetry, staged rollout, long soak and scale tests." },
]

export function Limits() {
  const limits = [
    "Adaptation is slower at low rates: median 2.4 s at 50→10 Mbit/s against 1.6 s at 100→20 (Team-defined target 2 s); follow-ups adapted in 1.7–1.9 s in 5/6 runs.",
    "Downloads are shaped after the access link, so TCP bursts can briefly refill the modem queue when shaping reopens.",
    "The ML classifier is better offline but showed no live gain; the heuristic ships.",
    "The intent layer gave no measurable latency benefit over HALO alone in S8; the language front end is a convenience.",
    "Physical run proves enforcement on real traffic, not QoS benefit; no real ISP router or embedded CPE tested.",
    "G6 stability: below the plan rate the estimator changes rate 18.7–24 times per minute (Team-defined bound 12).",
  ]
  return (
    <Section id="limits" kicker="Prototype vs production" title="Where a real product would need more."
             lead="The problem statement asks for an honest boundary between a reference implementation and a production solution.">
      <div className="overflow-hidden rounded-[1.25rem] border border-white/10">
        <table className="w-full text-left text-[14px]">
          <thead className="bg-white/5 text-white/60"><tr><th className="px-5 py-3 font-medium">Area</th><th className="px-5 py-3 font-medium">This prototype</th><th className="px-5 py-3 font-medium">Production would need</th></tr></thead>
          <tbody>
            {BOUNDARY.map(b => (
              <tr key={b.area} className="border-t border-white/10 align-top">
                <td className="px-5 py-4 font-semibold text-white">{b.area}</td><td className="px-5 py-4 text-white/70">{b.proto}</td><td className="px-5 py-4 text-white/70">{b.prod}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-8 glass p-6">
        <p className="text-lg font-semibold text-white">Known limitations</p>
        <ul className="mt-3 space-y-2 text-[14px] text-white/70">{limits.map(l => <li key={l}>· {l}</li>)}</ul>
        <a className="mt-4 inline-block text-[13px] text-halo underline" href={evidence.repo + "docs/limitations/LIMITATIONS.md"} target="_blank" rel="noreferrer">Full limitations</a>
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ the problem statement, line by line */
const PS: [string, string, string][] = [
  ["Background", "Concurrent conferencing, gaming, voice, adaptive video, downloads, updates, cloud backup", "#home"],
  ["Background", "Static priority rules cannot always determine what matters", "#static"],
  ["Background", "High throughput alone is insufficient if queues add delay and jitter", "#bufferbloat"],
  ["Background", "Observe link conditions and traffic behaviour, fair scheduling, change policy as demand changes", "#capacity"],
  ["Background", "Protect interactive applications while bulk makes reasonable progress", "#fair"],
  ["Background", "Reference implementation, open interfaces, measurable experiments", "#results"],
  ["Background", "Prototype vs production boundary: security, performance, hardware, operations", "#limits"],
  ["Challenge", "Classify broad categories without reading private payloads", "#privacy"],
  ["Challenge", "Estimate link capacity", "#capacity"],
  ["Challenge", "Apply queueing and shaping policies", "#own"],
  ["Challenge", "Verify whether the policy improved user experience", "#safety"],
  ["Challenge", "Temporary user intent (e.g. a work call) while retaining fairness", "#intent"],
  ["Challenge", "Independently testable modules: inputs, outputs, states, failure handling, success conditions", "#architecture"],
  ["Challenge", "AI compared with a deterministic baseline on a measurable outcome", "#privacy"],
  ["Use case", "ISO download during a video conference: limit bulk, protect the call", "#own"],
  ["Use case", "WAN 100 → 20 Mbps: recalculate shaping, no large queue", "#capacity"],
  ["Use case", "Three TVs + a gaming device: balance the household", "#household"],
  ["Constraint", "Do not decrypt application traffic", "#privacy"],
  ["Constraint", "Linux traffic control / open, inspectable enforcement", "#own"],
  ["Constraint", "IPv4 and, where available, IPv6", "#privacy"],
  ["Constraint", "Policy rollback and no starvation of low-priority traffic", "#safety"],
  ["Constraint", "Classifier confidence and correction of misclassification", "#privacy"],
  ["Constraint", "Third-party licences documented, no improper redistribution", "#reproduce"],
  ["Constraint", "Generated data and impairment settings included for reproduction", "#reproduce"],
  ["Constraint", "Emulated capability labelled with model and limits", "#results"],
  ["Constraint", "No credentials in source control; example secrets fictitious", "#reproduce"],
  ["Constraint", "Remediation bounded, observable, reversible; failure → known safe state", "#safety"],
  ["Output", "Traffic-class and link-capacity estimator", "#capacity"],
  ["Output", "Dynamic QoS policy engine and enforcement module", "#architecture"],
  ["Output", "Dashboard: latency, jitter, loss, throughput, queue depth, fairness", "dashboard"],
  ["Output", "Automated baseline-versus-optimised experiments", "#results"],
  ["Output", "API or UI for temporary service intent", "#intent"],
  ["Output", "Architecture diagram: device, edge, network, data, analytics, UI", "#architecture"],
  ["Output", "Setup guide with versions, commands, configuration, verification", "#reproduce"],
  ["Output", "Scripted demo: reset, introduce condition, collect evidence, report", "#reproduce"],
  ["Output", "Known limitations: hardware, certification, scale, proprietary integration", "#limits"],
]

export function Checklist() {
  return (
    <Section id="checklist" kicker="Problem statement checklist" title="Every line of Case Study 3, and where it is answered.">
      <div className="grid gap-2 md:grid-cols-2">
        {PS.map(([group, line, href]) => (
          <a key={line} href={href === "dashboard" ? dashHref() : href}
             className="flex items-start gap-3 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-3 text-[14px] text-white/75 hover:border-halo/40 hover:text-white">
            <span className="mt-0.5 text-halo">✓</span>
            <span><span className="mr-2 text-[11px] uppercase tracking-wider text-white/40">{group}</span>{line}</span>
          </a>
        ))}
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ reproduce, licences, secrets */
export function Reproduce() {
  const link = (p: string, t: string) => <a className="text-halo underline" href={evidence.repo + p} target="_blank" rel="noreferrer">{t}</a>
  return (
    <Section id="reproduce" kicker="Reproduce it" title="Setup, scripted demo, licences, secrets.">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="glass p-6">
          <p className="font-semibold text-white">Run it (Linux)</p>
          <pre className="mt-3 overflow-x-auto rounded-xl bg-black/60 p-4 font-mono text-[12.5px] leading-relaxed text-white/80">{`python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-halo.txt httpx2
make
.venv/bin/python -m pytest tests_halo -q     # no root needed
scripts/demo.sh --dry-run                    # print the demo plan
sudo scripts/demo.sh --stages S1             # inside a disposable VM only`}</pre>
          <p className="mt-3 text-[13px] text-white/60">The demo resets the environment, introduces the selected condition, collects evidence and writes a report. Full steps: {link("docs/setup/SETUP.md", "setup guide")} · {link("docs/setup/REPLAY.md", "byte-for-byte replay")}.</p>
        </div>
        <div className="glass space-y-3 p-6 text-[14px] text-white/70">
          <p><b className="text-white">Generated data and impairment settings</b> for every run are in the repository with seeds and the frozen scorer ({link("docs/evidence/EVIDENCE.md", "evidence report")}).</p>
          <p><b className="text-white">Licences:</b> every third-party component, and the media on this page, are listed in {link("THIRD_PARTY_LICENSES.md", "THIRD_PARTY_LICENSES.md")}. The videos are AI-generated illustrations; the 3D models were supplied by the team.</p>
          <p><b className="text-white">Secrets:</b> no credentials or tokens are committed; examples are fictitious and a secret scan runs in the test suite.</p>
          <p><b className="text-white">Emulation labels:</b> every number on this page carries its environment badge.</p>
          <a href={dashHref("experiments")} className="inline-block rounded-full bg-white px-4 py-2 text-[13px] font-semibold text-black">All recorded numbers →</a>
        </div>
      </div>
    </Section>
  )
}
