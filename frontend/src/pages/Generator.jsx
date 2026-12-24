import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, Eye, Monitor, Rocket, Smartphone, Trash2 } from 'lucide-react'
import { api, restoreSettings } from '../api.js'
import JobPanel, { isRunning } from '../components/JobPanel.jsx'

const CATEGORIES = ['Motivation', 'Tech/AI', 'Facts', 'Finance', 'Tutorial/Explainer', 'Custom']
const DURATIONS = {
  '9:16': [[30, '30s'], [45, '45s'], [60, '60s'], [90, '90s']],
  '16:9': [[60, '1m'], [120, '2m'], [300, '5m'], [480, '8m']],
}
const PLATFORMS = [['instagram', 'Instagram'], ['facebook', 'Facebook'], ['youtube', 'YouTube']]

export default function Generator() {
  const [form, setForm] = useState({
    format: '9:16', category: 'Motivation', customCategory: '', topic: '', duration: 30,
    voice: 'en-US-AriaNeural', visual_source: 'auto', platforms: [], instagram_16x9: 'crop',
  })
  const [voices, setVoices] = useState([])
  const [ready, setReady] = useState({})
  const [job, setJob] = useState(null)
  const [history, setHistory] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (patch) => setForm((f) => ({ ...f, ...patch }))

  const refreshHistory = useCallback(() => api('/jobs').then((jobs) => {
    setHistory(jobs)
    setJob((current) => current ?? jobs[0] ?? null)
  }).catch((e) => setError(e.message)), [])

  useEffect(() => {
    api('/voices').then(setVoices).catch(() => {})
    api('/settings').then((s) => setReady(s.platforms)).catch(() => {})
    refreshHistory()
  }, [refreshHistory])

  useEffect(() => {
    if (!isRunning(job)) return
    const timer = setTimeout(async () => {
      try {
        const next = await api(`/jobs/${job.id}`)
        setJob((current) => (current?.id === next.id ? next : current))
        if (!isRunning(next)) refreshHistory()
      } catch (e) {
        setError(e.message)
        setJob((current) => current && { ...current }) // try again
      }
    }, 1500)
    return () => clearTimeout(timer)
  }, [job, refreshHistory])

  async function act(request) {
    setBusy(true)
    setError('')
    try {
      setJob(await request())
      refreshHistory()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const generate = (auto_publish) => {
    const { customCategory, ...body } = form
    if (body.category === 'Custom') body.category = customCategory || 'Custom'
    return act(async () => {
      await restoreSettings() // the server may have slept since this page was opened
      return api('/jobs', { method: 'POST', body: { ...body, auto_publish } })
    })
  }
  const publish = (platforms) =>
    act(() => api(`/jobs/${job.id}/publish`, { method: 'POST', body: { platforms, instagram_16x9: form.instagram_16x9 } }))

  async function remove(id) {
    if (!window.confirm('Delete this job and its video files? Published posts stay online.')) return
    try {
      await api(`/jobs/${id}`, { method: 'DELETE' })
      if (job?.id === id) setJob(null)
      refreshHistory()
    } catch (e) {
      setError(e.message)
    }
  }

  const toggle = (p) =>
    set({ platforms: form.platforms.includes(p) ? form.platforms.filter((x) => x !== p) : [...form.platforms, p] })
  const wide = form.format === '16:9'
  const valid = form.topic.trim().length >= 3 && !busy

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[1fr_26rem]">
      <div className="space-y-6">
        <section className="card space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            {[['9:16', '9:16 Vertical', '1080×1920 · Reels & Shorts', Smartphone],
              ['16:9', '16:9 Widescreen', '1920×1080 · YouTube', Monitor]].map(([value, title, sub, Icon]) => (
              <button
                key={value}
                onClick={() => set({ format: value, duration: DURATIONS[value][0][0] })}
                className={`flex items-center gap-3 rounded-xl border p-4 text-left ${form.format === value ? 'border-violet-500 bg-violet-500/10' : 'border-zinc-800 hover:border-zinc-600'}`}
              >
                <Icon className="size-6 text-violet-400" />
                <span><span className="block text-sm font-medium">{title}</span><span className="text-xs text-zinc-500">{sub}</span></span>
              </button>
            ))}
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-sm">
              <span className="text-zinc-400">Category</span>
              <select className="input" value={form.category} onChange={(e) => set({ category: e.target.value })}>
                {CATEGORIES.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-zinc-400">Voice</span>
              <select className="input" value={form.voice} onChange={(e) => set({ voice: e.target.value })}>
                {!voices.some((v) => v.id === form.voice) && <option>{form.voice}</option>}
                {voices.map((v) => <option key={v.id} value={v.id}>{v.id.replace('Neural', '')} ({v.gender})</option>)}
              </select>
            </label>
          </div>
          {form.category === 'Custom' && (
            <input className="input" placeholder="Your category" maxLength={60} value={form.customCategory} onChange={(e) => set({ customCategory: e.target.value })} />
          )}

          <label className="block space-y-1 text-sm">
            <span className="text-zinc-400">Topic / prompt</span>
            <textarea className="input min-h-28" maxLength={4000} placeholder="e.g. Why small daily habits beat big goals" value={form.topic} onChange={(e) => set({ topic: e.target.value })} />
          </label>

          <div className="flex flex-wrap gap-6 text-sm">
            <div className="space-y-1">
              <span className="text-zinc-400">Target duration</span>
              <div className="flex gap-1">
                {DURATIONS[form.format].map(([value, label]) => (
                  <button key={value} onClick={() => set({ duration: value })} className={form.duration === value ? 'btn-primary' : 'btn-ghost'}>{label}</button>
                ))}
              </div>
            </div>
            <label className="space-y-1">
              <span className="block text-zinc-400">Visual source</span>
              <select className="input" value={form.visual_source} onChange={(e) => set({ visual_source: e.target.value })}>
                <option value="auto">Auto (ComfyUI, else Pexels)</option>
                <option value="comfyui">ComfyUI only</option>
                <option value="pexels">Pexels only</option>
              </select>
            </label>
          </div>

          <div className="space-y-2 text-sm">
            <span className="text-zinc-400">Target platforms</span>
            <div className="flex flex-wrap gap-4">
              {PLATFORMS.map(([id, label]) => (
                <label key={id} className="flex items-center gap-2">
                  <input type="checkbox" className="accent-violet-500" checked={form.platforms.includes(id)} onChange={() => toggle(id)} />
                  {label}
                  {ready[id] === false && <span className="text-xs text-amber-400">not configured</span>}
                </label>
              ))}
            </div>
            {wide && form.platforms.includes('instagram') && (
              <div className="rounded-lg border border-amber-900 bg-amber-950/30 p-3 text-amber-200">
                <p className="flex gap-2"><AlertTriangle className="size-4 shrink-0" />Instagram Reels is vertical. Choose what to do with a 16:9 video:</p>
                <select className="input mt-2" value={form.instagram_16x9} onChange={(e) => set({ instagram_16x9: e.target.value })}>
                  <option value="crop">Auto-crop the centre to 9:16 for Instagram</option>
                  <option value="skip">Don't post to Instagram</option>
                </select>
              </div>
            )}
            {!wide && form.duration >= 90 && form.platforms.includes('facebook') && (
              <p className="text-amber-300">Facebook Reels allows 3–90s. A longer video is posted as a normal Page video.</p>
            )}
          </div>

          {error && <p className="text-sm text-red-400">{error}</p>}
          <div className="flex flex-wrap gap-3">
            <button className="btn-primary" disabled={!valid || !form.platforms.length} onClick={() => generate(true)}>
              <Rocket className="size-4" /> Generate & Auto-Publish
            </button>
            <button className="btn-ghost" disabled={!valid} onClick={() => generate(false)}>
              <Eye className="size-4" /> Generate Preview Only
            </button>
          </div>
        </section>

        {history.length > 0 && (
          <section className="card">
            <h2 className="mb-3 font-semibold">History</h2>
            <ul className="divide-y divide-zinc-800">
              {history.map((h) => (
                <li key={h.id} className="flex items-center gap-3 py-2 text-sm">
                  <button className="flex-1 truncate text-left hover:text-violet-300" onClick={() => setJob(h)}>
                    {h.script?.title || h.request.topic}
                  </button>
                  <span className="text-xs text-zinc-500">{h.request.format}</span>
                  <span className={`text-xs ${h.status === 'failed' ? 'text-red-400' : 'text-zinc-400'}`}>{h.status}</span>
                  <button aria-label="Delete job" disabled={isRunning(h)} onClick={() => remove(h.id)} className="text-zinc-600 hover:text-red-400 disabled:opacity-30">
                    <Trash2 className="size-4" />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      {job
        ? <JobPanel job={job} platforms={form.platforms} onPublish={publish} />
        : <div className="card text-sm text-zinc-500">Job progress and the video preview appear here.</div>}
    </div>
  )
}
