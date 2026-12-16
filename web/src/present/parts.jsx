import { useMemo } from 'react'
import { prefersReducedMotion } from '../motion/index.js'
import { CLASS_LABEL } from '../api/client.js'
import { CountUp } from '../motion/primitives.jsx'
import { EVIDENCE_LABEL, fmt } from '../domlur/panels.jsx'
import { inferredHelp } from '../copy/index.js'

/* Presentation view building blocks. Every figure is passed in from an API response; nothing is recomputed here
   except display geometry (scales, projections). */

export const EVIDENCE_COLOR = { VERIFIED: '#a78bfa', SUPPORTED: '#34d399', DISPUTED: '#fbbf24', UNVERIFIED: '#94a3b8' }

/* ---- one big number: animated count-up + a plain label ---- */
export function BigNum({ value, decimals = 0, unit, label, tone, duration }) {
  return (
    <div className={`pr-big pr-anim ${tone ?? ''}`}>
      <div className="pr-num">
        <CountUp value={value} decimals={decimals} {...(duration ? { duration } : {})} />
        {unit && <span className="pr-unit">{unit}</span>}
      </div>
      <div className="pr-lbl">{label}</div>
    </div>
  )
}

/* ---- amber key-finding callout (amber = key finding; red is kept for real errors) ---- */
export function Key({ children }) {
  return <div className="pr-key pr-anim" role="note">{children}</div>
}

/* ---- per-screen state when an endpoint is loading or refused ---- */
export function ScreenState({ results }) {
  const bad = results.find((r) => r.status === 'error')
  if (bad) {
    const e = bad.error
    return (
      <div className="pr-err" role="alert">
        <strong>{e.status === 502 ? 'This result was refused by its validator (HTTP 502), so it is not shown.' : e.status === 0 ? 'The API is not reachable.' : `The API returned an error (HTTP ${e.status}).`}</strong>
        <span>{e.message}</span>
      </div>
    )
  }
  if (results.some((r) => r.status === 'loading' && !r.env)) return <p className="pr-loading">Loading from the API…</p>
  return null
}

/* ---- Details: class and provenance badges, limitations, network_version and source files ---- */
export function DetailsBody({ envs, children }) {
  const list = envs.filter(Boolean)
  const classes = [...new Set(list.map((e) => e.exp_class).filter(Boolean))]
  const versions = [...new Set(list.map((e) => e.provenance?.network_version).filter(Boolean))]
  const sources = [...new Set(list.map((e) => e.provenance?.source).filter(Boolean))]
  const status = [...new Set(list.map((e) => e.provenance?.catchment_status).filter(Boolean))]
  const caveats = [...new Set(list.flatMap((e) => e.provenance?.caveats ?? []))]
  return (
    <div className="pr-det-body">
      <div className="pr-chips">
        {classes.map((c) => <span key={c} className="pr-chip">{CLASS_LABEL[c] ?? c}</span>)}
        {status.map((s) => <span key={s} className="pr-chip">Catchment: {s}</span>)}
        {list.flatMap((e) => (e.provenance?.producer ? [e.provenance.producer] : [])).filter((v, i, a) => a.indexOf(v) === i)
          .map((p) => <span key={p} className="pr-chip">Produced by: {p}</span>)}
      </div>
      <dl>
        <dt>network_version</dt>
        <dd>{versions.length ? versions.join(', ') : 'not available'}</dd>
        <dt>Source files</dt>
        <dd>{sources.length ? sources.map((s) => <div key={s}>{s}</div>) : 'not available'}</dd>
      </dl>
      {caveats.length > 0 && (
        <>
          <h4>Limitations</h4>
          <ul>{caveats.map((c) => <li key={c}>{c}</li>)}</ul>
        </>
      )}
      {children}
    </div>
  )
}

/* ---- network map (own copy of the projection so the audit view's panels stay untouched) ---- */
export function project(features, w, h, pad = 14) {
  const pts = []
  const walk = (c) => (typeof c[0] === 'number' ? pts.push(c) : c.forEach(walk))
  features.forEach((f) => f.geometry && walk(f.geometry.coordinates))
  const lat0 = pts.reduce((a, p) => a + p[1], 0) / pts.length
  const k = Math.cos((lat0 * Math.PI) / 180)
  const xs = pts.map((p) => p[0] * k)
  const ys = pts.map((p) => p[1])
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const s = Math.min((w - 2 * pad) / (x1 - x0), (h - 2 * pad) / (y1 - y0))
  const ox = (w - s * (x1 - x0)) / 2
  const oy = (h - s * (y1 - y0)) / 2
  return ([lon, lat]) => [ox + (lon * k - x0) * s, h - (oy + (lat - y0) * s)]
}

export const pathOf = (geom, pr) => {
  const line = (cs) => cs.map((c, i) => `${i ? 'L' : 'M'}${pr(c).map((v) => v.toFixed(1)).join(' ')}`).join('')
  if (geom.type === 'LineString') return line(geom.coordinates)
  if (geom.type === 'MultiLineString') return geom.coordinates.map(line).join('')
  if (geom.type === 'Polygon') return geom.coordinates.map((r) => `${line(r)}Z`).join('')
  if (geom.type === 'MultiPolygon') return geom.coordinates.flatMap((p) => p.map((r) => `${line(r)}Z`)).join('')
  return ''
}

/* The flooding animation is illustrative: it only reveals each drain point's final volume, upstream to downstream.
   There is no time series behind it. Static final state for prefers-reduced-motion and ?lite. */
export const isLite = () => typeof window !== 'undefined' && /[?&]lite\b/.test(window.location.search + window.location.hash)

/* distance along the drain network to the outlet, so the animation can run upstream to downstream */
function upstreamRank(nodes, links, floodByNode) {
  const next = new Map()
  const len = new Map()
  links.forEach((f) => { next.set(f.properties.from_node, f.properties.to_node); len.set(f.properties.from_node, f.properties.length_m ?? 0) })
  const memo = new Map()
  const dist = (id, depth = 0) => {
    if (memo.has(id)) return memo.get(id)
    const n = next.get(id)
    const v = n == null || depth > 400 ? 0 : (len.get(id) ?? 0) + dist(n, depth + 1)
    memo.set(id, v)
    return v
  }
  const ids = nodes.map((f) => f.properties.node_id).filter((id) => (floodByNode?.[id] ?? 0) > 0)
  ids.sort((a, b) => dist(b) - dist(a) || (a < b ? -1 : 1))
  return new Map(ids.map((id, i) => [id, ids.length > 1 ? i / (ids.length - 1) : 0]))
}

function RainFx() {
  const drops = Array.from({ length: 64 }, (_, i) => ({ x: (i * 37.7) % 100, len: 5 + ((i * 13) % 7), delay: ((i * 0.137) % 0.7).toFixed(2), dur: (0.48 + (i % 5) * 0.05).toFixed(2) }))
  return (
    <svg className="pr-rainfx" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      {drops.map((d, i) => (
        <line key={i} x1={d.x} x2={d.x - 1} y1="0" y2={d.len} style={{ animationDelay: `${d.delay}s`, animationDuration: `${d.dur}s` }} />
      ))}
    </svg>
  )
}

export function PresentMap({ nodes, links, connectors, boundary, floodByNode, showConnectors = false, showFlood = false, byEvidence = true, animate = false, visit = 0 }) {
  const W = 760
  const H = 520
  const pr = useMemo(() => project([...(boundary ?? []), ...links], W, H), [boundary, links])
  const maxVol = Math.max(1, ...Object.values(floodByNode ?? {}))
  const play = animate && showFlood && visit > 0 && !prefersReducedMotion() && !isLite()
  const rank = useMemo(() => (animate && showFlood ? upstreamRank(nodes, links, floodByNode) : new Map()), [animate, showFlood, nodes, links, floodByNode])
  return (
    <div className="pr-map">
      {play && <RainFx key={`rain-${visit}`} />}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" preserveAspectRatio="xMidYMid meet"
        aria-label={showFlood ? 'Domlur drainage network with simulated flooding at drain points as discs' : 'Domlur drainage network coloured by evidence status'}>
        {boundary?.map((f, i) => (
          <path key={i} d={pathOf(f.geometry, pr)} fill="rgba(56,189,248,.05)" stroke="rgba(148,163,184,.45)" strokeDasharray="5 5" />
        ))}
        {links.map((f) => (
          <path key={f.properties.link_id} d={pathOf(f.geometry, pr)} fill="none" strokeLinecap="round"
            stroke={byEvidence ? (EVIDENCE_COLOR[f.properties.evidence_status] ?? '#64748b') : '#5f7390'}
            strokeWidth={f.properties.hierarchy === 'primary' ? 4 : 2.4} opacity={byEvidence ? 0.95 : 0.75}>
            <title>{`${f.properties.link_id} · ${EVIDENCE_LABEL[f.properties.evidence_status] ?? f.properties.evidence_status}`}</title>
          </path>
        ))}
        {showConnectors && connectors.map((f, i) => (
          <path key={i} d={pathOf(f.geometry, pr)} fill="none" stroke="#c4b5fd" strokeWidth="2.6" strokeDasharray="6 5" strokeLinecap="round">
            <title>{`${f.properties.conn_id ?? 'connection'} · inferred connection (${inferredHelp(connectors.length)})`}</title>
          </path>
        ))}
        {nodes.map((f) => {
          const id = f.properties.node_id
          const v = showFlood ? (floodByNode?.[id] ?? 0) : 0
          const [x, y] = pr(f.geometry.coordinates)
          const out = f.properties.node_type === 'outfall'
          return (
            <g key={`${id}-${play ? visit : 0}`}>
              {v > 0 && <circle className={play ? 'pr-disc play' : 'pr-disc'} style={play ? { animationDelay: `${(0.35 + (rank.get(id) ?? 0) * 1.3).toFixed(2)}s` } : undefined}
                cx={x} cy={y} r={4 + 26 * Math.sqrt(v / maxVol)} fill="rgba(56,189,248,.30)" stroke="#7dd3fc" strokeWidth="1.2" />}
              <circle cx={x} cy={y} r={out ? 5 : 2.6} fill={out ? '#04070d' : '#e9eff9'} stroke={out ? '#fff' : 'none'} strokeWidth="2" />
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function MapLegend({ connectors, flood, outfalls = false, evidence = true }) {
  return (
    <div className="pr-legend">
      {evidence && Object.keys(EVIDENCE_COLOR).filter((k) => k !== 'VERIFIED').map((k) => (
        <span key={k}><i style={{ background: EVIDENCE_COLOR[k] }} />{EVIDENCE_LABEL[k]}</span>
      ))}
      {connectors && <span title={inferredHelp()}><i className="dash" />Inferred connection</span>}
      {outfalls && <span><i className="ring" />Outfall (water leaves the network)</span>}
      {flood && <span><i className="disc" />Flooding at a drain point (simulator)</span>}
    </div>
  )
}

export { fmt }
