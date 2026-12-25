import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Track } from '../lib/api'
import { fmtInt } from '../lib/format'
import { PlayButton, useData } from './common'

/** A song's other versions, and your say when the vault gets it wrong. */
export default function Versions({ track }: { track: Track }) {
  const { data: v } = useData(() => api.trackVersions(track.track_id), [track.track_id])
  const [err, setErr] = useState<string | null>(null)
  if (!v || (!v.versions.length && !v.same_title.length && !v.chosen)) return null
  const choose = async (id: string, body: { same_as?: string; automatic?: boolean }) => {
    setErr(null)
    try { await api.chooseVersion(id, body) } catch (e) { setErr((e as Error).message) }
  }
  const row = (t: (typeof v.versions)[number], right?: React.ReactNode) => (
    <div key={t.track_id} className="list-item" style={{ padding: '4px 0', gap: 8 }}>
      <span className="chip">{t.version}</span>
      {t.track_id === track.track_id ? <span className="grow ellipsis"><strong>{t.title}</strong> <span className="muted">· this one</span></span>
        : <Link to={`/tracks/${t.track_id}`} className="grow ellipsis" style={{ color: 'inherit' }}>{t.title} <span className="muted">— {t.artist}</span></Link>}
      <span className="small muted tnum">{fmtInt(t.plays)}</span>
      {right}
      <PlayButton track={t} />
    </div>
  )
  return (
    <section className="card" aria-label="Versions">
      <div className="spread">
        <h2 style={{ margin: 0 }}>Versions</h2>
        {v.versions.length > 0 && <span className="small muted">{fmtInt(v.plays)} plays together</span>}
      </div>
      {err && <div className="banner">{err}</div>}
      {v.versions.length > 0 && <div className="list" style={{ marginTop: 8 }}>{v.versions.map((t) => row(t))}</div>}
      <div className="row small">
        {v.versions.length > 0 && !v.chosen && <button className="ghost" onClick={() => choose(track.track_id, {})}>This one isn’t the same song</button>}
        {v.chosen && <button className="ghost" onClick={() => choose(track.track_id, { automatic: true })}>Undo my choice about this song</button>}
      </div>
      {v.same_title.length > 0 && (
        <details>
          <summary className="small muted" style={{ cursor: 'pointer', padding: '10px 0' }}>Same title by other artists: a cover?</summary>
          <div className="list">{v.same_title.map((t) => row(t, <button className="small" onClick={() => choose(t.track_id, { same_as: track.track_id })}>Same song</button>))}</div>
        </details>
      )}
    </section>
  )
}
