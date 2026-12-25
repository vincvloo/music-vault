import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type SearchResults } from '../lib/api'
import { artistLine, artistUrl, fmtInt, fmtMonth } from '../lib/format'
import { KIND } from '../lib/memoryKinds'
import { IconSearch } from './icons'

/** One search for artists, songs, memories, eras and playlists. Ctrl+K or / opens it. */
export default function SearchBox() {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as Element).closest?.('input,textarea,select,[contenteditable]')
      if ((e.key === 'k' && (e.ctrlKey || e.metaKey)) || (e.key === '/' && !typing && !e.ctrlKey && !e.altKey)) {
        e.preventDefault()
        setOpen(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return (
    <>
      <button className="ghost search-btn" aria-label="Search" title="Search (Ctrl+K)" onClick={() => setOpen(true)}><IconSearch /></button>
      {open && <Panel onClose={() => setOpen(false)} />}
    </>
  )
}

type Row = { key: string; group: string; to: string; label: string; note: string }

/** Groups keep their order, but one holding exactly what you typed comes first. */
function rowsOf(r: SearchResults, q: string): Row[] {
  const exact = new Set<string>()
  const same = (group: string, name: string) => { if (name.toLowerCase() === q.toLowerCase()) exact.add(group) }
  r.artists.forEach((a) => same('Artists', a.artist))
  r.tracks.forEach((t) => same('Songs', t.title))
  r.memories.forEach((m) => same('Memories', m.title))
  r.eras.forEach((e) => same('Eras', e.title))
  r.playlists.forEach((p) => same('Playlists', p.title))
  const rows = [
    ...r.artists.map((a) => ({ key: `a${a.artist}`, group: 'Artists', to: artistUrl(a.artist), label: a.artist, note: `${fmtInt(a.plays)} plays` })),
    ...r.tracks.map((t) => ({ key: t.track_id, group: 'Songs', to: `/tracks/${t.track_id}`, label: `${t.loved ? '♥ ' : ''}${t.title}`, note: artistLine(t) })),
    ...r.memories.map((m) => ({ key: m.memory_id, group: 'Memories', to: `/memories/${m.memory_id}`, label: `${KIND[m.kind].icon} ${m.title}`, note: KIND[m.kind].label })),
    ...r.eras.map((e) => ({ key: e.start, group: 'Eras', to: `/stats/eras#${e.start}`, label: e.title, note: `${fmtMonth(e.start)} – ${e.current ? 'now' : fmtMonth(e.end)}` })),
    ...r.playlists.map((p) => ({ key: p.playlist_id, group: 'Playlists', to: `/playlists/mine/${p.playlist_id}`, label: p.title, note: '' })),
  ]
  return [...rows.filter((x) => exact.has(x.group)), ...rows.filter((x) => !exact.has(x.group))]
}

function Panel({ onClose }: { onClose: () => void }) {
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const [found, setFound] = useState<{ q: string; rows: Row[] } | null>(null)
  const [at, setAt] = useState(0)
  const [err, setErr] = useState<string | null>(null)
  const typed = q.trim()
  useEffect(() => {
    if (!typed) return
    let live = true
    const id = setTimeout(() => api.search(typed)
      .then((r) => { if (live) { setFound({ q: typed, rows: rowsOf(r, typed) }); setAt(0); setErr(null) } })
      .catch((e) => live && setErr((e as Error).message)), 150)
    return () => { live = false; clearTimeout(id) }
  }, [typed])
  const rows = typed ? found?.rows ?? [] : []
  const go = (r: Row) => { onClose(); nav(r.to) }
  useEffect(() => { document.getElementById(`found-${at}`)?.scrollIntoView({ block: 'nearest' }) }, [at])
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.stopPropagation(); onClose() }
    else if (e.key === 'ArrowDown' && rows.length) { e.preventDefault(); setAt((at + 1) % rows.length) }
    else if (e.key === 'ArrowUp' && rows.length) { e.preventDefault(); setAt((at - 1 + rows.length) % rows.length) }
    else if (e.key === 'Enter' && rows[at] && found?.q === typed) { e.preventDefault(); go(rows[at]) }
  }
  return (
    <div className="sheet-backdrop search-back" onClick={onClose}>
      <div className="search-panel" role="dialog" aria-modal="true" aria-label="Search" onClick={(e) => e.stopPropagation()} onKeyDown={onKey}>
        <div className="row" style={{ flexWrap: 'nowrap' }}>
          <input autoFocus type="search" role="combobox" aria-expanded={rows.length > 0} aria-controls="found" aria-activedescendant={rows.length ? `found-${at}` : undefined}
                 aria-label="Search everything" placeholder="An artist, a song, a memory, an era…" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="ghost" onClick={onClose}>Close</button>
        </div>
        {err && <div className="banner" style={{ marginTop: 10 }}>{err}</div>}
        <div id="found" role="listbox" aria-label="Results" className="search-results">
          {rows.map((r, i) => (
            <div key={r.group + r.key} role="presentation">
              {(i === 0 || rows[i - 1].group !== r.group) && <div className="small muted" style={{ padding: '10px 10px 4px' }}>{r.group}</div>}
              <div id={`found-${i}`} role="option" aria-selected={i === at} className="search-row" onClick={() => go(r)} onMouseMove={() => i !== at && setAt(i)}>
                <span className="ellipsis">{r.label}</span><span className="small muted ellipsis">{r.note}</span>
              </div>
            </div>
          ))}
          {typed && found?.q === typed && rows.length === 0 && <div className="empty">Nothing found for “{typed}”.</div>}
        </div>
      </div>
    </div>
  )
}
