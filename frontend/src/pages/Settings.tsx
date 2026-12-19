import { useEffect, useState } from 'react'
import { useData } from '../components/common'
import { api, type YoutubeStatus } from '../lib/api'
import { fmtDate } from '../lib/format'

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
      <Accounts />
      <YoutubeDurations />
      <div className="card" style={{ maxWidth: 520 }}>
        <h2>This device</h2>
        <p className="small muted">The PIN is changed from the PC with <code>vault set-pin</code>.</p>
        <button onClick={async () => { await api.logout(); onLogout() }}>Sign out on this device</button>
      </div>
    </div>
  )
}

function YoutubeDurations() {
  const { data } = useData(() => api.youtubeStatus())
  const [st, setSt] = useState<YoutubeStatus | null>(null)
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { if (data) setSt(data) }, [data])
  if (!st) return null

  const run = async (fn: () => Promise<void>) => {
    setMsg(null)
    try { await fn() } catch (e) { setMsg(String((e as Error).message)) }
  }
  const saveKey = (k: string) => run(async () => { setSt(await api.setYoutubeKey(k)); setKey(''); setMsg(k ? 'Key saved.' : 'Key removed.') })
  const fetchAll = () => run(async () => {
    setBusy(true)
    try {
      const r = await api.fetchYoutubeDurations()
      setSt(r.status)
      setMsg(r.error ?? `Done: ${r.fetched.toLocaleString()} lengths found, ${r.unavailable.toLocaleString()} videos private, deleted or live (${r.calls} calls).`)
    } finally { setBusy(false) }
  })

  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>YouTube listening time</h2>
      <p className="small muted" style={{ margin: 0 }}>
        YouTube doesn't export how long you listened. The vault estimates it from each video's length, cut short when you
        started the next one. Video lengths come from the YouTube Data API, with your own free key.
      </p>
      <p className="small" style={{ margin: 0 }}>
        {st.videos_with_length.toLocaleString()} of {st.videos.toLocaleString()} videos have a length
        {st.videos_unavailable > 0 && ` · ${st.videos_unavailable.toLocaleString()} unavailable`}
        {st.videos_to_fetch > 0 && ` · ${st.videos_to_fetch.toLocaleString()} to fetch`}
        <br />{st.plays_estimated.toLocaleString()} plays estimated · {st.hours_estimated.toLocaleString()} hours
      </p>
      {st.key_from_env ? (
        <p className="small muted" style={{ margin: 0 }}>Using the key from the VAULT_YOUTUBE_API_KEY environment variable.</p>
      ) : (
        <div>
          <label htmlFor="ytkey">API key {st.key_set && <span className="chip small">saved</span>}</label>
          <div className="row">
            <input id="ytkey" type="password" autoComplete="off" placeholder={st.key_set ? 'Paste a new key to replace it' : 'Paste your key'}
                   value={key} onChange={(e) => setKey(e.target.value)} style={{ flex: 1 }} />
            <button disabled={!key.trim()} onClick={() => saveKey(key)}>Save</button>
            {st.key_set && <button className="ghost" onClick={() => saveKey('')}>Remove</button>}
          </div>
          <div className="small muted">Kept on this PC only, in the private vault database. Never shown again.</div>
        </div>
      )}
      <div className="row">
        <button className="primary" disabled={!st.key_set || busy || st.videos_to_fetch === 0} onClick={fetchAll}>
          {busy ? 'Fetching… about a minute' : st.videos_to_fetch === 0 ? 'All lengths fetched' : `Fetch ${st.videos_to_fetch.toLocaleString()} video lengths`}
        </button>
      </div>
      {msg && <div className="small">{msg}</div>}
      {!st.key_set && (
        <details className="small">
          <summary>How to get a free key (5 minutes)</summary>
          <ol style={{ paddingLeft: 18 }}>
            <li>Open <a href="https://console.cloud.google.com/projectcreate" target="_blank" rel="noreferrer">Google Cloud console</a> and create a project (e.g. “Music Vault”).</li>
            <li>In that project, enable the <a href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" target="_blank" rel="noreferrer">YouTube Data API v3</a>.</li>
            <li>Go to <a href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noreferrer">Credentials</a> → Create credentials → API key.</li>
            <li>Restrict the key to “YouTube Data API v3”, then paste it above.</li>
          </ol>
          <p className="muted">Free: the vault uses about 1 quota unit per 50 videos, out of 10,000 a day. No billing account needed.</p>
        </details>
      )}
    </div>
  )
}

function Accounts() {
  const { data } = useData(() => api.accounts())
  const [names, setNames] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  if (!data || data.length === 0) return null
  const rename = async (from: string) => {
    const to = (names[from] ?? '').trim()
    if (!to || to === from) return
    setMsg(null)
    try {
      await api.renameAccount(from, to)
      setNames({ ...names, [from]: '' })
      setMsg(data.some((a) => a.account === to) ? `Merged “${from}” into “${to}”.` : `Renamed to “${to}”.`)
    } catch (e) { setMsg(String((e as Error).message)) }
  }
  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>Accounts</h2>
      <p className="small muted" style={{ margin: 0 }}>The account each export came from. Rename one to an existing name to merge them.</p>
      {data.map((a) => (
        <div key={a.account}>
          <div className="small"><strong>{a.account}</strong> · {a.plays.toLocaleString()} plays · {fmtDate(a.first)} → {fmtDate(a.last)}</div>
          <div className="row" style={{ marginTop: 4 }}>
            <input placeholder="New name" value={names[a.account] ?? ''} onChange={(e) => setNames({ ...names, [a.account]: e.target.value })}
                   onKeyDown={(e) => e.key === 'Enter' && rename(a.account)} style={{ flex: 1 }} />
            <button disabled={!(names[a.account] ?? '').trim()} onClick={() => rename(a.account)}>Rename</button>
          </div>
        </div>
      ))}
      {msg && <div className="small">{msg}</div>}
    </div>
  )
}
