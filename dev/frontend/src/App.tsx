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

export default function App() {
  const [auth, setAuth] = useState<'checking' | 'in' | 'out'>('checking')
  const [dev, setDev] = useState(false)
  useEffect(() => {
    api.authStatus().then((s) => { setDev(s.dev); setAuth(s.authenticated ? 'in' : 'out') }).catch(() => setAuth('out'))
    const onUnauthorized = () => setAuth('out')
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [])

  if (auth === 'checking') return <div className="empty">…</div>
  if (auth === 'out') return <Login onIn={() => setAuth('in')} />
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

function Login({ onIn }: { onIn: () => void }) {
  const [pin, setPin] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      await api.login(pin)
      onIn()
    } catch (e) {
      setErr((e as Error).message)
      setPin('')
    }
  }
  return (
    <div className="login">
      <form className="card" onSubmit={submit}>
        <img src="/favicon.svg" width={48} height={48} alt="" />
        <h1 style={{ marginTop: 10 }}>Music Vault</h1>
        <p className="muted small">Enter your PIN. This device will stay signed in.</p>
        <input className="pin-input" type="password" inputMode="numeric" autoComplete="current-password" autoFocus
               value={pin} onChange={(e) => setPin(e.target.value)} aria-label="PIN" />
        <button className="primary" style={{ width: '100%' }} disabled={pin.length < 4}>Unlock</button>
        {err && <p className="small" style={{ color: 'var(--series-8)' }}>{err}</p>}
      </form>
    </div>
  )
}
