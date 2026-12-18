import { useState } from 'react'
import { useData } from '../components/common'
import { api, type ReviewData } from '../lib/api'

export default function Review() {
  const { data } = useData(() => api.review())
  return (
    <div className="stack">
      <div className="page-head">
        <h1>Review</h1>
        <p className="muted small">Uncertain matches and YouTube videos that may not be music. Plays are already counted; this only cleans things up.</p>
      </div>
      {!data ? <div className="empty">Loading…</div> : (
        <>
          <div className="card">
            <h2>Possible duplicates & unreadable rows ({data.matches.length})</h2>
            {data.matches.length === 0 ? <div className="empty small">All clear.</div> : (
              <div className="list">{data.matches.map((m) => <MatchItem key={m.staging_id} m={m} />)}</div>
            )}
          </div>
          <div className="card">
            <h2>YouTube channels to sort ({data.channels.length})</h2>
            <p className="small muted" style={{ marginTop: -6 }}>Videos from these channels weren't recognised as music. Approving a channel imports its videos and trusts it from now on.</p>
            {data.channels.length === 0 ? <div className="empty small">All clear.</div> : (
              <div className="list">
                {data.channels.map((c) => (
                  <div key={c.channel ?? '—'} className="list-item">
                    <span className="grow">
                      <div className="ellipsis">{c.channel ?? '(no channel)'}</div>
                      <div className="small muted ellipsis">{c.n} videos · e.g. {c.example?.replace(/^Watched /, '')}</div>
                    </span>
                    <button onClick={() => api.decideChannel(c.channel, true)}>Music</button>
                    <button className="ghost" onClick={() => api.decideChannel(c.channel, false)}>Not music</button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function MatchItem({ m }: { m: ReviewData['matches'][number] }) {
  const [artist, setArtist] = useState('')
  const [title, setTitle] = useState('')
  if (m.source_type === 'excel_legacy' && !m.candidate) {
    return (
      <div className="list-item" style={{ flexWrap: 'wrap' }}>
        <span className="grow">
          <div className="small muted">Excel row, couldn't split into artist and title</div>
          <div>{m.raw_text}</div>
        </span>
        <div className="row" style={{ width: '100%' }}>
          <input placeholder="Artist" value={artist} onChange={(e) => setArtist(e.target.value)} style={{ flex: 1, minWidth: 120 }} />
          <input placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} style={{ flex: 1, minWidth: 120 }} />
          <button className="primary" disabled={!artist || !title} onClick={() => api.resolve(m.staging_id, 'fix', artist, title)}>Save</button>
          <button className="ghost" onClick={() => api.resolve(m.staging_id, 'ignore')}>Skip</button>
        </div>
      </div>
    )
  }
  return (
    <div className="list-item" style={{ flexWrap: 'wrap' }}>
      <span className="grow">
        <div className="small muted">Same track?</div>
        <div>{m.track ? `${m.track.title} — ${m.track.artist}` : m.raw_text}</div>
        <div className="muted">{m.candidate ? `${m.candidate.title} — ${m.candidate.artist}` : '?'}</div>
      </span>
      <div className="row">
        <button className="primary" onClick={() => api.resolve(m.staging_id, 'same')}>Same</button>
        <button onClick={() => api.resolve(m.staging_id, 'different')}>Different</button>
        <button className="ghost" onClick={() => api.resolve(m.staging_id, 'ignore')} title="Remove this play">Ignore</button>
      </div>
    </div>
  )
}
