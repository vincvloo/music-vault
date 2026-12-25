import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { PlayButton, useData } from '../components/common'
import { api, type Era } from '../lib/api'
import { artistUrl, fmtInt, fmtMonth } from '../lib/format'
import { youtubeQueue } from '../lib/launcher'
import { KIND } from '../lib/memoryKinds'
import SavePlaylist from '../components/SavePlaylist'
import { StatsTabs } from './Stats'

/* Your eras: chapters of your history, cut where your taste shifts (backend: eras.py). */

const COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)']
const OTHER = '#4A4E57'

const span = (e: Era) => (e.start === e.end ? fmtMonth(e.start) : `${fmtMonth(e.start)} – ${e.current ? 'now' : fmtMonth(e.end)}`)

export default function Eras() {
  const { data, error } = useData(() => api.eras())
  // A genre keeps its colour in every era: the six you play most overall.
  const total = new Map<string, number>()
  data?.forEach((e) => e.genres.forEach((g) => total.set(g.genre, (total.get(g.genre) ?? 0) + g.pct * e.plays)))
  const main = [...total].sort((a, b) => b[1] - a[1]).slice(0, 6).map(([g]) => g)
  const color = (g: string) => COLORS[main.indexOf(g)] ?? OTHER
  return (
    <div className="stack" style={{ gap: 16 }}>
      <div>
        <StatsTabs />
        <h1>Your eras</h1>
        <p className="muted" style={{ margin: 0 }}>
          Chapters of your life in music, cut where your taste shifts. Worked out on this PC, without AI. The borders can still move
          as more songs get a style; give an era your own name to keep it as it is.
        </p>
      </div>
      {error && <div className="banner">{error}</div>}
      {!data ? <div className="empty">Loading…</div> : data.length === 0 ? <div className="card empty">Import some music to see your eras.</div> : (
        <>
          <div className="row small" style={{ gap: 14 }} aria-label="Colours">
            {main.map((g) => <Key key={g} color={color(g)} label={g} />)}
            <Key color={OTHER} label="Other genres" />
          </div>
          {data.map((e) => <EraCard key={e.start} e={e} color={color} />)}
        </>
      )}
    </div>
  )
}

function Key({ color, label }: { color: string; label: string }) {
  return <span className="row" style={{ gap: 6 }}><span style={{ width: 10, height: 10, borderRadius: 3, background: color }} />{label}</span>
}

function EraCard({ e, color }: { e: Era; color: (g: string) => string }) {
  const here = useLocation().hash === `#${e.start}`          // arriving from the search or a year
  const target = useRef<HTMLElement>(null)
  useEffect(() => { if (here) target.current?.scrollIntoView() }, [here])
  const [open, setOpen] = useState(e.current)
  const [name, setName] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const rename = async (title: string) => {
    setErr(null)
    try { await api.nameEra(e.start, title); setName(null) } catch (x) { setErr((x as Error).message) }
  }
  const videos = e.tracks.flatMap((t) => (t.youtube_video_id ? [t.youtube_video_id] : []))
  const rest = 100 - e.genres.reduce((n, g) => n + g.pct, 0)
  return (
    <article id={e.start} ref={target} className="card stack" style={{ gap: 12, scrollMarginTop: 16, borderColor: here ? 'var(--accent)' : undefined }}>
      <div className="spread" style={{ alignItems: 'flex-start', flexWrap: 'wrap', gap: 8 }}>
        <div style={{ minWidth: 0 }}>
          <div className="small muted">{span(e)}</div>
          {name === null ? <h2 style={{ margin: 0 }}>{e.title}</h2> : (
            <form className="row" onSubmit={(x) => { x.preventDefault(); void rename(name) }}>
              <input autoFocus aria-label="Name of this era" maxLength={80} placeholder={e.auto_title} value={name} onChange={(x) => setName(x.target.value)} />
              <button className="primary">Save</button>
              <button type="button" className="ghost" onClick={() => setName(null)}>Cancel</button>
            </form>
          )}
          <div className="small muted">{fmtInt(e.plays)} plays · {fmtInt(e.songs)} songs · {e.artists.slice(0, 3).map((a, i) => <span key={a.artist}>{i > 0 && ', '}<Link to={artistUrl(a.artist)} style={{ color: 'inherit' }}>{a.artist}</Link></span>)}</div>
        </div>
        <div className="row" style={{ gap: 6 }}>
          {name === null && <button className="ghost" onClick={() => setName(e.named ? e.title : '')}>{e.named ? 'Rename' : 'Name it'}</button>}
          {e.named && name === null && <button className="ghost" onClick={() => rename('')}>Use the vault’s name</button>}
          <SavePlaylist title={e.title} source={{ type: 'era', start: e.start }} />
          {videos.length > 0 && <a className="btn" href={youtubeQueue(videos)} target="_blank" rel="noreferrer">Play this era</a>}
        </div>
      </div>
      {err && <div className="banner">{err}</div>}
      {e.genres.length > 0 && (
        <div className="stackbar" role="img" aria-label={e.genres.map((g) => `${g.genre} ${g.pct} %`).join(', ')}>
          {e.genres.filter((g) => g.pct > 0).map((g) => <div key={g.genre} style={{ width: `${g.pct}%`, background: color(g.genre) }} title={`${g.genre} ${g.pct} % (usually ${g.usual_pct} %)`} />)}
          {rest > 0 && <div style={{ width: `${rest}%`, background: OTHER }} title={`Other genres ${rest} %`} />}
        </div>
      )}
      {e.summary.length > 0 && <p style={{ margin: 0 }}>{e.summary.join(' ')}</p>}
      {e.memories.length > 0 && (
        <div className="row" style={{ gap: 6 }}>
          <span className="small muted">Memories</span>
          {e.memories.map((m) => (
            <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="chip" style={{ color: 'inherit' }}
                  title={m.month ? `Dated ${fmtMonth(m.month)}` : `You played its songs ${m.plays} times in this era`}>
              {KIND[m.kind].icon} {m.title}
            </Link>
          ))}
        </div>
      )}
      <button className="ghost" style={{ alignSelf: 'flex-start' }} aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide songs' : 'Songs of this era'}</button>
      {open && (
        <div className="list">
          {e.tracks.slice(0, 8).map((t) => (
            <div key={t.track_id} className="list-item" style={{ padding: '4px 0', gap: 8 }}>
              <Link to={`/tracks/${t.track_id}`} className="grow ellipsis" style={{ color: 'inherit' }}>{t.loved ? <span style={{ color: 'var(--love)' }}>♥ </span> : null}{t.title} <span className="muted">— {t.artist}</span></Link>
              <span className="small muted tnum">{t.plays} plays</span>
              <PlayButton track={t} />
            </div>
          ))}
        </div>
      )}
    </article>
  )
}
