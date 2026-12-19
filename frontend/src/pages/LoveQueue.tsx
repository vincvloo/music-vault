import { useState } from 'react'
import { Link } from 'react-router-dom'
import { MemorySheet, PlayButton, useData } from '../components/common'
import { api, type Track } from '../lib/api'

export default function LoveQueue() {
  const { data } = useData(() => api.proposals())
  const [sheet, setSheet] = useState<Track | null>(null)
  return (
    <div>
      <div className="page-head">
        <h1>Love proposals</h1>
        <p className="muted small">You played these a lot. Repetition isn't love, so you decide.</p>
      </div>
      {!data ? <div className="empty">Loading…</div> : data.length === 0 ? (
        <div className="card empty">Nothing to decide right now.</div>
      ) : (
        <div className="grid grid-2">
          {data.map((p) => (
            <div key={p.track_id} className="card stack" style={{ gap: 10 }}>
              <div className="spread">
                <Link to={`/tracks/${p.track_id}`} style={{ color: 'inherit', minWidth: 0 }}>
                  <div className="ellipsis" style={{ fontWeight: 600 }}>{p.title}</div>
                  <div className="ellipsis small muted">{p.artist}</div>
                </Link>
                <PlayButton track={p} />
              </div>
              <div className="small muted">{p.reason}</div>
              <div className="row">
                <button className="primary" onClick={() => api.decide(p.track_id, 'accept')}>♥ Accept</button>
                <button onClick={() => api.decide(p.track_id, 'snooze')}>Snooze</button>
                <button className="ghost" onClick={() => api.decide(p.track_id, 'stats_only')}>Keep in stats only</button>
                <button className="ghost" onClick={() => setSheet(p)} title="Attach a memory (place, person, moment…)">✎ Memory</button>
              </div>
            </div>
          ))}
        </div>
      )}
      {sheet && <MemorySheet track={sheet} onClose={() => setSheet(null)} />}
    </div>
  )
}
