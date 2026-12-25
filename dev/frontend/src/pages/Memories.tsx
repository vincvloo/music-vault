import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { TrackRow, useData } from '../components/common'
import SavePlaylist from '../components/SavePlaylist'
import MemoryStory from '../components/MemoryStory'
import MemoryTabs from '../components/MemoryTabs'
import Moments from '../components/Moments'
import { api, type Memory, type MemoryKind, type MemoryRef } from '../lib/api'
import { fmtDate, fmtMonth } from '../lib/format'
import { KIND, KINDS } from '../lib/memoryKinds'


const songs = (n: number) => `${n} song${n === 1 ? '' : 's'}`
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e))

function MemoryChip({ m, extra, onRemove }: { m: MemoryRef; extra?: string; onRemove?: () => void }) {
  return (
    <span className="chip" style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
      <Link to={`/memories/${m.memory_id}`} style={{ color: 'inherit' }}>
        {m.kind ? `${KIND[m.kind].icon} ` : ''}{m.title}{extra ? <span className="muted"> · {extra}</span> : null}
      </Link>
      {onRemove && <button className="ghost small" style={{ padding: '0 4px' }} title="Remove" onClick={onRemove}>✕</button>}
    </span>
  )
}

function Suggestions() {
  const { data } = useData(() => api.memorySuggestions(), [])
  const [error, setError] = useState<string | null>(null)
  if (!data || data.length === 0) return null
  const act = async (s: (typeof data)[number], action: 'accept' | 'reverse' | 'ignore') => {
    setError(null)
    try { await api.decideMemorySuggestion(s, action) } catch (e) { setError(errorText(e)) }
  }
  return (
    <div className="card">
      <h2>Group your memories?</h2>
      <p className="small muted" style={{ marginTop: 0 }}>
        These always show up together in your songs. If one is part of the other, its songs also count for the bigger one.
      </p>
      {error && <div className="banner">{error}</div>}
      <div className="list">
        {data.map((s) => (
          <div key={s.child_id + s.parent_id} className="list-item" style={{ flexWrap: 'wrap', gap: 8 }}>
            <span className="grow">
              <strong>{s.child}</strong> is part of <strong>{s.parent}</strong>?
              <div className="small muted">{s.shared} of {s.child}'s {songs(s.child_songs)} are also in {s.parent} ({songs(s.parent_songs)})</div>
            </span>
            <span className="row" style={{ gap: 6 }}>
              <button className="primary small" onClick={() => act(s, 'accept')}>Yes</button>
              <button className="small" onClick={() => act(s, 'reverse')} title={`${s.parent} is part of ${s.child}`}>Other way</button>
              <button className="ghost small" onClick={() => act(s, 'ignore')}>Ignore</button>
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

export function MemoryList() {
  const [q, setQ] = useState('')
  const [params, setParams] = useSearchParams()
  const kind = (params.get('kind') ?? '') as MemoryKind | ''
  const { data } = useData(() => api.memories(q, kind), [q, kind])
  const sorted = data ? [...data].sort((a, b) => (b.tracks_total ?? 0) - (a.tracks_total ?? 0) || a.title.localeCompare(b.title)) : null
  return (
    <div className="stack">
      <div className="page-head">
        <MemoryTabs />
        <h1>Memories</h1>
        <p className="muted small">Add a memory from any track with ✎. Group places and events: Lofoten can be part of Norway. <Link to="/sort?what=dates">Date your memories</Link></p>
      </div>
      <Moments />
      <Suggestions />
      <div className="filters" style={{ flexWrap: 'wrap' }}>
        <input placeholder="Search title, people, place, period" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 360 }} />
        <div className="segmented scroll" role="group" aria-label="Type">
          <button className={kind === '' ? 'on' : ''} onClick={() => setParams({}, { replace: true })}>All</button>
          {KINDS.map((k) => (
            <button key={k} className={kind === k ? 'on' : ''} onClick={() => setParams({ kind: k }, { replace: true })}>
              {KIND[k].icon} {KIND[k].plural}
            </button>
          ))}
        </div>
      </div>
      <div className="card">
        {!sorted ? <div className="empty">Loading…</div> : sorted.length === 0 ? <div className="empty">No memories here.</div> : (
          <div className="list">
            {sorted.map((m) => {
              const own = typeof m.tracks === 'number' ? m.tracks : 0
              const total = m.tracks_total ?? own
              return (
                <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="list-item" style={{ color: 'inherit' }}>
                  <span title={KIND[m.kind].label}>{KIND[m.kind].icon}</span>
                  <span className="grow" style={{ minWidth: 0 }}>
                    <div className="ellipsis">{m.title}</div>
                    <div className="small muted ellipsis">
                      {[m.parents?.length ? `in ${m.parents.map((p) => p.title).join(', ')}` : '', m.month ? fmtMonth(m.month) : '', m.period_label, m.place, m.people.join(', ')].filter(Boolean).join(' · ')}
                    </div>
                  </span>
                  <span className="chip" title={total > own ? `${own} linked directly, ${total - own} from what's inside it` : undefined}>
                    {songs(total)}
                  </span>
                </Link>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

function ParentPicker({ m }: { m: { memory_id: string; title: string } }) {
  const [q, setQ] = useState('')
  const [error, setError] = useState<string | null>(null)
  const { data } = useData(() => (q.length > 0 ? api.memories(q) : Promise.resolve([] as Memory[])), [q])
  const options = (data ?? []).filter((o) => o.memory_id !== m.memory_id && o.kind !== 'person').slice(0, 8)
  return (
    <div style={{ marginTop: 10 }}>
      <input placeholder={`${m.title} is part of… (e.g. Norway)`} value={q} onChange={(e) => { setQ(e.target.value); setError(null) }} />
      {error && <div className="banner" style={{ marginTop: 6 }}>{error}</div>}
      {options.length > 0 && (
        <div className="list">
          {options.map((o) => (
            <button key={o.memory_id} className="list-item ghost" style={{ width: '100%', textAlign: 'left' }}
                    onClick={async () => {
                      try { await api.addParent(m.memory_id, o.memory_id); setQ('') } catch (e) { setError(errorText(e)) }
                    }}>
              <span className="grow ellipsis">{KIND[o.kind].icon} {o.title}</span>
              <span className="chip">part of</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export function MemoryDetail() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const { data: m } = useData(() => api.memory(id), [id])
  const [edit, setEdit] = useState<Partial<Memory> | null>(null)
  const [add, setAdd] = useState('')
  const [showInherited, setShowInherited] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const { data: results } = useData(() => (add.length > 1 ? api.tracks({ q: add, limit: 8 }) : Promise.resolve([])), [add])

  if (!m) return <div className="empty">Loading…</div>
  const tracks = m.tracks
  const isPerson = m.kind === 'person'
  const byKind = (k: MemoryKind) => m.related.filter((r) => r.kind === k)

  const save = async () => {
    if (!edit) return
    await api.patchMemory(m.memory_id, edit)
    setEdit(null)
  }
  const setKind = async (kind: MemoryKind) => {
    setError(null)
    try { await api.patchMemory(m.memory_id, { kind }) } catch (e) { setError(errorText(e)) }
  }

  return (
    <div className="stack">
      <div className="page-head spread">
        <div style={{ minWidth: 0 }}>
          <h1>{KIND[m.kind].icon} {m.title}</h1>
          <div className="muted small">{[m.period_label, m.place, m.memory_date ? fmtDate(m.memory_date) : m.month ? fmtMonth(m.month) : ''].filter(Boolean).join(' · ') || `Created ${fmtDate(m.created_at_utc)}`}</div>
        </div>
        <div className="row">
          {m.tracks.length + m.inherited_tracks.length > 0 && <SavePlaylist title={m.title} source={{ type: 'memory', memory_id: m.memory_id }} />}
          {!edit && <button onClick={() => setEdit({ title: m.title, people: m.people, place: m.place, period_label: m.period_label, memory_date: m.memory_date, month: m.month, notes: m.notes })}>Edit</button>}
          {/* In-page confirmation: browser confirm() dialogs are blocked in some browsers. */}
          {!confirmDelete && <button className="ghost" onClick={() => setConfirmDelete(true)}>Delete</button>}
        </div>
      </div>

      {confirmDelete && (
        <div className="banner row" style={{ flexWrap: 'wrap', gap: 8 }} role="alertdialog" aria-label="Confirm deletion">
          <span className="grow">Delete the memory “{m.title}”? Its songs stay in the vault{m.children.length ? `, and ${m.children.map((c) => c.title).join(', ')} stop being part of it` : ''}.</span>
          <button className="primary" onClick={async () => {
            try { await api.deleteMemory(m.memory_id); nav('/memories') } catch (e) { setError(errorText(e)); setConfirmDelete(false) }
          }}>Delete</button>
          <button className="ghost" onClick={() => setConfirmDelete(false)}>Cancel</button>
        </div>
      )}

      <div className="card">
        <div className="row" style={{ flexWrap: 'wrap', gap: 6, marginBottom: 12 }}>
          <span className="small muted">This is a</span>
          <div className="segmented scroll" role="group" aria-label="Type">
            {KINDS.map((k) => (
              <button key={k} className={m.kind === k ? 'on' : ''} onClick={() => setKind(k)}>{KIND[k].icon} {KIND[k].label}</button>
            ))}
          </div>
        </div>
        {error && <div className="banner">{error}</div>}
        {edit ? (
          <div className="stack" style={{ gap: 10 }}>
            <div><label>Title</label><input value={edit.title ?? ''} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></div>
            <div><label>People (comma separated)</label><input value={(edit.people ?? []).join(', ')} onChange={(e) => setEdit({ ...edit, people: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })} /></div>
            <div className="grid grid-2">
              <div><label>Place</label><input value={edit.place ?? ''} onChange={(e) => setEdit({ ...edit, place: e.target.value || null })} /></div>
              <div><label>Period</label><input value={edit.period_label ?? ''} onChange={(e) => setEdit({ ...edit, period_label: e.target.value || null })} /></div>
            </div>
            <div className="grid grid-2">
              <div><label>Month (optional)</label><input type="month" value={edit.month ?? ''} onChange={(e) => setEdit({ ...edit, month: e.target.value || null })} /></div>
              <div><label>Exact date (optional)</label><input type="date" value={edit.memory_date ?? ''} onChange={(e) => setEdit({ ...edit, memory_date: e.target.value || null, month: e.target.value ? e.target.value.slice(0, 7) : edit.month })} /></div>
            </div>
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

      <MemoryStory id={m.memory_id} />

      <div className="grid grid-2">
        <div className="card">
          <h2>{isPerson ? 'Where' : 'Part of'}</h2>
          {isPerson ? (
            byKind('place').length ? (
              <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
                {byKind('place').map((r) => <MemoryChip key={r.memory_id} m={r} extra={songs(r.shared)} />)}
              </div>
            ) : <p className="small muted" style={{ margin: 0 }}>No place shares a song with {m.title} yet.</p>
          ) : (
            <>
              {m.parents.length ? (
                <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
                  {m.parents.map((p) => <MemoryChip key={p.memory_id} m={p} onRemove={() => api.removeParent(m.memory_id, p.memory_id)} />)}
                </div>
              ) : <p className="small muted" style={{ margin: 0 }}>Not part of anything bigger.</p>}
              <ParentPicker m={m} />
            </>
          )}
          {isPerson && <p className="small muted">Computed from the songs you share: tag a song with {m.title} and a place, and it shows up here.</p>}
          {!isPerson && m.children.length > 0 && (
            <>
              <h2 style={{ marginTop: 16 }}>Includes</h2>
              <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
                {m.children.map((c) => <MemoryChip key={c.memory_id} m={c} extra={songs(c.tracks_total)} />)}
              </div>
            </>
          )}
        </div>
        <div className="card">
          <h2>{isPerson ? 'Also with' : 'People & more'}</h2>
          {m.related.filter((r) => !(isPerson && r.kind === 'place')).length === 0 ? (
            <p className="small muted" style={{ margin: 0 }}>No other memory shares a song with this one.</p>
          ) : (
            KINDS.filter((k) => !(isPerson && k === 'place')).map((k) => byKind(k).length > 0 && (
              <div key={k} style={{ marginBottom: 10 }}>
                <div className="small muted" style={{ marginBottom: 4 }}>{KIND[k].plural}</div>
                <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
                  {byKind(k).map((r) => <MemoryChip key={r.memory_id} m={r} extra={`${r.shared}`} />)}
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="card">
        <div className="spread">
          <h2>Songs ({tracks.length}{m.inherited_tracks.length ? ` + ${m.inherited_tracks.length} from inside` : ''})</h2>
          {m.inherited_tracks.length > 0 && (
            <label className="small row" style={{ gap: 6 }}>
              <input type="checkbox" checked={showInherited} onChange={(e) => setShowInherited(e.target.checked)} style={{ width: 'auto' }} />
              Include {m.children.map((c) => c.title).join(', ')}
            </label>
          )}
        </div>
        <div className="list">
          {tracks.map((t) => (
            <TrackRow key={t.track_id} t={t} right={<button className="ghost small" title="Unlink" onClick={() => api.unlinkTrack(m.memory_id, t.track_id)}>✕</button>} />
          ))}
          {showInherited && m.inherited_tracks.map((t) => (
            <TrackRow key={t.track_id} t={t} right={<span className="chip small" title="Linked to a memory inside this one">via {t.via}</span>} />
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
