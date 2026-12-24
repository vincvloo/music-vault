import { Link, useSearchParams } from 'react-router-dom'
import { useData } from '../components/common'
import MemoryTabs from '../components/MemoryTabs'
import { api, type PersonOrPlace } from '../lib/api'
import { fmtDate, fmtInt, fmtMonth } from '../lib/format'
import { KIND } from '../lib/memoryKinds'

export default function PeoplePlaces() {
  const [params, setParams] = useSearchParams()
  const kind = params.get('kind') === 'place' ? 'place' : 'person'
  const { data, error } = useData(() => api.peopleAndPlaces())
  const shown = data?.filter((m) => m.kind === kind)
  return (
    <div className="stack">
      <div>
        <MemoryTabs />
        <h1>People and places</h1>
        <p className="muted" style={{ margin: 0 }}>The music you tie to each of them, and when it filled your days.</p>
      </div>
      <div className="segmented" role="group" aria-label="Show" style={{ alignSelf: 'flex-start' }}>
        {(['person', 'place'] as const).map((k) => (
          <button key={k} className={kind === k ? 'on' : ''} aria-pressed={kind === k} onClick={() => setParams({ kind: k }, { replace: true })}>{KIND[k].icon} {KIND[k].plural}</button>
        ))}
      </div>
      {error && <div className="banner">{error}</div>}
      {!shown ? (!error && <div className="empty">Loading…</div>) : shown.length === 0 ? (
        <div className="card empty">None yet. Open a song, press ✎ and add a {kind === 'person' ? 'person' : 'place'}.</div>
      ) : <div className="grid grid-2">{shown.map((m) => <Card key={m.memory_id} m={m} />)}</div>}
    </div>
  )
}

function Card({ m }: { m: PersonOrPlace }) {
  return (
    <article className="card stack" style={{ gap: 6 }}>
      <div className="spread">
        <h2 style={{ margin: 0, minWidth: 0 }} className="ellipsis"><Link to={`/memories/${m.memory_id}`} style={{ color: 'inherit' }}>{m.title}</Link></h2>
        <span className="small muted">{fmtInt(m.songs)} {m.songs === 1 ? 'song' : 'songs'} · {fmtInt(m.plays)} plays</span>
      </div>
      {m.plays > 0 ? (
        <>
          <div>
            {m.genres[0] && <>Mostly {m.genres[0].genre}. </>}
            {m.month ? <>Dated {fmtMonth(m.month)}. </> : m.peak_month && <>Played most in {fmtMonth(m.peak_month)}. </>}
            <span className="muted">Last heard {fmtDate(m.last_played)}.</span>
          </div>
          <div className="small muted ellipsis">{m.tracks.map((t) => t.title).join(' · ')}</div>
        </>
      ) : <div className="muted">{m.songs ? 'You haven’t played these songs yet.' : 'No songs linked yet.'}</div>}
      {m.with.length > 0 && (
        <div className="row" style={{ gap: 6 }}>
          {m.with.map((w) => <Link key={w.memory_id} to={`/memories/${w.memory_id}`} className="chip" style={{ color: 'inherit' }}>{KIND[w.kind].icon} {w.title}</Link>)}
        </div>
      )}
    </article>
  )
}
