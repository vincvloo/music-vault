import { useState } from 'react'
import { api, type MemoryStory as Story } from '../lib/api'
import { fmtDate, fmtInt, fmtMonth } from '../lib/format'
import { Columns } from './charts'
import { TrackRow, useData } from './common'

/** A memory in your listening: its songs month by month, and songs from the same time you could link. */
export default function MemoryStory({ id }: { id: string }) {
  const { data: s } = useData(() => api.memoryStory(id), [id])
  if (!s || s.plays === 0) return null
  return (
    <>
      <section className="card" aria-label="In your listening">
        <h2>In your listening</h2>
        <p style={{ marginTop: 0 }}>
          {fmtInt(s.plays)} plays since {fmtDate(s.first_played)}
          {s.peak_month && <>, most of all in <strong>{fmtMonth(s.peak_month)}</strong> ({s.peak_plays})</>}. Last heard {fmtDate(s.last_played)}.
          {s.genres.length > 0 && <span className="muted"> {s.genres.slice(0, 3).map((g) => `${g.genre} ${g.pct} %`).join(' · ')}</span>}
        </p>
        <Columns height={130} series={['Plays']} data={s.months.map((m) => ({ label: fmtMonth(m.month), values: [m.plays] }))} />
      </section>
      {s.also_then.length > 0 && s.when && <AlsoThen id={id} s={s} when={s.when} />}
    </>
  )
}

function AlsoThen({ id, s, when }: { id: string; s: Story; when: string }) {
  const [err, setErr] = useState<string | null>(null)
  const link = async (track: string) => {
    setErr(null)
    try { await api.linkTrack(id, track) } catch (e) { setErr((e as Error).message) }
  }
  return (
    <section className="card" aria-label="From the same time">
      <h2>From the same time</h2>
      <p className="small muted" style={{ marginTop: 0 }}>You mostly played these in {fmtMonth(when)}{s.dated ? '' : ', when this memory’s songs were at their peak'}. Do they belong here too?</p>
      {err && <div className="banner">{err}</div>}
      <div className="list">
        {s.also_then.map((t) => <TrackRow key={t.track_id} t={t} right={<button className="small" onClick={() => link(t.track_id)}>Link</button>} />)}
      </div>
    </section>
  )
}
