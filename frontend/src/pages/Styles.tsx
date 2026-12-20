import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { PlayButton, useData } from '../components/common'
import { StyleChips } from '../components/StyleEditor'
import { api, type StyleList, type StyleSuggestion } from '../lib/api'

/** Every style grouped by genre. Move a style to another genre (or a new one you name). */
export default function Styles() {
  const { data } = useData(() => api.styles(), [])
  const [list, setList] = useState<StyleList | null>(null)
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const [newGenre, setNewGenre] = useState('')
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { if (data) setList(data) }, [data])
  if (!list) return <div className="empty">Loading…</div>

  const move = async (style: string, genre: string | null) => {
    setError(null)
    try { setList(await api.setStyleGenre(style, genre)); setOpen(null); setNewGenre('') }
    catch (e) { setError(String((e as Error).message)) }
  }
  const needle = q.trim().toLowerCase()
  const shown = list.styles.filter((s) => s.tracks > 0 && (!needle || s.style.toLowerCase().includes(needle)))
  const groups = list.genres
    .map((g) => ({ genre: g, styles: shown.filter((s) => s.genre === g) }))
    .filter((g) => g.styles.length > 0)
    .sort((a, b) => (list.tracks_by_genre[b.genre] ?? 0) - (list.tracks_by_genre[a.genre] ?? 0))

  return (
    <div className="stack">
      <div className="page-head">
        <h1>Genres & styles</h1>
        <p className="muted small">
          Each style belongs to a genre, which groups songs in the charts. Genres are picked automatically; move a style
          when it’s wrong, or put it in a genre of your own. A song’s styles are edited on its page.
        </p>
        <Link to="/styles/missing">Songs without a style: review them, with MusicBrainz or AI →</Link>
      </div>
      <div className="filters">
        <input placeholder="Find a style" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 320 }} />
        <span className="small muted">{list.styles.filter((s) => s.tracks > 0).length} styles · {(list.tracks_by_genre.unclassified ?? 0).toLocaleString()} songs without a style</span>
      </div>
      {error && <div className="banner">{error}</div>}
      <Proposals onDecided={async () => setList(await api.styles())} />
      {groups.length === 0 && <div className="card empty">No styles yet. Fill them in from Settings → Styles & countries.</div>}
      {groups.map((g) => (
        <div key={g.genre} className="card">
          <div className="spread">
            <h2 style={{ margin: 0 }}>{g.genre}</h2>
            <Link className="small" to={`/tracks?genre=${encodeURIComponent(g.genre)}`}>{(list.tracks_by_genre[g.genre] ?? 0).toLocaleString()} songs →</Link>
          </div>
          <div className="list" style={{ marginTop: 8 }}>
            {g.styles.map((s) => (
              <div key={s.style} className="list-item small" style={{ flexWrap: 'wrap' }}>
                <Link className="grow" to={`/tracks?style=${encodeURIComponent(s.style)}`}>{s.style}</Link>
                {s.moved && <span className="chip" title={`Automatic genre: ${s.auto_genre}`}>moved by you</span>}
                <span className="num">{s.tracks}</span>
                <button className="ghost" onClick={() => setOpen(open === s.style ? null : s.style)}>Move</button>
                {open === s.style && (
                  <div className="row" style={{ width: '100%', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                    <select aria-label={`Genre of ${s.style}`} value={s.genre} onChange={(e) => move(s.style, e.target.value)}>
                      {list.genres.map((x) => <option key={x} value={x}>{x}</option>)}
                    </select>
                    <input placeholder="or a new genre" value={newGenre} onChange={(e) => setNewGenre(e.target.value)}
                           onKeyDown={(e) => e.key === 'Enter' && newGenre.trim() && move(s.style, newGenre)} style={{ maxWidth: 180 }} />
                    <button disabled={!newGenre.trim()} onClick={() => move(s.style, newGenre)}>Create</button>
                    {s.moved && <button className="ghost" onClick={() => move(s.style, null)}>Back to {s.auto_genre}</button>}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

/** Songs whose MusicBrainz styles bring a genre their artist doesn't have: accept or keep the artist's. */
function Proposals({ onDecided }: { onDecided: () => void }) {
  const { data } = useData(() => api.styleSuggestions(), [])
  const [items, setItems] = useState<StyleSuggestion[] | null>(null)
  const [showAll, setShowAll] = useState(false)
  useEffect(() => { if (data) setItems(data) }, [data])
  if (!items || items.length === 0) return null
  const decide = async (id: string, accept: boolean) => {
    await api.decideStyleSuggestion(id, accept)
    setItems(items.filter((x) => x.track_id !== id))
    onDecided()
  }
  const shown = showAll ? items : items.slice(0, 10)
  return (
    <div className="card">
      <h2 style={{ margin: 0 }}>Songs with a different style ({items.length})</h2>
      <p className="small muted">MusicBrainz lists other styles for these songs than for their artist. Use them for the song, or keep the artist’s.</p>
      <div className="list">
        {shown.map((s) => (
          <div key={s.track_id} className="list-item" style={{ flexWrap: 'wrap', gap: 8 }}>
            <div className="grow" style={{ minWidth: 220 }}>
              <Link to={`/tracks/${s.track_id}`}><strong>{s.title}</strong></Link>
              <div className="small muted">{s.artist} · {s.plays} plays{s.loved ? ' · ♥' : ''}</div>
              <div className="small" style={{ marginTop: 6 }}>Song: <StyleChips styles={s.styles} /></div>
              <div className="small muted" style={{ marginTop: 4 }}>Artist: {s.artist_styles.map((x) => x.style).join(' · ') || 'none'}</div>
            </div>
            <PlayButton track={s} />
            <div className="row">
              <button className="primary" onClick={() => decide(s.track_id, true)}>Use for the song</button>
              <button className="ghost" onClick={() => decide(s.track_id, false)}>Keep the artist’s</button>
            </div>
          </div>
        ))}
      </div>
      {items.length > 10 && !showAll && <button className="ghost" onClick={() => setShowAll(true)}>Show all {items.length}</button>}
    </div>
  )
}
