import { useState } from "react"
import { usePolled, writeJson } from "../lib/api"
import { AdminCredential } from "./AdminCredential"
import { Card } from "./ui"

interface ExperimentStatus {
  state: string
  can_administer: boolean
  live_available: boolean
  blocked_reason: string | null
  log_tail: string[]
  failure_reason?: string | null
}

export function ExperimentLab() {
  const status = usePolled<ExperimentStatus>("/v1/experiments/status")
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [credential, setCredential] = useState("")
  const [dryRun, setDryRun] = useState(true)
  const allowed = status.data?.can_administer || Boolean(credential.trim())
  const run = async (action: "run" | "stop", form?: FormData) => {
    setBusy(true)
    setMessage("")
    try {
      const r = await writeJson("POST", `/v1/experiments/${action}`, form ? {
        scenario: form.get("scenario"),
        mode: form.get("mode"),
        seed: Number(form.get("rep")),
        dry_run: form.has("dry-run"),
      } : undefined, status.data?.can_administer ? undefined : credential.trim())
      setMessage(r.ok ? r.json.state
        : r.status === 403 || r.status === 401 ? "Admin credential required or invalid."
        : `HTTP ${r.status} · ${r.json?.blocked_reason ?? (typeof r.json?.detail === "string" ? r.json.detail : "Check the experiment inputs.")}`)
      status.reload()
    } catch {
      setMessage("The gateway did not answer.")
    } finally {
      setBusy(false)
    }
  }
  const active = status.data?.state === "running" || status.data?.state === "stopping"
  const canStart = !busy && !active && allowed && (dryRun || status.data?.live_available === true)
  return (
    <Card title="Controlled Network Experiment Lab" sub="Namespace emulation for baseline and optimized QoS.">
      {status.data && (
        <div className="mb-4 space-y-1 text-sm text-slate-600">
          <p>State: {status.data.state}</p>
          {status.data.blocked_reason && <p>{status.data.blocked_reason}</p>}
          {status.data.failure_reason && <p role="status">{status.data.failure_reason}</p>}
          {status.data.log_tail.length > 0 && <pre className="overflow-x-auto">{status.data.log_tail.join("\n")}</pre>}
        </div>
      )}
      {status.error && <p role="status">{status.error}</p>}
      {status.data && !status.data.can_administer && <AdminCredential value={credential} onChange={setCredential} />}
      <form className="flex flex-wrap items-end gap-3" onSubmit={event => {
        event.preventDefault()
        if (canStart) void run("run", new FormData(event.currentTarget))
      }}>
        <label className="grid gap-1 text-sm">Scenario
          <select name="scenario" className="input">
            <option value="S1">S1 · Call and bulk</option>
            <option value="S2X">S2X · 100→20 Mbit/s</option>
            <option value="S3B">S3B · Three TVs and gaming</option>
          </select>
        </label>
        <label className="grid gap-1 text-sm">Mode
          <select name="mode" className="input">
            <option value="comparison">Baseline and optimized</option>
            <option value="baseline">Baseline CAKE</option>
            <option value="optimized">Optimized HALO</option>
          </select>
        </label>
        <label className="grid gap-1 text-sm">Replicate
          <input className="input w-24" type="number" name="rep" min="0" max="999999" defaultValue="42" required />
        </label>
        <label className="flex items-center gap-2 py-2 text-sm">
          <input type="checkbox" name="dry-run" checked={dryRun} onChange={event => setDryRun(event.target.checked)} /> Dry-run validation
        </label>
        <button className="btn btn-primary" disabled={!canStart}>Start experiment</button>
        <button className="btn btn-ghost" type="button" disabled={busy || !allowed || status.data?.state !== "running"}
          onClick={() => run("stop")}>Stop</button>
      </form>
      {message && <p role="status" className="mt-3 text-sm">{message}</p>}
    </Card>
  )
}
