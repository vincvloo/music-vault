import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useData } from '../components/common'
import { api, type WrappedData } from '../lib/api'
import { fmtInt, fmtMonth } from '../lib/format'

/* Vault Wrapped: a year told one fact at a time, like the streaming services do it. */

type Slide = { bg: string; ink: string; kicker: string; big: string; line?: string; foot?: string; list?: { t: string; v: string }[] }

function slides(w: WrappedData): Slide[] {
  const out: Slide[] = []
  const vs = w.vs_last_year_pct
  out.push({ bg: '#101114', ink: 'var(--accent)', kicker: `In ${w.year} you listened for`, big: `${fmtInt(w.hours ?? 0)} hours`,
    line: `${fmtInt(w.plays)} plays.${vs != null ? ` ${Math.abs(vs)} % ${vs >= 0 ? 'more' : 'fewer'} than in ${w.year - 1}.` : ''}`,
    foot: w.top_month ? `Your biggest month: ${fmtMonth(w.top_month)}, ${fmtInt(w.top_month_plays ?? 0)} plays.` : undefined })
  if (w.top_artist)
    out.push({ bg: '#13233A', ink: '#9CC4F2', kicker: 'Your artist of the year', big: w.top_artist,
      line: `${fmtInt(w.top_artist_plays ?? 0)} plays this year.`,
      foot: (w.top_artist_years ?? 0) > 1 ? `Number one in ${w.top_artist_years} of your years.` : undefined })
  if (w.top_tracks?.length)
    out.push({ bg: '#101114', ink: 'var(--accent)', kicker: 'Your songs of the year', big: 'On repeat',
      list: w.top_tracks.map((t) => ({ t: `${t.title} — ${t.artist}`, v: String(t.plays) })) })
  if (w.genres?.length)
    out.push({ bg: '#2A1A10', ink: 'var(--accent)', kicker: 'Your sound', big: `${w.genres[0].genre} ${w.genres[0].pct} %`,
      line: w.genres.length > 1 ? `Then ${w.genres.slice(1).map((g) => `${g.genre} ${g.pct} %`).join(', ')}.` : undefined,
      foot: w.decade ? `${w.decade.pct} % of your dated plays came out in the ${w.decade.decade}s.` : undefined })
  if (w.clock?.peak_hour != null)
    out.push({ bg: '#13233A', ink: '#9CC4F2', kicker: 'Your listening clock', big: w.clock.label,
      line: `Your peak on weekdays: ${w.clock.peak_hour} h to ${w.clock.peak_hour + 1} h.` })
  out.push({ bg: 'var(--love-bg)', ink: 'var(--love)', kicker: 'You kept exploring', big: `${fmtInt(w.new_artists ?? 0)} new artists`,
    line: `${fmtInt(w.songs ?? 0)} different songs, ${w.new_songs_pct ?? 0} % of them new to you.`, foot: 'See you next year.' })
  return out
}

export default function Wrapped() {
  const [thisYear] = useState(() => new Date().getFullYear())
  const year = Number(useParams().year) || thisYear
  const { data: w } = useData(() => api.wrapped(year), [year])
  const [i, setI] = useState(0)
  const nav = useNavigate()
  if (!w) return <div className="empty">Loading…</div>
  if (!w.plays) return (
    <div className="card empty"><h2>No music in {year}</h2><Link to="/">Back to your board</Link></div>
  )
  const all = slides(w)
  const s = all[Math.min(i, all.length - 1)]
  const last = i >= all.length - 1
  return (
    <div style={{ maxWidth: 420, margin: '0 auto' }}>
      <div className="card" style={{ background: s.bg, minHeight: 'min(760px, calc(100vh - 160px))', display: 'flex', flexDirection: 'column', padding: 0, overflow: 'hidden' }}
           aria-live="polite">
        <div style={{ display: 'flex', gap: 4, padding: '16px 16px 0' }}>
          {all.map((_, n) => <div key={n} style={{ flex: 1, height: 3, borderRadius: 2, background: n <= i ? 'var(--text-primary)' : '#3A3E46' }} />)}
        </div>
        <div className="spread" style={{ padding: '4px 8px 0 16px' }}>
          <span style={{ fontFamily: 'var(--display)', fontWeight: 700 }}>Vault Wrapped {w.year}</span>
          <Link to="/" aria-label="Close" className="btn" style={{ border: 0, background: 'transparent', color: 'var(--text-primary)' }}>✕</Link>
        </div>
        <div style={{ flex: 1, padding: '24px 28px', display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 14 }}>
          <div style={{ color: '#C9C6BF' }}>{s.kicker}</div>
          <div style={{ fontFamily: 'var(--display)', fontSize: s.big.length > 12 ? '2.8rem' : '3.6rem', fontWeight: 700, lineHeight: 1.02, letterSpacing: '-0.03em', color: s.ink }}>{s.big}</div>
          {s.line && <div style={{ fontSize: '1.15rem' }}>{s.line}</div>}
          {s.list && (
            <ol style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 10 }}>
              {s.list.map((l, n) => (
                <li key={n} style={{ display: 'grid', gridTemplateColumns: '28px minmax(0, 1fr) auto', gap: 10, alignItems: 'baseline' }}>
                  <span style={{ fontFamily: 'var(--display)', fontWeight: 700, color: s.ink }}>{n + 1}</span>
                  <span>{l.t}</span><span className="tnum" style={{ color: '#C9C6BF' }}>{l.v}</span>
                </li>
              ))}
            </ol>
          )}
          {s.foot && <div style={{ color: '#C9C6BF' }}>{s.foot}</div>}
        </div>
        <div style={{ display: 'flex', gap: 10, padding: '0 20px 24px' }}>
          <button onClick={() => setI(Math.max(0, i - 1))} aria-label="Previous" disabled={i === 0} style={{ width: 56, height: 56, background: 'transparent' }}>‹</button>
          <button className="primary" style={{ flex: 1, height: 56, background: last ? 'var(--accent)' : 'var(--text-primary)', borderColor: 'transparent' }}
                  onClick={() => (last ? nav('/') : setI(i + 1))}>{last ? 'Back to my board' : 'Next'}</button>
        </div>
      </div>
      <p className="small muted" style={{ textAlign: 'center' }}>
        Other years: {[year - 1, year + 1].filter((y) => y <= thisYear).map((y) => <Link key={y} to={`/wrapped/${y}`} style={{ marginLeft: 8 }} onClick={() => setI(0)}>{y}</Link>)}
      </p>
    </div>
  )
}
