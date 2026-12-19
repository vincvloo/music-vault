import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Columns } from '../components/charts'
import { LaunchButtons, LoveButton, MemorySheet, useData } from '../components/common'
import { api } from '../lib/api'
import { fmtDate, fmtMonth, PLATFORM_LABEL } from '../lib/format'

const STYLE_SOURCE: Record<string, string> = {
  excel: 'your Excel sheet (artist style)', manual: 'set by you', unclassified: 'not classified yet',
}

export default function TrackDetail() {
  const { id = '' } = useParams()
  const { data: t, error } = useData(() => api.track(id), [id])
  const [sheet, setSheet] = useState(false)
  const [style, setStyle] = useState<string | null>(null)

  if (error) return <div className="banner">{error}</div>
  if (!t) return <div className="empty">Loading…</div>

  const love = t.love?.is_loved ? t.love : null
  const sourceLabel: Record<string, string> = { manual: 'by hand', recurrence_proposed: 'from a proposal', excel_import: 'from your Excel sheet' }

  return (
    <div className="stack">
      <div className="page-head spread">
        <div style={{ minWidth: 0 }}>
          <h1 className="ellipsis">{t.title}</h1>
          <div className="muted">{t.artist}{t.album ? ` · ${t.album}` : ''}{t.release_year ? ` · released ${t.release_year}` : ''}</div>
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
          <button className="primary" onClick={() => setSheet(true)}>✎ Add memory</button>
        </div>
      </div>

      <div className="card">
        <h2>Play</h2>
        <LaunchButtons track={t} />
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
        <div className="card">
          <h2>Style</h2>
          <div className="row">
            <input placeholder="e.g. Indie rock" defaultValue={t.primary_style ?? ''} onChange={(e) => setStyle(e.target.value)} style={{ flex: 1 }} />
            <button disabled={style === null} onClick={async () => { await api.patchTrack(t.track_id, { primary_style: style || null }); setStyle(null) }}>Save</button>
          </div>
          {t.secondary_styles.length > 0 && <p className="small" style={{ margin: '8px 0 0' }}>Also: {t.secondary_styles.join(' · ')}</p>}
          <p className="small muted">Source: {STYLE_SOURCE[t.style_source ?? ''] ?? t.style_source}. A style you set by hand is never overwritten.</p>
        </div>
      </div>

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
      {sheet && <MemorySheet track={t} onClose={() => setSheet(false)} />}
    </div>
  )
}
