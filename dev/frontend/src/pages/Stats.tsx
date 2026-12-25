import { useState } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { Columns, GridHeat, HBars, Heatmap, LoveMatrix } from '../components/charts'
import { TrackRow, useData } from '../components/common'
import { api, type Dashboard } from '../lib/api'
import { artistUrl, countryName, fmtDate, fmtInt, fmtMonth, PLATFORM_LABEL } from '../lib/format'

/* ------------------------------------------------------------------ shared filters */
type Range = 'month' | 'year' | '12m' | 'all' | 'custom'

function rangeBounds(range: Range, from: string, to: string): { start?: string; end?: string } {
  const now = new Date()
  const iso = (d: Date) => d.toISOString().replace(/\.\d{3}Z$/, 'Z')
  if (range === 'month') return { start: iso(new Date(now.getFullYear(), now.getMonth(), 1)) }
  if (range === 'year') return { start: iso(new Date(now.getFullYear(), 0, 1)) }
  if (range === '12m') return { start: iso(new Date(now.getFullYear() - 1, now.getMonth() + 1, 1)) }
  if (range === 'custom')
    return {
      start: from ? iso(new Date(`${from}T00:00:00`)) : undefined,
      end: to ? iso(new Date(new Date(`${to}T00:00:00`).getTime() + 86_400_000)) : undefined,
    }
  return {}
}

const RANGE_LABEL: Record<Range, string> = { all: 'All time', month: 'This month', year: 'This year', '12m': 'Last 12 months', custom: 'Custom dates' }

// The filters live in the URL-less module state so How and What share them while you switch tabs.
const remembered = { scope: 'all' as 'all' | 'love', range: 'all' as Range, platform: '', account: '', from: '', to: '' }

function useStats() {
  const [f, setF] = useState(remembered)
  const set = (patch: Partial<typeof remembered>) => { Object.assign(remembered, patch); setF({ ...remembered }) }
  const { data: accounts } = useData(() => api.accounts(), [])
  const bounds = rangeBounds(f.range, f.from, f.to)
  const { data, error } = useData(() => api.dashboard({ scope: f.scope, platform: f.platform, account: f.account, ...bounds }),
    [f.scope, f.range, f.platform, f.account, f.from, f.to])
  const summary = [f.scope === 'love' ? 'Favourites only' : 'All history', RANGE_LABEL[f.range],
    f.platform ? PLATFORM_LABEL[f.platform] : 'all platforms', f.account || (accounts && accounts.length > 1 ? 'all accounts' : '')]
    .filter(Boolean).join(' · ')
  const bar = (sections: [string, string][]) => (
    <div className="filterbar">
      <div className="filters">
        <div className="segmented" role="group" aria-label="Scope">
          <button className={f.scope === 'all' ? 'on' : ''} aria-pressed={f.scope === 'all'} onClick={() => set({ scope: 'all' })}>All history</button>
          <button className={f.scope === 'love' ? 'on' : ''} aria-pressed={f.scope === 'love'} onClick={() => set({ scope: 'love' })}>♥ Favourites</button>
        </div>
        <select value={f.range} onChange={(e) => set({ range: e.target.value as Range })} aria-label="Period" style={{ width: 'auto' }}>
          {(Object.keys(RANGE_LABEL) as Range[]).map((r) => <option key={r} value={r}>{r === 'custom' ? 'Custom…' : RANGE_LABEL[r]}</option>)}
        </select>
        {f.range === 'custom' && (
          <>
            <input type="date" value={f.from} onChange={(e) => set({ from: e.target.value })} style={{ width: 'auto' }} aria-label="From" />
            <input type="date" value={f.to} onChange={(e) => set({ to: e.target.value })} style={{ width: 'auto' }} aria-label="To" />
          </>
        )}
        <select value={f.platform} onChange={(e) => set({ platform: e.target.value })} aria-label="Platform" style={{ width: 'auto' }}>
          <option value="">All platforms</option>
          <option value="spotify">Spotify</option>
          <option value="youtube_music">YouTube Music</option>
          <option value="youtube">YouTube</option>
        </select>
        {accounts && accounts.length > 1 && (
          <select value={f.account} onChange={(e) => set({ account: e.target.value })} aria-label="Account" style={{ width: 'auto' }}>
            <option value="">All accounts</option>
            {accounts.map((a) => <option key={a.account} value={a.account}>{a.account}</option>)}
          </select>
        )}
        <nav className="sections" aria-label="Sections">
          {sections.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}
        </nav>
      </div>
    </div>
  )
  return { data, error, bar, summary }
}

export function StatsTabs() {
  return (
    <div className="subtabs">
      <NavLink to="/stats" end>How you listen</NavLink>
      <NavLink to="/stats/what">What you listen to</NavLink>
      <NavLink to="/stats/year">Your year</NavLink>
      <NavLink to="/stats/evolution">Your evolution</NavLink>
      <NavLink to="/stats/eras">Your eras</NavLink>
    </div>
  )
}

function Head({ title, summary }: { title: string; summary: string }) {
  return (
    <div style={{ marginBottom: 16 }}>
      <StatsTabs />
      <h1>{title}</h1>
      <p className="muted" style={{ margin: 0 }}>{summary}</p>
    </div>
  )
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="card stat">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {note && <div className="small muted">{note}</div>}
    </div>
  )
}

function Empty() {
  return (
    <div className="card empty">
      <h2>Nothing here yet</h2>
      <p>Import your YouTube Takeout, Spotify export or Excel sheet, or widen the filters.</p>
      <Link to="/imports" className="btn primary">Go to Import</Link>
    </div>
  )
}

function Toggle<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map(([v, l]) => <button key={v} className={value === v ? 'on' : ''} aria-pressed={value === v} onClick={() => onChange(v)}>{l}</button>)}
    </div>
  )
}

const pct = (n: number, of: number) => (of ? Math.round((100 * n) / of) : 0)

/* ------------------------------------------------------------------ How you listen */
export function StatsHow() {
  const { data: d, error, bar, summary } = useStats()
  const { data: sync } = useData(() => api.sync())
  const [measure, setMeasure] = useState<'plays' | 'hours'>('plays')
  return (
    <div>
      <Head title="How you listen" summary={`How much, when, where and in what kind of sessions · ${summary}`} />
      {bar([['time', 'Over time'], ['when', 'When'], ['where', 'Where'], ['habits', 'Habits']])}
      {sync?.warnings.map((w) => <div key={w} className="banner">⚠ {w}</div>)}
      {error && <div className="banner">{error}</div>}
      {!d ? <div className="empty">Loading…</div> : d.overview.plays === 0 ? <Empty /> : (
        <div className="stack" style={{ gap: 20 }}>
          <div className="grid grid-stats">
            <Stat label="Plays" value={fmtInt(d.overview.plays)} />
            <Stat label="Hours listened" value={d.overview.hours ? fmtInt(Math.round(d.overview.hours)) : '—'}
                  note={d.overview.hours_estimated ? 'YouTube time estimated' : undefined} />
            <Stat label="Per day" value={`${d.days.hours_per_day.toLocaleString(undefined, { maximumFractionDigits: 1 })} h`} note="average over the period" />
            <Stat label="Days with music" value={fmtInt(d.days.days)} note={`of ${fmtInt(d.days.span_days)} days`} />
            <Stat label="Longest streak" value={`${d.days.longest_streak} days`} note={d.days.current_streak ? `now: ${d.days.current_streak} days` : 'music every day'} />
            <Stat label="Sessions" value={fmtInt(d.sessions.count)} note={`${d.sessions.avg_plays} songs each`} />
          </div>

          <section id="time" className="grid grid-2">
            <PerYear d={d} measure={measure} setMeasure={setMeasure} />
            <div className="card">
              <h2>Per month</h2>
              <Columns series={[measure === 'plays' ? 'Plays' : 'Hours']} unit={measure === 'plays' ? 'plays' : 'h'}
                       data={d.overview.by_month.map((m) => ({ label: fmtMonth(m.month), values: [measure === 'plays' ? m.plays : m.hours] }))} />
            </div>
          </section>

          <section id="when" className="card">
            <div className="spread"><h2 style={{ margin: 0 }}>When you listen</h2><span className="small muted">Plays by day and hour, your time zone</span></div>
            <div style={{ marginTop: 12 }}><Heatmap grid={d.heatmap} /></div>
            <WhenFacts grid={d.heatmap} />
          </section>

          <section id="where" className="grid grid-2">
            <div className="card">
              <h2>Where you listen</h2>
              <HBars items={Object.entries(d.where.platforms).sort((a, b) => b[1] - a[1]).map(([p, n]) => ({ label: `${PLATFORM_LABEL[p] ?? p} · ${pct(n, d.overview.plays)} %`, value: n }))} />
              {Object.keys(d.where.devices).some((k) => k !== 'unknown') && (
                <>
                  <h3 style={{ marginTop: 18 }}>Spotify devices</h3>
                  <HBars items={Object.entries(d.where.devices).sort((a, b) => b[1] - a[1]).map(([p, n]) => ({ label: p === 'unknown' ? 'not known' : p, value: n }))} />
                </>
              )}
            </div>
            <div className="card">
              <h2>Sessions</h2>
              <p className="small muted" style={{ marginTop: -6 }}>Plays less than 20 minutes apart count as one session.</p>
              <div className="big">{fmtInt(d.sessions.count)}</div>
              <p className="muted" style={{ margin: 0 }}>sessions, {d.sessions.avg_plays} songs on average</p>
              {d.sessions.longest_start && <p>Longest: <strong>{d.sessions.longest_plays} songs</strong> in a row, {fmtDate(d.sessions.longest_start)}</p>}
            </div>
          </section>

          <section id="habits" className="grid grid-2">
            <div className="card">
              <h2>Comebacks</h2>
              <p className="small muted" style={{ marginTop: -6 }}>Songs you came back to after a year or more.</p>
              {d.comebacks.length === 0 ? <div className="empty small">None yet.</div> : (
                <div className="list">
                  {d.comebacks.map((c) => (
                    <Link key={c.track_id + c.returned_at} to={`/tracks/${c.track_id}`} className="list-item" style={{ color: 'inherit' }}>
                      <span className="grow ellipsis">{c.title} <span className="muted">— {c.artist}</span></span>
                      <span className="small muted tnum">{(c.gap_days / 365).toFixed(1)} yrs · {fmtDate(c.returned_at)}</span>
                    </Link>
                  ))}
                </div>
              )}
            </div>
            <div className="card">
              <h2>Phases</h2>
              <p className="small muted" style={{ marginTop: -6 }}>More than 10 plays in a month, then silence for 6 months.</p>
              {d.phase_decay.length === 0 ? <div className="empty small">None yet.</div> : (
                <div className="list">
                  {d.phase_decay.map((p) => (
                    <Link key={p.track_id + p.month} to={`/tracks/${p.track_id}`} className="list-item" style={{ color: 'inherit' }}>
                      <span className="grow ellipsis">{p.title} <span className="muted">— {p.artist}</span></span>
                      <span className="small muted tnum">{p.plays} plays in {fmtMonth(p.month)}</span>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </section>
          <p className="muted">Next: <Link to="/stats/what">what you listen to →</Link></p>
        </div>
      )}
    </div>
  )
}

function PerYear({ d, measure, setMeasure }: { d: Dashboard; measure: 'plays' | 'hours'; setMeasure: (m: 'plays' | 'hours') => void }) {
  const years = new Map<string, { plays: number; hours: number }>()
  d.overview.by_month.forEach((m) => {
    const y = years.get(m.month.slice(0, 4)) ?? { plays: 0, hours: 0 }
    years.set(m.month.slice(0, 4), { plays: y.plays + m.plays, hours: y.hours + m.hours })
  })
  return (
    <div className="card">
      <div className="spread" style={{ marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>Per year</h2>
        <Toggle label="Measure" value={measure} onChange={setMeasure} options={[['plays', 'Plays'], ['hours', 'Hours']]} />
      </div>
      <Columns series={[measure === 'plays' ? 'Plays' : 'Hours']} unit={measure === 'plays' ? 'plays' : 'h'}
               data={[...years.entries()].map(([y, v]) => ({ label: y, values: [measure === 'plays' ? v.plays : Math.round(v.hours)] }))} />
    </div>
  )
}

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

function WhenFacts({ grid }: { grid: number[][] }) {
  const dayTotals = grid.map((r) => r.reduce((a, b) => a + b, 0))
  const hourTotals = Array.from({ length: 24 }, (_, h) => grid.reduce((a, r) => a + r[h], 0))
  const peak = hourTotals.indexOf(Math.max(...hourTotals))
  const quiet = dayTotals.indexOf(Math.min(...dayTotals))
  const busy = dayTotals.indexOf(Math.max(...dayTotals))
  const part = (h: number) => (h < 5 || h >= 22 ? 'night' : h < 12 ? 'morning' : h < 18 ? 'afternoon' : 'evening')
  const all = hourTotals.reduce((a, b) => a + b, 0)
  const parts = ['morning', 'afternoon', 'evening', 'night'].map((p) => [p, hourTotals.reduce((a, n, h) => a + (part(h) === p ? n : 0), 0)] as const)
  return (
    <div className="row" style={{ gap: 24, marginTop: 14 }}>
      <span>Peak hour: <strong>{peak} h</strong></span>
      <span>Busiest day: <strong>{DAYS[busy]}</strong> ({fmtInt(dayTotals[busy])})</span>
      <span>Quietest day: <strong>{DAYS[quiet]}</strong> ({fmtInt(dayTotals[quiet])})</span>
      <span className="muted">{parts.map(([p, n]) => `${p} ${pct(n, all)} %`).join(' · ')}</span>
    </div>
  )
}

/* ------------------------------------------------------------------ What you listen to */
const GENRE_SLOTS = 6
const GENRE_COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)', 'var(--series-8)']

export function StatsWhat() {
  const { data: d, error, bar, summary } = useStats()
  const { data: sync } = useData(() => api.sync())
  const nav = useNavigate()
  return (
    <div>
      <Head title="What you listen to" summary={`How many different songs, artists, styles, countries and eras · ${summary}`} />
      {bar([['variety', 'Variety'], ['top', 'Top'], ['styles', 'Styles'], ['countries', 'Countries'], ['eras', 'Eras'], ['love', 'Love'], ['years', 'Year by year']])}
      {error && <div className="banner">{error}</div>}
      {!d ? <div className="empty">Loading…</div> : d.overview.plays === 0 ? <Empty /> : (
        <div className="stack" style={{ gap: 20 }}>
          <div className="grid grid-stats">
            <Stat label="Different songs" value={fmtInt(d.variety.songs)} />
            <Stat label="Artists" value={fmtInt(d.variety.artists)} note="featured ones included" />
            <Stat label="Countries" value={fmtInt(d.variety.countries)} note="of the artists" />
            <Stat label="Genres" value={fmtInt(d.variety.genres)} note="plus Other" />
            <Stat label="Decades" value={fmtInt(d.variety.decades)} note="of release" />
            <Stat label="Memories" value={fmtInt(d.variety.memories)} note="linked to songs" />
          </div>

          <section id="variety" className="grid grid-2">
            <div className="card">
              <h2>Variety per year</h2>
              <p className="small muted" style={{ marginTop: -6 }}>Different songs and artists played each year.</p>
              <Variety years={d.years} />
            </div>
            <div className="card facts">
              <h2 style={{ margin: 0 }}>Explorer or loyal?</h2>
              <div><div className="big">{pct(d.variety.songs_once, d.variety.songs)} %</div><div className="muted">of songs played only once ({fmtInt(d.variety.songs_once)})</div></div>
              <div><div className="big">{fmtInt(d.variety.songs_ten_plus)}</div><div className="muted">songs played 10 times or more</div></div>
              <div><div className="big">{d.variety.top10_artists_pct} %</div><div className="muted">of plays go to your top 10 artists · {fmtInt(d.variety.artists_fifty_plus)} artists have 50+ plays, {fmtInt(d.variety.artists_once)} just one</div></div>
            </div>
          </section>

          <section id="top" className="grid grid-2">
            <div className="card">
              <h2>Top songs</h2>
              <div className="list">{d.overview.top_tracks.map((t) => <TrackRow key={t.track_id} t={t} />)}</div>
            </div>
            <div className="card">
              <h2>Top artists</h2>
              <p className="small muted" style={{ marginTop: -6 }}>Featured artists count too.</p>
              <HBars items={d.overview.top_artists.map((a) => ({ label: a.artist, value: a.plays, to: artistUrl(a.artist) }))} />
            </div>
          </section>

          <StylesOverTime d={d} />
          <Countries d={d} />

          <section id="eras" className="stack" style={{ gap: 20 }}>
            <Eras eras={d.eras} />
            <div className="grid grid-2">
              <div className="card">
                <h2>New to you</h2>
                <p className="small muted" style={{ marginTop: -6 }}>Share of each month's songs heard for the first time.</p>
                <Columns unit="% new" series={['% new']} data={d.discovery.map((m) => ({ label: fmtMonth(m.month), values: [m.new_pct] }))} />
              </div>
              {d.nostalgia.length > 0 && (
                <div className="card">
                  <h2>Nostalgia gap</h2>
                  <p className="small muted" style={{ marginTop: -6 }}>Average years between a song's release and when you played it.</p>
                  <Columns unit="years" series={['Years']} data={d.nostalgia.map((n) => ({ label: n.year, values: [n.avg_gap] }))} />
                </div>
              )}
            </div>
          </section>

          <section id="love" className="stack" style={{ gap: 20 }}>
            <div className="grid grid-stats">
              <div className="card stat love-card"><div className="label muted">Plays of songs you love</div><div className="value" style={{ color: 'var(--love)' }}>{d.ratios.love_to_play_pct} %</div></div>
              <Stat label="Songs in Love" value={fmtInt(d.ratios.loved_tracks)} />
              <Stat label="Loved songs with a memory" value={`${d.ratios.memory_coverage_pct} %`} />
              <Link to="/proposals" className="card stat" style={{ color: 'inherit' }}><div className="label">Waiting for your decision</div><div className="value">{fmtInt(sync?.counts.proposals ?? 0)}</div><div className="small" style={{ color: 'var(--accent)' }}>Decide now</div></Link>
            </div>
            <div className="card">
              <h2>Recurrence vs. Love</h2>
              <LoveMatrix points={d.matrix} onSelect={(id) => nav(`/tracks/${id}`)} />
            </div>
          </section>

          <section id="years" className="card">
            <h2>Year by year</h2>
            <YearTable years={d.years} />
          </section>
          <p className="muted"><Link to="/stats">← How you listen</Link></p>
        </div>
      )}
    </div>
  )
}

function Variety({ years }: { years: Dashboard['years'] }) {
  const max = Math.max(...years.map((y) => y.songs), 1)
  return (
    <>
      <div className="legend" style={{ margin: '0 0 10px' }}>
        <span><span className="swatch" style={{ background: 'var(--series-1)' }} />Songs</span>
        <span><span className="swatch" style={{ background: 'var(--series-2)' }} />Artists</span>
      </div>
      <div className="stack" style={{ gap: 8 }}>
        {years.slice().reverse().map((y) => (
          <div key={y.year} className="bar-row" style={{ '--label-w': '44px', '--value-w': '0px', gap: 10 } as React.CSSProperties}>
            <span className="small tnum">{y.year}</span>
            <div className="stack" style={{ gap: 2 }}>
              {([['songs', 'var(--series-1)'], ['artists', 'var(--series-2)']] as const).map(([k, c]) => (
                <div key={k} className="row" style={{ gap: 8, flexWrap: 'nowrap' }}>
                  <div style={{ height: 12, width: `${(85 * y[k]) / max}%`, minWidth: 3, background: c, borderRadius: '0 3px 3px 0' }} />
                  <span className="small muted tnum">{fmtInt(y[k])}</span>
                </div>
              ))}
            </div>
            <span />
          </div>
        ))}
      </div>
    </>
  )
}

function StylesOverTime({ d }: { d: Dashboard }) {
  const [by, setBy] = useState<'year' | 'month'>('year')
  const totals = new Map<string, number>()
  d.styles.forEach((m) => Object.entries(m.styles).forEach(([s, n]) => { if (s !== 'unclassified') totals.set(s, (totals.get(s) ?? 0) + n) }))
  const named = [...totals.entries()].sort((a, b) => b[1] - a[1]).slice(0, GENRE_SLOTS).map(([s]) => s)
  const groups = new Map<string, Record<string, number>>()
  const source = by === 'month' ? d.styles.slice(-12) : d.styles
  source.forEach((m) => {
    const key = by === 'year' ? m.month.slice(0, 4) : m.month
    const g = groups.get(key) ?? {}
    Object.entries(m.styles).forEach(([s, n]) => { if (s !== 'unclassified') g[s] = (g[s] ?? 0) + n })
    groups.set(key, g)
  })
  const classified = [...totals.values()].reduce((a, b) => a + b, 0)
  const unclassified = d.styles.reduce((a, m) => a + (m.styles.unclassified ?? 0), 0)
  const labels = [...named, 'Other']
  if (!classified) return (
    <section id="styles" className="card"><h2>Styles over time</h2>
      <p className="muted small">No genres yet. <Link to="/styles/missing">Fill them in</Link>, or add styles on a track page.</p></section>
  )
  return (
    <section id="styles" className="card">
      <div className="spread">
        <div><h2 style={{ margin: 0 }}>Styles over time</h2>
          <span className="small muted">Share of plays with a style · {pct(classified, classified + unclassified)} % of plays have one so far · <Link to="/styles/missing">add the missing ones</Link></span></div>
        <Toggle label="Group by" value={by} onChange={setBy} options={[['year', 'By year'], ['month', 'By month']]} />
      </div>
      <div className="legend" style={{ margin: '14px 0 12px' }}>
        {labels.map((l, i) => <span key={l}><span className="swatch" style={{ background: GENRE_COLORS[i] }} />{l}</span>)}
      </div>
      <div className="stack" style={{ gap: 6 }}>
        {[...groups.entries()].map(([key, g]) => {
          const sum = Object.values(g).reduce((a, b) => a + b, 0)
          if (!sum) return null
          const vals = named.map((s) => g[s] ?? 0)
          vals.push(sum - vals.reduce((a, b) => a + b, 0))
          const top = vals.slice(0, GENRE_SLOTS).indexOf(Math.max(...vals.slice(0, GENRE_SLOTS)))
          return (
            <div key={key} className="bar-row" style={{ '--label-w': '72px', '--value-w': '120px' } as React.CSSProperties}>
              <span className="small muted tnum">{by === 'year' ? key : fmtMonth(key)}</span>
              <div className="stackbar" role="img" aria-label={labels.map((l, i) => `${l} ${pct(vals[i], sum)} %`).join(', ')}>
                {vals.map((v, i) => v > 0 && <div key={i} title={`${labels[i]}: ${pct(v, sum)} % (${fmtInt(v)} plays)`} style={{ width: `${(100 * v) / sum}%`, background: GENRE_COLORS[i] }} />)}
              </div>
              <span className="small">{labels[top]} {pct(vals[top], sum)} %</span>
            </div>
          )
        })}
      </div>
      <p className="small muted" style={{ marginBottom: 0 }}>All time: {[...totals.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([s, n]) => `${s} ${fmtInt(n)}`).join(' · ')} plays.</p>
    </section>
  )
}

function Countries({ d }: { d: Dashboard }) {
  const [by, setBy] = useState<'plays' | 'artists'>('plays')
  if (d.countries.countries.length === 0) return null
  const list = d.countries.countries.slice().sort((a, b) => (by === 'plays' ? b.plays - a.plays : b.artist_count - a.artist_count)).slice(0, 12)
  const max = Math.max(...list.map((c) => (by === 'plays' ? c.plays : c.artist_count)))
  const [first, second] = d.countries.countries
  return (
    <section id="countries" className="card">
      <div className="spread">
        <div><h2 style={{ margin: 0 }}>Where the music comes from</h2>
          <span className="small muted">Main artist's country, from MusicBrainz · {d.countries.total} countries · {d.countries.coverage_pct} % of plays known</span></div>
        <Toggle label="Count" value={by} onChange={setBy} options={[['plays', 'Plays'], ['artists', 'Artists']]} />
      </div>
      <div className="stack" style={{ gap: 8, marginTop: 16 }}>
        {list.map((c) => {
          const v = by === 'plays' ? c.plays : c.artist_count
          return (
            <div key={c.country} className="bar-row" style={{ '--label-w': '150px', '--value-w': '200px' } as React.CSSProperties}>
              <span className="ellipsis">{countryName(c.country)}</span>
              <div className="bar-track"><div className="bar-fill" style={{ width: `${(100 * v) / max}%`, background: 'var(--series-3)' }} /></div>
              <span className="small tnum">{fmtInt(v)} <span className="muted">{by === 'plays' ? `· ${c.artist_count} artists` : `· ${fmtInt(c.plays)} plays`}</span></span>
            </div>
          )
        })}
      </div>
      {first && second && (
        <p style={{ marginBottom: 0 }}>
          {countryName(first.country)}: {first.artist_count} artists, {Math.round(first.plays / first.artist_count)} plays each on average.{' '}
          {countryName(second.country)}: {second.artist_count} artists, {Math.round(second.plays / second.artist_count)} plays each.
        </p>
      )}
    </section>
  )
}

function Eras({ eras }: { eras: Dashboard['eras'] }) {
  if (eras.plays_known === 0) return null
  const decades = eras.decades.map((x) => x.decade)
  const years = eras.by_year.filter((y) => y.plays >= 20)   // a few plays make a noisy row
  return (
    <div className="card">
      <h2>Release eras</h2>
      <p className="small muted" style={{ marginTop: -6 }}>
        When the songs you play came out. Release year known for {eras.coverage_pct} % of plays ({fmtInt(eras.plays_known)} of {fmtInt(eras.plays)}).
      </p>
      <div className="grid grid-2">
        <div>
          <h3>Plays by release decade</h3>
          <HBars items={eras.decades.slice().reverse().map((x) => ({ label: `${x.decade}s`, value: x.plays }))} />
        </div>
        <div>
          <h3>Most played, by decade</h3>
          <div className="list">
            {eras.top_by_decade.slice(0, 6).map((d) => (
              <div key={d.decade} className="list-item" style={{ alignItems: 'flex-start' }}>
                <strong style={{ width: 52 }}>{d.decade}s</strong>
                <span className="grow small">
                  {d.tracks.map((t) => (
                    <div key={t.track_id} className="ellipsis">
                      <Link to={`/tracks/${t.track_id}`}>{t.title}</Link> — {t.artist} <span className="muted">· {t.release_year} · {t.plays}</span>
                    </div>
                  ))}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
      {years.length > 1 && (
        <div className="grid grid-2" style={{ marginTop: 18 }}>
          <div>
            <h3>Which eras, when</h3>
            <p className="small muted" style={{ marginTop: -6 }}>Each row is a year you listened; brighter = a bigger share of that year's plays.</p>
            <GridHeat
              label="Share of plays by release decade, per listening year"
              rows={years.map((y) => String(y.year))}
              cols={decades.map((x) => `${String(x).slice(2)}s`)}
              values={years.map((y) => decades.map((x) => (y.decades[String(x)] ?? 0) / y.plays))}
              fmt={(v) => `${Math.round(v * 100)} % of the year's plays`}
              caption={(r) => `${years[r].new_pct} % were new releases`}
            />
          </div>
          <div>
            <h3>New releases</h3>
            <p className="small muted" style={{ marginTop: -6 }}>Share of each year's plays that came out that year or the year before.</p>
            <Columns unit="%" series={['New releases']} data={years.map((y) => ({ label: String(y.year), values: [y.new_pct] }))} />
          </div>
        </div>
      )}
    </div>
  )
}

const YEAR_COLS = '60px repeat(5, minmax(0, 1fr)) minmax(0, 1.6fr) minmax(0, 1fr) minmax(0, 1.8fr)'

function YearTable({ years }: { years: Dashboard['years'] }) {
  return (
    <div className="scroll-x">
      <div role="table" aria-label="Year by year" style={{ minWidth: 980 }}>
        <div role="row" className="table-grid head" style={{ gridTemplateColumns: YEAR_COLS }}>
          {['Year', 'Plays', 'Hours', 'Songs', 'Artists', 'New artists', 'Top artist', 'Top style', 'Top song'].map((h, i) =>
            <span key={h} role="columnheader" style={{ textAlign: i > 0 && i < 6 ? 'right' : 'left' }}>{h}</span>)}
        </div>
        {years.map((y) => (
          <div key={y.year} role="row" className="table-grid" style={{ gridTemplateColumns: YEAR_COLS }}>
            <span role="rowheader" style={{ fontFamily: 'var(--display)', fontWeight: 600, fontSize: '1.05rem' }}>{y.year}</span>
            {[y.plays, Math.round(y.hours), y.songs, y.artists, y.new_artists].map((n, i) => <span key={i} role="cell" style={{ textAlign: 'right' }}>{fmtInt(n)}</span>)}
            <span role="cell" className="ellipsis">{y.top_artist ?? '—'}</span>
            <span role="cell">{y.top_genre && y.top_genre !== 'unclassified' ? y.top_genre : '—'}</span>
            <span role="cell" className="ellipsis">{y.top_track ? <Link to={`/tracks/${y.top_track.track_id}`}>{y.top_track.title}</Link> : '—'}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
