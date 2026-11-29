import { useEffect, useState } from 'react'

export async function request(path, body) {
  if (import.meta.env.VITE_HOSTED_DEMO === '1') {
    const { browserRequest } = await import('./browserApi')
    return browserRequest(path, body)
  }
  const options = body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }
  const response = await fetch('/api' + path, options)
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : 'Request failed')
  }
  return response.json()
}

export function usePoll(read) {
  const [state, setState] = useState({ data: null, error: '' })
  useEffect(() => {
    let active = true
    let timer
    async function poll() {
      try {
        const data = await read()
        if (active) setState({ data, error: '' })
      } catch {
        if (active) setState(old => ({ ...old, error: 'Connecting to the local simulator…' }))
      } finally {
        if (active) timer = setTimeout(poll, 1000)
      }
    }
    poll()
    return () => { active = false; clearTimeout(timer) }
  }, [read])
  return state
}

export const money = amount => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', maximumFractionDigits: 0,
}).format(amount)

export const label = code => code?.toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase())
export const clock = timestamp => new Date(timestamp.replace(' ', 'T') + 'Z')
  .toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
