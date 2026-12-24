import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useData } from '../components/common'
import { api, type BoardData } from '../lib/api'
import SongList from '../components/SongList'
import { countryName, fmtDate, fmtInt, fmtMonth } from '../lib/format'
import { momentText } from '../lib/moments'

/* My board: the home page. You pick the widgets; the choice is saved on this device.
   Widgets that list songs are the ones phase 2 turns into playlists. */

type WidgetId = 'wrapped' | 'onRepeat' | 'thisDay' | 'forgotten' | 'styleMix' | 'streak' | 'milestone'
  | 'letter' | 'capsule' | 'chapter' | 'moment' | 'clock' | 'toDecide' | 'discovery' | 'era' | 'countries' | 'memory'

const LIBRARY: { id: WidgetId; name: string; desc: string; songs?: boolean }[] = [
  { id: 'wrapped', name: 'Your evolution', desc: 'Every year compared, month by month' },
  { id: 'chapter', name: 'Your current era', desc: 'The chapter you are in now' },
  { id: 'moment', name: 'What was happening?', desc: 'A moment worth a memory' },
  { id: 'onRepeat', name: 'On repeat', desc: 'Most played these 30 days', songs: true },
  { id: 'thisDay', name: 'On this day', desc: 'This day in earlier years', songs: true },
  { id: 'letter', name: 'Monthly letter', desc: 'Last month, told in a few lines' },
  { id: 'capsule', name: 'Time capsules', desc: 'What you sealed for later' },
  { id: 'forgotten', name: 'Forgotten favourites', desc: 'Loved songs gone quiet', songs: true },
  { id: 'styleMix', name: 'Style mix', desc: 'Your genres this month' },
  { id: 'discovery', name: 'Discovery', desc: 'How much is new to you' },
  { id: 'era', name: 'Your decades', desc: 'The decades you play this year' },
  { id: 'countries', name: 'Around the world', desc: 'Countries this year' },
  { id: 'memory', name: 'Memory of the day', desc: 'A memory and its songs' },
  { id: 'streak', name: 'Streak', desc: 'Days of music in a row' },
  { id: 'milestone', name: 'Next milestone', desc: 'Plays to the next round number' },
  { id: 'clock', name: 'Listening clock', desc: 'Your plays by hour' },
  { id: 'toDecide', name: 'To decide', desc: 'Proposals waiting' },
]
const DEFAULT: WidgetId[] = ['wrapped', 'chapter', 'moment', 'onRepeat', 'thisDay', 'letter', 'capsule', 'forgotten', 'styleMix', 'streak', 'milestone', 'clock', 'toDecide']
const KEY = 'board-widgets'

function loadChoice(): WidgetId[] {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    if (Array.isArray(saved)) return saved.filter((id) => LIBRARY.some((w) => w.id === id))
  } catch { /* fall back to the default board */ }
  return DEFAULT
}

function greeting() {
  const h = new Date().getHours()
  return h < 5 ? 'Good night' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export default function Board() {
  const [chosen, setChosen] = useState<WidgetId[]>(loadChoice)
  const [editing, setEditing] = useState(false)
  const { data: b, error } = useData(() => api.board())
  const toggle = (id: WidgetId) => {
    const next = chosen.includes(id) ? chosen.filter((w) => w !== id) : LIBRARY.map((w) => w.id).filter((w) => w === id || chosen.includes(w))
    setChosen(next)
    localStorage.setItem(KEY, JSON.stringify(next))
  }
  const [hello] = useState(greeting)
  const today = b ? new Date(`${b.today}T12:00:00`) : null
  return (
    <div className="row" style={{ alignItems: 'flex-start', gap: 20 }}>
      <div style={{ flex: '999 1 620px', minWidth: 0 }} className="stack">
        <div className="spread" style={{ alignItems: 'flex-end' }}>
          <div>
            <h1>{hello}</h1>
            <p className="muted" style={{ margin: 0 }}>Your board{today ? ` · ${today.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}` : ''}</p>
          </div>
          <button onClick={() => setEditing(!editing)} aria-pressed={editing}>{editing ? 'Done' : 'Edit board'}</button>
        </div>
        {error && <div className="banner">{error}</div>}
        {!b ? <div className="empty">Loading…</div> : chosen.length === 0 ? (
          <div className="card empty">Your board is empty. Press <strong>Edit board</strong> to add widgets.</div>
        ) : (
          <div className="grid grid-3">
            {LIBRARY.filter((w) => chosen.includes(w.id)).map((w) => <Widget key={w.id} id={w.id} b={b} />)}
          </div>
        )}
      </div>
      {editing && (
        <aside className="card" aria-label="Widget library" style={{ flex: '1 1 300px', minWidth: 0 }}>
          <h2 style={{ margin: 0 }}>Widgets</h2>
          <p className="small muted" style={{ marginTop: 2 }}>Tap to add or remove. Saved on this device.</p>
          <div className="stack" style={{ gap: 6 }}>
            {LIBRARY.map((w) => {
              const on = chosen.includes(w.id)
              return (
                <button key={w.id} className="library-item" aria-pressed={on} onClick={() => toggle(w.id)}>
                  <span className="check" aria-hidden="true">{on ? '✓' : ''}</span>
                  <span><span style={{ display: 'block', fontWeight: 600 }}>{w.name}</span><span className="small muted">{w.desc}</span></span>
                  <span className="small" style={{ color: 'var(--accent)' }}>{w.songs ? 'Songs' : ''}</span>
                </button>
              )
            })}
          </div>
        </aside>
      )}
    </div>
  )
}

function Card({ kicker, love, children }: { kicker: string; love?: boolean; children: ReactNode }) {
  return (
    <div className={`card widget${love ? ' love-card' : ''}`}>
      <div className="kicker muted">{kicker}</div>
      {children}
    </div>
  )
}

const GENRE_COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)']

function ThisDay() {
  const { data } = useData(() => api.onThisDay())
  const y = data?.years.find((x) => x.tracks.length > 0)
  return (
    <Card kicker={y ? `On this day · ${y.year}` : 'On this day'}>
      {!data ? <p className="muted">Loading…</p> : !y ? <p className="muted">No music on this day in earlier years.</p> : <><div className="small muted">{fmtInt(y.plays)} plays that day</div><SongList tracks={y.tracks} /></>}
      <Link to="/memories/on-this-day" style={{ color: 'var(--accent)', fontWeight: 600 }}>Every year →</Link>
    </Card>
  )
}

function LastLetter() {
  const { data, error } = useData(() => api.letter())
  return (
    <Link to="/memories/letters" className="card widget" style={{ color: 'inherit' }}>
      <div className="kicker muted">Monthly letter{data ? ` · ${fmtMonth(data.month)}` : ''}</div>
      {data ? <div>{data.paragraphs[0]} {data.paragraphs[1]}</div> : <p className="muted">{error ?? (data === null ? 'Your first letter comes once a month of music is complete.' : 'Loading…')}</p>}
      {data && <span style={{ color: 'var(--accent)', fontWeight: 600 }}>Read the letter →</span>}
    </Link>
  )
}

function CapsuleCount() {
  const { data } = useData(() => api.capsules())
  const ready = data?.filter((c) => c.state === 'ready') ?? []
  const next = data?.find((c) => c.state === 'sealed')
  return (
    <Link to="/memories/capsules" className="card widget" style={{ color: 'inherit', borderColor: ready.length ? 'var(--accent)' : undefined }}>
      <div className="kicker muted">Time capsules</div>
      {!data ? <p className="muted">Loading…</p> : ready.length ? <><div className="big">{ready[0].title}</div><div className="muted">is ready to open</div></>
        : next ? <><div>{next.title}</div><div className="muted">opens {fmtDate(`${next.opens_on}T12:00:00`)}</div></>
        : <div className="muted">Write to your future self, sealed with today’s songs.</div>}
      <span style={{ color: 'var(--accent)', fontWeight: 600 }}>{ready.length ? 'Open it →' : next ? 'Your capsules →' : 'Seal one →'}</span>
    </Link>
  )
}

function CurrentEra() {
  const { data } = useData(() => api.eras())
  const e = data?.[0]
  return (
    <Link to="/stats/eras" className="card widget" style={{ color: 'inherit' }}>
      <div className="kicker muted">Your current era</div>
      {!data ? <p className="muted">Loading…</p> : !e ? <p className="muted">Import some music first.</p> : (
        <>
          <div className="big">{e.title}</div>
          <div className="muted">Since {fmtMonth(e.start)} · {e.artists.slice(0, 3).map((a) => a.artist).join(', ')}</div>
        </>
      )}
      <span style={{ color: 'var(--accent)', fontWeight: 600 }}>All your eras →</span>
    </Link>
  )
}

function NextMoment() {
  const { data } = useData(() => api.moments())
  const m = data?.moments[0]
  return (
    <Link to="/memories" className="card widget" style={{ color: 'inherit' }}>
      <div className="kicker muted">What was happening?</div>
      {!data ? <p className="muted">Loading…</p> : !m ? <p className="muted">No open questions.</p> : <div>{momentText(m)}</div>}
      {m && <span style={{ color: 'var(--accent)', fontWeight: 600 }}>Add a memory →</span>}
    </Link>
  )
}

function Widget({ id, b }: { id: WidgetId; b: BoardData }) {
  const year = Number(b.today.slice(0, 4))
  switch (id) {
    case 'wrapped':
      return (
        <Link to="/stats/evolution" className="card widget" style={{ color: 'inherit', background: '#13233A', borderColor: '#1D4675' }}>
          <div className="kicker" style={{ color: '#9CC4F2' }}>Your evolution</div>
          <div className="big">Year by year</div>
          <div>How your listening changed, year by year and month by month.</div>
          <span style={{ color: 'var(--accent)', fontWeight: 600 }}>Open →</span>
        </Link>
      )
    case 'chapter':
      return <CurrentEra />
    case 'moment':
      return <NextMoment />
    case 'onRepeat':
      return <Card kicker="On repeat · last 30 days">{b.on_repeat.length ? <SongList tracks={b.on_repeat} /> : <p className="muted">Nothing played this month yet.</p>}</Card>
    case 'thisDay':
      return <ThisDay />
    case 'letter':
      return <LastLetter />
    case 'capsule':
      return <CapsuleCount />
    case 'forgotten':
      return (
        <Card kicker="Forgotten favourites" love>
          <div className="big" style={{ color: 'var(--love)' }}>{fmtInt(b.forgotten.count)}</div>
          <div className="muted">songs in Love you haven't played for a year</div>
          <SongList tracks={b.forgotten.tracks.slice(0, 3)} />
        </Card>
      )
    case 'styleMix':
      return (
        <Card kicker="Style mix · this month">
          {b.style_mix.length ? (
            <>
              <div className="stackbar" role="img" aria-label={b.style_mix.map((g) => `${g.genre} ${g.pct} %`).join(', ')}>
                {b.style_mix.map((g, i) => <div key={g.genre} style={{ width: `${g.pct}%`, background: GENRE_COLORS[i] }} title={`${g.genre} ${g.pct} %`} />)}
              </div>
              <div>{b.style_mix.slice(0, 3).map((g) => `${g.genre} ${g.pct} %`).join(' · ')}</div>
            </>
          ) : <p className="muted">No styles for this month's songs yet.</p>}
        </Card>
      )
    case 'streak':
      return (
        <Card kicker="Streak">
          <div className="big">{b.streak.current} {b.streak.current === 1 ? 'day' : 'days'}</div>
          <div className="muted">of music in a row · record {b.streak.record} days</div>
        </Card>
      )
    case 'milestone':
      return b.milestone ? (
        <Card kicker="Next milestone">
          <div><strong>{b.milestone.artist}</strong> · {fmtInt(b.milestone.plays)} of {fmtInt(b.milestone.goal)} plays</div>
          <div className="bar-track" style={{ height: 10 }}><div className="bar-fill" style={{ width: `${(100 * b.milestone.plays) / b.milestone.goal}%`, background: 'var(--accent)' }} /></div>
          <div className="small muted">{fmtInt(b.milestone.goal - b.milestone.plays)} to go</div>
        </Card>
      ) : null
    case 'clock': {
      const max = Math.max(...b.clock, 1)
      const peak = b.clock.indexOf(max)
      return (
        <Card kicker="Listening clock">
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 3, height: 70 }} role="img" aria-label={`Plays by hour, peak at ${peak} h`}>
            {b.clock.map((n, h) => <div key={h} title={`${h} h: ${fmtInt(n)} plays`} style={{ flex: 1, height: `${(100 * n) / max}%`, background: 'var(--series-1)', borderRadius: '2px 2px 0 0' }} />)}
          </div>
          <div className="spread small muted"><span>0 h</span><span>6</span><span>12</span><span>18</span><span>23</span></div>
          <div>Peak: {peak} h</div>
        </Card>
      )
    }
    case 'toDecide':
      return (
        <Link to="/proposals" className="card widget" style={{ color: 'inherit' }}>
          <div className="kicker muted">To decide</div>
          <div className="big">{fmtInt(b.to_decide)}</div>
          <div className="muted">songs you play a lot: favourites or habits?</div>
          <span style={{ color: 'var(--accent)', fontWeight: 600 }}>Decide now →</span>
        </Link>
      )
    case 'discovery':
      return (
        <Card kicker={`Discovery · ${b.discovery.year}`}>
          <div className="big">{b.discovery.new_pct} %</div>
          <div className="muted">of songs were new to you · {fmtInt(b.discovery.new_artists)} new artists</div>
        </Card>
      )
    case 'era':
      return (
        <Card kicker={`Your decades · ${year}`}>
          {b.era.length ? <><div className="big">{b.era[0].decade}s</div><div className="muted">{b.era.map((e) => `${e.decade}s ${e.pct} %`).join(' · ')} of dated plays</div></> : <p className="muted">No release years yet.</p>}
        </Card>
      )
    case 'countries':
      return (
        <Card kicker={`Around the world · ${year}`}>
          {b.countries.length ? <div>{b.countries.map((c) => `${countryName(c.country)} ${fmtInt(c.plays)}`).join(' · ')}</div> : <p className="muted">No countries yet.</p>}
        </Card>
      )
    case 'memory':
      return (
        <Card kicker="Memory of the day">
          {b.memory ? (
            <Link to={`/memories/${b.memory.memory_id}`} style={{ color: 'inherit' }}>
              <div style={{ fontFamily: 'var(--display)', fontSize: '1.3rem', fontWeight: 600 }}>{b.memory.title}</div>
              <div className="muted">{b.memory.songs} {b.memory.songs === 1 ? 'song' : 'songs'} linked</div>
            </Link>
          ) : <p className="muted">Link a memory to a song to see it here.</p>}
        </Card>
      )
  }
}
