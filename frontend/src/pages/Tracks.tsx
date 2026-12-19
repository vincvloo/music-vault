import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { MemorySheet, TrackRow, useData } from '../components/common'
import { api, type TagKind, type Track } from '../lib/api'

const KIND_LABEL: Record<TagKind, string> = { language: 'Language', playlist: 'Playlist', chords: 'Chords' }

const PAGE = 50

export default function Tracks({ lovedOnly = false }: { lovedOnly?: boolean }) {
  const [q, setQ] = useState('')
  const [debounced, setDebounced] = useState('')
  const [sort, setSort] = useState('plays')
  const [limit, setLimit] = useState(PAGE)
  const [sheet, setSheet] = useState<Track | null>(null)
  const [params, setParams] = useSearchParams()
  const tag = params.get('tag') ?? ''
  const setTag = (v: string) => setParams(v ? { tag: v } : {}, { replace: true })
  const { data: tags } = useData(() => api.tags(), [])
  useEffect(() => {
    const id = setTimeout(() => setDebounced(q), 200)
    return () => clearTimeout(id)
  }, [q])
  useEffect(() => setLimit(PAGE), [debounced, sort, lovedOnly, tag])
  const { data } = useData(() => api.tracks({ q: debounced, sort, loved: lovedOnly, limit, tag }), [debounced, sort, lovedOnly, limit, tag])

  return (
    <div>
      <div className="page-head">
        <h1>{lovedOnly ? '♥ All Love' : 'Tracks'}</h1>
        {lovedOnly && <p className="muted small">Tracks you decided you love — not just the ones you played most.</p>}
      </div>
      <div className="filters">
        <input placeholder="Search artist or title" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 360 }} />
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort">
          <option value="plays">Most played</option>
          <option value="recent">Recently played</option>
          <option value="title">Artist A–Z</option>
        </select>
        {tags && tags.length > 0 && (
          <select value={tag} onChange={(e) => setTag(e.target.value)} aria-label="Label">
            <option value="">All labels</option>
            {(Object.keys(KIND_LABEL) as TagKind[]).map((kind) => {
              const opts = tags.filter((g) => g.kind === kind)
              return opts.length ? (
                <optgroup key={kind} label={KIND_LABEL[kind]}>
                  {opts.map((g) => <option key={g.value} value={`${kind}:${g.value}`}>{g.value} ({g.tracks})</option>)}
                </optgroup>
              ) : null
            })}
          </select>
        )}
      </div>
      <div className="card">
        {!data ? <div className="empty">Loading…</div> : data.length === 0 ? (
          <div className="empty">{lovedOnly ? 'Nothing loved yet. Import your Excel sheet or accept proposals.' : 'No tracks found.'}</div>
        ) : (
          <div className="list">
            {data.map((t) => (
              <TrackRow key={t.track_id} t={t} onMemory={setSheet}
                        right={t.memories ? <span className="chip" title="Memories">✎ {t.memories}</span> : undefined} />
            ))}
          </div>
        )}
        {data && data.length >= limit && (
          <div style={{ textAlign: 'center', marginTop: 12 }}>
            <button onClick={() => setLimit(limit + PAGE)}>Show more</button>
          </div>
        )}
      </div>
      {sheet && <MemorySheet track={sheet} onClose={() => setSheet(null)} />}
    </div>
  )
}
