import { useState } from 'react'
import { api, type Track } from '../lib/api'
import { useData } from './common'

/** Which of your playlists hold this song: tap to add or take out, or start a new one. */
export default function AddToPlaylist({ track, onClose }: { track: Track; onClose: () => void }) {
  const { data } = useData(() => api.myPlaylists(track.track_id), [track.track_id])
  const [name, setName] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const act = async (fn: () => Promise<unknown>) => {
    setErr(null)
    try { await fn() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" role="dialog" aria-label="Add to a playlist" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.key === 'Escape' && onClose()}>
        <div className="spread"><h2 style={{ margin: 0 }}>Add to a playlist</h2><button className="ghost" onClick={onClose}>Done</button></div>
        <p className="small muted" style={{ marginTop: 4 }}>{track.title} — {track.artist}</p>
        <form className="row" style={{ flexWrap: 'nowrap' }} onSubmit={(e) => { e.preventDefault(); void act(async () => { await api.createPlaylist(name, { track_ids: [track.track_id] }); setName('') }) }}>
          <input autoFocus aria-label="New playlist" placeholder="New playlist" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
          <button className="primary" disabled={!name.trim()}>Create</button>
        </form>
        {err && <div className="banner" style={{ marginTop: 8 }}>{err}</div>}
        <div className="stack" style={{ gap: 6, marginTop: 12 }}>
          {data?.map((p) => (
            <button key={p.playlist_id} className="library-item" aria-pressed={p.has}
                    onClick={() => act(() => (p.has ? api.removeFromPlaylist(p.playlist_id, track.track_id) : api.addToPlaylist(p.playlist_id, track.track_id)))}>
              <span className="check">{p.has ? '✓' : ''}</span><span className="ellipsis">{p.title}</span><span className="small muted tnum">{p.count}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
