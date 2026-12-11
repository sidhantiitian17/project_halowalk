import { apiAvailable, usePolled, useSession } from "../lib/api"
import { Card } from "./ui"

const rigStates = {
  idle: "No active CLI rig detected",
  rig_active: "CLI rig active",
  unavailable: "Rig status unavailable",
} as const

export function ExperimentStatus() {
  const session = useSession()
  const canRead = apiAvailable && Boolean(session.token) && session.state !== "unauthorized"
  const status = usePolled<{ state: keyof typeof rigStates }>(canRead ? "/v1/experiments/status" : null)
  return (
    <Card title="Experiment status">
      <p className="text-sm text-slate-600" role="status">
        {!apiAvailable ? "Open the gateway dashboard to see rig status."
          : !canRead ? "Sign in to the gateway to see rig status."
          : status.error ? `Could not read experiment status (${status.error}).`
          : status.data ? (rigStates[status.data.state] ?? "Rig status unavailable") : "Loading experiment status…"}
      </p>
      <p className="mt-2 text-sm text-slate-600">Experiments are run from the command line (see README Level 3)</p>
    </Card>
  )
}
