import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type MyPlaylist, type PlaylistSource } from '../lib/api'

/** "Save as playlist": name it, and it's in Your playlists. Made from a source, or from these songs. */
export default function SavePlaylist({ title, source, trackIds }: { title: string; source?: PlaylistSource; trackIds?: string[] }) {
  const [name, setName] = useState<string | null>(null)
  const [saved, setSaved] = useState<MyPlaylist | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const save = async () => {
    setBusy(true)
    setErr(null)
    try {
      setSaved(await api.createPlaylist(name ?? '', source ? { source } : { track_ids: trackIds }))
      setName(null)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  if (saved) return <span role="status" className="small">✓ Saved. <Link to={`/playlists/mine/${saved.playlist_id}`}>Open “{saved.title}”</Link></span>
  if (name === null) return <button onClick={() => setName(title)}>Save as playlist</button>
  return (
    <form className="row" onSubmit={(e) => { e.preventDefault(); void save() }}>
      <input autoFocus aria-label="Name of the playlist" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} style={{ width: 200 }} />
      <button className="primary" disabled={busy || !name.trim()}>Save</button>
      <button type="button" className="ghost" onClick={() => setName(null)}>Cancel</button>
      {err && <span className="small" role="alert">{err}</span>}
    </form>
  )
}
