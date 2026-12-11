export function AdminCredential({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <label className="mb-3 grid w-fit gap-1 text-sm text-slate-600">
      Admin credential required
      <input className="input" type="password" autoComplete="off" value={value}
        onChange={event => onChange(event.target.value)} />
    </label>
  )
}
