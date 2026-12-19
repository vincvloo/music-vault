import { useEffect, useRef, useState } from 'react'
import { useData } from '../components/common'
import { api, type ImportResult } from '../lib/api'
import { daysAgo, fmtDate } from '../lib/format'

const SOURCE_LABEL: Record<string, string> = {
  youtube_takeout: 'YouTube Takeout',
  youtube_portability: 'YouTube (Data Portability)',
  spotify_extended: 'Spotify Extended history',
  spotify_account_data: 'Spotify Account data',
  listenbrainz: 'ListenBrainz',
  excel_legacy: 'Excel sheet',
}

const ACCEPTED = /\.(json|html|zip|xlsx|xlsm)$/i

export default function Imports() {
  const { data: sync } = useData(() => api.sync())
  const [status, setStatus] = useState<string | null>(null)
  const [progress, setProgress] = useState(0)
  const [results, setResults] = useState<ImportResult[]>([])
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  // Which account the export comes from; remembered on this device.
  const [account, setAccount] = useState(() => localStorage.getItem('vault.importAccount') || 'Main')
  const { data: accounts } = useData(() => api.accounts(), [])
  useEffect(() => { localStorage.setItem('vault.importAccount', account) }, [account])
  const input = useRef<HTMLInputElement>(null)
  const busy = status !== null

  const upload = async (list: FileList | File[] | null) => {
    const files = Array.from(list ?? []).filter((f) => ACCEPTED.test(f.name))
    if (!files.length) {
      if (list && Array.from(list).length) setError('Only .json, .html, .zip, .xlsx or .xlsm files can be imported.')
      return
    }
    setError(null)
    setResults([])
    const out: ImportResult[] = []
    try {
      for (const [i, f] of files.entries()) {
        const label = files.length > 1 ? `${f.name} (${i + 1}/${files.length})` : f.name
        setProgress(0)
        setStatus(`Uploading ${label}`)
        out.push(...(await api.upload(f, (p) => {
          setProgress(p)
          if (p >= 1) setStatus(`Importing ${label}… large exports can take a minute`)
        }, account.trim())))
        setResults([...out])
      }
    } catch (e) {
      setError(String((e as Error).message))
    } finally {
      setStatus(null)
      if (input.current) input.current.value = ''
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <h1>Imports & sync</h1>
        <p className="muted small">Re-importing the same file is safe: nothing is counted twice.</p>
      </div>
      {sync?.warnings.map((w) => <div key={w} className="banner">⚠ {w}</div>)}

      <div className="card">
        <h2>Import a file</h2>
        <p className="small muted" style={{ marginTop: -6 }}>
          YouTube Takeout <code>watch-history.json</code> / <code>.html</code> or the whole Takeout <code>.zip</code>, Spotify <code>Streaming_History_Audio_*.json</code> / <code>StreamingHistory_music_*.json</code> or the <code>.zip</code>, or your Excel sheet.
        </p>
        <div
          className={`dropzone${dragging ? ' over' : ''}${busy ? ' busy' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); if (!busy) upload(e.dataTransfer.files) }}
        >
          {busy ? (
            <div style={{ width: '100%', maxWidth: 420 }}>
              <div className="small" style={{ marginBottom: 8 }}>{status}</div>
              <div className="progress" role="progressbar" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100}>
                <div className={progress >= 1 ? 'indeterminate' : ''} style={{ width: `${Math.round(progress * 100)}%` }} />
              </div>
            </div>
          ) : (
            <>
              <div style={{ fontSize: '2rem' }}>📥</div>
              <button className="primary" onClick={() => input.current?.click()}>Choose files</button>
              <div className="small muted desktop-hint">or drop them here</div>
            </>
          )}
          <input ref={input} type="file" multiple accept=".json,.html,.zip,.xlsx,.xlsm" hidden onChange={(e) => upload(e.target.files)} />
        </div>
        <div style={{ marginTop: 12, maxWidth: 360 }}>
          <label htmlFor="account">Account this export comes from</label>
          <input id="account" list="accounts" value={account} onChange={(e) => setAccount(e.target.value)}
                 placeholder="Main" disabled={busy} />
          <datalist id="accounts">{accounts?.map((a) => <option key={a.account} value={a.account} />)}</datalist>
          <div className="small muted">E.g. “Main” or “Old Google account”. Lets you filter the dashboard by account. The Excel sheet ignores it.</div>
        </div>
        <p className="small muted">Uploaded files are kept on the PC in <code>data/uploads/</code> (private, never pushed to GitHub).</p>
        {error && <div className="banner" style={{ marginTop: 10, whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}>{error}</div>}
        {results.map((r, i) => (
          <div key={i} className="card" style={{ marginTop: 10 }}>
            <strong>{r.file}</strong> <span className="chip">{SOURCE_LABEL[r.source_type] ?? r.source_type}</span>
            {r.account && <span className="chip" style={{ marginLeft: 6 }}>👤 {r.account}</span>}
            <div className="small" style={{ marginTop: 6 }}>
              {r.source_type === 'excel_legacy'
                ? `${r.records_in} rows · ${r.loved} loved · ${r.review} to review · ${r.already_imported} already imported`
                : `${r.records_in} records · ${r.plays_added} new plays · ${r.duplicates_skipped} duplicates merged · ${r.non_music} possible non-music · ${r.review} to review · ${r.already_imported} already imported`}
            </div>
            {r.first_play && <div className="small muted">{fmtDate(r.first_play)} → {fmtDate(r.last_play)}</div>}
            {r.notes.map((n) => <div key={n} className="banner" style={{ marginTop: 8 }}>⚠ {n}</div>)}
          </div>
        ))}
      </div>

      <div className="card">
        <h2>Sources</h2>
        {!sync ? <div className="empty small">Loading…</div> : sync.sources.length === 0 ? <div className="empty small">Nothing imported yet.</div> : (
          <div className="list">
            {sync.sources.map((s) => (
              <div key={s.source_type} className="list-item">
                <span className="grow">{SOURCE_LABEL[s.source_type] ?? s.source_type}</span>
                <span className="small muted">newest play {daysAgo(s.last_event_at_utc)} · imported {daysAgo(s.last_success_at_utc)}</span>
              </div>
            ))}
          </div>
        )}
        <p className="small muted">Automatic sync (ListenBrainz hourly, YouTube daily) arrives in milestone 3.</p>
      </div>

      <div className="card">
        <h2>Recent imports</h2>
        {sync?.runs.length ? (
          <div className="list">
            {sync.runs.map((r) => (
              <div key={r.run_id} className="list-item small">
                <span className="grow">{SOURCE_LABEL[r.source_type] ?? r.source_type}{r.account ? ` · ${r.account}` : ''}{r.gap_detected ? ' ⚠ gap' : ''}</span>
                <span className="muted">{r.plays_added} new · {fmtDate(r.started_at_utc, true)}</span>
              </div>
            ))}
          </div>
        ) : <div className="empty small">None yet.</div>}
      </div>
    </div>
  )
}
