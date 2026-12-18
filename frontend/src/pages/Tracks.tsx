import { useEffect, useState } from 'react'
import { MemorySheet, TrackRow, useData } from '../components/common'
import { api, type Track } from '../lib/api'

const PAGE = 50

export default function Tracks({ lovedOnly = false }: { lovedOnly?: boolean }) {
  const [q, setQ] = useState('')
  const [debounced, setDebounced] = useState('')
  const [sort, setSort] = useState('plays')
  const [limit, setLimit] = useState(PAGE)
  const [sheet, setSheet] = useState<Track | null>(null)
  useEffect(() => {
    const id = setTimeout(() => setDebounced(q), 200)
    return () => clearTimeout(id)
  }, [q])
  useEffect(() => setLimit(PAGE), [debounced, sort, lovedOnly])
  const { data } = useData(() => api.tracks({ q: debounced, sort, loved: lovedOnly, limit }), [debounced, sort, lovedOnly, limit])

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
