import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router-dom'
import { Clapperboard, Settings as SettingsIcon, Sparkles } from 'lucide-react'
import Generator from './pages/Generator.jsx'
import Settings from './pages/Settings.jsx'
import { restoreSettings } from './api.js'
import './index.css'

const link = ({ isActive }) =>
  `flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm ${isActive ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-white'}`

await restoreSettings().catch(() => {}) // the pages show their own errors

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <header className="border-b border-zinc-800">
        <nav className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-3">
          <span className="mr-auto flex items-center gap-2 font-semibold">
            <Clapperboard className="size-5 text-violet-400" /> ReelFlow Studio
          </span>
          <NavLink to="/" className={link} end><Sparkles className="size-4" /> Generate</NavLink>
          <NavLink to="/settings" className={link}><SettingsIcon className="size-4" /> Settings</NavLink>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Routes>
          <Route path="/" element={<Generator />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </main>
    </BrowserRouter>
  </StrictMode>,
)
