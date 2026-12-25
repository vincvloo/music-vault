import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Columns } from '../components/charts'
import { LaunchButtons, LoveButton, MemorySheet, useData } from '../components/common'
import { StyleChips, StyleEditor } from '../components/StyleEditor'
import AddToPlaylist from '../components/AddToPlaylist'
import Versions from '../components/Versions'
import { api } from '../lib/api'
import { artistLine, artistUrl, countryName, flag, fmtDate, fmtMonth, PLATFORM_LABEL } from '../lib/format'

const ARTIST_SOURCE: Record<string, string> = {
  manual: 'set by you', excel: 'from your Excel sheet', musicbrainz: 'from MusicBrainz', ai: 'AI guess',
  unclassified: 'none yet',
}

export default function TrackDetail() {
  const { id = '' } = useParams()
  const { data: t, error, reload } = useData(() => api.track(id), [id])
  const [sheet, setSheet] = useState(false)
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<'song' | 'artist' | null>(null)
  const { data: styleList, reload: reloadStyles } = useData(() => api.styles(), [])
  const suggestions = styleList?.styles.map((s) => s.style) ?? []
  const done = () => { setEditing(null); reload(); reloadStyles() }

  if (error) return <div className="banner">{error}</div>
  if (!t) return <div className="empty">Loading…</div>

  const love = t.love?.is_loved ? t.love : null
  const sourceLabel: Record<string, string> = { manual: 'by hand', recurrence_proposed: 'from a proposal', excel_import: 'from your Excel sheet' }

  return (
    <div className="stack">
      <div className="page-head spread">
        <div style={{ minWidth: 0 }}>
          <h1 className="ellipsis">{t.title}</h1>
          <div className="muted"><Link to={artistUrl(t.artist)}>{t.artist}</Link>{artistLine(t).slice(t.artist.length)}{t.album ? ` · ${t.album}` : ''}{t.release_year ? ` · released ${t.release_year}` : ''}</div>
          {Object.keys(t.tags).length > 0 && (
            <div className="row" style={{ flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
              {(['language', 'playlist', 'chords'] as const).flatMap((kind) => (t.tags[kind] ?? []).map((v) => (
                <Link key={kind + v} to={`/tracks?tag=${encodeURIComponent(`${kind}:${v}`)}`} className="chip"
                      title={`All tracks with ${kind} “${v}”`}>
                  {kind === 'language' ? '🗣 ' : kind === 'playlist' ? '♫ ' : '🎸 '}{v}
                </Link>
              )))}
            </div>
          )}
        </div>
        <div className="row">
          <LoveButton trackId={t.track_id} loved={!!t.loved} />
          <button onClick={() => setAdding(true)}>+ Playlist</button>
          <button className="primary" onClick={() => setSheet(true)}>✎ Add memory</button>
        </div>
      </div>

      <div className="card">
        <h2>Play</h2>
        <LaunchButtons track={t} />
        <div className="row" style={{ marginTop: 10 }}>
          <Link className="btn" to={`/playlists?kind=similar&track_id=${encodeURIComponent(t.track_id)}`}>Songs like this one</Link>
          <Link className="btn" to={`/playlists?kind=similar&artist=${encodeURIComponent(t.artist)}`}>Like {t.artist}</Link>
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h2>Listening</h2>
          <p style={{ margin: '0 0 6px' }}><strong>{t.plays.n.toLocaleString()}</strong> plays · first {fmtDate(t.plays.first)} · last {fmtDate(t.plays.last)}</p>
          <p className="small muted" style={{ margin: 0 }}>{t.by_platform.map((p) => `${PLATFORM_LABEL[p.platform] ?? p.platform}: ${p.plays}`).join(' · ') || 'No plays recorded.'}</p>
          {love && (
            <p className="small" style={{ marginTop: 10 }}>
              <span className="heart">♥</span> Loved {sourceLabel[love.source_of_love] ?? love.source_of_love} on {fmtDate(love.loved_at_utc)}
              {love.legacy_appearance_count != null && ` · ${love.legacy_appearance_count} appearances`}
              {love.legacy_diff_years != null && ` · ${love.legacy_diff_years} years (Excel)`}
            </p>
          )}
          {t.proposal?.status === 'stats_only' && !love && <p className="small muted">Kept in stats only — won't be proposed again.</p>}
        </div>
        <div className="card stack" style={{ gap: 12 }}>
          <div className="spread">
            <h2 style={{ margin: 0 }}>Styles</h2>
            <Link className="small" to="/styles">Genres & styles →</Link>
          </div>
          {t.genres.length > 0 && (
            <div className="chips">
              {t.genres.map((g, i) => (
                <Link key={g} className={`chip${i === 0 ? ' genre-chip' : ''}`} to={`/tracks?genre=${encodeURIComponent(g)}`}
                      title={i === 0 ? 'Main genre' : 'Genre'}>{g}</Link>
              ))}
            </div>
          )}

          {t.style_proposal && (
            <div className="banner stack" style={{ gap: 6, margin: 0 }}>
              <div className="small">MusicBrainz lists other styles for this song than for its artist:</div>
              <StyleChips styles={t.style_proposal} />
              <div className="row">
                <button className="primary" onClick={async () => { await api.decideStyleSuggestion(t.track_id, true); done() }}>Use for this song</button>
                <button className="ghost" onClick={async () => { await api.decideStyleSuggestion(t.track_id, false); done() }}>Keep the artist’s</button>
              </div>
            </div>
          )}
          <div>
            <div className="small muted" style={{ marginBottom: 4 }}>This song</div>
            {editing === 'song' ? (
              <StyleEditor initial={t.styles.map((s) => s.style)} suggestions={suggestions} saveLabel="Save for this song"
                           onCancel={() => setEditing(null)}
                           onSave={async (list) => { await api.setTrackStyles(t.track_id, list); done() }} />
            ) : (
              <>
                <StyleChips styles={t.styles} />
                <div className="row small" style={{ marginTop: 6 }}>
                  <span className="muted grow">{t.own_styles ? 'Set for this song only.' : 'Same as the artist.'}</span>
                  <button className="ghost" onClick={() => setEditing('song')}>{t.own_styles ? 'Edit' : 'Set for this song only'}</button>
                  {t.own_styles && <button className="ghost" onClick={async () => { await api.setTrackStyles(t.track_id, []); done() }}>Use the artist’s</button>}
                </div>
              </>
            )}
          </div>

          <div>
            <div className="small muted" style={{ marginBottom: 4 }}>
              Artist · {t.artist} · {ARTIST_SOURCE[t.artist_styles.source] ?? t.artist_styles.source}
            </div>
            {editing === 'artist' ? (
              <StyleEditor initial={t.artist_styles.styles.map((s) => s.style)} suggestions={suggestions}
                           saveLabel={`Save for all songs of ${t.artist}`} onCancel={() => setEditing(null)}
                           onSave={async (list) => { await api.setArtistStyles(t.artist, list); done() }} />
            ) : (
              <>
                <StyleChips styles={t.artist_styles.styles} />
                <div className="row small" style={{ marginTop: 6 }}>
                  <span className="grow" />
                  <button className="ghost" onClick={() => setEditing('artist')}>Edit artist styles</button>
                  {t.artist_styles.source === 'manual' && (
                    <button className="ghost" onClick={async () => { await api.setArtistStyles(t.artist, []); done() }}>Back to automatic</button>
                  )}
                </div>
                {t.artist_styles.source === 'manual' && t.artist_styles.automatic.length > 0 && (
                  <div className="small muted">{ARTIST_SOURCE[t.artist_styles.automatic_source]}: {t.artist_styles.automatic.map((s) => s.style).join(' · ')}</div>
                )}
              </>
            )}
          </div>
          {t.country && <p className="small" style={{ margin: 0 }}>Artist from {flag(t.country)} {countryName(t.country)}</p>}
        </div>
      </div>

      <Versions key={t.track_id} track={t} />

      {t.by_month.length > 0 && (
        <div className="card">
          <h2>Plays per month</h2>
          <Columns series={['Plays']} height={140} data={t.by_month.map((m) => ({ label: fmtMonth(m.month), values: [m.plays] }))} />
        </div>
      )}

      <div className="card">
        <h2>Memories</h2>
        {t.memories.length === 0 ? (
          <p className="muted small">No memories yet. <button className="ghost" onClick={() => setSheet(true)}>Add one</button></p>
        ) : (
          <div className="list">
            {t.memories.map((m) => (
              <Link key={m.memory_id} to={`/memories/${m.memory_id}`} className="list-item" style={{ color: 'inherit' }}>
                <span className="grow">
                  <div>{m.title}</div>
                  <div className="small muted">{[m.period_label, m.place, m.people.join(', ')].filter(Boolean).join(' · ')}</div>
                </span>
              </Link>
            ))}
          </div>
        )}
      </div>
      {adding && <AddToPlaylist track={t} onClose={() => setAdding(false)} />}
      {sheet && <MemorySheet track={t} onClose={() => setSheet(false)} />}
    </div>
  )
}
