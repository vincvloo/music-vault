import { useEffect, useState } from 'react'
import { useData } from '../components/common'
import { api } from '../lib/api'

const FIELDS: { key: string; label: string; hint: string }[] = [
  { key: 'display_timezone', label: 'Display timezone', hint: 'IANA name, e.g. Europe/Paris. Used for the heatmap and months.' },
  { key: 'proposal_min_plays', label: 'Propose after N plays', hint: 'Counted (≥ 30 s) plays before a track is proposed for All Love.' },
  { key: 'proposal_min_months', label: '…across at least N months', hint: 'Spreads the rule out so a one-week binge isn’t enough.' },
  { key: 'snooze_days', label: 'Snooze length (days)', hint: '' },
]

export default function Settings({ onLogout }: { onLogout: () => void }) {
  const { data } = useData(() => api.settings())
  const [form, setForm] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { if (data) setForm(data) }, [data])

  const save = async () => {
    try {
      await api.saveSettings(form)
      setMsg('Saved.')
    } catch (e) {
      setMsg(String((e as Error).message))
    }
  }

  return (
    <div className="stack">
      <div className="page-head"><h1>Settings</h1></div>
      <div className="card stack" style={{ gap: 12, maxWidth: 520 }}>
        {FIELDS.map((f) => (
          <div key={f.key}>
            <label htmlFor={f.key}>{f.label}</label>
            <input id={f.key} value={form[f.key] ?? ''} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
            {f.hint && <div className="small muted">{f.hint}</div>}
          </div>
        ))}
        <div className="row">
          <button className="primary" onClick={save}>Save</button>
          {msg && <span className="small muted">{msg}</span>}
        </div>
      </div>
      <div className="card" style={{ maxWidth: 520 }}>
        <h2>This device</h2>
        <p className="small muted">The PIN is changed from the PC with <code>vault set-pin</code>.</p>
        <button onClick={async () => { await api.logout(); onLogout() }}>Sign out on this device</button>
      </div>
    </div>
  )
}
