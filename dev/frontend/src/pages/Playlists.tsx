import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { TrackRow, useData } from '../components/common'
import SavePlaylist from '../components/SavePlaylist'
import { youtubeQueue } from '../lib/launcher'
import { api, type ListSource, type PlaylistQuery, type Track } from '../lib/api'
import { countryName, fmtInt } from '../lib/format'

/* Playlists built from what you listen to. The open playlist lives in the URL
   (?kind=…&type=…&sub=…), so a track page can link to "songs like this one". */

const SORTS: [string, string][] = [['', 'Best first'], ['plays', 'Most played'], ['recent', 'Played lately'],
  ['forgotten', 'Longest forgotten'], ['release', 'Newest releases'], ['random', 'Shuffle']]

const KEYS = ['kind', 'type', 'sub', 'decade', 'country', 'language', 'sort', 'track_id', 'artist'] as const

export default function Playlists() {
  const [params, setParams] = useSearchParams()
  const { data: o } = useData(() => api.playlists())
  const kind = params.get('kind')
  const set = (patch: Record<string, string | number | null | undefined>, replace = false) => {
    const next = new URLSearchParams(replace ? '' : params)
    Object.entries(patch).forEach(([k, v]) => (v === null || v === undefined || v === '' ? next.delete(k) : next.set(k, String(v))))
    setParams(next)
  }
  const listRef = useRef<HTMLDivElement>(null)
  useEffect(() => { if (kind) listRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }, [kind])
  const type = params.get('type')
  const typeInfo = o?.types.find((t) => t.type === type)

  return (
    <div className="stack" style={{ gap: 20 }}>
      <div>
        <h1>Playlists</h1>
        <p className="muted" style={{ margin: 0 }}>Built from what you listen to. Open one, then play it on YouTube (up to 50 songs in a row) or song by song.</p>
      </div>

      <Mine />

      <SimilarSearch onPick={(p) => set({ kind: 'similar', ...p }, true)} />

      <section aria-label="Ready-made playlists" className="grid grid-3">
        {!o ? <div className="empty">Loading…</div> : o.ready.map((r) => (
          <button key={r.kind} className={`card widget${r.kind === 'old_love' ? ' love-card' : ''}`}
                  aria-pressed={kind === r.kind}
                  style={{ textAlign: 'left', alignItems: 'stretch', justifyContent: 'flex-start', color: 'inherit',
                           borderColor: kind === r.kind ? 'var(--accent)' : undefined }}
                  onClick={() => set({ kind: r.kind }, true)}>
            <div className="spread"><strong style={{ fontFamily: 'var(--display)', fontSize: '1.15rem' }}>{r.title}</strong>
              <span className="small muted tnum">{fmtInt(r.count)}</span></div>
            <div className="small muted">{r.description}</div>
            <div className="small" style={{ color: 'var(--text-secondary)' }}>
              {r.preview.slice(0, 3).map((p) => <div key={p} className="ellipsis">{p}</div>)}
            </div>
          </button>
        ))}
      </section>

      <section className="card" aria-label="By type">
        <h2 style={{ marginBottom: 4 }}>By type and sub-type</h2>
        <p className="small muted" style={{ marginTop: 0 }}>The type is the song's main genre; sub-types are its styles, from MusicBrainz or your own edits.</p>
        <div className="row" style={{ gap: 6 }}>
          {o?.types.map((t) => (
            <button key={t.type} className={type === t.type ? 'primary' : ''} aria-pressed={type === t.type}
                    onClick={() => set({ kind: 'all', type: t.type, sub: null }, true)}>
              {t.type} <span className="small" style={{ opacity: 0.7 }}>{fmtInt(t.tracks)}</span>
            </button>
          ))}
        </div>
        {typeInfo && typeInfo.subtypes.length > 0 && (
          <div className="row" style={{ gap: 6, marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
            <span className="small muted">{typeInfo.type}:</span>
            <button className={!params.get('sub') ? 'primary' : ''} onClick={() => set({ kind: 'all', type: typeInfo.type, sub: null })}>All</button>
            {typeInfo.subtypes.slice(0, 24).map((s) => (
              <button key={s.style} className={params.get('sub') === s.style ? 'primary' : ''} aria-pressed={params.get('sub') === s.style}
                      onClick={() => set({ kind: 'all', type: typeInfo.type, sub: s.style })}>
                {s.style} <span className="small" style={{ opacity: 0.7 }}>{s.tracks}</span>
              </button>
            ))}
          </div>
        )}
        <div className="row" style={{ marginTop: 12 }}>
          <button className="ghost" style={{ color: 'var(--accent)' }} onClick={() => set({ kind: 'all' }, true)}>All your music, with filters →</button>
        </div>
      </section>

      {o && <ByLanguage languages={o.languages} current={params.get('language')} onPick={(language) => set({ kind: 'all', language }, true)} />}

      <div ref={listRef} style={{ scrollMarginTop: 16 }}>
        {kind && o && <OpenPlaylist params={params} set={set} overview={o} />}
      </div>
    </div>
  )
}

function Mine() {
  const { data } = useData(() => api.myPlaylists())
  const nav = useNavigate()
  const [name, setName] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  if (!data) return null
  const create = async () => {
    setErr(null)
    try { nav(`/playlists/mine/${(await api.createPlaylist(name ?? '')).playlist_id}`) } catch (e) { setErr((e as Error).message) }
  }
  return (
    <section className="card" aria-label="Your playlists">
      <div className="spread">
        <h2 style={{ margin: 0 }}>Your playlists</h2>
        {name === null && <button onClick={() => setName('')}>New playlist</button>}
      </div>
      {name !== null && (
        <form className="row" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); void create() }}>
          <input autoFocus aria-label="Name of the playlist" placeholder="Name" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} style={{ flex: 1, minWidth: 160 }} />
          <button className="primary" disabled={!name.trim()}>Create</button>
          <button type="button" className="ghost" onClick={() => setName(null)}>Cancel</button>
        </form>
      )}
      {err && <div className="banner">{err}</div>}
      {data.length === 0 ? (
        <p className="small muted" style={{ margin: '8px 0 0' }}>None yet. Open any list below, an era, a memory or an artist, and press “Save as playlist”.</p>
      ) : (
        <div className="grid grid-3" style={{ marginTop: 12 }}>
          {data.map((p) => (
            <Link key={p.playlist_id} to={`/playlists/mine/${p.playlist_id}`} className="card" style={{ color: 'inherit', background: 'var(--surface-2)', padding: 14 }}>
              <div className="spread" style={{ flexWrap: 'nowrap' }}><strong className="ellipsis">{p.title}</strong><span className="small muted tnum">{fmtInt(p.count)}</span></div>
              {p.preview.map((t) => <div key={t} className="small muted ellipsis">{t}</div>)}
              {p.count === 0 && <div className="small muted">Empty for now</div>}
            </Link>
          ))}
        </div>
      )}
    </section>
  )
}

function OpenPlaylist({ params, set, overview: o }: {
  params: URLSearchParams
  set: (patch: Record<string, string | number | null | undefined>, replace?: boolean) => void
  overview: NonNullable<Awaited<ReturnType<typeof api.playlists>>>
}) {
  const kind = params.get('kind') ?? 'all'
  const [limit, setLimit] = useState(100)
  const q: PlaylistQuery = { limit }
  KEYS.forEach((k) => {
    const v = params.get(k)
    if (v && k !== 'kind') (q as Record<string, string | number>)[k] = k === 'decade' ? Number(v) : v
  })
  const key = params.toString()
  const { limit: _limit, type: genre, ...rest } = q
  const source: ListSource = { type: 'list', kind, genre, ...rest }
  const { data: p, error } = useData(() => api.playlist(kind, q), [key, limit])
  const select = (label: string, k: string, options: [string, string][]) => (
    <select aria-label={label} value={params.get(k) ?? ''} style={{ width: 'auto' }}
            onChange={(e) => set({ [k]: e.target.value || null, ...(k === 'type' ? { sub: null } : {}) })}>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  )
  const subs = o.types.find((t) => t.type === params.get('type'))?.subtypes ?? []
  return (
    <section className="card">
      <div className="spread" style={{ alignItems: 'flex-start' }}>
        <div>
          <h2 style={{ margin: 0 }}>{p?.title ?? '…'}</h2>
          <div className="small muted">{p ? `${p.description} · ${fmtInt(p.count)} songs` : 'Loading…'}</div>
        </div>
        <div className="row">
          {p && p.youtube_ids.length > 0 && (
            <a className="btn primary" href={youtubeQueue(p.youtube_ids)} target="_blank" rel="noreferrer">
              ▶ Play on YouTube ({p.youtube_ids.length})
            </a>
          )}
          {p && p.tracks.length > 0 && <SavePlaylist title={p.title} source={q.sort === 'random' ? undefined : source} trackIds={p.tracks.map((t) => t.track_id)} />}
          <button className="ghost" onClick={() => set({}, true)} aria-label="Close the playlist">✕</button>
        </div>
      </div>
      <div className="filters" style={{ margin: '14px 0' }}>
        {select('Type', 'type', [['', 'Every type'], ...o.types.map((t) => [t.type, t.type] as [string, string])])}
        {subs.length > 0 && select('Sub-type', 'sub', [['', 'Every sub-type'], ...subs.map((s) => [s.style, `${s.style} (${s.tracks})`] as [string, string])])}
        {select('Decade', 'decade', [['', 'Every decade'], ...o.decades.map((d) => [String(d.decade), `${d.decade}s`] as [string, string])])}
        {select('Country', 'country', [['', 'Every country'], ...o.countries.slice(0, 40).map((c) => [c.country, countryName(c.country)] as [string, string])])}
        {o.languages.length > 0 && select('Language', 'language', [['', 'Every language'], ...o.languages.map((l) => [l.language, l.language] as [string, string])])}
        {select('Order', 'sort', SORTS)}
      </div>
      {error && <div className="banner">{error}</div>}
      {p && p.tracks.length === 0 && <div className="empty">No songs match. Try fewer filters.</div>}
      {p && (
        <div className="list">
          {p.tracks.map((t) => (
            <TrackRow key={t.track_id} t={t}
                      right={t.reason ? <span className="small muted ellipsis" style={{ maxWidth: 320 }}>{t.reason}</span> : undefined} />
          ))}
        </div>
      )}
      {p && p.count > p.tracks.length && (
        <div className="row" style={{ justifyContent: 'center', marginTop: 12 }}>
          <button onClick={() => setLimit(limit + 100)}>Show more ({fmtInt(p.count - p.tracks.length)} left)</button>
        </div>
      )}
    </section>
  )
}

function SimilarSearch({ onPick }: { onPick: (p: { track_id?: string; artist?: string }) => void }) {
  const [q, setQ] = useState('')
  const [found, setFound] = useState<Track[]>([])
  useEffect(() => {
    if (q.trim().length < 2) return
    let live = true
    const id = setTimeout(() => api.tracks({ q, limit: 6, sort: 'plays' }).then((r) => live && setFound(r)), 250)
    return () => { live = false; clearTimeout(id) }
  }, [q])
  const shown = q.trim().length < 2 ? [] : found
  const artists = [...new Set(shown.map((t) => t.artist))].slice(0, 3)
  return (
    <section className="card">
      <h2 style={{ marginBottom: 4 }}>Similar to…</h2>
      <p className="small muted" style={{ marginTop: 0 }}>Pick a song or an artist: songs with the same styles, and those you play in the same sessions.</p>
      <input type="search" placeholder="Search a song or an artist" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Song or artist" />
      {shown.length > 0 && (
        <div className="list" style={{ marginTop: 8 }}>
          {artists.map((a) => (
            <button key={`a-${a}`} className="list-item ghost" style={{ justifyContent: 'flex-start', textAlign: 'left' }}
                    onClick={() => { onPick({ artist: a }); setQ('') }}>
              <span className="badge">Artist</span> Like {a}
            </button>
          ))}
          {shown.map((t) => (
            <button key={t.track_id} className="list-item ghost" style={{ justifyContent: 'flex-start', textAlign: 'left' }}
                    onClick={() => { onPick({ track_id: t.track_id }); setQ('') }}>
              <span className="badge">Song</span> <span className="ellipsis">{t.title} <span className="muted">— {t.artist}</span></span>
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

function ByLanguage({ languages, current, onPick }: {
  languages: { language: string; tracks: number }[]; current: string | null; onPick: (language: string) => void
}) {
  const { data: st, reload } = useData(() => api.languages(), [])
  const [err, setErr] = useState<string | null>(null)
  const running = !!st?.job.running
  useEffect(() => {                         // follow the detection while it runs
    if (!running) return
    const id = setInterval(reload, 4000)
    return () => clearInterval(id)
  }, [running, reload])
  const act = async (fn: () => Promise<unknown>) => {
    setErr(null)
    try { await fn() } catch (e) { setErr(String((e as Error).message)) }
  }
  return (
    <section className="card" aria-label="By language">
      <h2 style={{ marginBottom: 4 }}>By language</h2>
      <p className="small muted" style={{ marginTop: 0 }}>
        The language a song is sung in: from your sheet, or detected by Gemini from the artist and title.
        {st && ` ${fmtInt(st.songs_with_language)} songs have one.`}
      </p>
      <div className="row" style={{ gap: 6 }}>
        {languages.map((l) => (
          <button key={l.language} className={current === l.language ? 'primary' : ''} aria-pressed={current === l.language} onClick={() => onPick(l.language)}>
            {l.language} <span className="small" style={{ opacity: 0.7 }}>{fmtInt(l.tracks)}</span>
          </button>
        ))}
        {languages.length === 0 && <span className="small muted">No languages yet.</span>}
      </div>
      {st && (st.to_detect > 0 || running) && (
        <div className="row" style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)', alignItems: 'center' }}>
          {running ? (
            <>
              <span className="small">Detecting… {fmtInt(st.job.done)} of {fmtInt(st.job.total)} songs · {fmtInt(st.job.found)} found</span>
              <button className="ghost" onClick={() => act(api.languagesStop)}>Stop</button>
            </>
          ) : st.key_set ? (
            <>
              <span className="small">{fmtInt(st.to_detect)} songs without a language · about {Math.max(1, Math.ceil(st.requests / 12))} min, {fmtInt(st.requests)} Gemini requests (only artist and title are sent)</span>
              <button className="primary" onClick={() => act(api.languagesStart)}>Detect with Gemini</button>
            </>
          ) : (
            <span className="small">{fmtInt(st.to_detect)} songs without a language. Add your Gemini key in <Link to="/settings">Settings</Link> to detect them.</span>
          )}
          {st.job.last_error && !running && <span className="small" style={{ color: 'var(--love-text)' }}>Last run: {st.job.last_error}</span>}
        </div>
      )}
      {err && <div className="banner">{err}</div>}
    </section>
  )
}
