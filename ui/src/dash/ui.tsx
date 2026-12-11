import { useEffect, useRef, useState, type ReactNode } from "react"
import { fmt } from "../lib/evidence"

export function Card({ title, sub, right, children, className = "" }: { title?: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card p-5 ${className}`}>
      {(title || right) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-2">
          <div>
            {title && <h3 className="text-[15px] font-semibold text-slate-800">{title}</h3>}
            {sub && <p className="mt-0.5 text-[12px] text-slate-500">{sub}</p>}
          </div>
          {right}
        </header>
      )}
      {children}
    </section>
  )
}

export function Kpi({ label, value, unit, hint, badge, digits = 2, live = false }: {
  label: string
  value: number | string | null | undefined
  unit?: string
  hint?: ReactNode
  badge?: ReactNode
  digits?: number
  live?: boolean
}) {
  const missing = value === null || value === undefined
  return (
    <div className="card p-5">
      <p className="text-[13px] font-medium text-slate-500">{label}</p>
      {badge && <div className="mt-2 flex flex-wrap gap-1">{badge}</div>}
      <p className={`mt-2 text-3xl font-semibold tabular-nums tracking-tight ${missing ? live ? "text-lg text-slate-500" : "text-slate-300" : "text-slate-800"}`}>
        {live && missing ? "No sample yet" : fmt(value as number | string | null, digits)}
        {!missing && unit && <span className="ml-1 text-base font-normal text-slate-400">{unit}</span>}
      </p>
      {hint && <p className="mt-1 text-[11.5px] leading-snug text-slate-500">{hint}</p>}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center text-[13px] text-slate-500">{children}</div>
}

/** Line chart for a short series. Nulls are drawn as gaps, never interpolated. */
export function LineChart({ series, height = 180, yLabel, xLabel, live = false }: {
  series: { name: string; color: string; points: { x: number; y: number | null }[]; dashed?: boolean; step?: boolean }[]
  height?: number
  yLabel?: string
  xLabel?: string
  live?: boolean
}) {
  const box = useRef<HTMLDivElement>(null)
  const [W, setW] = useState(800)
  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(([e]) => setW(Math.max(live ? 120 : 320, Math.round(e.contentRect.width))))
    ro.observe(el)
    return () => ro.disconnect()
  }, [live])
  const H = height, PL = 48, PR = 12, PT = 28, PB = 26
  const xs = series.flatMap(s => s.points.map(p => p.x))
  const ys = series.flatMap(s => s.points.map(p => p.y)).filter((y): y is number => y !== null)
  if (xs.length < 2 || ys.length === 0 || (live && !series.some(s => s.points.filter(p => p.y !== null).length >= 2))) return <div ref={box}><Empty>Not enough samples yet.</Empty></div>
  const x0 = Math.min(...xs), x1 = Math.max(...xs)
  const y1 = Math.max(...ys) * 1.1 || 1
  const sx = (x: number) => PL + ((x - x0) / (x1 - x0 || 1)) * (W - PL - PR)
  const sy = (y: number) => PT + (1 - y / y1) * (H - PT - PB)
  const ticks = [0, y1 / 2, y1]
  return (
    <div ref={box} className={live ? "min-w-0" : undefined}>
    {live && <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600" aria-label="Chart series">
      {series.map(s => <li key={s.name} className="flex items-center gap-1.5">
        <span className="w-4 border-t-2" style={{ borderColor: s.color, borderStyle: s.dashed ? "dashed" : "solid" }} aria-hidden />
        {s.name}
      </li>)}
    </ul>}
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block max-w-full" role="img" aria-label={live ? `${series.map(s => s.name).join(" and ")} over the live session (${yLabel})` : yLabel}>
      {ticks.map(t => (
        <g key={t}><line x1={PL} x2={W - PR} y1={sy(t)} y2={sy(t)} style={{ stroke: "var(--color-slate-200)" }} />
          <text x={PL - 6} y={sy(t) + 4} textAnchor="end" fontSize="10" fill="#94a3b8">{fmt(t, 1)}</text></g>
      ))}
      {series.map(s => {
        let d = ""
        let pen = false
        let prev: number | null = null
        s.points.forEach(p => {
          if (p.y === null) { pen = false; return }
          if (s.step && pen && prev !== null) d += `L${sx(p.x)},${sy(prev)} `
          d += `${pen ? "L" : "M"}${sx(p.x)},${sy(p.y)} `
          pen = true
          prev = p.y
        })
        return <path key={s.name} d={d} fill="none" stroke={s.color} strokeWidth="2" strokeDasharray={s.dashed ? "5 4" : undefined} />
      })}
      {yLabel && <text x={PL - 6} y={14} textAnchor="end" fontSize="11" style={{ fill: "var(--color-slate-500)" }}>{yLabel}</text>}
      {xLabel && <text x={W - PR} y={H - 6} textAnchor="end" fontSize="10" fill="#94a3b8">{xLabel}</text>}
      {!live && <g transform={`translate(${PL + 6}, 6)`}>
        {series.map((s, i) => (
          <g key={s.name} transform={`translate(${i * 170}, 0)`}>
            <line x1="0" x2="14" y1="5" y2="5" stroke={s.color} strokeWidth="2" strokeDasharray={s.dashed ? "4 3" : undefined} />
            <text x="18" y="9" fontSize="11.5" style={{ fill: "var(--color-slate-600)" }}>{s.name}</text>
          </g>
        ))}
      </g>}
    </svg>
    </div>
  )
}

export function Bar({ value, max, color }: { value: number | null; max: number; color: string }) {
  const w = value === null || !max ? 0 : Math.min(100, (value / max) * 100)
  return (
    <span className="inline-block h-2 w-full overflow-hidden rounded-full bg-slate-100 align-middle">
      <span className="block h-full rounded-full" style={{ width: `${w}%`, background: color }} />
    </span>
  )
}

export const TIN_COLOR: Record<string, string> = { Voice: "#8b5cf6", Video: "#06b6d4", "Best Effort": "#64748b", Bulk: "#f59e0b" }
export const CORRECTION_CLASSES = ["call", "gaming", "streaming", "bulk"] as const
export const CLS_COLOR: Record<string, string> = { call: "#8b5cf6", gaming: "#65a30d", video: "#06b6d4", streaming: "#06b6d4", bulk: "#f59e0b", other: "#94a3b8" }


export function LiveTable({ label, columns, children }: { label: string; columns: string[]; children: ReactNode }) {
  return (
    <div className="live-table-frame">
      <table className="live-table w-full" aria-label={label}>
        <thead><tr>{columns.map(column => <th key={column} scope="col" className="th">{column}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

export function LiveCell({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <td className={`td ${className}`}>
      <span className="live-cell-label" aria-hidden>{label}</span>
      <div className="min-w-0">{children}</div>
    </td>
  )
}
