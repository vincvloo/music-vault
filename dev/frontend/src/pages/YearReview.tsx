import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useData } from '../components/common'
import SongList from '../components/SongList'
import { api } from '../lib/api'
import { artistUrl, fmtInt, fmtMonth } from '../lib/format'
import { youtubeQueue } from '../lib/launcher'
import { KIND } from '../lib/memoryKinds'
import { H, loadFonts, posters, W, type Poster } from '../lib/posters'
import { StatsTabs } from './Stats'

/* A year in review: images to keep or share, and the rest of the story below. */

export default function YearReview() {
  const [params, setParams] = useSearchParams()
  const year = Number(params.get('year')) || undefined
  const { data: y, error } = useData(() => api.yearReview(year), [year])
  const [fonts, setFonts] = useState(false)
  useEffect(() => { loadFonts().finally(() => setFonts(true)) }, [])
  const images = useMemo(() => (y ? posters(y) : []), [y])
  const videos = y ? [...new Map([...y.top_tracks, ...y.finds, ...y.comebacks].map((t) => [t.track_id, t])).values()].flatMap((t) => (t.youtube_video_id ? [t.youtube_video_id] : [])) : []
  return (
    <div className="stack" style={{ gap: 18 }}>
      <div>
        <StatsTabs />
        <div className="spread">
          <div>
            <h1>Your {y?.year ?? 'year'}{y?.so_far ? ' so far' : ''}</h1>
            <p className="muted" style={{ margin: 0 }}>Your year in images, to keep or to share. They’re drawn on this device and stay there until you save them.</p>
          </div>
          <div className="row">
            {y && y.years.length > 1 && (
              <select aria-label="Year" value={y.year} style={{ width: 'auto' }} onChange={(e) => setParams({ year: e.target.value }, { replace: true })}>
                {y.years.map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            )}
            {videos.length > 0 && <a className="btn" href={youtubeQueue(videos)} target="_blank" rel="noreferrer">Play this year</a>}
          </div>
        </div>
      </div>
      {error ? <div className="banner">{error}</div> : !y ? <div className="empty">Import some music to see your year.</div> : (
        <>
          {fonts && <div className="posters">{images.map((p) => <Image key={`${y.year}-${p.id}`} p={p} year={y.year} />)}</div>}
          <div className="grid grid-3">
            {y.eras.length > 0 && (
              <section className="card">
                <h2>Its eras</h2>
                {y.eras.map((e) => <div key={e.start}><Link to={`/stats/eras#${e.start}`}>{e.title}</Link> <span className="small muted">{fmtMonth(e.start)} – {e.current ? 'now' : fmtMonth(e.end)}</span></div>)}
              </section>
            )}
            {y.new_favourites.length > 0 && (
              <section className="card">
                <h2>New artists that stayed</h2>
                {y.new_favourites.map((a) => <div key={a.artist} className="spread" style={{ flexWrap: 'nowrap' }}><Link className="ellipsis" to={artistUrl(a.artist)}>{a.artist}</Link><span className="small muted tnum">{fmtInt(a.plays)}</span></div>)}
              </section>
            )}
            {y.comebacks.length > 0 && <section className="card"><h2>Back after a year or more</h2><SongList tracks={y.comebacks} /></section>}
            <section className="card">
              <h2>Your memories of {y.year}</h2>
              {y.memories.length > 0 ? (
                <div className="row" style={{ gap: 6 }}>{y.memories.map((m) => <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="chip" style={{ color: 'inherit' }}>{KIND[m.kind].icon} {m.title}</Link>)}</div>
              ) : <p className="small muted" style={{ margin: 0 }}>None dated in {y.year} yet. <Link to="/sort?what=dates">Date your memories</Link></p>}
              <p className="small muted" style={{ marginBottom: 0 }}>Memories are never in the images.</p>
            </section>
          </div>
        </>
      )}
    </div>
  )
}

function Image({ p, year }: { p: Poster; year: number }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => { const c = ref.current?.getContext('2d'); if (c) p.draw(c) }, [p])
  const name = `music-vault-${year}-${p.id}.png`
  const withFile = (use: (f: File) => void) => ref.current?.toBlob((b) => b && use(new File([b], name, { type: 'image/png' })), 'image/png')
  const save = () => withFile((f) => {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(f)
    a.download = name
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
  })
  const canShare = !!navigator.canShare?.({ files: [new File([], name, { type: 'image/png' })] })
  return (
    <figure className="poster">
      <canvas ref={ref} width={W} height={H} role="img" aria-label={p.label} />
      <figcaption>
        <button onClick={save}>Save image</button>
        {canShare && <button className="ghost" onClick={() => withFile((f) => void navigator.share({ files: [f] }).catch(() => {}))}>Share</button>}
      </figcaption>
    </figure>
  )
}
