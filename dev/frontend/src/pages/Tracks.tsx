import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { MemorySheet, TrackRow, useData } from '../components/common'
import { api, type TagKind, type Track } from '../lib/api'
import { countryName, flag } from '../lib/format'

const KIND_LABEL: Record<TagKind, string> = { language: 'Language', playlist: 'Playlist', chords: 'Chords' }

const PAGE = 50

export default function Tracks({ lovedOnly = false }: { lovedOnly?: boolean }) {
  const [q, setQ] = useState('')
  const [debounced, setDebounced] = useState('')
  const [sort, setSort] = useState('plays')
  const [limit, setLimit] = useState(PAGE)
  const [sheet, setSheet] = useState<Track | null>(null)
  const [params, setParams] = useSearchParams()
  const tag = params.get('tag') ?? ''
  const genre = params.get('genre') ?? ''
  const style = params.get('style') ?? ''
  const country = params.get('country') ?? ''
  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v); else next.delete(k)
    if (k === 'genre') next.delete('style')   // a style from another genre would show nothing
    setParams(next, { replace: true })
  }
  const setTag = (v: string) => setParam('tag', v)
  const { data: tags } = useData(() => api.tags(), [])
  const { data: styleList } = useData(() => api.styles(), [])
  useEffect(() => {
    const id = setTimeout(() => setDebounced(q), 200)
    return () => clearTimeout(id)
  }, [q])
  useEffect(() => setLimit(PAGE), [debounced, sort, lovedOnly, tag, genre, style, country])
  const { data } = useData(() => api.tracks({ q: debounced, sort, loved: lovedOnly, limit, tag, genre, style, country }),
    [debounced, sort, lovedOnly, limit, tag, genre, style, country])
  // Styles offered: those of the chosen genre (or all), plus the one in the link.
  const styleOptions = (styleList?.styles ?? []).filter((s) => s.tracks > 0 && (!genre || s.genre === genre))
  if (style && !styleOptions.some((s) => s.style.toLowerCase() === style.toLowerCase()))
    styleOptions.unshift({ style, genre: '', auto_genre: '', moved: false, tracks: 0 })

  return (
    <div>
      <div className="page-head">
        <h1>{lovedOnly ? '♥ All Love' : 'Tracks'}</h1>
        {!lovedOnly && <p className="muted small" style={{ margin: 0 }}><Link to="/versions">Songs in more than one version →</Link></p>}
        {lovedOnly && <p className="muted small">Tracks you decided you love — not just the ones you played most.</p>}
      </div>
      <div className="filters">
        <input placeholder="Search artist or title" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 360 }} />
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort">
          <option value="plays">Most played</option>
          <option value="recent">Recently played</option>
          <option value="title">Artist A–Z</option>
        </select>
        {tags && tags.length > 0 && (
          <select value={tag} onChange={(e) => setTag(e.target.value)} aria-label="Label">
            <option value="">All labels</option>
            {(Object.keys(KIND_LABEL) as TagKind[]).map((kind) => {
              const opts = tags.filter((g) => g.kind === kind)
              return opts.length ? (
                <optgroup key={kind} label={KIND_LABEL[kind]}>
                  {opts.map((g) => <option key={g.value} value={`${kind}:${g.value}`}>{g.value} ({g.tracks})</option>)}
                </optgroup>
              ) : null
            })}
          </select>
        )}
        {styleList && (
          <select value={genre} onChange={(e) => setParam('genre', e.target.value)} aria-label="Genre">
            <option value="">All genres</option>
            {styleList.genres.filter((g) => styleList.tracks_by_genre[g] || g === genre).map((g) =>
              <option key={g} value={g}>{g} ({styleList.tracks_by_genre[g] ?? 0})</option>)}
            <option value="unclassified">No style yet ({styleList.tracks_by_genre.unclassified ?? 0})</option>
          </select>
        )}
        {styleList && genre !== 'unclassified' && (styleOptions.length > 0) && (
          <select value={style} onChange={(e) => setParam('style', e.target.value)} aria-label="Style">
            <option value="">{genre ? `All ${genre} styles` : 'All styles'}</option>
            {styleOptions.map((s) => <option key={s.style} value={s.style}>{s.style}{s.tracks ? ` (${s.tracks})` : ''}</option>)}
          </select>
        )}
        {styleList && (styleList.countries.length > 0 || country) && (
          <select value={country} onChange={(e) => setParam('country', e.target.value)} aria-label="Country">
            <option value="">All countries</option>
            {styleList.countries.map((c) =>
              <option key={c.country} value={c.country}>{flag(c.country)} {countryName(c.country)} ({c.tracks})</option>)}
          </select>
        )}
      </div>
      <div className="card">
        {!data ? <div className="empty">Loading…</div> : data.length === 0 ? (
          <div className="empty">{lovedOnly ? 'Nothing loved yet. Import your Excel sheet or accept proposals.' : 'No tracks found.'}</div>
        ) : (
          <div className="list">
            {data.map((t) => (
              <TrackRow key={t.track_id} t={t} onMemory={setSheet}
                        right={t.memories ? <span className="chip" title="Memories">✎ {t.memories}</span> : undefined} />
            ))}
          </div>
        )}
        {data && data.length >= limit && (
          <div style={{ textAlign: 'center', marginTop: 12 }}>
            <button onClick={() => setLimit(limit + PAGE)}>Show more</button>
          </div>
        )}
      </div>
      {sheet && <MemorySheet track={sheet} onClose={() => setSheet(null)} />}
    </div>
  )
}
