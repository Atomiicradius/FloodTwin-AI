import { useMemo, useState } from 'react'
import { CLASS_LABEL } from '../api/client.js'

export const DOMLUR_LABEL = 'Domlur (proposed catchment, synthetic experiments, class B)'

const EVIDENCE_COLOR = { VERIFIED: '#a78bfa', SUPPORTED: '#34d399', DISPUTED: '#fbbf24', UNVERIFIED: '#94a3b8' }
const EVIDENCE_LABEL = { VERIFIED: 'Observed / verified', SUPPORTED: 'Supported', DISPUTED: 'Disputed', UNVERIFIED: 'Unverified' }
const fmt = (v, d = 0) => (v == null || Number.isNaN(v) ? '–' : Number(v).toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: d }))

/* ---- badges: always say what the numbers are (exp_class from the API, never assumed) ---- */
export function ClassBadges({ envs }) {
  const classes = [...new Set(envs.map((e) => e?.exp_class).filter(Boolean))]
  const out = classes
    .filter((c) => c !== 'B_synthetic')
    .map((c) => (
      <span key={c} className="dl-chip data" title={`API exp_class = ${c}. This panel shows an input data layer, not a model result.`}>
        {c === 'C_historical' ? 'Input data: mapped layers, not model results' : (CLASS_LABEL[c] ?? c)}
      </span>
    ))
  // Every panel on this page belongs to the class B synthetic experiment set, whatever its own label.
  out.push(
    <span key="B" className="dl-chip b" title="exp_class = B_synthetic">Class B · synthetic</span>,
    <span key="syn" className="dl-chip syn">Synthetic storm · not validation</span>,
  )
  return <>{out}</>
}

/* ---- provenance footer with the API's own caveats ---- */
function Provenance({ envs }) {
  const [open, setOpen] = useState(false)
  const caveats = [...new Set(envs.flatMap((e) => e?.provenance?.caveats ?? []))]
  // Identity of the network is the semantic network_version; raw file hashes are only informational.
  const versions = [...new Set(envs.map((e) => e?.provenance?.network_version).filter(Boolean))]
  return (
    <div className="dl-foot">
      <span title="Semantic network identity (content hash of the network tables), same on every machine">
        network_version: {versions.length ? versions.join(', ') : 'not available'}
      </span>
      {envs.map((e, i) => (
        <span key={i} title={e.provenance.source}>
          source: {e.provenance.source.split('/').slice(-2).join('/')}
          {e.provenance.sha256 ? ` · file hash (varies by machine) ${e.provenance.sha256.slice(0, 8)}` : ''}
        </span>
      ))}
      {caveats.length > 0 && (
        <button onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {open ? 'Hide' : 'Show'} limitations &amp; provenance ({caveats.length})
        </button>
      )}
      {open && (
        <ul className="dl-cav" style={{ flexBasis: '100%' }}>
          {caveats.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

export const FEW = 30

export function NChip({ n, title }) {
  return <span className="dl-chip" title={title ?? 'Number of sampled scenarios or ensemble members, from the API'}>n = {n}</span>
}

export function FewSamples({ n }) {
  return n < FEW ? (
    <p className="sub" style={{ margin: '8px 0 0', color: '#fcd34d' }}>Few samples: illustrates the mechanics, not an uncertainty result.</p>
  ) : null
}

export function Panel({ title, sub, envs, aside, n, nTitle, className = '', children }) {
  return (
    <section className={`dl-panel ${className}`}>
      <div className="dl-ptitle">
        <h2>{title}</h2>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <ClassBadges envs={envs} />
          {n != null && <NChip n={n} title={nTitle} />}
          <span className="dl-chip warn" title="Catchment status from the API">Proposed catchment</span>
        </div>
      </div>
      {sub && <p className="sub">{sub}</p>}
      {aside}
      {children}
      <Provenance envs={envs} />
    </section>
  )
}

export function Pending({ title, planned }) {
  return (
    <section className="dl-panel dl-pending">
      <div className="dl-ptitle">
        <h2>{title}</h2>
        <span className="dl-chip">No data yet</span>
      </div>
      <p className="sub">Planned (Role C): {planned}</p>
    </section>
  )
}

/* ---- network map ---- */
function project(features, w, h, pad = 18) {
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

const pathOf = (geom, pr) => {
  const line = (cs) => cs.map((c, i) => `${i ? 'L' : 'M'}${pr(c).map((v) => v.toFixed(1)).join(' ')}`).join('')
  if (geom.type === 'LineString') return line(geom.coordinates)
  if (geom.type === 'MultiLineString') return geom.coordinates.map(line).join('')
  if (geom.type === 'Polygon') return geom.coordinates.map((r) => `${line(r)}Z`).join('')
  if (geom.type === 'MultiPolygon') return geom.coordinates.flatMap((p) => p.map((r) => `${line(r)}Z`)).join('')
  return ''
}

export function NetworkMap({ nodes, links, connectors, boundary, floodByNode, scenarioLabel }) {
  const W = 760
  const H = 520
  const pr = useMemo(() => project([...(boundary ?? []), ...links], W, H), [boundary, links])
  const maxVol = Math.max(1, ...Object.values(floodByNode ?? {}))
  return (
    <>
      <svg className="dl-svg" viewBox={`0 0 ${W} ${H}`} width="100%" role="img"
        aria-label={`Domlur drainage network coloured by evidence status; node size shows simulated flood volume for ${scenarioLabel}`}>
        {boundary?.map((f, i) => (
          <path key={i} d={pathOf(f.geometry, pr)} fill="rgba(56,189,248,.04)" stroke="rgba(148,163,184,.35)" strokeDasharray="4 4" />
        ))}
        {links.map((f) => (
          <path key={f.properties.link_id} d={pathOf(f.geometry, pr)} fill="none" strokeLinecap="round"
            stroke={EVIDENCE_COLOR[f.properties.evidence_status] ?? '#64748b'} strokeWidth={f.properties.hierarchy === 'primary' ? 3.2 : 1.8} opacity=".92">
            <title>{`${f.properties.link_id} · ${EVIDENCE_LABEL[f.properties.evidence_status] ?? f.properties.evidence_status} (evidence status, not a probability)`}</title>
          </path>
        ))}
        {connectors.map((f, i) => (
          <path key={i} d={pathOf(f.geometry, pr)} fill="none" stroke="#a78bfa" strokeWidth="1.6" strokeDasharray="5 4" opacity=".9">
            <title>{`${f.properties.conn_id ?? 'connector'} · proposed connector (inferred, not a mapped drain)`}</title>
          </path>
        ))}
        {nodes.map((f) => {
          const id = f.properties.node_id
          const v = floodByNode?.[id] ?? 0
          const [x, y] = pr(f.geometry.coordinates)
          return (
            <g key={id}>
              {v > 0 && <circle cx={x} cy={y} r={3 + 20 * Math.sqrt(v / maxVol)} fill="rgba(251,113,133,.28)" stroke="#fb7185" strokeWidth=".8" />}
              <circle cx={x} cy={y} r={f.properties.node_type === 'outfall' ? 4 : 2} fill={f.properties.node_type === 'outfall' ? '#38bdf8' : '#e9eff9'}>
                <title>{`${id}${v > 0 ? ` · simulated node flooding ${fmt(v)} m³` : ''}`}</title>
              </circle>
            </g>
          )
        })}
      </svg>
      <div className="dl-legend">
        {Object.keys(EVIDENCE_COLOR).map((k) => (
          <span key={k}><i style={{ background: EVIDENCE_COLOR[k] }} />{EVIDENCE_LABEL[k]}</span>
        ))}
        <span><i style={{ background: '#a78bfa', height: 0, borderTop: '2px dashed #a78bfa' }} />Proposed connector (inferred)</span>
        <span><i style={{ background: '#fb7185', height: 8, width: 8, borderRadius: 8 }} />Node flooding, {scenarioLabel} (SWMM node volume, not a flood map)</span>
      </div>
    </>
  )
}

/* ---- evidence status bar ---- */
export function EvidenceBar({ counts }) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0)
  return (
    <div>
      <div style={{ display: 'flex', height: 18, borderRadius: 9, overflow: 'hidden', background: 'rgba(255,255,255,.05)' }} role="img"
        aria-label={`Evidence status of ${total} mapped links`}>
        {Object.entries(counts).map(([k, n]) => (
          <div key={k} style={{ flex: n, background: EVIDENCE_COLOR[k] }} title={`${EVIDENCE_LABEL[k]}: ${n}`} />
        ))}
      </div>
      <div className="dl-legend">
        {Object.entries(counts).map(([k, n]) => (
          <span key={k}><i style={{ background: EVIDENCE_COLOR[k] }} />{EVIDENCE_LABEL[k]} <b style={{ color: '#fff', fontWeight: 500 }}>{n}</b></span>
        ))}
        <span>of {total} mapped links</span>
      </div>
    </div>
  )
}

export function Stat({ label, value, unit }) {
  return (
    <div className="dl-stat">
      <div className="l">{label}</div>
      <div className="v">{value}{unit && <small>{unit}</small>}</div>
    </div>
  )
}

/* ---- scenario bars: total node-flooding volume per scenario ---- */
export function ScenarioBars({ items }) {
  const max = Math.max(...items.map((i) => i.value))
  const W = 520
  return (
    <svg className="dl-svg" viewBox={`0 0 ${W} ${items.length * 68 + 20}`} width="100%" role="img" aria-label="Total simulated node flooding by scenario">
      {items.map((it, i) => {
        const y = 12 + i * 68
        const w = (it.value / max) * (W - 170 - 120)
        return (
          <g key={it.label}>
            <text x="0" y={y + 14} fontSize="11">{it.label}</text>
            <rect x="170" y={y} width={Math.max(2, w)} height="22" rx="5" fill={it.color} opacity=".9" />
            <text x={170 + w + 8} y={y + 15} fontSize="11">{fmt(it.value)} m³</text>
            <text x="170" y={y + 38} fontSize="10" style={{ fill: '#6b7a93' }}>{it.sub}</text>
            <text x="170" y={y + 51} fontSize="10" style={{ fill: '#6b7a93' }}>{it.sub2}</text>
          </g>
        )
      })}
    </svg>
  )
}

/* ---- counterfactual envelopes (SWMM only; scenario envelope, not bounds) ---- */
// With few samples a percentage over-states precision, so say how many scenarios it was.
const share = (frac, n) => {
  if (n >= FEW) return `in ${fmt(frac * 100)} % of ${n} scenarios`
  if (frac >= 1) return `in all ${n} sampled scenarios`
  if (frac <= 0) return `in none of ${n} sampled scenarios`
  return `in ${Math.round(frac * n)} of ${n} sampled scenarios`
}

// Plain-language titles built from the modification the API reports (kind, target, value).
function cfTitle(cf, name) {
  const m = cf.modification
  if (m?.kind === 'capacity_factor' && m.value === 2) {
    return m.target === 'disputed' ? 'Double the capacity of all disputed links' : `Double the capacity of disputed link ${m.target}`
  }
  return m?.note ?? name
}

const sgn = (v) => (v >= 0 ? 'reduced' : 'increased')

export function CfRow({ name, cf, lim }) {
  const med = cf.median_delta_total_flood_m3 ?? cf.delta_total_flood_m3
  const lo = cf.p05_delta_total_flood_m3 ?? med
  const hi = cf.p95_delta_total_flood_m3 ?? med
  const n = cf.n_scenarios ?? 1
  const down = cf.median_delta_downstream_flood_m3 ?? cf.delta_downstream_flood_m3
  const worse = cf.fraction_downstream_worsened ?? (cf.non_monotonic_downstream_worsening ? 1 : 0)
  const W = 420
  const x = (v) => W / 2 + (v / lim) * (W / 2 - 6)
  return (
    <div style={{ padding: '12px 0', borderTop: '1px solid var(--hairline)' }}>
      <div style={{ font: '500 13px var(--font-sans)' }}>{cfTitle(cf, name)}</div>
      <svg className="dl-svg" viewBox={`0 0 ${W} 44`} width="100%" role="img"
        aria-label={`Total node flooding ${sgn(med)} by ${fmt(Math.abs(med))} cubic metres (median) across ${n} scenarios, envelope ${fmt(lo)} to ${fmt(hi)}`}>
        <line x1={W / 2} y1="4" x2={W / 2} y2="28" stroke="rgba(255,255,255,.3)" />
        <line x1={x(lo)} y1="16" x2={x(hi)} y2="16" stroke="#fbbf24" strokeWidth="6" strokeLinecap="round" opacity=".55" />
        <circle cx={x(med)} cy="16" r="5" fill="#fbbf24" />
        <text x="2" y="40" fontSize="9" style={{ fill: '#6b7a93' }}>← flooding increased</text>
        <text x={W} y="40" fontSize="9" textAnchor="end" style={{ fill: '#6b7a93' }}>flooding reduced →</text>
      </svg>
      <div style={{ font: '12px/1.5 var(--font-mono)', color: 'var(--muted-foreground)' }}>
        Total node flooding {sgn(med)} by <b style={{ color: '#fff' }}>{fmt(Math.abs(med))} m³</b> (median)
        {n > 1 && <> across {n} sampled scenarios, envelope {fmt(lo)} to {fmt(hi)} m³</>}
        {cf.fraction_decreased_total != null && <> · flooding reduced {share(cf.fraction_decreased_total, n)}</>}
        {down != null && <> · downstream nodes {down < 0 ? <b style={{ color: '#fb7185' }}>worse by {fmt(-down)} m³</b> : `change by ${fmt(down)} m³`}</>}
        {worse > 0 && <> · <b style={{ color: '#fb7185' }}>non-monotonic: downstream worsened {n > 1 ? share(worse, n) : 'in the single run'}</b></>}
      </div>
    </div>
  )
}

/* ---- fair comparison (official vs reconciled), whiskers = p05..p95 across n_ensemble ---- */
export function FairComparison({ official, reconciled }) {
  const n = official.csi.n_ensemble
  const rows = [['csi', 'CSI', false], ['f1', 'F1', false], ['depth_mae_m', 'Depth MAE ↓', true]]
  const W = 520
  return (
    <>
    <svg className="dl-svg" viewBox={`0 0 ${W} ${rows.length * 64}`} width="100%" role="img" aria-label="Held-out synthetic score, official versus reconciled network">
      {rows.map(([key, label, lowerBetter], i) => {
        const y = 6 + i * 64
        const max = lowerBetter ? Math.max(official[key].p95, reconciled[key].p95) * 1.2 : 1
        const bar = (m, yy, color, name) => {
          const w = (m.median / max) * (W - 200)
          return (
            <g key={name}>
              <rect x="150" y={yy} width={Math.max(2, w)} height="14" rx="4" fill={color} opacity=".85" />
              <line x1={150 + (m.p05 / max) * (W - 200)} x2={150 + (m.p95 / max) * (W - 200)} y1={yy + 7} y2={yy + 7} stroke="#fff" strokeWidth="1.4" />
              <text x={150 + (m.p95 / max) * (W - 200) + 8} y={yy + 11} fontSize="10">{fmt(m.median, 3)}{lowerBetter ? ' m' : ''}</text>
            </g>
          )
        }
        return (
          <g key={key}>
            <text x="0" y={y + 22} fontSize="11">{label}</text>
            {bar(official[key], y, '#94a3b8', 'official')}
            {bar(reconciled[key], y + 22, '#38bdf8', 'reconciled')}
          </g>
        )
      })}
    </svg>
    <div className="dl-legend">
      <span><i style={{ background: '#94a3b8' }} />Official network</span>
      <span><i style={{ background: '#38bdf8' }} />Reconciled network</span>
      <span>bar = median, whisker = p05 to p95 over {n} accepted parameter sets; held-out synthetic storm</span>
    </div>
    </>
  )
}

// One place that maps API parameter keys to readable names with units.
export const PARAM_LABELS = {
  conduit_diameter_m: 'Conduit diameter (m)',
  conduit_manning_n: 'Conduit roughness, Manning n (s/m^(1/3))',
  infiltration_green_ampt_conductivity_mm_per_hr: 'Soil hydraulic conductivity, Green-Ampt (mm/h)',
  rainfall_scale: 'Rainfall scale factor (–)',
  imperviousness: 'Imperviousness (fraction)',
  status_capacity_factor: 'Capacity factor for disputed/unverified links (fraction)',
}
const paramLabel = (k) => PARAM_LABELS[k] ?? k.replaceAll('_', ' ')

export function Identifiability({ rows }) {
  return (
    <div style={{ overflowX: 'auto' }}>
    <table className="dl-table">
      <thead><tr><th>Parameter</th><th>Provenance</th><th>Prior range</th><th>Accepted median [p05–p95]</th><th>Result</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.parameter}>
            <td title={r.parameter}>{paramLabel(r.parameter)}</td>
            <td>{r.provenance}</td>
            <td>{fmt(r.prior_min, 3)}–{fmt(r.prior_max, 3)} {r.unit}</td>
            <td>{fmt(r.accepted_median, 3)} [{fmt(r.accepted_p05, 3)}–{fmt(r.accepted_p95, 3)}]</td>
            <td>{r.identifiability.replaceAll('_', ' ').toLowerCase()}</td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  )
}

export function RunsTable({ rows }) {
  return (
    <div style={{ overflowX: 'auto' }}>
    <table className="dl-table">
      <thead><tr><th>Run</th><th>Scenario / config</th><th>Class</th><th>Event</th><th>Seed</th><th>Runtime</th><th title="SWMM continuity error, runoff / routing (%)">Continuity %</th><th>Git</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.run_id}>
            <td title={r.run_id}>{r.run_id.slice(0, 22)}</td>
            <td title={`config hash ${r.config_hash}`}>{r.scenario_id ?? '–'}</td>
            <td>{r.exp_class}</td>
            <td>{r.event_id}</td>
            <td>{r.seed}</td>
            <td>{r.runtime_s == null ? '–' : `${fmt(r.runtime_s, 1)} s`}</td>
            <td title="runoff / routing">{r.continuity_runoff_pct == null ? '–' : fmt(r.continuity_runoff_pct, 3)} / {r.continuity_routing_pct == null ? '–' : fmt(r.continuity_routing_pct, 3)}</td>
            <td>{(r.git_commit ?? '–').slice(0, 7)}{r.git_dirty ? '*' : ''}</td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  )
}

export { fmt, EVIDENCE_LABEL }
