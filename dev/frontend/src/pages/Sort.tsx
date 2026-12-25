import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { PlayButton } from '../components/common'
import { Question } from '../components/Moments'
import { api, type Moment, type Proposal, type UndatedMemory } from '../lib/api'
import { fmtInt, fmtMonth } from '../lib/format'
import { KIND } from '../lib/memoryKinds'

/* Quick sort: ten questions in a row, one at a time, full screen. Keys on the PC, swipes on the phone. */

const ROUND = 10
type What = 'love' | 'moments' | 'dates'
const TABS: [What, string][] = [['love', 'Songs'], ['moments', 'Moments'], ['dates', 'Dates']]

export default function Sort() {
  const [params, setParams] = useSearchParams()
  const nav = useNavigate()
  const what = TABS.find(([w]) => w === params.get('what'))?.[0] ?? 'love'
  const leave = () => nav(what === 'love' ? '/proposals' : what === 'moments' ? '/stats/eras' : '/memories')
  const leaving = useRef(leave)
  useEffect(() => { leaving.current = leave })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') leaving.current() }
    window.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => { window.removeEventListener('keydown', onKey); document.body.style.overflow = '' }
  }, [])
  return (
    <div className="sorter" role="dialog" aria-modal="true" aria-label="Quick sort">
      <div className="sorter-in">
        <div className="spread" style={{ flexWrap: 'nowrap' }}>
          <div className="segmented" role="group" aria-label="What to sort">
            {TABS.map(([w, label]) => <button key={w} className={what === w ? 'on' : ''} aria-pressed={what === w} onClick={() => setParams({ what: w }, { replace: true })}>{label}</button>)}
          </div>
          <button className="ghost" onClick={leave}>Finish</button>
        </div>
        {what === 'love' ? <Songs onLeave={leave} /> : what === 'moments' ? <MomentsRound onLeave={leave} /> : <Dates onLeave={leave} />}
      </div>
    </div>
  )
}

/** Ten items loaded once: answering one doesn't reshuffle the others. */
function useRound<T>(load: () => Promise<T[]>) {
  const [items, setItems] = useState<T[] | null>(null)
  const [at, setAt] = useState(0)
  const [round, setRound] = useState(0)
  const [err, setErr] = useState<string | null>(null)
  const loader = useRef(load)
  useEffect(() => {
    let live = true
    loader.current().then((r) => { if (live) { setItems(r.slice(0, ROUND)); setAt(0) } }).catch((e) => live && setErr((e as Error).message))
    return () => { live = false }
  }, [round])
  return { items, at, setAt, err, setErr, again: () => { setItems(null); setRound((r) => r + 1) } }
}

function Progress({ at, of }: { at: number; of: number }) {
  return (
    <div className="row" style={{ flexWrap: 'nowrap' }}>
      <div className="progress" style={{ flex: 1 }} aria-hidden="true"><div style={{ width: `${(100 * at) / of}%` }} /></div>
      <span className="small muted tnum">{Math.min(at + 1, of)} of {of}</span>
    </div>
  )
}

function Done({ text, empty, onAgain, onLeave }: { text: string; empty?: boolean; onAgain: () => void; onLeave: () => void }) {
  return (
    <div className="sorter-card" role="status">
      <h1>{empty ? 'Nothing left here' : 'Done'}</h1>
      <p className="muted">{text}</p>
      <div className="row" style={{ justifyContent: 'center' }}>
        {!empty && <button className="primary" autoFocus onClick={onAgain}>Ten more</button>}
        <button onClick={onLeave}>Finish</button>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ songs
type Choice = 'accept' | 'stats_only' | 'snooze'
const SWIPE = 90

function Songs({ onLeave }: { onLeave: () => void }) {
  const { items, at, setAt, err, setErr, again } = useRound<Proposal>(api.proposals)
  const [made, setMade] = useState<Choice[]>([])
  const [dx, setDx] = useState(0)
  const start = useRef<{ x: number; y: number } | null>(null)
  const sending = useRef<Promise<unknown>>(Promise.resolve())      // one after the other, so an undo never overtakes its choice
  const p = items?.[at]

  const send = (id: string, action: Choice | 'undo', position: number) => {
    sending.current = sending.current.then(() => api.decide(id, action)).catch((e) => {
      setErr(`${(e as Error).message}. That song is asked again.`)
      setAt(position)
      setMade((m) => m.slice(0, position))
    })
  }
  const choose = (choice: Choice) => {
    if (!p) return
    setErr(null)
    setDx(0)
    send(p.track_id, choice, at)
    setMade([...made, choice])
    setAt(at + 1)
  }
  const undo = () => {
    if (!items || at === 0) return
    send(items[at - 1].track_id, 'undo', at - 1)
    setMade(made.slice(0, -1))
    setAt(at - 1)
  }
  const keys = useRef({ choose, undo })
  useEffect(() => { keys.current = { choose, undo } })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return
      const act = { ArrowRight: () => keys.current.choose('accept'), ArrowLeft: () => keys.current.choose('stats_only'),
        ArrowDown: () => keys.current.choose('snooze'), z: () => keys.current.undo(), Backspace: () => keys.current.undo() }[e.key]
      if (act) { e.preventDefault(); act() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  if (!items) return err ? <div className="banner">{err}</div> : <div className="empty">Loading…</div>
  if (!items.length) return <Done empty text="Every song is decided. New ones appear as you keep listening." onAgain={again} onLeave={onLeave} />
  const count = (c: Choice) => made.filter((m) => m === c).length
  const undoButton = at > 0 && <button className="ghost" onClick={undo}>↶ Undo</button>
  if (!p) {
    return <>
      <Done text={`${count('accept')} in Love, ${count('stats_only')} not a favourite, ${count('snooze')} for later.`} onAgain={() => { setMade([]); again() }} onLeave={onLeave} />
      <div className="row" style={{ justifyContent: 'center' }}>{undoButton}</div>
    </>
  }
  const lean = dx > SWIPE ? 'love' : dx < -SWIPE ? 'no' : ''
  return (
    <>
      <Progress at={at} of={items.length} />
      {err && <div className="banner" role="alert">{err}</div>}
      <div key={p.track_id} className={`sorter-card swipe ${lean}`} style={dx ? { transform: `translateX(${dx}px) rotate(${dx / 40}deg)`, transition: 'none' } : undefined}
           onPointerDown={(e) => { if (!(e.target as Element).closest('a,button')) { start.current = { x: e.clientX, y: e.clientY }; e.currentTarget.setPointerCapture(e.pointerId) } }}
           onPointerMove={(e) => { if (start.current) setDx(e.clientX - start.current.x) }}
           onPointerUp={() => { if (start.current) { start.current = null; if (lean) choose(lean === 'love' ? 'accept' : 'stats_only'); else setDx(0) } }}
           onPointerCancel={() => { start.current = null; setDx(0) }}>
        <div className="small muted">{p.reason}</div>
        <h1 style={{ overflowWrap: 'anywhere' }}>{p.title}</h1>
        <p className="muted" style={{ fontSize: '1.1rem', marginTop: 0 }}>{p.artist}</p>
        <PlayButton track={p} />
      </div>
      <div className="sorter-actions">
        <button onClick={() => choose('stats_only')}><kbd>←</kbd> Not a favourite</button>
        <button onClick={() => choose('snooze')}><kbd>↓</kbd> Later</button>
        <button className="love-btn" onClick={() => choose('accept')}>♥ Love it <kbd>→</kbd></button>
      </div>
      <div className="spread small muted" style={{ minHeight: 44 }}>
        <span className="desktop-hint">Arrow keys choose, Z undoes, Esc finishes.</span>
        <span className="mobile-only">Swipe right for Love, left if not.</span>
        {undoButton}
      </div>
    </>
  )
}

// ------------------------------------------------------------------ moments
function MomentsRound({ onLeave }: { onLeave: () => void }) {
  const { items, at, setAt, err, again } = useRound<Moment>(async () => (await api.moments()).moments)
  const [saved, setSaved] = useState(0)
  if (!items) return err ? <div className="banner">{err}</div> : <div className="empty">Loading…</div>
  if (!items.length) return <Done empty text="No moment is waiting for you." onAgain={again} onLeave={onLeave} />
  const m = items[at]
  if (!m) return <Done text={`${saved} ${saved === 1 ? 'moment' : 'moments'} kept as a memory.`} onAgain={() => { setSaved(0); again() }} onLeave={onLeave} />
  return (
    <>
      <Progress at={at} of={items.length} />
      <div className="sorter-card" style={{ textAlign: 'left' }}>
        <Question key={m.key} m={m} onSaved={() => { setSaved(saved + 1); setAt(at + 1) }} onSkipped={() => setAt(at + 1)} onNext={() => setAt(at + 1)} />
      </div>
    </>
  )
}

// ------------------------------------------------------------------ memories without a date
function Dates({ onLeave }: { onLeave: () => void }) {
  const { items, at, setAt, err, setErr, again } = useRound<UndatedMemory>(api.undatedMemories)
  const [dated, setDated] = useState(0)
  const [busy, setBusy] = useState(false)
  if (!items) return err ? <div className="banner">{err}</div> : <div className="empty">Loading…</div>
  if (!items.length) return <Done empty text="Every place, event and period has a date, or needs none." onAgain={again} onLeave={onLeave} />
  const m = items[at]
  if (!m) return <Done text={`${dated} ${dated === 1 ? 'memory' : 'memories'} dated.`} onAgain={() => { setDated(0); again() }} onLeave={onLeave} />
  const settle = async (month: string | null) => {
    setBusy(true)
    setErr(null)
    try {
      await api.dateMemory(m.memory_id, month)
      if (month) setDated(dated + 1)
      setAt(at + 1)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <>
      <Progress at={at} of={items.length} />
      {err && <div className="banner" role="alert">{err}</div>}
      <DateCard key={m.memory_id} m={m} busy={busy} onSettle={settle} onLater={() => setAt(at + 1)} />
    </>
  )
}

function DateCard({ m, busy, onSettle, onLater }: { m: UndatedMemory; busy: boolean; onSettle: (month: string | null) => void; onLater: () => void }) {
  const [month, setMonth] = useState('')
  const about = [m.period_label, m.notes.slice(0, 160)].find((s) => s && s !== 'From your Excel sheet')
  return (
    <form className="sorter-card" onSubmit={(e) => { e.preventDefault(); onSettle(month) }}>
      <div className="small muted">{KIND[m.kind].icon} {KIND[m.kind].label} · {fmtInt(m.songs)} {m.songs === 1 ? 'song' : 'songs'}</div>
      <h1 style={{ overflowWrap: 'anywhere' }}>When was {m.title}?</h1>
      {about && <p className="muted" style={{ marginTop: 0 }}>{about}</p>}
      {m.tracks.length > 0 && <p className="small muted">{m.tracks.map((t) => t.title).join(' · ')}</p>}
      {m.guesses.length > 0 && (
        <>
          <p className="small" style={{ marginBottom: 6 }}>You played its songs most in:</p>
          <div className="row" style={{ justifyContent: 'center' }}>
            {m.guesses.map((g) => <button key={g.month} type="button" disabled={busy} onClick={() => onSettle(g.month)}>{fmtMonth(g.month)} <span className="small muted">{fmtInt(g.plays)}</span></button>)}
          </div>
        </>
      )}
      <div className="row" style={{ justifyContent: 'center', marginTop: 14 }}>
        <label htmlFor="sort-month" style={{ margin: 0 }}>Another month</label>
        <input id="sort-month" type="month" value={month} onChange={(e) => setMonth(e.target.value)} style={{ width: 190 }} />
        <button className="primary" disabled={busy || !month}>Save</button>
      </div>
      <div className="row" style={{ justifyContent: 'center', marginTop: 14 }}>
        <button type="button" disabled={busy} onClick={onLater}>Later</button>
        <button type="button" className="ghost" disabled={busy} onClick={() => onSettle(null)}>It has no date</button>
      </div>
    </form>
  )
}
