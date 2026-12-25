import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { PlayButton, useData } from '../components/common'
import { api, type Track } from '../lib/api'
import { artistLine, fmtInt } from '../lib/format'
import { youtubeQueue } from '../lib/launcher'

/* One playlist you keep: play it, reorder it, add and take out songs. */

const CHUNK = 50     // YouTube takes 50 videos at a time

export default function MyPlaylist() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const { data: p, error } = useData(() => api.myPlaylist(id), [id])
  const [name, setName] = useState<string | null>(null)
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  if (error) return <div className="banner">{error}</div>
  if (!p) return <div className="empty">Loading…</div>
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setErr(null)
    try { await fn() } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const ids = p.tracks.map((t) => t.track_id)
  const order = (next: string[]) => act(() => api.patchPlaylist(id, { track_ids: next }))
  const move = (i: number, to: number) => { const next = [...ids]; next.splice(to, 0, ...next.splice(i, 1)); return order(next) }
  const shuffle = () => {
    const next = [...ids]
    for (let i = next.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [next[i], next[j]] = [next[j], next[i]] }
    return order(next)
  }
  const videos = p.tracks.flatMap((t) => (t.youtube_video_id ? [t.youtube_video_id] : []))
  const spotify = p.tracks.flatMap((t) => (t.spotify_uri ? [`https://open.spotify.com/track/${t.spotify_uri.split(':').pop()}`] : []))
  const parts = Array.from({ length: Math.ceil(videos.length / CHUNK) }, (_, i) => videos.slice(i * CHUNK, (i + 1) * CHUNK))

  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <div>
        <Link to="/playlists" className="small">← Playlists</Link>
        {name === null ? (
          <div className="spread">
            <h1 style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{p.title}</h1>
            <div className="row">
              <button className="ghost" onClick={() => setName(p.title)}>Rename</button>
              <button className="ghost" onClick={() => setConfirm(true)}>Delete</button>
            </div>
          </div>
        ) : (
          <form className="row" onSubmit={(e) => { e.preventDefault(); void act(async () => { await api.patchPlaylist(id, { title: name }); setName(null) }) }}>
            <input autoFocus aria-label="Name of the playlist" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} style={{ maxWidth: 420 }} />
            <button className="primary" disabled={!name.trim()}>Save</button>
            <button type="button" className="ghost" onClick={() => setName(null)}>Cancel</button>
          </form>
        )}
        <p className="muted" style={{ margin: 0 }}>{fmtInt(p.tracks.length)} {p.tracks.length === 1 ? 'song' : 'songs'}</p>
      </div>
      {confirm && (
        <div className="banner row" role="alertdialog" aria-label="Confirm deletion" style={{ margin: 0 }}>
          <span style={{ flex: 1 }}>Delete “{p.title}”? Its songs stay in your vault.</span>
          <button className="primary" onClick={() => act(async () => { nav('/playlists'); await api.deletePlaylist(id) })}>Delete</button>
          <button className="ghost" onClick={() => setConfirm(false)}>Cancel</button>
        </div>
      )}
      {err && <div className="banner" role="alert" style={{ margin: 0 }}>{err}</div>}
      {p.tracks.length > 0 && (
        <div>
          <div className="row">
            {parts.map((part, i) => (
              <a key={i} className={`btn${i === 0 ? ' primary' : ''}`} href={youtubeQueue(part)} target="_blank" rel="noreferrer">
                ▶ Play on YouTube{parts.length > 1 && ` ${i * CHUNK + 1}–${i * CHUNK + part.length}`}
              </a>
            ))}
            {spotify.length > 0 && navigator.clipboard && (
              <button onClick={() => act(async () => { await navigator.clipboard.writeText(spotify.join('\n')); setCopied(true) })}>{copied ? '✓ Copied' : 'Copy for Spotify'}</button>
            )}
            <button disabled={busy || ids.length < 2} onClick={shuffle}>Shuffle</button>
          </div>
          {copied && <p className="small muted" role="status" style={{ margin: '8px 0 0' }}>In Spotify on your PC, open a playlist and press Ctrl+V: its {fmtInt(spotify.length)} songs are added.</p>}
          {videos.length < p.tracks.length && <p className="small muted" style={{ margin: '8px 0 0' }}>Songs without a known YouTube video, left out of the queue: {fmtInt(p.tracks.length - videos.length)}. ▶ on their line searches for them.</p>}
        </div>
      )}
      <div className="card">
        {p.tracks.length === 0 ? <div className="empty">Empty for now. Add songs below.</div> : (
          <ol className="list" style={{ margin: 0, padding: 0, listStyle: 'none' }}>
            {p.tracks.map((t, i) => (
              <li key={t.track_id} className="list-item" style={{ gap: 4 }}>
                <span className="small muted tnum" style={{ width: 26, flex: 'none' }}>{i + 1}</span>
                <Link to={`/tracks/${t.track_id}`} className="grow" style={{ color: 'inherit' }}>
                  <div className="ellipsis">{t.loved ? <span className="heart">♥ </span> : null}{t.title}</div>
                  <div className="ellipsis small muted">{artistLine(t)}</div>
                </Link>
                <button className="ghost" style={{ padding: '8px' }} disabled={busy || i === 0} aria-label={`Move ${t.title} up`} onClick={() => move(i, i - 1)}>↑</button>
                <button className="ghost" style={{ padding: '8px' }} disabled={busy || i === ids.length - 1} aria-label={`Move ${t.title} down`} onClick={() => move(i, i + 1)}>↓</button>
                <button className="ghost" style={{ padding: '8px' }} disabled={busy} aria-label={`Take ${t.title} out`} onClick={() => act(() => api.removeFromPlaylist(id, t.track_id))}>✕</button>
                <PlayButton track={t} />
              </li>
            ))}
          </ol>
        )}
      </div>
      <AddSongs has={ids} onAdd={(t) => act(() => api.addToPlaylist(id, t))} />
    </div>
  )
}

function AddSongs({ has, onAdd }: { has: string[]; onAdd: (id: string) => void }) {
  const [q, setQ] = useState('')
  const [found, setFound] = useState<Track[]>([])
  useEffect(() => {
    if (q.trim().length < 2) return
    let live = true
    const id = setTimeout(() => api.search(q).then((r) => live && setFound(r.tracks)).catch(() => {}), 200)
    return () => { live = false; clearTimeout(id) }
  }, [q])
  return (
    <section className="card">
      <h2>Add songs</h2>
      <input type="search" aria-label="Search a song to add" placeholder="Search a song" value={q} onChange={(e) => setQ(e.target.value)} />
      {q.trim().length >= 2 && (
        <div className="list" style={{ marginTop: 8 }}>
          {found.length === 0 && <div className="small muted">No song found.</div>}
          {found.map((t) => (
            <div key={t.track_id} className="list-item">
              <span className="grow ellipsis">{t.title} <span className="muted">— {t.artist}</span></span>
              {has.includes(t.track_id) ? <span className="small muted">✓ In it</span> : <button onClick={() => onAdd(t.track_id)}>Add</button>}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
