import { Link } from 'react-router-dom'
import type { PlayedTrack } from '../lib/api'
import { PlayButton } from './common'

type Song = Omit<PlayedTrack, 'track_id'> & { track_id: string | null }

/** A short list of songs with their plays. Without a track_id the song is no longer in the vault: only its name is left. */
export default function SongList({ tracks }: { tracks: Song[] }) {
  return (
    <div className="list">
      {tracks.map((t, i) => {
        const name = <>{t.title} <span className="muted">— {t.artist}</span></>
        return (
          <div key={t.track_id ?? i} className="list-item" style={{ padding: '4px 0', gap: 8 }}>
            {t.track_id ? <Link to={`/tracks/${t.track_id}`} className="grow ellipsis" style={{ color: 'inherit' }}>{name}</Link> : <span className="grow ellipsis">{name}</span>}
            <span className="small muted tnum">{t.plays}</span>
            {t.track_id && <PlayButton track={t} />}
          </div>
        )
      })}
    </div>
  )
}
