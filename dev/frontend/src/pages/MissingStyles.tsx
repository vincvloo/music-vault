import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useData } from '../components/common'
import { StyleEditor } from '../components/StyleEditor'
import { api, type MissingStyles as Data } from '../lib/api'
import { fmtInt } from '../lib/format'

/* Songs without a style, grouped by artist (styles come from the artist), with why and what to do:
   look the artist up on MusicBrainz, set its styles yourself, or let Gemini suggest some to review. */

const PAGE = 50

export default function MissingStyles() {
  const [params, setParams] = useSearchParams()
  const reason = params.get('reason') ?? ''
  const [limit, setLimit] = useState(PAGE)
  const { data, error, reload } = useData(() => api.missingStyles({ reason: reason || undefined, limit }), [reason, limit])
  const { data: styleList } = useData(() => api.styles(), [])
  const { data: enrich } = useData(() => api.enrichStatus(), [])
  const running = data?.ai.job.running
  useEffect(() => {                       // follow the AI job while it runs
    if (!running) return
    const id = setInterval(reload, 4000)
    return () => clearInterval(id)
  }, [running, reload])
  const suggestions = styleList?.styles.filter((s) => s.tracks > 0).map((s) => s.style) ?? []
  const pick = (r: string) => { setLimit(PAGE); setParams(r ? { reason: r } : {}) }

  return (
    <div className="stack" style={{ gap: 20 }}>
      <div className="page-head">
        <h1>Songs without a style</h1>
        <p className="muted small" style={{ margin: 0 }}>
          {data ? `${fmtInt(data.songs)} songs by ${fmtInt(data.artists)} artists have no style yet, so the style charts and playlists leave them out. ` : ''}
          A song takes its artist's styles, so each artist below fixes all of its songs. <Link to="/styles">Genres & styles →</Link>
          {' '}Some may not be music at all: <Link to="/review/not-music">Maybe not music →</Link>
        </p>
      </div>
      {error && <div className="banner">{error}</div>}
      {data && (
        <>
          <div className="grid grid-2">
            <MusicBrainzCard data={data} running={!!enrich?.job.running} />
            <GeminiCard data={data} />
          </div>

          <div className="row" style={{ gap: 6 }} role="group" aria-label="Why">
            <button className={!reason ? 'primary' : ''} aria-pressed={!reason} onClick={() => pick('')}>All {fmtInt(data.artists)}</button>
            {data.ai_pending > 0 && (
              <button className={reason === 'ai_pending' ? 'primary' : ''} aria-pressed={reason === 'ai_pending'} onClick={() => pick('ai_pending')}>
                AI suggestions to review {fmtInt(data.ai_pending)}
              </button>
            )}
            {data.reasons.map((r) => (
              <button key={r.reason} className={reason === r.reason ? 'primary' : ''} aria-pressed={reason === r.reason} onClick={() => pick(r.reason)}
                      title={`${r.songs} songs`}>
                {r.label} {fmtInt(r.artists)}
              </button>
            ))}
          </div>

          {reason === 'ai_pending' && data.ai_pending > 0 && (
            <div className="card spread" style={{ padding: '10px 16px' }}>
              <span>Look through Gemini's styles below, change the wrong ones, then accept the rest at once.</span>
              <button className="primary" onClick={() => api.aiStylesAcceptAll()}>Accept all with styles</button>
            </div>
          )}

          <div className="card">
            <div className="small muted" style={{ marginBottom: 8 }}>{fmtInt(data.count)} artists, most played first</div>
            {data.rows.length === 0 ? <div className="empty">Nothing here.</div> : (
              <div className="list">{data.rows.map((r) => <ArtistRow key={r.artist_key} r={r} suggestions={suggestions} />)}</div>
            )}
            {data.count > data.rows.length && (
              <div className="row" style={{ justifyContent: 'center', marginTop: 12 }}>
                <button onClick={() => setLimit(limit + PAGE)}>Show more ({fmtInt(data.count - data.rows.length)} left)</button>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function MusicBrainzCard({ data, running }: { data: Data; running: boolean }) {
  const left = data.reasons.find((r) => r.reason === 'not_looked_up')
  return (
    <div className="card stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>1 · MusicBrainz</h2>
      <p className="small muted" style={{ margin: 0 }}>Free and reliable: looks each artist up, about one a second. Only artist names and song titles are sent.</p>
      {left ? <div><span className="big">{fmtInt(left.artists)}</span> <span className="muted">artists not looked up yet ({fmtInt(left.songs)} songs)</span></div>
        : <div className="muted">Every artist has been looked up.</div>}
      {running ? <div className="row"><span>Looking up…</span><Link to="/settings">See progress in Settings</Link></div>
        : left && <div><button className="primary" onClick={() => api.enrichStart()}>Look them up</button></div>}
    </div>
  )
}

function GeminiCard({ data }: { data: Data }) {
  const { ai } = data
  const [err, setErr] = useState<string | null>(null)
  const save = async (fn: () => Promise<unknown>) => {
    setErr(null)
    try { await fn() } catch (e) { setErr(String((e as Error).message)) }
  }
  const job = ai.job
  return (
    <div className="card stack" style={{ gap: 8 }}>
      <div className="spread"><h2 style={{ margin: 0 }}>2 · AI (Gemini)</h2>
        <Link className="small" to="/settings">{ai.model} · key & model in Settings</Link></div>
      <p className="small muted" style={{ margin: 0 }}>
        For artists MusicBrainz can't place. Gemini gets each artist's name and up to 3 song titles, nothing else, and only suggests:
        you review every answer. On the free tier, Google may use what it receives to improve its products.
      </p>
      {!ai.key_set && <div className="small">Add your Gemini API key in <Link to="/settings">Settings → AI styles</Link> first.</div>}
      {err && <div className="banner">{err}</div>}
      {job.running ? (
        <div className="stack" style={{ gap: 6 }}>
          <div>Asking Gemini… {fmtInt(job.done)} of {fmtInt(job.total)} artists · {fmtInt(job.styled)} styled{job.current ? ` · ${job.current}` : ''}</div>
          <div className="bar-track" style={{ height: 8 }}><div className="bar-fill" style={{ width: `${(100 * job.done) / Math.max(job.total, 1)}%`, background: 'var(--accent)' }} /></div>
          <div><button onClick={() => api.aiStylesStop()}>Stop</button></div>
        </div>
      ) : (
        <div className="stack" style={{ gap: 6 }}>
          <div><span className="big">{fmtInt(ai.to_ask)}</span> <span className="muted">artists not asked yet · about {Math.max(1, Math.ceil(ai.to_ask / 25 / 12))} min, {Math.ceil(ai.to_ask / 25)} requests</span></div>
          {job.last_error && <div className="small" style={{ color: 'var(--love-text)' }}>Last run: {job.last_error}</div>}
          {job.total > 0 && !job.last_error && <div className="small muted">Last run: {fmtInt(job.styled)} of {fmtInt(job.done)} artists styled.</div>}
          <div><button className="primary" disabled={!ai.key_set || ai.to_ask === 0} onClick={() => save(() => api.aiStylesStart())}>Ask Gemini</button></div>
        </div>
      )}
    </div>
  )
}

const REASON_SHORT: Record<string, string> = {
  not_looked_up: 'Not looked up', no_tags: 'No style on MusicBrainz', not_found: 'Not on MusicBrainz',
  ambiguous: 'Several on MusicBrainz', no_style: 'Tags aren’t styles', error: 'Lookup failed',
}

function ArtistRow({ r, suggestions }: { r: Data['rows'][number]; suggestions: string[] }) {
  const [editing, setEditing] = useState<string[] | null>(null)
  const ai = r.ai
  return (
    <div className="list-item" style={{ alignItems: 'flex-start', flexWrap: 'wrap' }}>
      <div className="grow" style={{ minWidth: 220 }}>
        <div><strong>{r.artist}</strong> <span className="small muted">· {r.songs} {r.songs === 1 ? 'song' : 'songs'} · {fmtInt(r.plays)} plays{r.loved ? ` · ${r.loved} ♥` : ''}</span></div>
        <div className="small muted ellipsis">
          {r.titles.map((t, i) => <span key={t.track_id}>{i > 0 && ' · '}<Link to={`/tracks/${t.track_id}`} style={{ color: 'inherit' }}>{t.title}</Link></span>)}
        </div>
        <div className="small" style={{ color: 'var(--text-secondary)' }}>{REASON_SHORT[r.reason] ?? r.reason}</div>
      </div>
      {editing ? (
        <div style={{ flex: '1 1 320px' }}>
          <StyleEditor initial={editing} suggestions={suggestions} saveLabel="Save for this artist"
                       onCancel={() => setEditing(null)}
                       onSave={async (styles) => {
                         if (ai?.status === 'pending') await api.aiStylesDecide(r.artist_key, true, styles)
                         else await api.setArtistStyles(r.artist, styles)
                         setEditing(null)
                       }} />
        </div>
      ) : ai && ai.status === 'pending' ? (
        <div className="stack" style={{ gap: 6, flex: '1 1 320px' }}>
          {ai.not_music ? <div className="small">Gemini: <strong>probably not music</strong> (a YouTube channel)</div>
            : ai.styles.length ? <div className="row" style={{ gap: 4 }}><span className="small muted">Gemini:</span>{ai.styles.map((s) => <span key={s} className="chip">{s}</span>)}</div>
              : <div className="small muted">Gemini doesn't know this artist.</div>}
          <div className="row" style={{ gap: 6 }}>
            {ai.styles.length > 0 && <button className="primary" onClick={() => api.aiStylesDecide(r.artist_key, true)}>Accept</button>}
            <button onClick={() => setEditing(ai.styles)}>Edit</button>
            <button className="ghost" onClick={() => api.aiStylesDecide(r.artist_key, false)}>{ai.styles.length ? 'Reject' : 'Dismiss'}</button>
          </div>
        </div>
      ) : (
        <button onClick={() => setEditing([])}>Set styles</button>
      )}
    </div>
  )
}
