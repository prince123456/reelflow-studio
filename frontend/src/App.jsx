import { useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { Clapperboard, LogOut, Settings as SettingsIcon, Sparkles } from 'lucide-react'
import { api, onSignedOut } from './api.js'
import Auth from './pages/Auth.jsx'
import Generator from './pages/Generator.jsx'
import Settings from './pages/Settings.jsx'

const link = ({ isActive }) =>
  `flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm ${isActive ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-white'}`

export default function App() {
  const [user, setUser] = useState(undefined) // undefined: checking, null: logged out
  const [error, setError] = useState('')

  useEffect(() => {
    onSignedOut(() => setUser(null))
    api('/auth/me').then(setUser).catch((e) => e.status !== 401 && setError(e.message))
  }, [])

  if (user === null) return <Auth onLogin={setUser} />
  if (!user) return <p className="p-8 text-center text-zinc-500">{error || 'Loading…'}</p>

  const logout = () => api('/auth/logout', { method: 'POST' }).then(() => setUser(null)).catch((e) => window.alert(e.message))

  return (
    <>
      <header className="border-b border-zinc-800">
        <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-4 py-3">
          <span className="mr-auto flex items-center gap-2 font-semibold">
            <Clapperboard className="size-5 text-violet-400" /> ReelFlow Studio
          </span>
          <NavLink to="/" className={link} end><Sparkles className="size-4" /> Generate</NavLink>
          <NavLink to="/settings" className={link}><SettingsIcon className="size-4" /> Settings</NavLink>
          <span className="max-w-48 truncate text-xs text-zinc-500" title={user.email}>{user.email}</span>
          <button className={link({ isActive: false })} onClick={logout}><LogOut className="size-4" /> Log out</button>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Routes>
          <Route path="/" element={<Generator />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </main>
    </>
  )
}
