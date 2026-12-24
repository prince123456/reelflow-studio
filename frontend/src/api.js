const STORE = 'reelflow.settings'
const MASK = '********'

export const remembered = () => {
  try { return JSON.parse(localStorage.getItem(STORE)) } catch { return null }
}

// Keep a copy in this browser, because free hosts wipe the server's disk when they sleep.
export function remember(values, enabled) {
  if (!enabled) return localStorage.removeItem(STORE)
  const typed = Object.entries(values).filter(([k, v]) => k !== 'logo_file' && v !== MASK)
  localStorage.setItem(STORE, JSON.stringify({ ...remembered(), ...Object.fromEntries(typed) }))
}

// Send the copy back if the server has lost the keys.
export async function restoreSettings() {
  const saved = remembered()
  if (!saved) return
  const { values, secrets } = await api('/settings')
  if (secrets.some((k) => saved[k] && !values[k])) await api('/settings', { method: 'PUT', body: saved })
}

export async function api(path, { method = 'GET', body } = {}) {
  const isForm = body instanceof FormData
  const res = await fetch(`/api${path}`, {
    method,
    headers: body && !isForm ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
  })
  if (res.status === 204) return null
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const detail = data?.detail
    const message = Array.isArray(detail) ? detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('; ') : detail
    throw new Error(message || `Request failed (${res.status})`)
  }
  return data
}
