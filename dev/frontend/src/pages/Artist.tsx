import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Columns } from '../components/charts'
import { TrackRow, useData } from '../components/common'
import SavePlaylist from '../components/SavePlaylist'
import { api } from '../lib/api'
import { artistUrl, countryName, flag, fmtDate, fmtInt, fmtMonth } from '../lib/format'
import { KIND } from '../lib/memoryKinds'

/* Your story with one artist. */

const SHOWN = 10

export default function Artist() {
  const { name = '' } = useParams()
  const { data: a, error } = useData(() => api.artist(name), [name])
  const [all, setAll] = useState(false)
  if (error) return <div className="banner">{error}</div>
  if (!a) return <div className="empty">Loading…</div>
  const maxYear = Math.max(...a.years.map((y) => y.plays), 1)
  return (
    <div className="stack">
      <div className="spread" style={{ alignItems: 'flex-start' }}>
        <div style={{ minWidth: 0 }}>
          <h1 style={{ overflowWrap: 'anywhere' }}>{a.artist}</h1>
          <div className="muted">{[a.country && `${flag(a.country)} ${countryName(a.country)}`.trim(), a.styles.slice(0, 4).join(', ')].filter(Boolean).join(' · ')}</div>
        </div>
        <div className="row">
          {a.plays > 0 && <SavePlaylist title={a.artist} source={{ type: 'artist', artist: a.artist }} />}
          <Link className="btn" to={`/playlists?kind=similar&artist=${encodeURIComponent(a.artist)}`}>Similar music</Link>
        </div>
      </div>

      <div className="grid grid-stats">
        <Stat label="Plays" value={fmtInt(a.plays)} note={a.rank ? `no. ${fmtInt(a.rank)} of all your artists` : undefined} />
        <Stat label="Hours" value={fmtInt(Math.round(a.hours))} />
        <Stat label="Songs" value={fmtInt(a.songs)} note={`${fmtInt(a.loved)} in Love`} />
        <Stat label="Last played" value={a.last_played ? fmtDate(a.last_played) : '—'} note={a.first_played ? `first on ${fmtDate(a.first_played)}` : undefined} />
      </div>

      {a.story.length > 0 && (
        <section className="card">
          <h2>Your story</h2>
          <p style={{ margin: 0, lineHeight: 1.65, maxWidth: 720 }}>{a.story.join(' ')}</p>
        </section>
      )}

      {a.months.length > 1 && (
        <section className="card">
          <h2>Month by month</h2>
          <Columns series={['Plays']} height={150} data={a.months.map((m) => ({ label: fmtMonth(m.month), values: [m.plays] }))} />
        </section>
      )}

      <div className="grid grid-2">
        <section className="card">
          <h2>Songs</h2>
          <div className="list">{a.tracks.slice(0, all ? undefined : SHOWN).map((t) => <TrackRow key={t.track_id} t={t} />)}</div>
          {a.tracks.length > SHOWN && <button className="ghost" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show ${a.songs > a.tracks.length ? `the first ${a.tracks.length}` : `all ${a.tracks.length}`}`}</button>}
        </section>
        <div className="stack">
          {a.years.length > 1 && (
            <section className="card">
              <h2>Year by year</h2>
              <div style={{ '--label-w': '44px', '--value-w': '120px' } as React.CSSProperties}>
                {a.years.map((y) => (
                  <div key={y.year} className="bar-row">
                    <span>{y.year}</span>
                    <div className="bar-track"><div className="bar-fill" style={{ width: `${(100 * y.plays) / maxYear}%` }} /></div>
                    <span className="small tnum">{fmtInt(y.plays)} <span className="muted">· no. {fmtInt(y.rank)}</span></span>
                  </div>
                ))}
              </div>
            </section>
          )}
          {a.forgotten.length > 0 && (
            <section className="card">
              <h2>Not heard for a year or more</h2>
              <div className="list">{a.forgotten.map((t) => <TrackRow key={t.track_id} t={t} />)}</div>
            </section>
          )}
          {a.memories.length > 0 && (
            <section className="card">
              <h2>Memories</h2>
              <div className="row" style={{ gap: 6 }}>
                {a.memories.map((m) => <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="chip" style={{ color: 'inherit' }}>{KIND[m.kind].icon} {m.title} <span className="muted">{m.songs}</span></Link>)}
              </div>
            </section>
          )}
          {a.with.length > 0 && (
            <section className="card">
              <h2>On songs together</h2>
              <div className="row" style={{ gap: 6 }}>
                {a.with.map((w) => <Link key={w.artist} to={artistUrl(w.artist)} className="chip" style={{ color: 'inherit' }}>{w.artist} <span className="muted">{w.songs}</span></Link>)}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  )
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return <div className="card stat"><div className="label">{label}</div><div className="value">{value}</div>{note && <div className="small muted">{note}</div>}</div>
}
