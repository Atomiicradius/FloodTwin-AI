// Thin client for the read-only FloodTwin API (src/floodtwin/api). Every response is an envelope
// { exp_class, provenance, data }. Base URL: VITE_API_URL, or same-origin (dev/preview proxy -> :8000).
import { useEffect, useState } from 'react'

const BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

export async function apiGet(path, signal) {
  let res
  try {
    res = await fetch(`${BASE}${path}`, { signal, headers: { Accept: 'application/json' } })
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new ApiError(`API not reachable at ${BASE || 'this origin'}${path}`, 0)
  }
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* body was not JSON */
    }
    throw new ApiError(String(detail), res.status)
  }
  const env = await res.json()
  if (!env || !('exp_class' in env) || !('provenance' in env)) {
    throw new ApiError(`${path}: response is not an {exp_class, provenance, data} envelope`, 502)
  }
  return env
}

/** useApi(path) -> { status: 'idle'|'loading'|'ok'|'error', env, error }. A null path stays idle. */
export function useApi(path) {
  const [s, setS] = useState({ status: path ? 'loading' : 'idle', env: null, error: null })
  useEffect(() => {
    if (!path) {
      setS({ status: 'idle', env: null, error: null })
      return undefined
    }
    const ctl = new AbortController()
    setS((p) => ({ status: 'loading', env: p.env, error: null }))
    apiGet(path, ctl.signal).then(
      (env) => setS({ status: 'ok', env, error: null }),
      (error) => error.name !== 'AbortError' && setS({ status: 'error', env: null, error }),
    )
    return () => ctl.abort()
  }, [path])
  return s
}

export const CLASS_LABEL = {
  A_unit: 'Class A · unit test',
  B_synthetic: 'Class B · synthetic',
  C_historical: 'Class C · historical data product',
  mixed: 'Mixed classes',
}
