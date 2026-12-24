import { useState } from 'react'
import { useData } from '../components/common'
import MemoryTabs from '../components/MemoryTabs'
import SongList from '../components/SongList'
import { api, type Capsule } from '../lib/api'
import { fmtDate } from '../lib/format'

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const inMonths = (n: number) => { const d = new Date(); d.setMonth(d.getMonth() + n); return iso(d) }

export default function Capsules() {
  const { data, error } = useData(() => api.capsules())
  return (
    <div className="stack">
      <div>
        <MemoryTabs />
        <h1>Time capsules</h1>
        <p className="muted" style={{ margin: 0 }}>Write to your future self. The vault seals your words with the songs you’re playing now, until the day you choose.</p>
      </div>
      <NewCapsule />
      {error && <div className="banner">{error}</div>}
      {data?.map((c) => <CapsuleCard key={c.capsule_id} c={c} />)}
    </div>
  )
}

function NewCapsule() {
  const [title, setTitle] = useState('')
  const [message, setMessage] = useState('')
  const [opens, setOpens] = useState(() => inMonths(12))
  const [tomorrow] = useState(() => { const d = new Date(); d.setDate(d.getDate() + 1); return iso(d) })
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const seal = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      await api.sealCapsule({ title, message, opens_on: opens })
      setStatus({ ok: true, text: `Sealed until ${fmtDate(`${opens}T12:00:00`)}.` })
      setTitle('')
      setMessage('')
    } catch (x) { setStatus({ ok: false, text: (x as Error).message }) }
    setBusy(false)
  }
  return (
    <form className="card stack" style={{ gap: 10 }} onSubmit={seal}>
      <h2 style={{ margin: 0 }}>New capsule</h2>
      <div><label htmlFor="cap-title">Title (visible while it’s sealed)</label><input id="cap-title" maxLength={80} value={title} onChange={(e) => setTitle(e.target.value)} /></div>
      <div><label htmlFor="cap-message">Your message (hidden until it opens)</label><textarea id="cap-message" rows={5} placeholder="Where are you in life? What do these songs mean to you right now?" value={message} onChange={(e) => setMessage(e.target.value)} /></div>
      <div>
        <label htmlFor="cap-date">Opens on</label>
        <div className="row" style={{ gap: 6 }}>
          <input id="cap-date" type="date" required min={tomorrow} value={opens} onChange={(e) => setOpens(e.target.value)} style={{ width: 'auto' }} />
          {([['6 months', 6], ['1 year', 12], ['5 years', 60]] as const).map(([label, n]) => <button key={n} type="button" className="small" onClick={() => setOpens(inMonths(n))}>{label}</button>)}
        </div>
      </div>
      <div className="row"><button className="primary" disabled={busy || !title.trim() || !opens}>Seal it</button></div>
      {status && <div className={status.ok ? 'small' : 'banner'} role="status">{status.text}</div>}
    </form>
  )
}

function CapsuleCard({ c }: { c: Capsule }) {
  const [confirm, setConfirm] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const act = async (f: () => Promise<unknown>) => { setErr(null); try { await f() } catch (e) { setErr((e as Error).message) } }
  const opens = fmtDate(`${c.opens_on}T12:00:00`)
  return (
    <article className="card stack" style={{ gap: 10, borderColor: c.state === 'ready' ? 'var(--accent)' : undefined }}>
      <div className="spread" style={{ flexWrap: 'wrap', gap: 8 }}>
        <div style={{ minWidth: 0 }}>
          <h2 style={{ margin: 0 }}>{c.title}</h2>
          <div className="small muted">Sealed {fmtDate(c.created_at_utc)} · {c.state === 'opened' ? `opened ${fmtDate(c.opened_at_utc)}` : c.state === 'ready' ? 'ready to open' : `opens ${opens}`}</div>
        </div>
        <div className="row" style={{ gap: 6 }}>
          {c.state === 'ready' && <button className="primary" onClick={() => act(() => api.openCapsule(c.capsule_id))}>Open it</button>}
          {!confirm && <button className="ghost" onClick={() => setConfirm(true)}>Delete</button>}
        </div>
      </div>
      {confirm && (
        <div className="banner row" role="alertdialog" aria-label="Confirm deletion" style={{ gap: 8 }}>
          <span className="grow">Delete “{c.title}”{c.state === 'opened' ? '' : ' without reading it'}? This can’t be undone.</span>
          <button className="primary" onClick={() => act(() => api.deleteCapsule(c.capsule_id))}>Delete</button>
          <button className="ghost" onClick={() => setConfirm(false)}>Cancel</button>
        </div>
      )}
      {err && <div className="banner">{err}</div>}
      {c.state === 'opened' && (
        <>
          {c.message && <p style={{ whiteSpace: 'pre-wrap', margin: 0, lineHeight: 1.65 }}>{c.message}</p>}
          {c.snapshot && c.snapshot.tracks.length > 0 && (
            <div>
              <h3 style={{ marginBottom: 4 }}>What you were playing</h3>
              <p className="small muted" style={{ margin: 0 }}>{[c.snapshot.genres.slice(0, 3).map((g) => `${g.genre} ${g.pct} %`).join(' · '), c.snapshot.artists.slice(0, 3).map((a) => a.artist).join(', ')].filter(Boolean).join(' — ')}</p>
              <SongList tracks={c.snapshot.tracks} />
            </div>
          )}
        </>
      )}
    </article>
  )
}
