import { useState } from 'react'
import { Clapperboard, LogIn, UserPlus } from 'lucide-react'
import { api } from '../api.js'

export default function Auth({ onLogin }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const registering = mode === 'register'

  async function submit(e) {
    e.preventDefault()
    if (registering && password !== confirm) return setError('The two passwords do not match.')
    setBusy(true)
    setError('')
    try {
      onLogin(await api(`/auth/${mode}`, { method: 'POST', body: { email, password } }))
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  const Icon = registering ? UserPlus : LogIn
  const password_ = (label, value, onChange) => (
    <label className="block space-y-1 text-sm">
      <span className="text-zinc-400">{label}</span>
      <input className="input" type="password" required minLength={8} maxLength={200} value={value}
        autoComplete={registering ? 'new-password' : 'current-password'} onChange={(e) => onChange(e.target.value)} />
    </label>
  )

  return (
    <main className="mx-auto max-w-sm px-4 py-16">
      <h1 className="mb-6 flex items-center justify-center gap-2 text-xl font-semibold">
        <Clapperboard className="size-6 text-violet-400" /> ReelFlow Studio
      </h1>
      <form className="card space-y-4" onSubmit={submit}>
        <h2 className="font-semibold">{registering ? 'Create your account' : 'Log in'}</h2>
        <label className="block space-y-1 text-sm">
          <span className="text-zinc-400">Email</span>
          <input className="input" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        {password_(registering ? 'Password (at least 8 characters)' : 'Password', password, setPassword)}
        {registering && password_('Repeat password', confirm, setConfirm)}
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        <button className="btn-primary w-full" disabled={busy}>
          <Icon className="size-4" /> {busy ? 'Please wait…' : registering ? 'Register' : 'Log in'}
        </button>
        <p className="text-center text-sm text-zinc-400">
          {registering ? 'Already have an account?' : 'New here?'}{' '}
          <button type="button" className="text-violet-300 hover:underline" onClick={() => { setMode(registering ? 'login' : 'register'); setError('') }}>
            {registering ? 'Log in' : 'Create an account'}
          </button>
        </p>
      </form>
    </main>
  )
}
