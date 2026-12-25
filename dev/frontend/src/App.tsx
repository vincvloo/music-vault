import { useEffect, useState } from 'react'
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useData } from './components/common'
import { api, UNAUTHORIZED_EVENT } from './lib/api'
import { IconBoard, IconList, IconNote, IconSpark, IconStats, Logo } from './components/icons'
import Board from './pages/Board'
import Imports from './pages/Imports'
import MissingStyles from './pages/MissingStyles'
import NotMusic from './pages/NotMusic'
import Playlists from './pages/Playlists'
import LoveQueue from './pages/LoveQueue'
import { MemoryDetail, MemoryList } from './pages/Memories'
import Review from './pages/Review'
import Settings from './pages/Settings'
import { StatsHow, StatsWhat } from './pages/Stats'
import Styles from './pages/Styles'
import TrackDetail from './pages/TrackDetail'
import Tracks from './pages/Tracks'
import Capsules from './pages/Capsules'
import Eras from './pages/Eras'
import Letters from './pages/Letters'
import OnThisDay from './pages/OnThisDay'
import PeoplePlaces from './pages/PeoplePlaces'
import Evolution from './pages/Evolution'
import Artist from './pages/Artist'
import MyPlaylist from './pages/MyPlaylist'
import Sort from './pages/Sort'
import VersionsPage from './pages/VersionsPage'
import YearReview from './pages/YearReview'
import SearchBox from './components/SearchBox'

export default function App() {
  const [auth, setAuth] = useState<'checking' | 'in' | 'out' | 'down'>('checking')
  const [dev, setDev] = useState(false)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    let wasDown = false
    const look = async () => {
      // A phone that scanned the QR code in Settings → Phone arrives with #pair=…
      const code = new URLSearchParams(location.hash.slice(1)).get('pair')
      if (code) {
        history.replaceState(null, '', location.pathname)
        try { await api.pair(code) } catch (e) { setProblem((e as Error).message) }
      }
      try {
        const s = await api.authStatus()
        if (wasDown) { location.reload(); return }     // it may be a newer version
        setDev(s.dev)
        setAuth(s.authenticated ? 'in' : 'out')
      } catch {
        wasDown = true
        setAuth('down')                       // starting, updating or stopped: not a question of access
        timer = setTimeout(look, 3000)
      }
    }
    void look()
    const onUnauthorized = () => setAuth('out')
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => { clearTimeout(timer); window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized) }
  }, [])

  if (auth === 'checking') return <div className="empty">…</div>
  if (auth === 'down') return <Notice title="Just a moment">Music Vault is starting, or it’s closed on the PC. This page opens by itself as soon as it answers.</Notice>
  if (auth === 'out') return <Notice title="Add this device">{problem && <><strong>{problem}</strong><br /></>}On the PC, open Music Vault, go to Settings → Phone, and scan the QR code with this device.</Notice>
  return (
    <BrowserRouter>
      <Shell dev={dev} onLogout={() => setAuth('out')} />
    </BrowserRouter>
  )
}

function Shell({ dev, onLogout }: { dev: boolean; onLogout: () => void }) {
  const { data: sync } = useData(() => api.sync())
  const counts = sync?.counts
  const toReview = (counts?.review ?? 0) + (counts?.non_music ?? 0)
  const toDecide = counts?.proposals ?? 0
  const statsActive = useLocation().pathname.startsWith('/stats')
  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/" className="brand"><Logo /> Music Vault{dev && <span className="badge">DEV</span>}</Link>
          <nav className="topnav" aria-label="Main">
            <NavLink to="/" end>My board</NavLink>
            <NavLink to="/stats" className={statsActive ? 'active' : ''}>Stats</NavLink>
            <NavLink to="/playlists">Playlists</NavLink>
            <NavLink to="/love">Love</NavLink>
            <NavLink to="/proposals">To decide {toDecide > 0 && <span className="badge love">{toDecide}</span>}</NavLink>
            <NavLink to="/tracks">Tracks</NavLink>
            <NavLink to="/memories">Memories</NavLink>
          </nav>
          <div className="side">
            <SearchBox />
            <NavLink to="/review" className="wide">Review {toReview > 0 && <span className="badge">{toReview}</span>}</NavLink>
            <NavLink to="/settings" className="wide">Settings</NavLink>
            <NavLink to="/imports" className="import">Import</NavLink>
          </div>
        </div>
      </header>
      <main className="main">
        <Routes>
          <Route path="/" element={<Board />} />
          <Route path="/stats" element={<StatsHow />} />
          <Route path="/stats/what" element={<StatsWhat />} />
          <Route path="/stats/eras" element={<Eras />} />
          <Route path="/stats/evolution" element={<Evolution />} />
          <Route path="/wrapped/*" element={<Navigate to="/stats/evolution" replace />} />
          <Route path="/playlists" element={<Playlists />} />
          <Route path="/playlists/mine/:id" element={<MyPlaylist />} />
          <Route path="/artists/:name" element={<Artist />} />
          <Route path="/versions" element={<VersionsPage />} />
          <Route path="/stats/year" element={<YearReview />} />
          <Route path="/sort" element={<Sort />} />
          <Route path="/love" element={<Tracks lovedOnly />} />
          <Route path="/proposals" element={<LoveQueue />} />
          <Route path="/tracks" element={<Tracks />} />
          <Route path="/tracks/:id" element={<TrackDetail />} />
          <Route path="/memories" element={<MemoryList />} />
          <Route path="/memories/people-and-places" element={<PeoplePlaces />} />
          <Route path="/memories/on-this-day" element={<OnThisDay />} />
          <Route path="/memories/letters" element={<Letters />} />
          <Route path="/memories/capsules" element={<Capsules />} />
          <Route path="/memories/:id" element={<MemoryDetail />} />
          <Route path="/review" element={<Review />} />
          <Route path="/review/not-music" element={<NotMusic />} />
          <Route path="/imports" element={<Imports />} />
          <Route path="/styles" element={<Styles />} />
          <Route path="/styles/missing" element={<MissingStyles />} />
          <Route path="/settings" element={<Settings onLogout={onLogout} />} />
          <Route path="*" element={<div className="empty">Page not found.</div>} />
        </Routes>
        <footer className="small muted mobile-links" style={{ marginTop: 32, gap: 16 }}>
          <NavLink to="/love">♥ Love</NavLink>
          <NavLink to="/memories">Memories</NavLink>
          <NavLink to="/review">Review{toReview > 0 ? ` (${toReview})` : ''}</NavLink>
          <NavLink to="/settings">Settings</NavLink>
        </footer>
      </main>
      <nav className="tabbar" aria-label="Main">
        <NavLink to="/" end><IconBoard />Board</NavLink>
        <NavLink to="/stats" className={statsActive ? 'active' : ''}><IconStats />Stats</NavLink>
        <NavLink to="/playlists"><IconList />Playlists</NavLink>
        <NavLink to="/proposals" className={({ isActive }) => (isActive ? 'active love-tab' : '')}><IconSpark />To decide{toDecide > 0 && <span className="badge love">{toDecide}</span>}</NavLink>
        <NavLink to="/tracks"><IconNote />Tracks</NavLink>
      </nav>
    </div>
  )
}

function Notice({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="login">
      <div className="card" role="status">
        <img src="/favicon.svg" width={48} height={48} alt="" />
        <h1 style={{ marginTop: 10 }}>{title}</h1>
        <p className="muted" style={{ marginBottom: 0 }}>{children}</p>
      </div>
    </div>
  )
}
