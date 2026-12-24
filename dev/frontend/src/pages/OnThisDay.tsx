import { Link, useSearchParams } from 'react-router-dom'
import { useData } from '../components/common'
import MemoryTabs from '../components/MemoryTabs'
import SongList from '../components/SongList'
import { api } from '../lib/api'
import { fmtInt, fmtMonth } from '../lib/format'
import { KIND } from '../lib/memoryKinds'

const at = (iso: string) => new Date(`${iso}T12:00:00`)
const shift = (iso: string, days: number) => {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

export default function OnThisDay() {
  const [params, setParams] = useSearchParams()
  const day = params.get('day') ?? undefined
  const { data, error } = useData(() => api.onThisDay(day), [day])
  const go = (days: number) => data && setParams({ day: shift(data.date, days) }, { replace: true })
  return (
    <div className="stack">
      <div>
        <MemoryTabs />
        <div className="spread" style={{ flexWrap: 'wrap', gap: 8 }}>
          <div>
            <h1>On this day</h1>
            <p className="muted" style={{ margin: 0 }}>{data ? `${at(data.date).toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}, in every year of your history` : ' '}</p>
          </div>
          <div className="row" style={{ gap: 6 }}>
            <button onClick={() => go(-1)} aria-label="Day before">←</button>
            {data && !data.today && <button onClick={() => setParams({}, { replace: true })}>Today</button>}
            <button onClick={() => go(1)} aria-label="Day after">→</button>
          </div>
        </div>
      </div>
      {error && <div className="banner">{error}</div>}
      {data && data.month_memories.length > 0 && (
        <div className="row" style={{ gap: 6 }}>
          <span className="small muted">Around this time</span>
          {data.month_memories.map((m) => <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="chip" style={{ color: 'inherit' }}>{KIND[m.kind].icon} {m.title} <span className="muted">· {fmtMonth(m.month)}</span></Link>)}
        </div>
      )}
      {!data ? (!error && <div className="empty">Loading…</div>) : data.years.length === 0 ? <div className="card empty">No music on this day in earlier years. Try the day before or after.</div> : (
        <div className="grid grid-2">
          {data.years.map((y) => (
            <section key={y.year} className="card stack" style={{ gap: 8 }} aria-label={String(y.year)}>
              <div className="spread">
                <h2 style={{ margin: 0 }}>{y.year}</h2>
                <span className="small muted">{y.years_ago === 0 ? 'this year' : y.years_ago === 1 ? 'a year ago' : `${y.years_ago} years ago`} · {fmtInt(y.plays)} {y.plays === 1 ? 'play' : 'plays'}</span>
              </div>
              {y.memories.length > 0 && <div className="row" style={{ gap: 6 }}>{y.memories.map((m) => <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="chip" style={{ color: 'inherit' }}>{KIND[m.kind].icon} {m.title}</Link>)}</div>}
              <SongList tracks={y.tracks} />
              {y.first_heard.length > 0 && (
                <p className="small" style={{ margin: 0 }}>First time you heard {y.first_heard.map((t, i) => <span key={t.track_id}>{i > 0 ? ', ' : ''}<Link to={`/tracks/${t.track_id}`}>{t.title}</Link> ({t.plays} plays since)</span>)}</p>
              )}
            </section>
          ))}
        </div>
      )}
    </div>
  )
}
