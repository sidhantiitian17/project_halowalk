import { usePolled } from "../lib/api"
import { Card } from "./ui"

const rigStates = {
  idle: "No active CLI rig detected",
  rig_active: "CLI rig active",
  unavailable: "Rig status unavailable",
} as const

export function ExperimentStatus() {
  const status = usePolled<{ state: keyof typeof rigStates }>("/v1/experiments/status")
  return (
    <Card title="Experiment status">
      <p className="text-sm text-slate-600" role="status">
        {status.error ? `Could not read experiment status (${status.error}).`
          : status.data ? rigStates[status.data.state] : "Loading experiment status…"}
      </p>
      <p className="mt-2 text-sm text-slate-600">Experiments are run from the command line (see README Level 3)</p>
    </Card>
  )
}
