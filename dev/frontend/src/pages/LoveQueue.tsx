import { useState } from 'react'
import { Link } from 'react-router-dom'
import { MemorySheet, PlayButton, useData } from '../components/common'
import { api, type Proposal, type Track } from '../lib/api'

type Choice = 'accept' | 'snooze' | 'stats_only'
const DONE: Record<Choice, string> = { accept: 'Added to Love', snooze: 'Back in 30 days', stats_only: 'Kept in your stats only' }

export default function LoveQueue() {
  const { data } = useData(() => api.proposals())
  const { data: sync } = useData(() => api.sync())
  const total = sync?.counts.proposals ?? data?.length ?? 0
  const [sheet, setSheet] = useState<Track | null>(null)
  const [last, setLast] = useState<{ p: Proposal; choice: Choice } | null>(null)
  const decide = async (p: Proposal, choice: Choice) => {
    await api.decide(p.track_id, choice)
    setLast({ p, choice })
  }
  const undo = async () => {
    if (!last) return
    await api.decide(last.p.track_id, 'undo')
    setLast(null)
  }
  return (
    <div style={{ maxWidth: 980 }}>
      <div className="page-head">
        <h1>To decide {total > 0 && <span className="muted" style={{ fontSize: '0.6em' }}>{total.toLocaleString()}</span>}</h1>
        <div className="row" style={{ float: 'right' }}><Link className="btn primary" to="/sort">Quick sort</Link></div>
        <p className="muted" style={{ margin: 0 }}>You play these a lot. Playing a lot isn't loving, so you choose. You can change your mind later on the song's page.</p>
      </div>
      {last && (
        <div role="status" className="card spread" style={{ padding: '8px 16px', marginBottom: 14 }}>
          <span>{DONE[last.choice]} · {last.p.title}</span>
          <button className="ghost" style={{ color: 'var(--accent)', fontWeight: 600 }} onClick={undo}>Undo</button>
        </div>
      )}
      {data && total > data.length && (
        <p className="small muted">Showing the {data.length} songs you play most; the others appear as you decide.</p>
      )}
      {!data ? <div className="empty">Loading…</div> : data.length === 0 ? (
        <div className="card empty">All decided. New ones appear as you keep listening.</div>
      ) : (
        <div className="grid grid-2">
          {data.map((p) => (
            <div key={p.track_id} className="card stack" style={{ gap: 12 }}>
              <div className="spread" style={{ flexWrap: 'nowrap' }}>
                <Link to={`/tracks/${p.track_id}`} style={{ color: 'inherit', minWidth: 0 }}>
                  <div className="ellipsis" style={{ fontFamily: 'var(--display)', fontWeight: 600, fontSize: '1.2rem' }}>{p.title}</div>
                  <div className="ellipsis muted">{p.artist}</div>
                </Link>
                <PlayButton track={p} />
              </div>
              <div className="small muted">{p.reason}</div>
              <button className="love-btn" onClick={() => decide(p, 'accept')}>♥ Love it</button>
              <div className="grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 8 }}>
                <button onClick={() => decide(p, 'snooze')} style={{ flexDirection: 'column', gap: 0 }}>
                  <span style={{ fontWeight: 600 }}>Ask me later</span><span className="small muted">Back in 30 days</span>
                </button>
                <button onClick={() => decide(p, 'stats_only')} style={{ flexDirection: 'column', gap: 0 }}>
                  <span style={{ fontWeight: 600 }}>Not a favourite</span><span className="small muted">Stays in your stats</span>
                </button>
              </div>
              <button className="ghost small" onClick={() => setSheet(p)}>✎ Add a memory</button>
            </div>
          ))}
        </div>
      )}
      {sheet && <MemorySheet track={sheet} onClose={() => setSheet(null)} />}
    </div>
  )
}
