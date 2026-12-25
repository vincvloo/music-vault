import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PlayButton, useData } from '../components/common'
import { api } from '../lib/api'
import { fmtInt } from '../lib/format'

export default function VersionsPage() {
  const [limit, setLimit] = useState(40)
  const { data, error } = useData(() => api.versions(limit), [limit])
  return (
    <div className="stack">
      <div>
        <Link to="/tracks" className="small">← Tracks</Link>
        <h1>Versions</h1>
        <p className="muted" style={{ margin: 0 }}>
          Songs you know in more than one version: live, acoustic, remix, cover… Each version keeps its own plays and love in your stats.
          {data && ` ${fmtInt(data.count)} songs.`}
        </p>
      </div>
      {error && <div className="banner">{error}</div>}
      {!data ? !error && <div className="empty">Loading…</div> : (
        <div className="grid grid-2">
          {data.groups.map((g) => (
            <section key={g.versions[0].track_id} className="card">
              <div className="spread" style={{ flexWrap: 'nowrap' }}>
                <div style={{ minWidth: 0 }}><strong className="ellipsis" style={{ display: 'block' }}>{g.title}</strong><span className="small muted">{g.artist}</span></div>
                <span className="small muted" style={{ whiteSpace: 'nowrap' }}>{fmtInt(g.plays)} plays</span>
              </div>
              <div className="list" style={{ marginTop: 6 }}>
                {g.versions.map((t) => (
                  <div key={t.track_id} className="list-item" style={{ padding: '4px 0', gap: 8 }}>
                    <span className="chip">{t.version}</span>
                    <Link to={`/tracks/${t.track_id}`} className="grow ellipsis" style={{ color: 'inherit' }}>{t.loved ? <span className="heart">♥ </span> : null}{t.title}</Link>
                    <span className="small muted tnum">{fmtInt(t.plays)}</span>
                    <PlayButton track={t} />
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
      {data && data.count > data.groups.length && limit < 200 && <button style={{ alignSelf: 'center' }} onClick={() => setLimit(limit + 80)}>Show more</button>}
    </div>
  )
}
