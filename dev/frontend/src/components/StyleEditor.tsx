import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { StyleTag } from '../lib/api'

/** Style chips; each opens the tracks with that style. The genre shows on hover. */
export function StyleChips({ styles, empty = 'None yet' }: { styles: StyleTag[]; empty?: string }) {
  if (!styles.length) return <span className="small muted">{empty}</span>
  return (
    <span className="chips">
      {styles.map((s) => (
        <Link key={s.style} className="chip" to={`/tracks?style=${encodeURIComponent(s.style)}`} title={`Genre: ${s.genre}`}>
          {s.style}
        </Link>
      ))}
    </span>
  )
}

/** Edit a list of styles: type and press Enter (or pick a suggestion), × to remove. */
export function StyleEditor({ initial, suggestions, onSave, onCancel, saveLabel = 'Save' }: {
  initial: string[]
  suggestions: string[]
  onSave: (styles: string[]) => Promise<void>
  onCancel: () => void
  saveLabel?: string
}) {
  const [list, setList] = useState(initial)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase()
  const add = (value: string) => {
    const v = value.trim()
    if (v && !list.some((s) => same(s, v))) setList([...list, v])
    setText('')
  }
  const save = async () => {
    setBusy(true)
    setError(null)
    // A style typed but not yet added still counts.
    const final = text.trim() && !list.some((s) => same(s, text)) ? [...list, text.trim()] : list
    try { await onSave(final) } catch (e) { setError(String((e as Error).message)); setBusy(false) }
  }
  return (
    <div className="stack" style={{ gap: 8 }}>
      <span className="chips">
        {list.map((s, i) => (
          <span key={s} className="chip">
            {i === 0 && <span title="Main style">★ </span>}{s}
            <button className="chip-x" aria-label={`Remove ${s}`} onClick={() => setList(list.filter((x) => x !== s))}>×</button>
          </span>
        ))}
        {!list.length && <span className="small muted">No styles</span>}
      </span>
      <div className="row">
        <input list="style-suggestions" placeholder="Add a style, e.g. Post-grunge" value={text} autoFocus
               onChange={(e) => setText(e.target.value)}
               onKeyDown={(e) => {
                 if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(text) }
                 if (e.key === 'Backspace' && !text && list.length) setList(list.slice(0, -1))
               }} style={{ flex: 1 }} />
        <button className="ghost" disabled={!text.trim()} onClick={() => add(text)}>Add</button>
        <datalist id="style-suggestions">
          {suggestions.filter((s) => !list.some((x) => same(x, s))).slice(0, 200).map((s) => <option key={s} value={s} />)}
        </datalist>
      </div>
      <div className="small muted">The first style counts most for the genre. Pick from your existing styles or type a new one.</div>
      <div className="row">
        <button className="primary" disabled={busy} onClick={save}>{saveLabel}</button>
        <button className="ghost" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
      {error && <div className="small">{error}</div>}
    </div>
  )
}
