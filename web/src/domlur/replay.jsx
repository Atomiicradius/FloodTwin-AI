import { useState } from 'react'
import { fmt } from './panels.jsx'

/* Real-rainfall replay (D-014). Class C historical event forced with coarse hourly reanalysis rainfall.
   It is a plausibility check, never validation. Own markup on purpose: the shared Panel adds class B badges. */

const HOUR = (iso) => iso.slice(5, 13).replace('T', ' ') + 'h'
const dayLabel = (id) => `${id.slice(0, 4)}-${id.slice(4, 6)}-${id.slice(6, 8)}`

function RainBars({ hourly, windowStart }) {
  const W = 560
  const H = 150
  const pad = { l: 34, r: 8, t: 10, b: 26 }
  const max = Math.max(1, ...hourly.map((h) => h.mm))
  const bw = (W - pad.l - pad.r) / hourly.length
  const y = (v) => pad.t + (1 - v / max) * (H - pad.t - pad.b)
  const ws = hourly.findIndex((h) => h.t_start_utc >= windowStart)
  const peak = hourly.reduce((a, h, i) => (h.mm > hourly[a].mm ? i : a), 0)
  return (
    <svg className="dl-svg" viewBox={`0 0 ${W} ${H}`} width="100%" role="img"
      aria-label={`Hourly rainfall, ${hourly.length} hours, peak ${hourly[peak].mm} mm in one hour, from reanalysis`}>
      {[0, 0.5, 1].map((f) => (
        <g key={f}>
          <line x1={pad.l} x2={W - pad.r} y1={y(max * f)} y2={y(max * f)} stroke="rgba(148,163,184,.18)" />
          <text x={pad.l - 4} y={y(max * f) + 3} textAnchor="end" fontSize="9" fill="#94a3b8">{fmt(max * f, 1)}</text>
        </g>
      ))}
      {hourly.map((h, i) => (
        <rect key={h.t_start_utc} x={pad.l + i * bw + 0.5} width={Math.max(1, bw - 1)} y={y(h.mm)} height={H - pad.b - y(h.mm)}
          fill={i >= ws ? '#38bdf8' : '#64748b'} opacity={h.mm > 0 ? 0.95 : 0.2}>
          <title>{HOUR(h.t_start_utc)} UTC: {h.mm} mm</title>
        </rect>
      ))}
      {ws > 0 && <line x1={pad.l + ws * bw} x2={pad.l + ws * bw} y1={pad.t} y2={H - pad.b} stroke="#fbbf24" strokeDasharray="3 3" />}
      <text x={pad.l + (ws > 0 ? ws * bw + 4 : 2)} y={pad.t + 9} fontSize="9" fill="#fcd34d">{ws > 0 ? 'event window starts' : ''}</text>
      <text x={pad.l} y={H - 8} fontSize="9" fill="#94a3b8">{HOUR(hourly[0].t_start_utc)}</text>
      <text x={W - pad.r} y={H - 8} fontSize="9" textAnchor="end" fill="#94a3b8">{HOUR(hourly[hourly.length - 1].t_start_utc)} UTC</text>
      <text x={4} y={H / 2} fontSize="9" fill="#94a3b8" transform={`rotate(-90 4 ${H / 2})`} textAnchor="middle">mm per hour</text>
    </svg>
  )
}

function EventBlock({ ev, nearM }) {
  const r = ev.run
  const rep = ev.rainfall.reported
  return (
    <div style={{ border: '1px solid var(--hairline)', borderRadius: 14, padding: '12px 14px', background: 'rgba(255,255,255,.02)' }}>
      <h3 style={{ margin: '0 0 2px', font: '600 14px/1.3 var(--font-sans)' }}>Event {dayLabel(ev.event_id)} <span className="sub" style={{ margin: 0 }}>({ev.event_id})</span></h3>
      <p className="sub" style={{ margin: '0 0 6px' }}>
        Hourly rainfall: event window plus the 24 h before ({fmt(ev.rainfall.total_mm_in_window, 1)} mm in all), peak {fmt(ev.rainfall.peak_hourly_mm, 1)} mm in one hour.
      </p>
      <RainBars hourly={ev.rainfall.hourly} windowStart={ev.event_window_utc[0].replace('+00:00', '')} />
      {rep && (
        <div className="dl-stats">
          <div className="dl-stat" title="Open-Meteo reanalysis, provenance ESTIMATED">
            <div className="l">Reanalysis, same 24 h</div>
            <div className="v">{fmt(rep.reanalysis_same_24h_mm, 1)}<small>mm</small></div>
          </div>
          <div className="dl-stat" title={rep.headline.as_quoted}>
            <div className="l">Reported ({rep.headline.label}) · DOCUMENTED</div>
            <div className="v">{fmt(rep.headline.mm, 1)}<small>mm</small></div>
          </div>
        </div>
      )}
      {rep && (
        <p className="sub" style={{ margin: '6px 0 0' }}>
          Reanalysis captured about <strong>{fmt(rep.headline.reanalysis_pct_of_reported)} %</strong> of the reported rainfall
          {rep.others.map((o) => `; ${fmt(o.reanalysis_pct_of_reported)} % of ${o.label} (${fmt(o.mm, 1)} mm)`)}.
          The replay is a plausibility check only. Source: <a href={rep.source_url} target="_blank" rel="noreferrer">{rep.source_name}</a>. {rep.note}
        </p>
      )}
      <div className="dl-stats">
        <div className="dl-stat"><div className="l">Flooded nodes (simulated)</div><div className="v">{r.flooded_node_count}<small>of {r.n_nodes}</small></div></div>
        <div className="dl-stat"><div className="l">Node flooding volume</div><div className="v">{fmt(r.total_flood_volume_m3)}<small>m³</small></div></div>
      </div>
      <p className="sub" style={{ marginTop: 10 }}><strong>Reported localities</strong> (low-confidence news reports, locality level):</p>
      <ul style={{ margin: '0 0 8px', paddingLeft: 18, fontSize: 12.5, lineHeight: 1.5, color: 'var(--muted-foreground)' }}>
        {Object.values(
          ev.reported_localities.reduce((m, c) => {
            const g = m[c.locality] ?? { ...c, n: 0 }
            g.n += 1
            m[c.locality] = g
            return m
          }, {}),
        ).map((c) => (
          <li key={c.locality}>
            {c.locality} ({c.n} report{c.n > 1 ? 's' : ''}): {c.flooded_nodes_within_near_m} of {c.nodes_within_near_m} nodes within {fmt(nearM)} m flood in the model;
            nearest flooded node {c.nearest_flooded_node_m == null ? 'none' : `${fmt(c.nearest_flooded_node_m)} m`} away.
          </li>
        ))}
      </ul>
      <p className="sub" style={{ margin: 0 }}>{ev.statement}</p>
    </div>
  )
}

export function ReplayPanel({ env }) {
  const d = env.data
  const [open, setOpen] = useState(false)
  const caveats = env.provenance.caveats
  return (
    <section className="dl-panel dl-col-12" aria-labelledby="replay-title">
      <div className="dl-ptitle">
        <h2 id="replay-title">Real-rainfall replay</h2>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <span className="dl-chip data" title={`API exp_class = ${env.exp_class}`}>Class C · historical event</span>
          <span className="dl-chip b">Coarse hourly reanalysis rainfall</span>
          <span className="dl-chip warn">Not validation</span>
          <span className="dl-chip warn" title="Catchment status from the API">Proposed catchment</span>
        </div>
      </div>
      <p className="sub">
        The baseline (mapped-only) network, untuned, forced with real hourly rainfall from the Open-Meteo reanalysis for {d.events.length} past events
        with a flood report inside the catchment. This is a plausibility check only: it shows what the model does with real weather, not that it is right. Where a reported rainfall total could be found it is shown next to the reanalysis total.
      </p>
      <div className="dl-note" role="note" style={{ border: '1px solid rgba(251,191,36,.5)', borderRadius: 12, padding: '10px 14px', margin: '4px 0 12px' }}>
        <strong>Sub-hourly bursts are smoothed in hourly data, so real peak intensities were probably higher and flooding is likely underestimated.</strong>{' '}
        Yet this model floods a large share of its nodes even for this modest rainfall, so &ldquo;flooding near a report&rdquo; is close to certain and does not discriminate.
        No skill score is computed and nothing is calibrated; the held-out event is not used.
      </div>
      <div style={{ display: 'grid', gap: 14, gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))' }}>
        {d.events.map((ev) => <EventBlock key={ev.event_id} ev={ev} nearM={d.near_distance_m} />)}
      </div>
      <div className="dl-foot">
        <span title="Semantic network identity">network_version: {env.provenance.network_version}</span>
        <span title={env.provenance.source}>source: {env.provenance.source.split('/').slice(-1)[0]}</span>
        <span>rainfall: Weather data by Open-Meteo.com (CC BY 4.0), reanalysis, provenance ESTIMATED</span>
        <button onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? 'Hide' : 'Show'} limitations &amp; provenance ({caveats.length})</button>
        {open && <ul className="dl-cav" style={{ flexBasis: '100%' }}>{caveats.map((c) => <li key={c}>{c}</li>)}</ul>}
      </div>
    </section>
  )
}
