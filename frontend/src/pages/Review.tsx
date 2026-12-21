import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useData } from '../components/common'
import { api, type ReviewData } from '../lib/api'
import { fmtDate, fmtInt } from '../lib/format'

export default function Review() {
  const { data } = useData(() => api.review())
  return (
    <div className="stack">
      <div className="page-head">
        <h1>Review</h1>
        <p className="muted small">Uncertain matches and YouTube videos that may not be music. Plays are already counted; this only cleans things up.</p>
      </div>
      {!data ? <div className="empty">Loading…</div> : (
        <>
          <div className="card">
            <h2>Possible duplicates & unreadable rows ({fmtInt(data.totals.matches)})</h2>
            {data.totals.matches > data.matches.length && <Showing shown={data.matches.length} total={data.totals.matches} what="rows" />}
            {data.matches.length === 0 ? <div className="empty small">All clear.</div> : (
              <div className="list">{data.matches.map((m) => <MatchItem key={m.staging_id} m={m} />)}</div>
            )}
          </div>
          <div className="card">
            <h2>YouTube channels to sort ({fmtInt(data.totals.channels)})</h2>
            <p className="small muted" style={{ marginTop: -6 }}>Videos from these channels weren't recognised as music. <strong>Music</strong> imports its videos and
              trusts the channel from now on. <strong>Not music</strong> sets them aside and ignores its next videos too (nothing is deleted; undo below).</p>
            <p className="small" style={{ marginTop: -6 }}>{fmtInt(data.totals.channel_videos)} videos in all.
              {data.totals.channels > data.channels.length && ` Showing the ${data.channels.length} channels with the most videos; the next ones appear as you sort these.`}</p>
            {data.channels.length === 0 ? <div className="empty small">All clear.</div> : (
              <div className="list">
                {data.channels.map((c) => (
                  <div key={c.channel ?? '—'} className="list-item">
                    <span className="grow">
                      <div className="ellipsis">{c.channel ?? '(no channel)'}</div>
                      <div className="small muted ellipsis">{c.n} videos · e.g. {c.example?.replace(/^Watched /, '')}</div>
                    </span>
                    <button onClick={() => api.decideChannel(c.channel, true)}>Music</button>
                    <button className="ghost" onClick={() => api.decideChannel(c.channel, false)}>Not music</button>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="card spread">
            <div><h2 style={{ margin: 0 }}>Songs without a style</h2>
              <span className="small muted">Look their artists up on MusicBrainz, set styles yourself, or let AI suggest some.</span></div>
            <Link className="btn" to="/styles/missing">Review them →</Link>
          </div>
          <div className="card spread">
            <div><h2 style={{ margin: 0 }}>Maybe not music</h2>
              <span className="small muted">Artists with no style or language found: YouTube sketches, science, gaming or compilations?</span></div>
            <Link className="btn" to="/review/not-music">Check them →</Link>
          </div>
          <ByCategory info={data.categories} />
          <IgnoredChannels channels={data.ignored_channels} />
        </>
      )}
    </div>
  )
}

function ByCategory({ info }: { info: ReviewData['categories'] }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const lookUp = async () => {
    setBusy(true); setMsg(null)
    try {
      const r = await api.fetchYoutubeDurations()
      setMsg(r.error ?? `${r.music_by_category.toLocaleString()} imported as Music, ${r.ignored_by_category.toLocaleString()} set aside.`)
    } catch (e) { setMsg((e as Error).message) } finally { setBusy(false) }
  }
  const setAside = info.categories.reduce((n, c) => n + c.videos, 0)
  return (
    <div className="card">
      <h2>Sorted by YouTube category</h2>
      <p className="small muted" style={{ marginTop: -6 }}>
        YouTube files each video in a category. Videos under <strong>Music</strong> are imported; videos under clearly
        non-music ones (Gaming, News, Education…) are set aside. Entertainment, People &amp; Blogs, Comedy and Film often
        hold music, so those stay above for you to decide.
      </p>
      <div className="small">
        {info.music_videos.toLocaleString()} imported as Music · {setAside.toLocaleString()} set aside
      </div>
      {info.to_look_up > 0 && (
        <div className="row" style={{ marginTop: 10 }}>
          {info.key_set
            ? <button className="primary" disabled={busy} onClick={lookUp}>{busy ? 'Looking up… about a minute' : `Look up ${info.to_look_up.toLocaleString()} videos`}</button>
            : <span className="small muted">Add a YouTube API key in Settings → YouTube listening time to sort {info.to_look_up.toLocaleString()} videos.</span>}
        </div>
      )}
      {msg && <div className="small" style={{ marginTop: 6 }}>{msg}</div>}
      <ImportedChannels channels={info.imported} />
      {info.categories.length > 0 && (
        <div className="list" style={{ marginTop: 8 }}>
          {info.categories.map((c) => (
            <div key={c.category} className="list-item">
              <span className="grow">
                <div>{c.name}</div>
                <div className="small muted">{c.videos.toLocaleString()} video{c.videos === 1 ? '' : 's'} set aside{!c.auto && ' · no longer set aside automatically'}</div>
              </span>
              {c.auto && <button className="ghost" onClick={() => api.undoIgnoredCategory(c.category)} title="Put these videos back in the list to sort">Undo</button>}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function ImportedChannels({ channels }: { channels: ReviewData['categories']['imported'] }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [confirm, setConfirm] = useState<string | null>(null)
  if (channels.length === 0) return null
  const shown = channels.filter((c) => (c.channel ?? '').toLowerCase().includes(q.trim().toLowerCase()))
  return (
    <div style={{ marginTop: 10 }}>
      <div className="spread">
        <span className="small">Imported as Music, by channel ({channels.length})</span>
        <button className="ghost" onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Check them'}</button>
      </div>
      {open && (
        <>
          <p className="small muted" style={{ margin: '4px 0 0' }}>
            If a channel isn't music (talks, podcasts, tutorials), <strong>Not music</strong> takes its plays out and ignores it from now on.
          </p>
          {channels.length > 8 && <input placeholder="Find a channel" value={q} onChange={(e) => setQ(e.target.value)} style={{ marginTop: 8, maxWidth: 300 }} />}
          <div className="list" style={{ marginTop: 8, maxHeight: 420, overflowY: 'auto' }}>
            {shown.map((c) => (
              <div key={c.channel} className="list-item">
                <span className="grow">
                  <div className="ellipsis">{c.channel}</div>
                  <div className="small muted ellipsis">{c.videos} video{c.videos === 1 ? '' : 's'} · e.g. {c.example?.replace(/^Watched /, '')}</div>
                </span>
                {confirm === c.channel ? (
                  <>
                    <button className="primary" onClick={() => { setConfirm(null); api.removeImportedChannel(c.channel) }}>Remove {c.videos} play{c.videos === 1 ? '' : 's'}</button>
                    <button className="ghost" onClick={() => setConfirm(null)}>Cancel</button>
                  </>
                ) : <button className="ghost" onClick={() => setConfirm(c.channel)}>Not music</button>}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function IgnoredChannels({ channels }: { channels: ReviewData['ignored_channels'] }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  if (channels.length === 0) return null
  const shown = channels.filter((c) => c.channel.toLowerCase().includes(q.trim().toLowerCase()))
  return (
    <div className="card">
      <div className="spread">
        <h2 style={{ margin: 0 }}>Ignored channels ({channels.length})</h2>
        <button className="ghost" onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Show'}</button>
      </div>
      <p className="small muted" style={{ margin: '6px 0 0' }}>
        Channels you marked “Not music”. Their videos stay on this PC but count nowhere, and new ones are ignored too.
        Undo puts the channel back in the list above.
      </p>
      {open && (
        <>
          {channels.length > 8 && <input placeholder="Find a channel" value={q} onChange={(e) => setQ(e.target.value)} style={{ marginTop: 10, maxWidth: 300 }} />}
          <div className="list" style={{ marginTop: 8 }}>
            {shown.map((c) => (
              <div key={c.channel} className="list-item">
                <span className="grow">
                  <div className="ellipsis">{c.channel}</div>
                  <div className="small muted">{c.videos} video{c.videos === 1 ? '' : 's'}{c.last && ` · last ${fmtDate(c.last)}`}</div>
                </span>
                <button className="ghost" onClick={() => api.undoIgnoredChannel(c.channel)}>Undo</button>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function MatchItem({ m }: { m: ReviewData['matches'][number] }) {
  const [artist, setArtist] = useState('')
  const [title, setTitle] = useState('')
  if (m.source_type === 'excel_legacy' && !m.candidate) {
    return (
      <div className="list-item" style={{ flexWrap: 'wrap' }}>
        <span className="grow">
          <div className="small muted">Excel row, couldn't split into artist and title</div>
          <div>{m.raw_text}</div>
        </span>
        <div className="row" style={{ width: '100%' }}>
          <input placeholder="Artist" value={artist} onChange={(e) => setArtist(e.target.value)} style={{ flex: 1, minWidth: 120 }} />
          <input placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} style={{ flex: 1, minWidth: 120 }} />
          <button className="primary" disabled={!artist || !title} onClick={() => api.resolve(m.staging_id, 'fix', artist, title)}>Save</button>
          <button className="ghost" onClick={() => api.resolve(m.staging_id, 'ignore')}>Skip</button>
        </div>
      </div>
    )
  }
  return (
    <div className="list-item" style={{ flexWrap: 'wrap' }}>
      <span className="grow">
        <div className="small muted">Same track?</div>
        <div>{m.track ? `${m.track.title} — ${m.track.artist}` : m.raw_text}</div>
        <div className="muted">{m.candidate ? `${m.candidate.title} — ${m.candidate.artist}` : '?'}</div>
      </span>
      <div className="row">
        <button className="primary" onClick={() => api.resolve(m.staging_id, 'same')}>Same</button>
        <button onClick={() => api.resolve(m.staging_id, 'different')}>Different</button>
        <button className="ghost" onClick={() => api.resolve(m.staging_id, 'ignore')} title="Remove this play">Ignore</button>
      </div>
    </div>
  )
}

function Showing({ shown, total, what }: { shown: number; total: number; what: string }) {
  return <p className="small muted" style={{ marginTop: -6 }}>Showing the first {fmtInt(shown)} of {fmtInt(total)} {what}; the next ones appear as you sort these.</p>
}
