import { useEffect, useRef, useState } from 'react'
import { Bot, Cloud, Image, Plug, Save, Share2, Stamp, Trash2, Upload } from 'lucide-react'
import { api, remember, remembered } from '../api.js'

// id, label, cost note, where to get a key
const PROVIDERS = [
  ['openrouter', 'OpenRouter (free models)', 'Free with the default model. Paid models are also available.', 'https://openrouter.ai/settings/keys'],
  ['groq', 'Groq (free tier)', 'Free tier with daily limits.', 'https://console.groq.com/keys'],
  ['gemini', 'Google Gemini (free tier)', 'Free tier with daily limits. Google may use free-tier content to improve its products.', 'https://aistudio.google.com/apikey'],
  ['openai', 'OpenAI (paid)', 'Billed to your OpenAI account.', 'https://platform.openai.com/api-keys'],
  ['anthropic', 'Claude by Anthropic (paid)', 'Billed to your Anthropic account.', 'https://platform.claude.com/settings/keys'],
  ['custom', 'Other (OpenAI-compatible)', 'Any service with an OpenAI-compatible API. Enter its base URL and a model name.', ''],
]

function Section({ icon: Icon, title, hint, children }) {
  return (
    <section className="card space-y-3">
      <h2 className="flex items-center gap-2 font-semibold"><Icon className="size-4 text-violet-400" />{title}</h2>
      {hint && <p className="text-xs text-zinc-500">{hint}</p>}
      {children}
    </section>
  )
}

export default function Settings() {
  const [values, setValues] = useState(null)
  const [meta, setMeta] = useState({})
  const [status, setStatus] = useState('')
  const [comfy, setComfy] = useState(null)
  const [keep, setKeep] = useState(() => Boolean(remembered()))
  const [logoVersion, setLogoVersion] = useState(Date.now())
  const fileInput = useRef(null)

  useEffect(() => {
    api('/settings').then((s) => { setValues(s.values); setMeta(s) }).catch((e) => setStatus(e.message))
  }, [])

  if (!values) return <p className="text-zinc-500">{status || 'Loading…'}</p>

  const provider = PROVIDERS.find(([id]) => id === values.llm_provider) ?? PROVIDERS[0]
  const set = (key, value) => setValues((v) => ({ ...v, [key]: value }))

  async function save() {
    setStatus('Saving…')
    try {
      const { logo_file: _, ...body } = values
      const saved = await api('/settings', { method: 'PUT', body })
      remember(body, keep)
      setValues(saved.values)
      setMeta(saved)
      const copy = remembered() ?? {}
      const missed = keep && saved.secrets.some((k) => saved.values[k] && !copy[k])
      setStatus(missed ? 'Saved. To remember keys you saved earlier, type them again and save.' : 'Saved')
    } catch (e) {
      setStatus(e.message)
    }
  }

  async function uploadLogo(file) {
    if (!file) return
    const body = new FormData()
    body.append('file', file)
    try {
      await api('/settings/logo', { method: 'POST', body })
      set('logo_file', 'logo.png')
      setLogoVersion(Date.now())
      setStatus('Logo uploaded')
    } catch (e) {
      setStatus(e.message)
    }
  }

  async function removeLogo() {
    await api('/settings/logo', { method: 'DELETE' }).catch((e) => setStatus(e.message))
    set('logo_file', '')
  }

  // Plain render helpers (not components) so inputs keep focus while typing.
  const field = (name, label, props = {}) => (
    <label className="block space-y-1 text-sm" key={name}>
      <span className="text-zinc-400">{label}</span>
      <input
        className="input"
        value={values[name]}
        onChange={(e) => set(name, e.target.value)}
        onFocus={(e) => e.target.value === '********' && e.target.select()}
        autoComplete="off"
        {...props}
      />
    </label>
  )
  const secret = (name, label) => field(name, label, { type: 'password', autoComplete: 'new-password' })
  const select = (name, label, options, onChange) => (
    <label className="block space-y-1 text-sm">
      <span className="text-zinc-400">{label}</span>
      <select className="input" value={values[name]} onChange={(e) => (onChange ?? ((v) => set(name, v)))(e.target.value)}>
        {options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
    </label>
  )

  return (
    <div className="space-y-4 pb-20">
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Section icon={Bot} title="LLM Configuration">
          {select('llm_provider', 'Provider', PROVIDERS.map(([id, label]) => [id, label]),
            (v) => setValues((s) => ({ ...s, llm_provider: v, llm_model: '', llm_api_key: '' })))}
          <p className="text-xs text-zinc-500">
            {provider[2]}{' '}
            {provider[3] && <a className="text-violet-300 hover:underline" href={provider[3]} target="_blank" rel="noreferrer">Get a key</a>}
          </p>
          {values.llm_provider === 'custom' && field('llm_base_url', 'Base URL', { placeholder: 'https://api.example.com/v1' })}
          {secret('llm_api_key', 'API key')}
          {field('llm_model', values.llm_provider === 'custom' ? 'Model name' : 'Model name (blank = default)', { placeholder: meta.default_models?.[values.llm_provider] })}
        </Section>

        <Section icon={Image} title="Visuals" hint="ComfyUI is used when reachable, otherwise Pexels stock video.">
          {field('comfyui_url', 'ComfyUI server URL', { placeholder: 'http://127.0.0.1:8188' })}
          <div className="flex items-center gap-3">
            <button className="btn-ghost" onClick={async () => {
              setComfy({ message: 'Testing…' })
              setComfy(await api('/settings/test-comfyui', { method: 'POST', body: { url: values.comfyui_url } }).catch((e) => ({ ok: false, message: e.message })))
            }}>
              <Plug className="size-4" /> Test Connection
            </button>
            {comfy && <span className={`text-sm ${comfy.ok ? 'text-emerald-400' : 'text-amber-400'}`}>{comfy.message}</span>}
          </div>
          <label className="block space-y-1 text-sm">
            <span className="text-zinc-400">Workflow (API format). Placeholders: {'{{prompt}} {{width}} {{height}} {{seed}}'}</span>
            <textarea className="input h-48 font-mono text-xs" spellCheck={false} value={values.comfyui_workflow} onChange={(e) => set('comfyui_workflow', e.target.value)} />
          </label>
          <button className="text-xs text-violet-300 hover:underline" onClick={() => set('comfyui_workflow', meta.default_workflow)}>Reset to default workflow</button>
          {secret('pexels_api_key', 'Pexels API key (free)')}
          <a className="text-xs text-violet-300 hover:underline" href="https://www.pexels.com/api/" target="_blank" rel="noreferrer">Get a free Pexels key</a>
        </Section>

        <Section icon={Stamp} title="Branding, Watermark & Captions">
          <div className="flex items-center gap-3">
            {values.logo_file && <img src={`/api/settings/logo?v=${logoVersion}`} alt="Logo" className="h-12 max-w-40 rounded bg-zinc-800 object-contain p-1" />}
            <input ref={fileInput} type="file" accept="image/png" hidden onChange={(e) => { uploadLogo(e.target.files[0]); e.target.value = '' }} />
            <button className="btn-ghost" onClick={() => fileInput.current.click()}><Upload className="size-4" /> Upload PNG</button>
            {values.logo_file && <button className="btn-ghost" onClick={removeLogo}><Trash2 className="size-4" /> Remove</button>}
          </div>
          {select('logo_position', 'Position', [['top-right', 'Top-Right'], ['top-left', 'Top-Left'], ['bottom-right', 'Bottom-Right'], ['bottom-left', 'Bottom-Left']])}
          {field('logo_opacity', `Opacity: ${values.logo_opacity}%`, { type: 'range', min: 10, max: 100, className: 'w-full accent-violet-500' })}
          {field('logo_scale', `Scale: ${values.logo_scale}% of video width`, { type: 'range', min: 3, max: 50, className: 'w-full accent-violet-500' })}
          {select('caption_engine', 'Captions', [['whisper', 'faster-whisper'], ['tts', 'Voiceover timings (faster, exact text)'], ['none', 'No captions']])}
          {select('whisper_model', 'Whisper model', ['tiny', 'base', 'small', 'medium'].map((m) => [m, m]))}
        </Section>

        <Section icon={Cloud} title="Public Media Host (Cloudflare R2)" hint="Meta downloads videos from here. Required for Instagram and Facebook.">
          {field('r2_endpoint', 'Endpoint URL', { placeholder: 'https://<account-id>.r2.cloudflarestorage.com' })}
          {secret('r2_access_key', 'Access key ID')}
          {secret('r2_secret_key', 'Secret access key')}
          {field('r2_bucket', 'Bucket name')}
          {field('r2_public_url', 'Public domain URL', { placeholder: 'https://media.example.com' })}
        </Section>

        <Section icon={Share2} title="Instagram & Facebook">
          {field('ig_user_id', 'Instagram Business Account ID')}
          {secret('ig_access_token', 'Meta long-lived access token')}
          {field('fb_page_id', 'Facebook Page ID')}
          {secret('fb_access_token', 'Page access token')}
        </Section>

        <Section icon={Share2} title="YouTube" hint="Get a refresh token with scripts/get_youtube_refresh_token.py. Unaudited Google API projects can only upload private videos.">
          {field('yt_client_id', 'OAuth client ID')}
          {secret('yt_client_secret', 'OAuth client secret')}
          {secret('yt_refresh_token', 'Refresh token')}
          {select('yt_privacy', 'Privacy', [['public', 'Public'], ['unlisted', 'Unlisted'], ['private', 'Private']])}
          {select('ai_disclosure', 'Label posts as AI-generated (YouTube, Instagram)', [['true', 'Yes'], ['false', 'No']])}
        </Section>
      </div>

      <div className="fixed inset-x-0 bottom-0 border-t border-zinc-800 bg-zinc-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3">
          <button className="btn-primary" onClick={save}><Save className="size-4" /> Save settings</button>
          <label className="flex items-center gap-2 text-sm text-zinc-400" title="Stored unencrypted in this browser. Use only on your own device.">
            <input type="checkbox" className="accent-violet-500" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
            Remember keys in this browser (own device only)
          </label>
          <span className="text-sm text-zinc-400">{status}</span>
        </div>
      </div>
    </div>
  )
}
