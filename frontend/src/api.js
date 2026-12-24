let signedOut = () => {}
export const onSignedOut = (callback) => { signedOut = callback }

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
    const message = Array.isArray(detail) ? detail.map((d) => `${d.loc?.at(-1)}: ${d.msg.replace('Value error, ', '')}`).join('; ') : detail
    if (res.status === 401 && !path.startsWith('/auth/log')) signedOut()
    throw Object.assign(new Error(message || `Request failed (${res.status})`), { status: res.status })
  }
  return data
}
