import { Link, useSearchParams } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { useData } from '../components/common'
import { api, type Update, type UpdateState, type AiStatus, type Backups as BackupsStatus, type EnrichStatus, type GoogleStatus, type ListenBrainzStatus, type YoutubeStatus } from '../lib/api'
import { fmtDate } from '../lib/format'

const FIELDS: { key: string; label: string; hint: string }[] = [
  { key: 'display_timezone', label: 'Display timezone', hint: 'IANA name, e.g. Europe/Paris. Used for the heatmap and months.' },
  { key: 'proposal_min_plays', label: 'Propose after N plays', hint: 'Counted (≥ 30 s) plays before a track is proposed for All Love.' },
  { key: 'proposal_min_months', label: '…across at least N months', hint: 'Spreads the rule out so a one-week binge isn’t enough.' },
  { key: 'snooze_days', label: 'Snooze length (days)', hint: '' },
]

export default function Settings({ onLogout }: { onLogout: () => void }) {
  const { data } = useData(() => api.settings())
  const [form, setForm] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { if (data) setForm(data) }, [data])

  const save = async () => {
    try {
      await api.saveSettings(form)
      setMsg('Saved.')
    } catch (e) {
      setMsg(String((e as Error).message))
    }
  }

  return (
    <div className="stack">
      <div className="page-head"><h1>Settings</h1></div>
      <div className="card stack" style={{ gap: 12, maxWidth: 520 }}>
        {FIELDS.map((f) => (
          <div key={f.key}>
            <label htmlFor={f.key}>{f.label}</label>
            <input id={f.key} value={form[f.key] ?? ''} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
            {f.hint && <div className="small muted">{f.hint}</div>}
          </div>
        ))}
        <div className="row">
          <button className="primary" onClick={save}>Save</button>
          {msg && <span className="small muted">{msg}</span>}
        </div>
      </div>
      <ThisApp />
      <Phone />
      <Backups />
      <GoogleSync />
      <SpotifySync />
      <Accounts />
      <Enrichment />
      <GeminiStyles />
      <YoutubeDurations />
      <ThisDevice onLogout={onLogout} />
    </div>
  )
}

function ThisDevice({ onLogout }: { onLogout: () => void }) {
  const { data } = useData(() => api.authStatus())
  if (!data || data.local) return null      // the PC itself never signs in
  return (
    <div className="card" style={{ maxWidth: 520 }}>
      <h2>This device</h2>
      <button onClick={async () => { await api.logout(); onLogout() }}>Remove this device</button>
    </div>
  )
}

const UPDATE_STEPS: Partial<Record<UpdateState, string>> = {
  testing: 'Testing the new version… You can keep using the app.',
  building: 'Building the new version… You can keep using the app.',
  closing: 'Closing the app…',
  installing: 'Installing… The app comes back by itself.',
}

function UpdateApp() {
  const [u, setU] = useState<Update | null>(null)
  const [updating, setUpdating] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => {
    let stop = false
    let seen = updating
    const look = async () => {
      try {
        const now = await api.update()
        if (stop) return
        setU(now)
        if (now.can_update && now.running) { seen = true; setUpdating(true) }
        else if (seen && now.can_update) {
          if (now.state === 'done') { location.reload(); return }
          seen = false
          setUpdating(false)
        }
      } catch { /* closed while it installs: keep asking */ }
      if (!stop && seen) timer = setTimeout(look, 2000)
    }
    let timer = setTimeout(look, 0)
    return () => { stop = true; clearTimeout(timer) }
  }, [updating])
  if (!u?.can_update) return null
  const start = async () => {
    setMsg(null)
    try { setU(await api.startUpdate()); setUpdating(true) } catch (e) { setMsg((e as Error).message) }
  }
  return (
    <div>
      <div className="row" style={{ gap: 10 }}>
        <button className={u.available ? 'primary' : ''} disabled={updating} onClick={start}>{updating ? 'Updating…' : u.available ? 'Update' : 'Reinstall'}</button>
        <span className="small muted">{u.available ? 'A new version is ready in the dev folder.' : 'You have the latest version.'} Installed {fmtDate(new Date(u.installed_at * 1000).toISOString(), true)}.</span>
      </div>
      {updating && <p role="status" className="small" style={{ margin: '8px 0 0' }}>{UPDATE_STEPS[u.state] ?? 'Restarting…'}</p>}
      {!updating && u.state === 'failed' && <div className="banner" style={{ marginTop: 8 }}>The last update failed: {u.message} Details are in app\data\update.log.</div>}
      {msg && <div className="banner" style={{ marginTop: 8 }}>{msg}</div>}
    </div>
  )
}

function ThisApp() {
  const { data } = useData(() => api.desktop())
  const [msg, setMsg] = useState<string | null>(null)
  if (!data?.app) return null
  const toggle = async (on: boolean) => {
    setMsg(null)
    try { await api.setStartWithWindows(on) } catch (e) { setMsg(String((e as Error).message)) }
  }
  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>This app</h2>
      <UpdateApp />
      <label className="row" style={{ gap: 8, alignItems: 'center' }}>
        <input type="checkbox" style={{ width: 'auto' }} checked={data.start_with_windows} onChange={(e) => toggle(e.target.checked)} />
        Start with Windows
      </label>
      <p className="small muted" style={{ margin: 0 }}>
        It starts quietly, without opening a window, so syncs, lookups and backups never miss a day. Closing the window leaves
        it running; to stop it, use Quit on its icon near the clock.
      </p>
      {msg && <div className="banner">{msg}</div>}
    </div>
  )
}

function Phone() {
  const { data: who } = useData(() => api.authStatus())
  return who?.local ? <PhoneSetup /> : null
}

function PhoneSetup() {
  const { data, error } = usePhone()
  const [msg, setMsg] = useState<string | null>(null)
  if (!data) return error ? <div className="banner">{error}</div> : null
  const remove = async () => {
    try { await api.removeDevices(); setMsg('Done. A device has to scan the code again to come back.') } catch (e) { setMsg((e as Error).message) }
  }
  const ts = data.tailscale
  return (
    <div className="card stack" style={{ gap: 12, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>Phone</h2>
      <div>
        <strong>Scan this with your phone</strong>
        {data.qr ? (
          <div className="row" style={{ alignItems: 'flex-start', marginTop: 8 }}>
            <img alt="QR code that adds your phone" width={170} height={170} style={{ borderRadius: 8 }} src={`data:image/svg+xml;utf8,${encodeURIComponent(data.qr)}`} />
            <div className="grow small" style={{ minWidth: 200 }}>
              <div>It opens the vault on that phone and remembers it. Nothing to type.</div>
              <p className="muted" style={{ marginBottom: 0 }}>
                {ts.state === 'on'
                  ? 'Works anywhere while Tailscale is on, on both the phone and this PC. In Chrome, choose ⋮ → Install app.'
                  : 'Works on the same Wi-Fi as this PC. If it doesn’t open, allow Python on private networks in the Windows firewall.'}
                {' '}The code changes every few minutes; devices you didn’t add can’t open the vault.
              </p>
            </div>
          </div>
        ) : <p className="small muted">This PC isn’t connected to a network.</p>}
      </div>
      <div>
        <strong>Use it away from home (optional)</strong>
        {ts.state === 'on' ? <p className="small muted" style={{ margin: '2px 0 0' }}>On, through your private Tailscale network.</p> : (
          <>
            <p className="small muted" style={{ margin: '2px 0 6px' }}>
              Tailscale is a free private network between your own devices: the vault never becomes public. It also gives the secure
              address Android needs to install the vault as an app.
            </p>
            <ol className="small" style={{ margin: 0, paddingLeft: 20 }}>
              {ts.state === 'missing' && <li>Install <a href="https://tailscale.com/download" target="_blank" rel="noreferrer">Tailscale</a> on this PC and on your phone, with the same account.</li>}
              {ts.state === 'off' && <li>Open Tailscale on this PC and sign in.</li>}
              <li>In a terminal on this PC, run <code>tailscale serve --bg {data.port}</code> and accept HTTPS if it asks.</li>
              <li>Reload this page: the QR code changes to the new address.</li>
            </ol>
          </>
        )}
      </div>
      <div className="row"><button className="ghost" onClick={remove}>Remove all devices</button>{msg && <span role="status" className="small muted">{msg}</span>}</div>
    </div>
  )
}

/** The QR code expires, so an open page asks for a fresh one. */
function usePhone() {
  const [n, setN] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setN((x) => x + 1), 120_000)
    return () => clearInterval(id)
  }, [])
  return useData(() => api.phone(), [n])
}

const BACKUP_KIND = { auto: 'Daily', manual: 'Made by you', upgrade: 'Before an update', restore: 'Before a restore' }

function Backups() {
  const { data, error } = useData(() => api.backups())
  const [folder, setFolder] = useState('')
  const [asking, setAsking] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const saved = data?.copy_folder
  useEffect(() => { if (saved !== undefined) setFolder(saved) }, [saved])
  if (!data) return error ? <div className="banner">{error}</div> : null
  const run = async (fn: () => Promise<BackupsStatus>, done: string) => {
    setMsg(null)
    setBusy(true)
    try { await fn(); setMsg(done) } catch (e) { setMsg(String((e as Error).message)) } finally { setBusy(false); setAsking(null) }
  }
  const rows = all ? data.backups : data.backups.slice(0, 5)
  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>Backups</h2>
      <p className="small muted" style={{ margin: 0 }}>
        Your whole vault, saved every day while it runs and before each update. Daily backups are thinned out after a week
        (one a week, then one a month, for a year); the ones you make yourself are never deleted.
      </p>
      {data.errors.map((e) => <div key={e} className="banner">{e}</div>)}
      <div className="row">
        <button className="primary" disabled={busy} onClick={() => run(api.backupNow, 'Backup saved.')}>Back up now</button>
        {msg && <span role="status" className="small muted">{msg}</span>}
      </div>
      {rows.length === 0 ? <div className="small muted">No backup yet.</div> : (
        <div className="list">
          {rows.map((b) => (
            <div key={b.name} className="list-item" style={{ flexWrap: 'wrap' }}>
              <div className="grow">
                <div>{fmtDate(b.taken_at_utc, true)}</div>
                <div className="small muted">
                  {BACKUP_KIND[b.kind]} · {(b.bytes / 1e6).toFixed(1)} MB{!b.here ? ' · second folder only' : b.copied ? ' · copied' : ''}
                </div>
              </div>
              {data.can_manage && asking !== b.name && <button className="ghost" disabled={busy} onClick={() => setAsking(b.name)}>Restore</button>}
              {asking === b.name && (
                <div style={{ width: '100%' }}>
                  <p className="small" style={{ margin: '4px 0 8px' }}>
                    Everything in the vault goes back to this date: plays, love, memories and styles. What you have now is backed up first, so you can return to it.
                  </p>
                  <div className="row">
                    <button className="primary" disabled={busy} onClick={() => run(() => api.restoreBackup(b.name), 'Restored. What you had before is in the list, as “Before a restore”.')}>Restore this backup</button>
                    <button disabled={busy} onClick={() => setAsking(null)}>Cancel</button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {data.backups.length > 5 && <button className="ghost" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${data.backups.length}`}</button>}
      <div className="small muted" style={{ overflowWrap: 'anywhere' }}>Saved in {data.folder}</div>
      {data.can_manage && (
        <div>
          <label htmlFor="backup-folder">Second folder (recommended)</label>
          <div className="row">
            <input id="backup-folder" className="grow" value={folder} placeholder="E:\Music Vault backups" onChange={(e) => setFolder(e.target.value)} />
            <button disabled={busy || folder === data.copy_folder} onClick={() => run(() => api.setBackupFolder(folder), folder ? 'Folder saved.' : 'Second folder removed.')}>Save</button>
          </div>
          <div className="small muted">
            Use another drive, so losing this disk doesn't lose your vault. Copies leave out your keys and tokens, but hold your
            full listening history and memories: in a synced folder like OneDrive, they leave this PC.
          </div>
        </div>
      )}
    </div>
  )
}

function YoutubeDurations() {
  const { data } = useData(() => api.youtubeStatus())
  const [st, setSt] = useState<YoutubeStatus | null>(null)
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { if (data) setSt(data) }, [data])
  if (!st) return null

  const run = async (fn: () => Promise<void>) => {
    setMsg(null)
    try { await fn() } catch (e) { setMsg(String((e as Error).message)) }
  }
  const saveKey = (k: string) => run(async () => { setSt(await api.setYoutubeKey(k)); setKey(''); setMsg(k ? 'Key saved.' : 'Key removed.') })
  const fetchAll = () => run(async () => {
    setBusy(true)
    try {
      const r = await api.fetchYoutubeDurations()
      setSt(r.status)
      setMsg(r.error ?? `Done: ${r.fetched.toLocaleString()} videos found, ${r.unavailable.toLocaleString()} private, deleted or live (${r.calls} calls). `
        + `Review sorted by YouTube category: ${r.music_by_category.toLocaleString()} imported as Music, ${r.ignored_by_category.toLocaleString()} set aside.`)
    } finally { setBusy(false) }
  })

  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>YouTube listening time</h2>
      <p className="small muted" style={{ margin: 0 }}>
        YouTube doesn't export how long you listened. The vault estimates it from each video's length, cut short when you
        started the next one. Video lengths come from the YouTube Data API, with your own free key. The same lookup gives each video's YouTube category, used to sort Review.
      </p>
      <p className="small" style={{ margin: 0 }}>
        {st.videos_with_length.toLocaleString()} of {st.videos.toLocaleString()} videos have a length
        {st.videos_unavailable > 0 && ` · ${st.videos_unavailable.toLocaleString()} unavailable`}
        {st.videos_to_fetch > 0 && ` · ${st.videos_to_fetch.toLocaleString()} to fetch`}
        <br />{st.plays_estimated.toLocaleString()} plays estimated · {st.hours_estimated.toLocaleString()} hours
      </p>
      {st.key_from_env ? (
        <p className="small muted" style={{ margin: 0 }}>Using the key from the VAULT_YOUTUBE_API_KEY environment variable.</p>
      ) : (
        <div>
          <label htmlFor="ytkey">API key {st.key_set && <span className="chip small">saved</span>}</label>
          <div className="row">
            <input id="ytkey" type="password" autoComplete="off" placeholder={st.key_set ? 'Paste a new key to replace it' : 'Paste your key'}
                   value={key} onChange={(e) => setKey(e.target.value)} style={{ flex: 1 }} />
            <button disabled={!key.trim()} onClick={() => saveKey(key)}>Save</button>
            {st.key_set && <button className="ghost" onClick={() => saveKey('')}>Remove</button>}
          </div>
          <div className="small muted">Kept on this PC only, in the private vault database. Never shown again.</div>
        </div>
      )}
      <div className="row">
        <button className="primary" disabled={!st.key_set || busy || st.videos_to_fetch === 0} onClick={fetchAll}>
          {busy ? 'Fetching… about a minute' : st.videos_to_fetch === 0 ? 'All videos looked up' : `Look up ${st.videos_to_fetch.toLocaleString()} videos`}
        </button>
      </div>
      {msg && <div className="small">{msg}</div>}
      {!st.key_set && (
        <details className="small">
          <summary>How to get a free key (5 minutes)</summary>
          <ol style={{ paddingLeft: 18 }}>
            <li>Open <a href="https://console.cloud.google.com/projectcreate" target="_blank" rel="noreferrer">Google Cloud console</a> and create a project (e.g. “Music Vault”).</li>
            <li>In that project, enable the <a href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" target="_blank" rel="noreferrer">YouTube Data API v3</a>.</li>
            <li>Go to <a href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noreferrer">Credentials</a> → Create credentials → API key.</li>
            <li>Restrict the key to “YouTube Data API v3”, then paste it above.</li>
          </ol>
          <p className="muted">Free: the vault uses about 1 quota unit per 50 videos, out of 10,000 a day. No billing account needed.</p>
        </details>
      )}
    </div>
  )
}

function Accounts() {
  const { data } = useData(() => api.accounts())
  const [names, setNames] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  if (!data || data.length === 0) return null
  const rename = async (from: string) => {
    const to = (names[from] ?? '').trim()
    if (!to || to === from) return
    setMsg(null)
    try {
      await api.renameAccount(from, to)
      setNames({ ...names, [from]: '' })
      setMsg(data.some((a) => a.account === to) ? `Merged “${from}” into “${to}”.` : `Renamed to “${to}”.`)
    } catch (e) { setMsg(String((e as Error).message)) }
  }
  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>Accounts</h2>
      <p className="small muted" style={{ margin: 0 }}>The account each export came from. Rename one to an existing name to merge them.</p>
      {data.map((a) => (
        <div key={a.account}>
          <div className="small"><strong>{a.account}</strong> · {a.plays.toLocaleString()} plays · {fmtDate(a.first)} → {fmtDate(a.last)}</div>
          <div className="row" style={{ marginTop: 4 }}>
            <input placeholder="New name" value={names[a.account] ?? ''} onChange={(e) => setNames({ ...names, [a.account]: e.target.value })}
                   onKeyDown={(e) => e.key === 'Enter' && rename(a.account)} style={{ flex: 1 }} />
            <button disabled={!(names[a.account] ?? '').trim()} onClick={() => rename(a.account)}>Rename</button>
          </div>
        </div>
      ))}
      {msg && <div className="small">{msg}</div>}
    </div>
  )
}

function Enrichment() {
  const { data } = useData(() => api.enrichStatus())
  const [st, setSt] = useState<EnrichStatus | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { if (data) setSt(data) }, [data])
  const running = st?.job.running ?? false
  // Poll while the lookup runs in the background (it keeps going if you leave this page).
  useEffect(() => {
    if (!running) return
    const id = setInterval(async () => { try { setSt(await api.enrichStatus()) } catch { /* retry next tick */ } }, 3000)
    return () => clearInterval(id)
  }, [running])
  if (!st) return null

  const act = async (fn: () => Promise<EnrichStatus>) => {
    setMsg(null)
    try { setSt(await fn()) } catch (e) { setMsg(String((e as Error).message)) }
  }
  const j = st.job
  const a = st.artists
  const looked = (a.found ?? 0) + (a.not_found ?? 0) + (a.ambiguous ?? 0)
  const bySource = st.tracks_by_source
  const songs = j.phase === 'songs'
  const pct = songs ? (j.songs_total ? Math.round((100 * j.songs_done) / j.songs_total) : 0)
    : (j.total ? Math.round((100 * j.done) / j.total) : 0)
  const songsChecked = (st.songs.found ?? 0) + (st.songs.not_found ?? 0)
  const left = st.artists_left + st.songs_left
  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>Styles & countries</h2>
      <p className="small muted" style={{ margin: 0 }}>
        Looks up each artist on MusicBrainz, a free open music encyclopedia: its styles and country. Then your loved and
        most played songs one by one: their release year, and their own styles when they differ from the artist’s (offered
        to you, never changed without you). Only artist names and song titles are sent. It runs in the background
        and carries on by itself when the vault restarts or new songs arrive. Your Excel styles and styles you set by hand always win.
      </p>
      <p className="small" style={{ margin: 0 }}>
        {looked.toLocaleString()} artists looked up: {(a.found ?? 0).toLocaleString()} found
        {a.ambiguous ? ` · ${a.ambiguous} with several same-name artists` : ''}
        {a.not_found ? ` · ${a.not_found.toLocaleString()} unknown` : ''}
        {' · '}{st.artists_left.toLocaleString()} left
        <br />{songsChecked.toLocaleString()} songs checked · {st.songs_left.toLocaleString()} left
        {st.suggestions_pending > 0 && <> · <Link to="/styles">{st.suggestions_pending} with a different style to review</Link></>}
        <br />Tracks with a style: {((bySource.excel ?? 0) + (bySource.musicbrainz ?? 0) + (bySource.manual ?? 0) + (bySource.ai ?? 0)).toLocaleString()}
        {' '}(sheet {(bySource.excel ?? 0).toLocaleString()} · MusicBrainz {(bySource.musicbrainz ?? 0).toLocaleString()}
        {bySource.manual ? ` · by you ${bySource.manual}` : ''}) · without: {(bySource.unclassified ?? 0).toLocaleString()}
      </p>
      {running && (
        <div>
          <div className="small">{!songs && j.total === 0 ? 'Starting…' : <>{songs ? `Songs ${j.songs_done.toLocaleString()} / ${j.songs_total.toLocaleString()}`
            : `Artists ${j.done.toLocaleString()} / ${j.total.toLocaleString()}`} · {j.current ?? ''}</>}
            {j.eta_minutes != null && (j.total > 0 || songs) && ` · ${j.eta_minutes >= 90 ? `about ${Math.round(j.eta_minutes / 60)} h` : `about ${j.eta_minutes} min`} left`}</div>
          {j.busy > j.done && <div className="small muted">MusicBrainz is busy and asks to slow down, so this goes slower than usual. You can close the page; it keeps going while the vault runs.</div>}
          <div className="progress" style={{ marginTop: 4 }}><div style={{ width: `${pct}%` }} /></div>
        </div>
      )}
      {!running && left > 0 && <div className="small muted">{st.keeps_going ? 'Paused for now; it starts again by itself.' : 'Stopped by you: it won’t start again until you press Continue.'}</div>}
      <div className="row">
        {running
          ? <button onClick={() => act(api.enrichStop)}>Stop</button>
          : <button className="primary" disabled={left === 0} onClick={() => act(api.enrichStart)}>
              {left === 0 ? 'All looked up'
                : st.artists_left > 0 ? `${looked ? 'Continue' : 'Look up'}: ${st.artists_left.toLocaleString()} artists, then ${st.songs_left.toLocaleString()} songs`
                : `Continue: ${st.songs_left.toLocaleString()} songs`}
            </button>}
      </div>
      {!running && j.total + j.songs_total > 0 && <div className="small">Last run: {j.found} artists found, {j.not_found} unknown, {j.ambiguous} unsure · {j.songs_found} songs found, {j.suggested} with a different style, {j.years} release years added{j.errors ? ` · ${j.errors} errors (retried next time)` : ''}.</div>}
      {j.last_error && <div className="small muted">Last error: {j.last_error}</div>}
      <Link className="small" to="/styles">Genres & styles: regroup styles into genres →</Link>
      <Link className="small" to="/styles/missing">Songs without a style, and AI suggestions (Gemini) →</Link>
      {msg && <div className="small">{msg}</div>}
    </div>
  )
}

const STEP: Record<string, string> = {
  requesting: 'Asking Google for an export…',
  waiting: 'Google is preparing the export (from a few minutes to a few hours)…',
  downloading: 'Downloading the export…',
  importing: 'Importing new plays…',
}

function SpotifySync() {
  const { data } = useData(() => api.listenbrainz())
  const [st, setSt] = useState<ListenBrainzStatus | null>(null)
  const [user, setUser] = useState('')
  const [account, setAccount] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { if (data) { setSt(data); setAccount(data.account) } }, [data])
  const running = st?.job.running ?? false
  useEffect(() => {
    if (!running) return
    const id = setInterval(async () => { try { setSt(await api.listenbrainz()) } catch { /* next tick */ } }, 3000)
    return () => clearInterval(id)
  }, [running])
  if (!st) return null
  const act = async (fn: () => Promise<ListenBrainzStatus>) => {
    setMsg(null)
    try { setSt(await fn()) } catch (e) { setMsg(String((e as Error).message)) }
  }
  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>Spotify sync (ListenBrainz)</h2>
      <p className="small muted" style={{ margin: 0 }}>
        ListenBrainz records your Spotify plays (Free accounts too) once linked in listenbrainz.org → Settings → Music services.
        The vault reads them every hour while it runs and catches up on plays made while the PC was off.
        Listens on ListenBrainz are public, so only your user name is needed.
      </p>
      {!st.user ? (
        <div className="row">
          <input placeholder="ListenBrainz user name or profile link" value={user} onChange={(e) => setUser(e.target.value)} style={{ flex: 1 }} />
          <button className="primary" disabled={!user.trim()} onClick={() => act(() => api.setListenBrainzUser(user))}>Connect</button>
        </div>
      ) : (
        <>
          <div className="small">
            User <strong>{st.user}</strong> · {st.plays.toLocaleString()} Spotify plays from ListenBrainz
            {st.last_play_at && ` · last ${fmtDate(st.last_play_at, true)}`}
          </div>
          <div className="small muted">
            {st.paused ? 'Paused.' : st.last_success_at ? `Last sync ${fmtDate(st.last_success_at, true)}${st.next_allowed_at ? ` · next after ${fmtDate(st.next_allowed_at, true)}` : ''}` : 'Not synced yet.'}
          </div>
          {st.last_error && <div className="small">⚠ {st.last_error}</div>}
          {st.job.message && !running && <div className="small">{st.job.message}</div>}
          <div className="row">
            <button className="primary" disabled={running} onClick={() => act(api.listenbrainzSync)}>{running ? 'Syncing…' : 'Sync now'}</button>
            <button className="ghost" onClick={() => act(() => api.listenbrainzSettings({ paused: !st.paused }))}>{st.paused ? 'Resume' : 'Pause'}</button>
            <button className="ghost" onClick={() => act(() => api.setListenBrainzUser(''))}>Disconnect</button>
          </div>
          <label className="small muted" htmlFor="lbaccount" style={{ marginBottom: -6 }}>Spotify plays go to account</label>
          <div className="row">
            <input id="lbaccount" value={account} onChange={(e) => setAccount(e.target.value)} style={{ flex: 1 }} />
            <button disabled={!account.trim() || account === st.account} onClick={() => act(() => api.listenbrainzSettings({ account }))}>Save account</button>
          </div>
        </>
      )}
      {msg && <div className="small">{msg}</div>}
    </div>
  )
}

function GoogleSync() {
  const { data } = useData(() => api.google())
  const { data: accounts } = useData(() => api.accounts(), [])
  const [st, setSt] = useState<GoogleStatus | null>(null)
  const [client, setClient] = useState('')
  const [changing, setChanging] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const [params, setParams] = useSearchParams()
  useEffect(() => { if (data) setSt(data) }, [data])
  // Back from Google's sign-in page.
  useEffect(() => {
    const ok = params.get('google'), err = params.get('google_error')
    if (ok || err) {
      setMsg(err ?? 'Connected. The first sync has started.')
      setParams({}, { replace: true })
    }
  }, [params, setParams])
  const [asking, setAsking] = useState(false)       // reconnecting drops the current access first: say so
  const [leaving, setLeaving] = useState(false)
  const running = st?.job.running ?? false
  useEffect(() => {
    if (!running) return
    const id = setInterval(async () => { try { setSt(await api.google()) } catch { /* next tick */ } }, 5000)
    return () => clearInterval(id)
  }, [running])
  if (!st) return null

  const act = async (fn: () => Promise<GoogleStatus | void>, ok?: string) => {
    setMsg(null)
    try { const r = await fn(); if (r) setSt(r); if (ok) setMsg(ok) } catch (e) { setMsg(String((e as Error).message)) }
  }
  const onPc = ['localhost', '127.0.0.1'].includes(window.location.hostname)
  const connect = () => act(async () => {
    setAsking(false)
    setLeaving(true)
    try {
      window.location.href = (await api.googleConnectUrl()).url
    } catch (e) {
      setLeaving(false)
      setSt(await api.google())
      throw e
    }
  })
  const nextAt = st.next_allowed_at ? new Date(st.next_allowed_at) : null
  const canSync = !running && (st.export_pending || !nextAt || nextAt <= new Date())
  const expiring = st.consent_days_left != null && st.consent_days_left <= 1

  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>YouTube sync (Google)</h2>
      <p className="small muted" style={{ margin: 0 }}>
        Gets your new YouTube and YouTube Music history every day through Google’s official Data Portability API, so you
        don’t need Takeout exports anymore. It runs while the vault runs on the PC.
      </p>

      {(!st.client_set || changing) && (
        <>
          <GoogleSetupSteps />
          <label htmlFor="gclient">OAuth client (paste the downloaded JSON file’s content)</label>
          <textarea id="gclient" rows={3} placeholder='{"installed":{"client_id":"….apps.googleusercontent.com", …}}'
                    value={client} onChange={(e) => setClient(e.target.value)} autoComplete="off" spellCheck={false} />
          <div className="small muted">Kept on this PC only, in the private vault database. Never shown again.</div>
          <div className="row">
            <button className="primary" disabled={!client.trim()} onClick={() => act(async () => {
              const r = await api.setGoogleClient(client); setClient(''); setChanging(false); return r
            }, 'Client saved. Now connect Google.')}>Save client</button>
            {changing && <button className="ghost" onClick={() => setChanging(false)}>Cancel</button>}
          </div>
        </>
      )}

      {st.client_set && !changing && !st.connected && (
        <>
          {st.last_error && <div className="banner" style={{ margin: 0 }}>{st.last_error}</div>}
          <p className="small" style={{ margin: 0 }}>
            Sign in on Google’s page and allow access to your YouTube activity. Google will warn that the app isn’t
            verified: it’s yours, click <em>Continue</em>.
          </p>
          <div className="row">
            <button className="primary" disabled={!onPc || leaving} onClick={connect}>Connect Google</button>
            <button className="ghost" onClick={() => setChanging(true)}>Change client</button>
          </div>
          {!onPc && <div className="small muted">Connect from the PC (http://localhost:8765/settings): Google only sends you back there.</div>}
        </>
      )}

      {st.connected && !changing && (
        <>
          <p className="small" style={{ margin: 0 }}>
            ✓ Connected
            {st.consent_days_left != null && <> · access for {st.consent_days_left} more day{st.consent_days_left === 1 ? '' : 's'}</>}
            <br />Last sync: {st.last_success_at ? fmtDate(st.last_success_at, true) : 'not yet'}
            {nextAt && nextAt > new Date() && <> · next after {fmtDate(st.next_allowed_at, true)}</>}
            {st.paused && <> · <strong>paused</strong></>}
          </p>
          {expiring && (
            <div className="banner" style={{ margin: 0 }}>
              Google access ends {st.consent_days_left === 0 ? 'today' : 'tomorrow'}. While your Google app is in “Testing”,
              Google only allows 7 days: reconnect to keep syncing.
              <div className="row" style={{ marginTop: 6 }}>{onPc && !asking && <button className="primary" disabled={running || leaving} onClick={() => setAsking(true)}>Reconnect</button>}</div>
            </div>
          )}
          {asking && (
            <div className="banner" style={{ margin: 0 }}>
              Reconnecting removes the current access, then opens Google’s page to give it again. Until you finish there,
              the sync is off. It covers the whole Google Cloud project: another app using the same one, such as n8n, may
              have to reconnect too.
              <div className="row" style={{ marginTop: 6 }}>
                <button className="primary" disabled={running} onClick={connect}>Continue to Google</button>
                <button className="ghost" onClick={() => setAsking(false)}>Cancel</button>
              </div>
            </div>
          )}
          {running && <div className="small">{STEP[st.job.step] ?? 'Starting…'}</div>}
          {!running && st.job.message && <div className="small">{st.job.message}</div>}
          {st.last_error && !running && <div className="small muted">Last problem: {st.last_error}</div>}
          <div className="row" style={{ flexWrap: 'wrap' }}>
            <button className="primary" disabled={!canSync || leaving} onClick={() => act(api.googleSync)}>
              {running ? 'Syncing…' : canSync ? 'Sync now' : 'Synced today'}
            </button>
            <button className="ghost" onClick={() => act(() => api.googleSettings({ paused: !st.paused }))}>
              {st.paused ? 'Resume daily sync' : 'Pause daily sync'}
            </button>
            {onPc && !expiring && !asking && <button className="ghost" disabled={running || leaving} onClick={() => setAsking(true)}>Reconnect</button>}
            <button className="ghost" onClick={() => act(api.googleDisconnect, 'Disconnected; Google access removed.')}>Disconnect</button>
          </div>
          <div>
            <label htmlFor="gaccount">Plays from this sync go to account</label>
            <input id="gaccount" list="gaccounts" defaultValue={st.account} style={{ maxWidth: 240 }}
                   onBlur={(e) => e.target.value.trim() && e.target.value.trim() !== st.account &&
                     act(() => api.googleSettings({ account: e.target.value }), 'Saved.')} />
            <datalist id="gaccounts">{accounts?.map((a) => <option key={a.account} value={a.account} />)}</datalist>
            <div className="small muted">Use the account of the Google account you connected.</div>
          </div>
        </>
      )}
      {msg && <div className="small">{msg}</div>}
    </div>
  )
}

function GoogleSetupSteps() {
  return (
    <details className="small" open>
      <summary>One-time setup in Google Cloud (about 10 minutes)</summary>
      <ol style={{ paddingLeft: 18, display: 'grid', gap: 4 }}>
        <li>Open the <a href="https://console.cloud.google.com/" target="_blank" rel="noreferrer">Google Cloud console</a> with
          the Google account whose YouTube history you want, and pick or create a project (e.g. “Music Vault”).</li>
        <li>Enable the <a href="https://console.cloud.google.com/apis/library/dataportability.googleapis.com" target="_blank" rel="noreferrer">Data Portability API</a>.</li>
        <li>Open <a href="https://console.cloud.google.com/auth/overview" target="_blank" rel="noreferrer">Google Auth Platform</a> →
          Get started: app name “Music Vault”, your email, audience <strong>External</strong>.</li>
        <li><a href="https://console.cloud.google.com/auth/audience" target="_blank" rel="noreferrer">Audience</a> → Test users → add your own Google account.
          Leave the app in <strong>Testing</strong>.</li>
        <li><a href="https://console.cloud.google.com/auth/scopes" target="_blank" rel="noreferrer">Data access</a> → Add scopes →
          search <code>dataportability.myactivity.youtube</code>, tick it, save.</li>
        <li><a href="https://console.cloud.google.com/auth/clients" target="_blank" rel="noreferrer">Clients</a> → Create client →
          type <strong>Desktop app</strong> → Create → <strong>Download JSON</strong>.</li>
        <li>Open that file in Notepad, copy everything and paste it below.</li>
      </ol>
      <div className="muted">Works for Google accounts in the EU/EEA. While the app is in Testing, Google lets the vault in for
        7 days at a time: the app reminds you to reconnect.</div>
    </details>
  )
}

function GeminiStyles() {
  const { data } = useData(() => api.aiStatus())
  const [st, setSt] = useState<AiStatus | null>(null)
  const [key, setKey] = useState('')
  const [model, setModel] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => { if (data) { setSt(data); setModel(data.model) } }, [data])
  if (!st) return null
  const run = async (fn: () => Promise<AiStatus>, done: string) => {
    setMsg(null)
    setBusy(true)
    try { const r = await fn(); setSt(r); setModel(r.model); setKey(''); setMsg(done) }
    catch (e) { setMsg(String((e as Error).message)) }
    finally { setBusy(false) }
  }
  return (
    <div className="card stack" style={{ gap: 10, maxWidth: 520 }}>
      <h2 style={{ margin: 0 }}>AI styles (Gemini)</h2>
      <p className="small muted" style={{ margin: 0 }}>
        Suggests styles for artists MusicBrainz can't place. Gemini receives each artist's name and up to 3 song titles, nothing
        else, and you review every answer. On the free tier, Google may use what it receives to improve its products.
      </p>
      {st.key_from_env ? (
        <p className="small muted" style={{ margin: 0 }}>Using the key from the VAULT_GEMINI_API_KEY environment variable.</p>
      ) : (
        <div>
          <label htmlFor="gemkey">API key {st.key_set && <span className="chip small">saved</span>}</label>
          <div className="row">
            <input id="gemkey" type="password" autoComplete="off" placeholder={st.key_set ? 'Paste a new key to replace it' : 'Paste your key'}
                   value={key} onChange={(e) => setKey(e.target.value)} style={{ flex: 1 }} />
            <button disabled={!key.trim() || busy} onClick={() => run(() => api.setGeminiKey(key), 'Key checked with Google and saved.')}>
              {busy && key ? 'Checking…' : 'Save'}
            </button>
            {st.key_set && <button className="ghost" disabled={busy} onClick={() => run(() => api.setGeminiKey(''), 'Key removed.')}>Remove</button>}
          </div>
          <div className="small muted">Checked with Google, then kept on this PC only, in the private vault database. Never shown again.</div>
        </div>
      )}
      <div>
        <label htmlFor="gemmodel">Model</label>
        <div className="row">
          <input id="gemmodel" value={model} onChange={(e) => setModel(e.target.value)} style={{ flex: 1 }} />
          <button disabled={busy || !model.trim() || model === st.model} onClick={() => run(() => api.setGeminiModel(model), 'Model saved.')}>Save</button>
          {st.model !== st.default_model && <button className="ghost" disabled={busy} onClick={() => run(() => api.setGeminiModel(''), 'Back to the default model.')}>Default</button>}
        </div>
        <div className="small muted">Default: {st.default_model}, on Gemini's free tier.</div>
      </div>
      <p className="small" style={{ margin: 0 }}>
        {st.to_ask.toLocaleString()} artists not asked yet · {st.pending.toLocaleString()} suggestions to review · {st.accepted.toLocaleString()} accepted
        {st.job.running && ` · running: ${st.job.done} of ${st.job.total}`}
      </p>
      {msg && <div className="small">{msg}</div>}
      <Link className="small" to="/styles/missing">Ask Gemini and review its suggestions →</Link>
      <Link className="small" to="/playlists">Song languages, for playlists by language →</Link>
    </div>
  )
}
