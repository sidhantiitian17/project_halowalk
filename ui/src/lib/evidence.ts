import data from "../data/evidence.json"

export type Environment = "emulation" | "native" | "hybrid" | "physical"
export type Status = "registered" | "post-hoc"

export interface Claim {
  label: string
  value: number | string
  unit: string
  environment: Environment
  status: Status
  n: string
  revision: string
  source: string
  url: string
  quote: string
}

export interface Fact {
  text: string
  source: string
  url: string
}

export interface Replay<T> {
  source: string
  environment: Environment
  status: Status
  run: string
  rows: T[]
}

export interface FlowRow {
  proto: string
  device: string
  cls: string | null
  p: number | null
  abstain: boolean | null
  tin: string | null
  override: string | null
  rate_dn: number | null
}
export interface RateRow { t: number; dir: string; old: number | null; new: number | null; why: string | null }
export interface EventRow { t: number; kind: string; dir: string | null; why: string | null; new: number | null }
export interface CapacityRow { t: number; down: number; up: number }

export interface RequirementRow { id: string; parent: string | null; text: string; section: string; page: number | null; modality: string; status: string; evidence_class: string; scope: string; implementation: string[]; mapping: string }

interface EvidenceFile {
  repo: string
  claims: Record<string, Claim>
  facts: Record<string, Fact>
  replays: {
    flows: Replay<FlowRow>
    rates: Replay<RateRow>
    events: Replay<EventRow>
    capacity: Replay<CapacityRow>
  }
  requirements: { source: string; counts: Record<string, number>; rows: RequirementRow[] }
}

export const evidence = data as unknown as EvidenceFile

export function claim(id: string): Claim {
  const c = evidence.claims[id]
  if (!c) throw new Error(`unknown claim ${id}`)
  return c
}

export function fact(id: string): Fact {
  const f = evidence.facts[id]
  if (!f) throw new Error(`unknown fact ${id}`)
  return f
}

export function fmt(value: number | string | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "n/a"
  if (typeof value === "string") return value
  if (!Number.isFinite(value)) return "n/a"
  const abs = Math.abs(value)
  if (abs !== 0 && abs < 0.1) return String(Number(value.toPrecision(2)))
  return value.toLocaleString("en-US", { maximumFractionDigits: digits })
}

export const repoUrl = (path: string) => evidence.repo + path
