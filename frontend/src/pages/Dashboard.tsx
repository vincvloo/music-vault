import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Columns, GridHeat, HBars, Heatmap, LoveMatrix } from '../components/charts'
import { TrackRow, useData } from '../components/common'
import { api, type Dashboard } from '../lib/api'
import { countryName, fmtDate, fmtInt, fmtMonth, PLATFORM_LABEL } from '../lib/format'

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

const STYLE_SLOTS = 7

function hoursHint(o: { hours_exact: number; hours_estimated: number }) {
  const parts = []
  if (o.hours_exact) parts.push(`${fmtInt(Math.round(o.hours_exact))} h exact (Spotify)`)
  if (o.hours_estimated) parts.push(`${fmtInt(Math.round(o.hours_estimated))} h estimated (YouTube)`)
  return parts.join(' + ')
}

export default function Dashboard() {
  const [scope, setScope] = useState<'all' | 'love'>('all')
  const [range, setRange] = useState<Range>('all')
  const [platform, setPlatform] = useState('')
  const [account, setAccount] = useState('')
  const { data: accounts } = useData(() => api.accounts(), [])
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const nav = useNavigate()
  const bounds = rangeBounds(range, from, to)
  const { data: d, error } = useData(() => api.dashboard({ scope, platform, account, ...bounds }), [scope, range, platform, account, from, to])
  const { data: sync } = useData(() => api.sync())

  // Styles: top N styles get fixed slots, the rest fold into "Other".
  const styleTotals = new Map<string, number>()
  d?.styles.forEach((m) => Object.entries(m.styles).forEach(([s, n]) => styleTotals.set(s, (styleTotals.get(s) ?? 0) + n)))
  const topStyles = [...styleTotals.entries()].sort((a, b) => b[1] - a[1]).map(([s]) => s)
  const named = topStyles.slice(0, STYLE_SLOTS)
  const styleSeries = topStyles.length > STYLE_SLOTS ? [...named, 'Other'] : named
  const onlyUnclassified = topStyles.length === 1 && topStyles[0] === 'unclassified'

  return (
    <div>
      <div className="page-head">
        <h1>Dashboard</h1>
      </div>
      {sync?.warnings.map((w) => <div key={w} className="banner">⚠ {w}</div>)}

      <div className="filters">
        <div className="segmented" role="group" aria-label="Scope">
          <button className={scope === 'all' ? 'on' : ''} onClick={() => setScope('all')}>All history</button>
          <button className={scope === 'love' ? 'on' : ''} onClick={() => setScope('love')}>♥ All Love only</button>
        </div>
        <select value={range} onChange={(e) => setRange(e.target.value as Range)} aria-label="Timeframe">
          <option value="all">All time</option>
          <option value="month">This month</option>
          <option value="year">This year</option>
          <option value="12m">Last 12 months</option>
          <option value="custom">Custom…</option>
        </select>
        {range === 'custom' && (
          <>
            <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} style={{ width: 'auto' }} aria-label="From" />
            <input type="date" value={to} onChange={(e) => setTo(e.target.value)} style={{ width: 'auto' }} aria-label="To" />
          </>
        )}
        <select value={platform} onChange={(e) => setPlatform(e.target.value)} aria-label="Platform">
          <option value="">All platforms</option>
          <option value="spotify">Spotify</option>
          <option value="youtube_music">YouTube Music</option>
          <option value="youtube">YouTube</option>
        </select>
        {accounts && accounts.length > 1 && (
          <select value={account} onChange={(e) => setAccount(e.target.value)} aria-label="Account">
            <option value="">All accounts</option>
            {accounts.map((a) => <option key={a.account} value={a.account}>{a.account}</option>)}
          </select>
        )}
      </div>

      {error && <div className="banner">{error}</div>}
      {!d ? (
        <div className="empty">Loading…</div>
      ) : d.overview.plays === 0 && scope === 'all' && range === 'all' && !platform && !account ? (
        <div className="card empty">
          <h2>Your vault is empty</h2>
          <p>Import your YouTube Takeout, Spotify export or Excel sheet to get started.</p>
          <Link to="/imports" className="btn primary">Go to Imports</Link>
        </div>
      ) : (
        <div className="stack">
          <div className="grid grid-stats">
            <Stat label="Plays" value={fmtInt(d.overview.plays)} />
            {d.overview.hours > 0
              ? <Stat label="Hours" value={fmtInt(Math.round(d.overview.hours))} hint={hoursHint(d.overview)} />
              : <Stat label="Hours" value="—" hint="YouTube doesn't record how long you listened; hours come with Spotify data" />}
            <Stat label="Tracks" value={fmtInt(d.overview.unique_tracks)} />
            <Stat label="Artists" value={fmtInt(d.overview.unique_artists)} />
            <Stat label="Love-to-play" value={`${d.ratios.love_to_play_pct}%`} />
            <Stat label="Memory coverage" value={`${d.ratios.memory_coverage_pct}%`} hint={`of ${fmtInt(d.ratios.loved_tracks)} loved tracks`} />
            <Stat label="Sessions" value={fmtInt(d.sessions.count)} hint={`~${d.sessions.avg_plays} plays each`} />
          </div>

          <div className="card">
            <h2>Plays per month</h2>
            <Columns
              series={['Plays']}
              data={d.overview.by_month.map((m) => ({ label: fmtMonth(m.month), values: [m.plays] }))}
            />
          </div>

          <div className="grid grid-2">
            <div className="card">
              <h2>Top tracks</h2>
              <div className="list">
                {d.overview.top_tracks.map((t) => <TrackRow key={t.track_id} t={t} />)}
              </div>
            </div>
            <div className="card">
              <h2>Top artists</h2>
              <HBars items={d.overview.top_artists.map((a) => ({ label: a.artist, value: a.plays }))} />
            </div>
          </div>

          <div className="card">
            <h2>Recurrence vs. Love</h2>
            <LoveMatrix points={d.matrix} onSelect={(id) => nav(`/tracks/${id}`)} />
          </div>

          <div className="card">
            <h2>When I listen</h2>
            <Heatmap grid={d.heatmap} />
          </div>

          <div className="grid grid-2">
            <div className="card">
              <h2>Where I listen</h2>
              <HBars items={Object.entries(d.where.platforms).sort((a, b) => b[1] - a[1]).map(([p, n]) => ({ label: PLATFORM_LABEL[p] ?? p, value: n }))} />
              {Object.keys(d.where.devices).some((k) => k !== 'unknown') && (
                <>
                  <h3 style={{ marginTop: 18 }}>Spotify devices</h3>
                  <p className="small muted" style={{ marginTop: -6 }}>Only Spotify’s full export says which device played; other plays count as “not known”.</p>
                  <HBars items={Object.entries(d.where.devices).sort((a, b) => b[1] - a[1])
                    .map(([p, n]) => ({ label: p === 'unknown' ? 'not known' : p, value: n }))} />
                </>
              )}
            </div>
            <div className="card">
              <h2>Sessions</h2>
              <p className="small muted" style={{ marginTop: -6 }}>Plays less than 20 minutes apart count as one session.</p>
              <p style={{ margin: '4px 0' }}><strong>{fmtInt(d.sessions.count)}</strong> sessions · ~{d.sessions.avg_plays} plays each</p>
              {d.sessions.longest_start && <p className="small muted">Longest: {d.sessions.longest_plays} plays, starting {fmtDate(d.sessions.longest_start, true)}</p>}
            </div>
          </div>

          <div className="card">
            <h2>Genres over time</h2>
            {onlyUnclassified ? (
              <p className="muted small">No genres yet. Fill them in from Settings → Styles & countries, or add styles on a track page.</p>
            ) : (
              <Columns
                series={styleSeries}
                data={d.styles.map((m) => {
                  const vals = named.map((s) => m.styles[s] ?? 0)
                  if (styleSeries.length > named.length)
                    vals.push(Object.entries(m.styles).filter(([s]) => !named.includes(s)).reduce((a, [, n]) => a + n, 0))
                  return { label: fmtMonth(m.month), values: vals }
                })}
              />
            )}
          </div>

          <div className="card">
            <h2>Discovery</h2>
            <p className="small muted" style={{ marginTop: -6 }}>Share of each month's tracks heard for the first time.</p>
            <Columns unit="% new" series={['% new']} data={d.discovery.map((m) => ({ label: fmtMonth(m.month), values: [m.new_pct] }))} />
          </div>

          <div className="grid grid-2">
            <div className="card">
              <h2>Comebacks</h2>
              <p className="small muted" style={{ marginTop: -6 }}>Back after a year or more of silence.</p>
              {d.comebacks.length === 0 ? <div className="empty small">None yet.</div> : (
                <div className="list">
                  {d.comebacks.map((c) => (
                    <Link key={c.track_id + c.returned_at} to={`/tracks/${c.track_id}`} className="list-item" style={{ color: 'inherit' }}>
                      <span className="grow ellipsis">{c.title} <span className="muted">— {c.artist}</span></span>
                      <span className="small muted">{Math.round(c.gap_days / 30)} mo gap · {fmtDate(c.returned_at)}</span>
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
                      <span className="small muted">{p.plays} plays in {fmtMonth(p.month)}</span>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </div>

          <Eras eras={d.eras} />

          <div className="grid grid-2">
            {d.countries.countries.length > 0 && (
              <div className="card">
                <h2>Where the music comes from</h2>
                <p className="small muted" style={{ marginTop: -6 }}>
                  The artist’s country, from MusicBrainz: known for {d.countries.coverage_pct}% of plays so far.
                </p>
                <HBars items={d.countries.countries.map((c) => ({ label: `${countryName(c.country)} · ${c.artists.join(', ')}`, value: c.plays }))} />
              </div>
            )}
            {d.years.length > 0 && <YearByYear years={d.years} />}
          </div>

          {d.nostalgia.length > 0 && (
            <div className="card">
              <h2>Nostalgia gap</h2>
              <p className="small muted" style={{ marginTop: -6 }}>Average years between a track's release and when you played it.</p>
              <Columns unit="years" series={['Years']} data={d.nostalgia.map((n) => ({ label: n.year, values: [n.avg_gap] }))} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="card stat" title={hint}>
      <div className="value">{value}</div>
      <div className="label">{label}</div>
      {hint && <div className="small muted">{hint}</div>}
    </div>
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
        When the songs you play came out. Release year known for {eras.coverage_pct}% of plays
        ({fmtInt(eras.plays_known)} of {fmtInt(eras.plays)}); it fills in as MusicBrainz and YouTube are looked up.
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
        <>
          <h3 style={{ marginTop: 18 }}>Which eras, when</h3>
          <p className="small muted" style={{ marginTop: -6 }}>Each row is a year you listened; darker = a bigger share of that year’s plays.</p>
          <GridHeat
            label="Share of plays by release decade, per listening year"
            rows={years.map((y) => String(y.year))}
            cols={decades.map((x) => `${String(x).slice(2)}s`)}
            values={years.map((y) => decades.map((x) => (y.decades[String(x)] ?? 0) / y.plays))}
            fmt={(v) => `${Math.round(v * 100)}% of the year’s plays`}
            caption={(r) => `${years[r].new_pct}% were new releases`}
          />
          <h3 style={{ marginTop: 18 }}>New releases</h3>
          <p className="small muted" style={{ marginTop: -6 }}>Share of each year’s plays that came out that year or the year before.</p>
          <Columns unit="%" series={['New releases']} data={years.map((y) => ({ label: String(y.year), values: [y.new_pct] }))} />
        </>
      )}
    </div>
  )
}

function YearByYear({ years }: { years: Dashboard['years'] }) {
  return (
    <div className="card">
      <h2>Year by year</h2>
      <div className="list">
        {years.map((y) => (
          <div key={y.year} className="list-item" style={{ alignItems: 'flex-start' }}>
            <strong style={{ width: 52 }}>{y.year}</strong>
            <span className="grow small">
              <div>{fmtInt(y.plays)} plays · {fmtInt(Math.round(y.hours))} h · {fmtInt(y.artists)} artists ({fmtInt(y.new_artists)} new)</div>
              <div className="muted ellipsis">
                Top: {y.top_artist ?? '—'}{y.top_genre && y.top_genre !== 'unclassified' ? ` · ${y.top_genre}` : ''}
                {y.top_track && <> · <Link to={`/tracks/${y.top_track.track_id}`}>{y.top_track.title}</Link> ({y.top_track.plays})</>}
              </div>
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}
