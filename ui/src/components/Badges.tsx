import type { Claim, Environment, Status } from "../lib/evidence"
import { fmt } from "../lib/evidence"

const ENV_STYLE: Record<Environment, string> = {
  emulation: "bg-sky-500/15 text-sky-600 ring-sky-500/30",
  native: "bg-indigo-500/15 text-indigo-600 ring-indigo-500/30",
  hybrid: "bg-amber-500/15 text-amber-700 ring-amber-500/30",
  physical: "bg-emerald-500/15 text-emerald-700 ring-emerald-500/30",
}

const ENV_TITLE: Record<Environment, string> = {
  emulation: "Measured in a disposable KVM guest with an emulated network",
  native: "Measured in host-kernel network namespaces",
  hybrid: "Real phone on real Wi-Fi through the HALO gateway, emulated WAN bottleneck",
  physical: "Real phone, real gateway, real cellular ISP",
}

export function EnvBadge({ env, dark = false }: { env: Environment; dark?: boolean }) {
  return (
    <span title={ENV_TITLE[env]} className={`badge ring-1 ${ENV_STYLE[env]} ${dark ? "!text-white/85" : ""}`}>
      {env}
    </span>
  )
}

export function StatusBadge({ status, dark = false }: { status: Status; dark?: boolean }) {
  const reg = status === "registered"
  return (
    <span
      title={reg ? "Pre-registered: metric and Team-defined threshold fixed before the run" : "Post-hoc: run on the final code, not part of the pre-registered matrix"}
      className={`badge ring-1 ${reg ? "bg-violet-500/15 text-violet-600 ring-violet-500/30" : "bg-zinc-500/15 text-zinc-600 ring-zinc-500/30"} ${dark ? "!text-white/85" : ""}`}
    >
      {status}
    </span>
  )
}

export function SourceBadge({ source, dark = false }: { source: "live" | "recorded"; dark?: boolean }) {
  const live = source === "live"
  return (
    <span
      title={live ? "Read from the gateway API right now" : "Archived result from the repository evidence"}
      className={`badge ring-1 ${live ? "bg-emerald-500/15 text-emerald-700 ring-emerald-500/40" : "bg-slate-500/15 text-slate-600 ring-slate-500/30"} ${dark ? "!text-white/85" : ""}`}
    >
      {live ? "● live" : "recorded"}
    </span>
  )
}

/** A recorded number with its unit, both badges and a link to the exact source file. */
export function ClaimValue({ c, dark = false, big = false }: { c: Claim; dark?: boolean; big?: boolean }) {
  return (
    <span className="inline-flex flex-col gap-1">
      <span className={`${big ? "text-4xl md:text-5xl" : "text-2xl"} font-semibold tabular-nums tracking-tight`}>
        {fmt(c.value, 4)}
        {c.unit && <span className={`ml-1 ${big ? "text-xl" : "text-sm"} font-normal opacity-70`}>{c.unit}</span>}
      </span>
      <span className="flex flex-wrap items-center gap-1">
        <SourceBadge source="recorded" dark={dark} />
        <EnvBadge env={c.environment} dark={dark} />
        <StatusBadge status={c.status} dark={dark} />
        <a className={`text-[11px] underline underline-offset-2 ${dark ? "text-white/60 hover:text-white" : "text-slate-500 hover:text-slate-900"}`}
           href={c.url} target="_blank" rel="noreferrer" title={`“${c.quote}”`}>
          source · n {c.n}
        </a>
      </span>
    </span>
  )
}
