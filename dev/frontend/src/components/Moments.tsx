import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Memory, type MemoryKind, type Moment } from '../lib/api'
import { fmtInt } from '../lib/format'
import { KIND, KINDS } from '../lib/memoryKinds'
import { momentText } from '../lib/moments'
import { PlayButton, useData } from './common'

/* "What was happening?": one moment at a time, found in your plays. Answer, skip for good, or see another. */

export default function Moments() {
  const { data } = useData(() => api.moments())
  const [at, setAt] = useState(0)
  const [saved, setSaved] = useState<{ id: string; title: string } | null>(null)
  if (!data || (data.count === 0 && !saved)) return null
  const m = data.moments[at % Math.max(data.moments.length, 1)]
  return (
    <section className="card" aria-label="What was happening?">
      <div className="spread">
        <h2 style={{ margin: 0 }}>What was happening?</h2>
        <span className="small muted">{fmtInt(data.count)} {data.count === 1 ? 'moment' : 'moments'} to look at · <Link to="/sort?what=moments">Ten in a row</Link></span>
      </div>
      {saved && <p role="status" className="small" style={{ margin: '6px 0 0' }}>✓ Saved in <Link to={`/memories/${saved.id}`}>{saved.title}</Link></p>}
      {m && <Question key={m.key} m={m} onSaved={(id, title) => { setSaved({ id, title }); setAt(0) }} onNext={data.moments.length > 1 ? () => { setSaved(null); setAt(at + 1) } : undefined} />}
    </section>
  )
}

export function Question({ m, onSaved, onNext, onSkipped }: { m: Moment; onSaved: (id: string, title: string) => void; onNext?: () => void; onSkipped?: () => void }) {
  const [title, setTitle] = useState('')
  const [kind, setKind] = useState<MemoryKind>('event')
  const [notes, setNotes] = useState('')
  const [month, setMonth] = useState(m.month)
  const [existing, setExisting] = useState<Memory[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const typed = title.trim()

  useEffect(() => {
    if (!typed) return
    const id = setTimeout(() => api.memories(typed).then(setExisting).catch(() => {}), 200)
    return () => clearTimeout(id)
  }, [typed])

  const send = async (body: Omit<Parameters<typeof api.answerMoment>[0], 'key'>, name: string) => {
    setBusy(true)
    setErr(null)
    try {
      const r = await api.answerMoment({ key: m.key, ...body })
      if (r.memory_id) onSaved(r.memory_id, name)
      else onSkipped?.()
    } catch (e) {
      setErr((e as Error).message)
      setBusy(false)
    }
  }
  const save = () => (m.type === 'when' ? send({ month }, m.title ?? '') : send({ title: typed, kind, notes }, typed))

  return (
    <form className="stack" style={{ gap: 10, marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); void save() }}>
      <div style={{ fontFamily: 'var(--display)', fontSize: '1.15rem', fontWeight: 600 }}>{momentText(m)}</div>
      <div className="list">
        {m.tracks.slice(0, 3).map((t) => (
          <div key={t.track_id} className="list-item" style={{ padding: '4px 0', gap: 8 }}>
            <Link to={`/tracks/${t.track_id}`} className="grow ellipsis" style={{ color: 'inherit' }}>{t.title} <span className="muted">— {t.artist}</span></Link>
            <PlayButton track={t} />
          </div>
        ))}
      </div>
      {m.type === 'when' ? (
        <div><label htmlFor="moment-month">Month</label>
          <input id="moment-month" type="month" required value={month} onChange={(e) => setMonth(e.target.value)} style={{ maxWidth: 220 }} /></div>
      ) : (
        <>
          <input aria-label="Who, where or what" placeholder="A person, a place, what was going on…" value={title} onChange={(e) => setTitle(e.target.value)} />
          {typed && existing.length > 0 && (
            <div className="row" style={{ gap: 6 }}>
              <span className="small muted">Already a memory:</span>
              {existing.slice(0, 5).map((x) => (
                <button key={x.memory_id} type="button" className="small" disabled={busy} onClick={() => send({ memory_id: x.memory_id }, x.title)}>{KIND[x.kind].icon} {x.title}</button>
              ))}
            </div>
          )}
          {typed && (
            <>
              <div className="row" style={{ gap: 6 }} role="group" aria-label="Type">
                {KINDS.map((k) => (
                  <button key={k} type="button" aria-pressed={kind === k} className={`small ${kind === k ? 'primary' : 'ghost'}`} onClick={() => setKind(k)}>{KIND[k].icon} {KIND[k].label}</button>
                ))}
              </div>
              <textarea aria-label="Notes" placeholder="Anything else you remember (optional)" value={notes} onChange={(e) => setNotes(e.target.value)} />
            </>
          )}
        </>
      )}
      <div className="row">
        <button className="primary" disabled={busy || (m.type === 'when' ? !month : !typed)}>Save</button>
        {onNext && <button type="button" disabled={busy} onClick={onNext}>Show another</button>}
        <button type="button" className="ghost" disabled={busy} onClick={() => send({ skip: true }, '')}>Nothing special</button>
      </div>
      {err && <div className="banner">{err}</div>}
    </form>
  )
}
