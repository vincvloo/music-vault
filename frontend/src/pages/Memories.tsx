import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { TrackRow, useData } from '../components/common'
import { api, type Memory } from '../lib/api'
import { fmtDate } from '../lib/format'

export function MemoryList() {
  const [q, setQ] = useState('')
  const { data } = useData(() => api.memories(q), [q])
  return (
    <div>
      <div className="page-head">
        <h1>Memories</h1>
        <p className="muted small">Add a memory from any track with ✎.</p>
      </div>
      <div className="filters">
        <input placeholder="Search title, people, place, period" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 360 }} />
      </div>
      <div className="card">
        {!data ? <div className="empty">Loading…</div> : data.length === 0 ? <div className="empty">No memories yet.</div> : (
          <div className="list">
            {data.map((m) => (
              <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="list-item" style={{ color: 'inherit' }}>
                <span className="grow">
                  <div>{m.title}</div>
                  <div className="small muted">{[m.period_label, m.place, m.people.join(', ')].filter(Boolean).join(' · ')}</div>
                </span>
                <span className="chip">{typeof m.tracks === 'number' ? m.tracks : 0} tracks</span>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export function MemoryDetail() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const { data: m } = useData(() => api.memory(id), [id])
  const [edit, setEdit] = useState<Partial<Memory> | null>(null)
  const [add, setAdd] = useState('')
  const { data: results } = useData(() => (add.length > 1 ? api.tracks({ q: add, limit: 8 }) : Promise.resolve([])), [add])

  if (!m) return <div className="empty">Loading…</div>
  const tracks = m.tracks

  const save = async () => {
    if (!edit) return
    await api.patchMemory(m.memory_id, edit)
    setEdit(null)
  }

  return (
    <div className="stack">
      <div className="page-head spread">
        <div>
          <h1>{m.title}</h1>
          <div className="muted small">{[m.period_label, m.place, m.memory_date].filter(Boolean).join(' · ') || `Created ${fmtDate(m.created_at_utc)}`}</div>
        </div>
        <div className="row">
          {!edit && <button onClick={() => setEdit({ title: m.title, people: m.people, place: m.place, period_label: m.period_label, memory_date: m.memory_date, notes: m.notes })}>Edit</button>}
          <button className="ghost" onClick={async () => { if (confirm(`Delete the memory “${m.title}”? Tracks stay in the vault.`)) { await api.deleteMemory(m.memory_id); nav('/memories') } }}>Delete</button>
        </div>
      </div>

      <div className="card">
        {edit ? (
          <div className="stack" style={{ gap: 10 }}>
            <div><label>Title</label><input value={edit.title ?? ''} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></div>
            <div><label>People (comma separated)</label><input value={(edit.people ?? []).join(', ')} onChange={(e) => setEdit({ ...edit, people: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })} /></div>
            <div className="grid grid-2">
              <div><label>Place</label><input value={edit.place ?? ''} onChange={(e) => setEdit({ ...edit, place: e.target.value || null })} /></div>
              <div><label>Period</label><input value={edit.period_label ?? ''} onChange={(e) => setEdit({ ...edit, period_label: e.target.value || null })} /></div>
            </div>
            <div><label>Date (optional)</label><input type="date" value={edit.memory_date ?? ''} onChange={(e) => setEdit({ ...edit, memory_date: e.target.value || null })} /></div>
            <div><label>Notes</label><textarea value={edit.notes ?? ''} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></div>
            <div className="row"><button className="primary" onClick={save}>Save</button><button className="ghost" onClick={() => setEdit(null)}>Cancel</button></div>
          </div>
        ) : (
          <>
            {m.people.length > 0 && <p style={{ marginTop: 0 }}>{m.people.map((p) => <span key={p} className="chip" style={{ marginRight: 6 }}>{p}</span>)}</p>}
            {m.notes ? <p style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{m.notes}</p> : <p className="muted small" style={{ margin: 0 }}>No notes.</p>}
          </>
        )}
      </div>

      <div className="card">
        <h2>Tracks ({tracks.length})</h2>
        <div className="list">
          {tracks.map((t) => (
            <TrackRow key={t.track_id} t={t} right={<button className="ghost small" title="Unlink" onClick={() => api.unlinkTrack(m.memory_id, t.track_id)}>✕</button>} />
          ))}
        </div>
        <div style={{ marginTop: 12 }}>
          <input placeholder="Link another track…" value={add} onChange={(e) => setAdd(e.target.value)} />
          {results && results.length > 0 && (
            <div className="list">
              {results.filter((r) => !tracks.some((t) => t.track_id === r.track_id)).map((r) => (
                <button key={r.track_id} className="list-item ghost" style={{ width: '100%', textAlign: 'left' }}
                        onClick={async () => { await api.linkTrack(m.memory_id, r.track_id); setAdd('') }}>
                  <span className="grow ellipsis">{r.title} <span className="muted">— {r.artist}</span></span>
                  <span className="chip">link</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
