import { Link, useSearchParams } from 'react-router-dom'
import { useData } from '../components/common'
import MemoryTabs from '../components/MemoryTabs'
import SongList from '../components/SongList'
import { api, type PlayedTrack } from '../lib/api'
import { fmtMonth } from '../lib/format'
import { youtubeQueue } from '../lib/launcher'
import { KIND } from '../lib/memoryKinds'

export default function Letters() {
  const [params, setParams] = useSearchParams()
  const month = params.get('month') ?? undefined
  const { data, error } = useData(() => api.letter(month), [month])
  const videos = data ? [...new Map([...data.tracks, ...data.discoveries, ...data.comebacks].map((t) => [t.track_id, t])).values()].flatMap((t) => (t.youtube_video_id ? [t.youtube_video_id] : [])) : []
  return (
    <div className="stack">
      <div>
        <MemoryTabs />
        <div className="spread" style={{ flexWrap: 'wrap', gap: 8 }}>
          <div>
            <h1>Monthly letter</h1>
            <p className="muted" style={{ margin: 0 }}>A new one on the first of every month, written on this PC without AI.</p>
          </div>
          {data && (
            <select aria-label="Month" value={data.month} onChange={(e) => setParams({ month: e.target.value }, { replace: true })} style={{ width: 'auto' }}>
              {data.months.map((m) => <option key={m} value={m}>{fmtMonth(m)}</option>)}
            </select>
          )}
        </div>
      </div>
      {error && <div className="banner">{error}</div>}
      {data === null && !error ? <Empty /> : data && (
        <>
          <article className="card" style={{ maxWidth: 720 }}>
            {data.paragraphs.map((p, i) => <p key={i} style={{ lineHeight: 1.65, fontSize: i === 0 ? '1.15rem' : undefined, marginTop: i === 0 ? 0 : undefined }}>{p}</p>)}
            {data.memories.length > 0 && (
              <div className="row" style={{ gap: 6 }}>{data.memories.map((m) => <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="chip" style={{ color: 'inherit' }}>{KIND[m.kind].icon} {m.title}</Link>)}</div>
            )}
            {videos.length > 0 && <a className="btn primary" style={{ marginTop: 14, display: 'inline-block' }} href={youtubeQueue(videos)} target="_blank" rel="noreferrer">Play this letter</a>}
          </article>
          <div className="grid grid-3">
            <Songs title="Most played" tracks={data.tracks} />
            <Songs title="New and here to stay" tracks={data.discoveries} />
            <Songs title="Back after a year or more" tracks={data.comebacks} />
          </div>
        </>
      )}
    </div>
  )
}

function Empty() {
  return <div className="card empty">Your first letter comes once a month of music is complete.</div>
}

function Songs({ title, tracks }: { title: string; tracks: PlayedTrack[] }) {
  if (!tracks.length) return null
  return <section className="card"><h2>{title}</h2><SongList tracks={tracks} /></section>
}
