import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useData } from '../components/common'
import { api } from '../lib/api'
import { fmtInt } from '../lib/format'

/* Artists that may not be music (YouTube sketches, science, gaming, compilations): the signs found
   for each, and your answer. "Not music" works like "Not music" on a channel in Review. */

const PAGE = 50

export default function NotMusic() {
  const [limit, setLimit] = useState(PAGE)
  const { data, error } = useData(() => api.notMusic({ limit }), [limit])
  const [done, setDone] = useState<string | null>(null)
  const decide = async (key: string, isMusic: boolean) => {
    const r = await api.decideNotMusic(key, isMusic)
    setDone(isMusic ? `${r.artist}: kept as music.`
      : `${r.artist}: ${fmtInt(r.plays_removed)} YouTube plays taken out${r.plays_kept ? `, ${fmtInt(r.plays_kept)} from YouTube Music or Spotify kept` : ''}. Undo in Review → Ignored channels.`)
  }
  return (
    <div className="stack" style={{ gap: 20 }}>
      <div className="page-head">
        <h1>Maybe not music</h1>
        <p className="muted small" style={{ margin: 0 }}>
          Artists with no style that MusicBrainz or Gemini couldn't place, or that Gemini calls a YouTube channel. Many are
          sketches, science, gaming or compilations; some are real music. <strong>Not music</strong> takes their plain-YouTube
          plays out of your stats and ignores their channels from now on (undo in <Link to="/review">Review → Ignored channels</Link>);
          YouTube Music and Spotify plays, love and memories stay. <strong>Music</strong> keeps them and removes them from this list.
        </p>
      </div>
      {error && <div className="banner">{error}</div>}
      {done && <div role="status" className="card" style={{ padding: '8px 16px' }}>{done}</div>}
      {!data ? <div className="empty">Loading…</div> : (
        <div className="card">
          <div className="small muted" style={{ marginBottom: 8 }}>
            {fmtInt(data.count)} artists · {fmtInt(data.plays)} YouTube plays · strongest signs first
            {(data.decided.music || data.decided.not_music) ? ` · answered: ${fmtInt(data.decided.music ?? 0)} music, ${fmtInt(data.decided.not_music ?? 0)} not music` : ''}
          </div>
          {data.rows.length === 0 ? <div className="empty">Nothing suspicious left. More can appear after MusicBrainz or Gemini runs.</div> : (
            <div className="list">
              {data.rows.map((a) => (
                <div key={a.artist_key} className="list-item" style={{ alignItems: 'flex-start', flexWrap: 'wrap' }}>
                  <div className="grow" style={{ minWidth: 240 }}>
                    <div><strong>{a.artist}</strong> <span className="small muted">· {a.songs} {a.songs === 1 ? 'song' : 'songs'} · {fmtInt(a.youtube_plays)} YouTube plays{a.other_plays ? ` · ${fmtInt(a.other_plays)} elsewhere` : ''}{a.loved ? ` · ${a.loved} ♥` : ''}</span></div>
                    <div className="small muted ellipsis">
                      {a.titles.map((t, i) => <span key={t.track_id}>{i > 0 && ' · '}<Link to={`/tracks/${t.track_id}`} style={{ color: 'inherit' }}>{t.title}</Link></span>)}
                    </div>
                    <div className="row" style={{ gap: 4, marginTop: 4 }}>
                      {a.signs.map((s) => <span key={s.sign} className="chip small" style={s.sign === 'ai_not_music' ? { borderColor: 'var(--accent)' } : undefined}>{s.label}</span>)}
                    </div>
                  </div>
                  <div className="row" style={{ gap: 6 }}>
                    <button onClick={() => decide(a.artist_key, true)}>Music</button>
                    <button className="ghost" style={{ color: 'var(--love-text)' }} onClick={() => decide(a.artist_key, false)}>Not music</button>
                  </div>
                </div>
              ))}
            </div>
          )}
          {data.count > data.rows.length && (
            <div className="row" style={{ justifyContent: 'center', marginTop: 12 }}>
              <button onClick={() => setLimit(limit + PAGE)}>Show more ({fmtInt(data.count - data.rows.length)} left)</button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
