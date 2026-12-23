import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { PlayButton, useData } from '../components/common'
import { api, type EvolutionYear, type PeriodFacts } from '../lib/api'
import { fmtInt, fmtMonth } from '../lib/format'
import { StatsTabs } from './Stats'

/* Your evolution: every Wrapped fact, year by year, and each year month by month.
   By default every year counts 1 January to today's date, so the year in progress compares fairly. */

const GENRE_COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)']
const RAMP = ['#1E2127', '#17304F', '#1D4675', '#2A62A0', '#4C8DDB', '#9CC4F2']

function Change({ pct }: { pct?: number | null }) {
  if (pct == null) return null
  return <span className="small" style={{ color: 'var(--text-secondary)' }}>{pct >= 0 ? '▲' : '▼'} {Math.abs(pct)} %</span>
}

function Section({ id, title, note, children }: { id: string; title: string; note?: string; children: ReactNode }) {
  return (
    <section id={id} className="card">
      <h2 style={{ marginBottom: note ? 2 : 12 }}>{title}</h2>
      {note && <p className="small muted" style={{ marginTop: 0 }}>{note}</p>}
      {children}
    </section>
  )
}

function Rows({ years, children }: { years: EvolutionYear[]; children: (y: EvolutionYear) => ReactNode }) {
  return (
    <div className="stack" style={{ gap: 8 }}>
      {years.map((y) => (
        <div key={y.year} className="row" style={{ gap: 14, flexWrap: 'nowrap', alignItems: 'center', minHeight: 30 }}>
          <span style={{ width: 44, flex: 'none', fontFamily: 'var(--display)', fontWeight: 600 }}>{y.year}</span>
          <div style={{ flex: 1, minWidth: 0 }}>{children(y)}</div>
        </div>
      ))}
    </div>
  )
}

function Bar({ value, max, color, label }: { value: number; max: number; color: string; label: ReactNode }) {
  return (
    <div className="row" style={{ gap: 10, flexWrap: 'nowrap' }}>
      <div style={{ height: 14, width: `${(70 * value) / Math.max(max, 1)}%`, minWidth: 3, background: color, borderRadius: '0 4px 4px 0' }} />
      <span className="small tnum" style={{ whiteSpace: 'nowrap' }}>{label}</span>
    </div>
  )
}

function Clock({ hours, title }: { hours: number[]; title: string }) {
  const max = Math.max(...hours, 1)
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(24, minmax(0, 1fr))', gap: 2 }} role="img" aria-label={title}>
      {hours.map((n, h) => (
        <div key={h} title={`${h} h: ${fmtInt(n)} plays`}
             style={{ height: 18, borderRadius: 3, background: n ? RAMP[Math.min(5, 1 + Math.floor((4.99 * n) / max))] : RAMP[0] }} />
      ))}
    </div>
  )
}

export default function Evolution() {
  const [sameMonths, setSameMonths] = useState(true)
  const { data, error } = useData(() => api.evolution(sameMonths), [sameMonths])
  const until = data ? new Date(`${data.until}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'long' }) : ''
  const years = data?.years ?? []
  const last = years[years.length - 1]
  const prev = years[years.length - 2]
  // Colour follows the genre, the same in every year
  const genreTotals = new Map<string, number>()
  years.forEach((y) => y.genres.forEach((g) => genreTotals.set(g.genre, (genreTotals.get(g.genre) ?? 0) + g.pct)))
  const genreOrder = [...genreTotals.entries()].sort((a, b) => b[1] - a[1]).map(([g]) => g)
  const genreColor = (g: string) => GENRE_COLORS[genreOrder.indexOf(g)] ?? 'var(--series-8)'
  const maxPlays = Math.max(...years.map((y) => y.plays), 1)
  const maxSongs = Math.max(...years.map((y) => y.songs), 1)
  return (
    <div>
      <div style={{ marginBottom: 16 }}>
        <StatsTabs />
        <div className="spread" style={{ alignItems: 'flex-end' }}>
          <div>
            <h1>Your evolution</h1>
            <p className="muted" style={{ margin: 0 }}>
              Your Wrapped, every year side by side. {sameMonths ? `Each year counts 1 January to ${until}, so ${last?.year ?? 'this year'} compares fairly.` : 'Whole years.'}
            </p>
          </div>
          <div className="segmented" role="group" aria-label="Period">
            <button className={sameMonths ? 'on' : ''} aria-pressed={sameMonths} onClick={() => setSameMonths(true)}>Jan – {until || 'today'}</button>
            <button className={!sameMonths ? 'on' : ''} aria-pressed={!sameMonths} onClick={() => setSameMonths(false)}>Full years</button>
          </div>
        </div>
      </div>
      {error && <div className="banner">{error}</div>}
      {!data ? <div className="empty">Loading…</div> : years.length === 0 ? <div className="card empty">No plays yet.</div> : (
        <div className="stack" style={{ gap: 20 }}>
          {last && (
            <div className="grid grid-stats">
              {([['Plays', 'plays'], ['Hours', 'hours'], ['Different songs', 'songs'], ['Artists', 'artists']] as const).map(([label, k]) => (
                <div key={k} className="card stat">
                  <div className="label">{label} in {last.year}</div>
                  <div className="value">{fmtInt(Math.round(last[k]))}</div>
                  {prev && <div className="row" style={{ gap: 6 }}><Change pct={last[`${k}_change_pct`]} /><span className="small muted">vs {prev.year} ({fmtInt(Math.round(prev[k]))})</span></div>}
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-2">
            <Section id="amount" title="How much you listened" note="Plays per year, with hours and the change from the year before.">
              <Rows years={years}>{(y) => <Bar value={y.plays} max={maxPlays} color="var(--series-1)"
                label={<>{fmtInt(y.plays)} · {fmtInt(Math.round(y.hours))} h <Change pct={y.plays_change_pct} /></>} />}</Rows>
            </Section>
            <Section id="variety" title="How varied" note="Different songs per year, and how many were new to you.">
              <Rows years={years}>{(y) => <Bar value={y.songs} max={maxSongs} color="var(--series-3)"
                label={<>{fmtInt(y.songs)} songs · {y.new_songs_pct} % new · {fmtInt(y.new_artists)} new artists</>} />}</Rows>
            </Section>
          </div>

          <div className="grid grid-2">
            <Section id="artist" title="Your artist of each year" note="Then the next two.">
              <Rows years={years}>{(y) => (
                <div className="ellipsis"><strong>{y.top_artist}</strong> <span className="muted small">{fmtInt(y.top_artist_plays)} · {y.top_artists.slice(1, 3).map((a) => a.artist).join(', ')}</span></div>
              )}</Rows>
            </Section>
            <Section id="song" title="Your song of each year">
              <Rows years={years}>{(y) => y.top_tracks[0] && (
                <div className="row" style={{ gap: 8, flexWrap: 'nowrap' }}>
                  <Link to={`/tracks/${y.top_tracks[0].track_id}`} className="grow ellipsis" style={{ color: 'inherit' }}>
                    {y.top_tracks[0].title} <span className="muted">— {y.top_tracks[0].artist} · {y.top_tracks[0].plays}</span>
                  </Link>
                  <PlayButton track={y.top_tracks[0]} />
                </div>
              )}</Rows>
            </Section>
          </div>

          <Section id="sound" title="Your sound" note="Share of the plays that have a style, four biggest styles per year.">
            <div className="legend" style={{ marginBottom: 12 }}>
              {genreOrder.slice(0, 6).map((g) => <span key={g}><span className="swatch" style={{ background: genreColor(g) }} />{g}</span>)}
              <span><span className="swatch" style={{ background: 'var(--series-8)' }} />Other</span>
            </div>
            <Rows years={years}>{(y) => {
              const rest = 100 - y.genres.reduce((a, g) => a + g.pct, 0)
              return (
                <div className="row" style={{ gap: 12, flexWrap: 'nowrap' }}>
                  <div className="stackbar" style={{ flex: 1 }} role="img" aria-label={y.genres.map((g) => `${g.genre} ${g.pct} %`).join(', ')}>
                    {y.genres.map((g) => <div key={g.genre} title={`${g.genre} ${g.pct} %`} style={{ width: `${g.pct}%`, background: genreColor(g.genre) }} />)}
                    {rest > 0 && <div title={`Other ${rest} %`} style={{ width: `${rest}%`, background: 'var(--series-8)' }} />}
                  </div>
                  <span className="small" style={{ width: 130 }}>{y.genres[0] ? `${y.genres[0].genre} ${y.genres[0].pct} %` : '—'}</span>
                </div>
              )
            }}</Rows>
          </Section>

          <div className="grid grid-2">
            <Section id="clock" title="Your listening clock" note="Plays by hour of the day, 0 h to 23 h. Brighter = more.">
              <Rows years={years}>{(y) => (
                <div className="row" style={{ gap: 12, flexWrap: 'nowrap' }}>
                  <div style={{ flex: 1 }}><Clock hours={y.clock} title={`${y.year}: peak at ${y.peak_hour} h`} /></div>
                  <span className="small" style={{ width: 150 }}>{y.clock_label} · {y.peak_hour} h</span>
                </div>
              )}</Rows>
            </Section>
            <Section id="era" title="Your era" note="The release decade you played most, and its share of dated plays.">
              <Rows years={years}>{(y) => y.decade
                ? <Bar value={y.decade.pct} max={100} color="var(--series-5)" label={<><strong>{y.decade.decade}s</strong> · {y.decade.pct} %</>} />
                : <span className="muted small">No release years</span>}</Rows>
            </Section>
          </div>

          <Section id="months" title="Year by year, month by month" note="Open a year to see each of its months. Months are always whole.">
            <div className="stack" style={{ gap: 8 }}>
              {years.slice().reverse().map((y) => <YearDetail key={y.year} y={y} />)}
            </div>
          </Section>
        </div>
      )}
    </div>
  )
}

const MONTH_COLS = '84px repeat(4, minmax(0, 0.7fr)) minmax(0, 1.4fr) minmax(0, 2fr) minmax(0, 1fr) 64px'

function YearDetail({ y }: { y: EvolutionYear }) {
  const max = Math.max(...y.months.map((m) => m.plays), 1)
  return (
    <details className="card" style={{ padding: '12px 16px', background: 'var(--surface-2)' }}>
      <summary style={{ cursor: 'pointer', display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap', minHeight: 32 }}>
        <span style={{ fontFamily: 'var(--display)', fontWeight: 700, fontSize: '1.2rem' }}>{y.year}</span>
        <span className="tnum">{fmtInt(y.plays)} plays · {fmtInt(Math.round(y.hours))} h</span>
        <span className="muted">{y.top_artist} · {y.top_tracks[0]?.title}</span>
        <span className="muted small">Biggest month: {fmtMonth(y.top_month)}</span>
      </summary>
      <div className="scroll-x" style={{ marginTop: 10 }}>
        <div role="table" aria-label={`${y.year} month by month`} style={{ minWidth: 960 }}>
          <div role="row" className="table-grid head" style={{ gridTemplateColumns: MONTH_COLS }}>
            {['Month', 'Plays', 'Hours', 'Songs', 'New artists', 'Top artist', 'Top song', 'Top style', 'Peak'].map((h, i) =>
              <span key={h} role="columnheader" style={{ textAlign: i > 0 && i < 5 ? 'right' : 'left' }}>{h}</span>)}
          </div>
          {y.months.map((m) => <MonthRow key={m.month} m={m} max={max} />)}
        </div>
      </div>
    </details>
  )
}

function MonthRow({ m, max }: { m: PeriodFacts & { month: string }; max: number }) {
  const t = m.top_tracks[0]
  return (
    <div role="row" className="table-grid" style={{ gridTemplateColumns: MONTH_COLS }}>
      <span role="rowheader">{fmtMonth(m.month)}</span>
      <span role="cell" style={{ textAlign: 'right', background: `linear-gradient(to left, rgba(76,141,219,.28) ${(100 * m.plays) / max}%, transparent 0)`, borderRadius: 4, paddingRight: 4 }}>{fmtInt(m.plays)}</span>
      <span role="cell" style={{ textAlign: 'right' }}>{fmtInt(Math.round(m.hours))}</span>
      <span role="cell" style={{ textAlign: 'right' }}>{fmtInt(m.songs)}</span>
      <span role="cell" style={{ textAlign: 'right' }}>{fmtInt(m.new_artists)}</span>
      <span role="cell" className="ellipsis">{m.top_artist}</span>
      <span role="cell" className="ellipsis">{t ? <Link to={`/tracks/${t.track_id}`}>{t.title}</Link> : '—'} <span className="muted small">{t?.plays}</span></span>
      <span role="cell" className="ellipsis">{m.genres[0]?.genre ?? '—'}</span>
      <span role="cell" className="tnum">{m.peak_hour} h</span>
    </div>
  )
}
