import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, DATA_CHANGED_EVENT, type Memory, type MemoryKind, type Track } from '../lib/api'
import { artistLine } from '../lib/format'
import { KIND, KINDS } from '../lib/memoryKinds'
import { defaultTarget, isDirect, linkFor, setDefaultTarget, TARGET_LABEL, type Target } from '../lib/launcher'

/** Re-run `load` whenever any mutation happens elsewhere in the app. */
export function useData<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const onChange = () => setTick((t) => t + 1)
    window.addEventListener(DATA_CHANGED_EVENT, onChange)
    return () => window.removeEventListener(DATA_CHANGED_EVENT, onChange)
  }, [])
  useEffect(() => {
    let live = true
    load()
      .then((d) => live && (setData(d), setError(null)))
      .catch((e) => live && setError(String(e.message ?? e)))
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])
  return { data, error, reload: () => setTick((t) => t + 1) }
}

export function PlayButton({ track }: { track: Pick<Track, 'spotify_uri' | 'youtube_video_id' | 'search_fallback'> }) {
  const target = defaultTarget()
  return (
    <a className="btn" href={linkFor(track, target)} target="_blank" rel="noreferrer" title={`Open in ${TARGET_LABEL[target]}`} onClick={(e) => e.stopPropagation()}>
      ▶
    </a>
  )
}

export function LaunchButtons({ track }: { track: Pick<Track, 'spotify_uri' | 'youtube_video_id' | 'search_fallback'> }) {
  const [def, setDef] = useState<Target>(defaultTarget())
  const targets: Target[] = ['spotify', 'ytmusic', 'youtube']
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="row">
        {targets.map((t) => (
          <a key={t} className="btn" href={linkFor(track, t)} target="_blank" rel="noreferrer"
             style={t === def ? { borderColor: 'var(--accent)', fontWeight: 600 } : undefined}>
            ▶ {TARGET_LABEL[t]}
            {!isDirect(track, t) && <span className="muted small"> (search)</span>}
          </a>
        ))}
      </div>
      <div className="small muted">
        Default on this device:{' '}
        <select value={def} style={{ width: 'auto', minHeight: 28, padding: '2px 6px' }}
                onChange={(e) => { setDefaultTarget(e.target.value as Target); setDef(e.target.value as Target) }}>
          {targets.map((t) => <option key={t} value={t}>{TARGET_LABEL[t]}</option>)}
        </select>
      </div>
    </div>
  )
}

export function LoveButton({ trackId, loved }: { trackId: string; loved: boolean }) {
  const [on, setOn] = useState(loved)
  useEffect(() => setOn(loved), [loved])
  return (
    <button className="ghost love" aria-pressed={on} title={on ? 'Remove from All Love' : 'Add to All Love'}
            onClick={async (e) => { e.stopPropagation(); setOn(!on); await api.setLove(trackId, !on) }}>
      {on ? '♥' : '♡'}
    </button>
  )
}

export function TrackRow({ t, right, onMemory }: { t: Track & { plays?: number }; right?: React.ReactNode; onMemory?: (t: Track) => void }) {
  return (
    <div className="list-item">
      <LoveButton trackId={t.track_id} loved={!!t.loved} />
      <Link to={`/tracks/${t.track_id}`} className="grow" style={{ color: 'inherit' }}>
        <div className="ellipsis">{t.title}</div>
        <div className="ellipsis small muted">{artistLine(t)}</div>
      </Link>
      {right}
      {t.plays !== undefined && <span className="num small">{t.plays.toLocaleString()}</span>}
      {onMemory && (
        <button className="ghost" title="Attach a memory" onClick={() => onMemory(t)}>✎</button>
      )}
      <PlayButton track={t} />
    </div>
  )
}

/** Two-tap memory flow: tap ✎ on a track, then pick an existing memory or type a title and save. */
export function MemorySheet({ track, onClose }: { track: Track; onClose: () => void }) {
  const [q, setQ] = useState('')
  const [memories, setMemories] = useState<Memory[]>([])
  const [more, setMore] = useState(false)
  const [people, setPeople] = useState('')
  const [place, setPlace] = useState('')
  const [period, setPeriod] = useState('')
  const [notes, setNotes] = useState('')
  const [kind, setKind] = useState<MemoryKind>('other')
  const [linked, setLinked] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    const id = setTimeout(() => api.memories(q).then(setMemories).catch(() => {}), 150)
    return () => clearTimeout(id)
  }, [q])

  const attach = async (m: Memory) => {
    setBusy(true)
    // Stay open: a song often goes with several memories (Norway + Linh).
    try { await api.linkTrack(m.memory_id, track.track_id); setLinked([...linked, m.title]); setQ('') } catch (e) { setErr(String(e)) } finally { setBusy(false) }
  }
  const create = async () => {
    if (!q.trim()) return
    setBusy(true)
    try {
      await api.createMemory({
        title: q.trim(),
        kind,
        people: people.split(',').map((s) => s.trim()).filter(Boolean),
        place: place || null,
        period_label: period || null,
        notes,
        track_ids: [track.track_id],
      })
      setLinked([...linked, q.trim()]); setQ(''); setMore(false); setKind('other')
      setPeople(''); setPlace(''); setPeriod(''); setNotes('')
    } catch (e) { setErr(String(e)) } finally { setBusy(false) }
  }

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Attach a memory">
        <div className="spread">
          <h2 style={{ margin: 0 }}>Attach a memory</h2>
          <button className={linked.length ? 'primary' : 'ghost'} onClick={onClose} aria-label="Close">{linked.length ? 'Done' : '✕'}</button>
        </div>
        <p className="small muted" style={{ marginTop: 4 }}>{track.title} — {track.artist}</p>
        {linked.length > 0 && <p className="small" style={{ marginTop: 0 }}>✓ Linked: {linked.join(', ')}. Add another, or Done.</p>}
        <input autoFocus placeholder="Search memories, or type a new title" value={q}
               onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && !more && create()} />
        <div className="list" style={{ margin: '8px 0' }}>
          {memories.filter((m) => !linked.includes(m.title)).slice(0, 6).map((m) => (
            <button key={m.memory_id} className="list-item ghost" style={{ textAlign: 'left', width: '100%' }} disabled={busy} onClick={() => attach(m)}>
              <span className="grow">
                <div>{KIND[m.kind]?.icon ?? '✎'} {m.title}</div>
                <div className="small muted">{[m.period_label, m.place, m.people.join(', ')].filter(Boolean).join(' · ')}</div>
              </span>
              <span className="chip">add</span>
            </button>
          ))}
        </div>
        {q.trim() && (
          <div className="stack" style={{ gap: 10 }}>
            {more && (
              <>
                <div><label>People (comma separated)</label><input value={people} onChange={(e) => setPeople(e.target.value)} /></div>
                <div><label>Place</label><input value={place} onChange={(e) => setPlace(e.target.value)} /></div>
                <div><label>Period</label><input placeholder="e.g. Berlin Trip 2022" value={period} onChange={(e) => setPeriod(e.target.value)} /></div>
                <div><label>Notes</label><textarea value={notes} onChange={(e) => setNotes(e.target.value)} /></div>
              </>
            )}
            <div className="row" style={{ flexWrap: 'wrap', gap: 6 }} role="group" aria-label="Type">
              {KINDS.map((k) => (
                <button key={k} className={`small ${kind === k ? 'primary' : 'ghost'}`} onClick={() => setKind(k)}>{KIND[k].icon} {KIND[k].label}</button>
              ))}
            </div>
            <div className="row">
              <button className="primary" disabled={busy} onClick={create}>Save “{q.trim()}”</button>
              {!more && <button className="ghost" onClick={() => setMore(true)}>Add details</button>}
            </div>
          </div>
        )}
        {err && <p className="small" style={{ color: 'var(--series-8)' }}>{err}</p>}
      </div>
    </div>
  )
}
