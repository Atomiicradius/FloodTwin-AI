import { BigNum, DetailsBody, Key, MapLegend, PresentMap, ScreenState, fmt } from './parts.jsx'
import { Identifiability, PARAM_LABELS } from '../domlur/panels.jsx'

/* One screen = one message: a takeaway headline, one main visual, at most 3 big numbers, one line of context.
   Tables and provenance live in Details. */

const pct = (v, d = 1) => (v == null ? '–' : `${(v * 100).toFixed(d)} %`)
const pctInt = (v) => (v == null ? '–' : `${Math.round(v * 100)} %`)
const dayLabel = (id) => `${id.slice(0, 4)}-${id.slice(4, 6)}-${id.slice(6, 8)}`
const HOUR = (iso) => `${iso.slice(5, 10)} ${iso.slice(11, 13)}h`

export function Screen({ id, kicker, headline, context, envs = [], state = [], open, onToggle, details, wide, children }) {
  const ready = state.every((r) => r.status === 'ok' || r.env)
  return (
    <section className="pr-screen" data-screen={id} aria-label={kicker}>
      <div className={`pr-inner ${wide ? 'wide' : ''}`}>
        <div className="pr-kicker pr-anim">{kicker}</div>
        <h2 className="pr-head pr-anim">{headline}</h2>
        <div className="pr-body">
          {ready ? children : <ScreenState results={state} />}
        </div>
        {context && ready && <p className="pr-context pr-anim">{context}</p>}
      </div>
      <button className="pr-toggle" aria-expanded={open} onClick={(e) => { e.currentTarget.blur(); onToggle() }}>
        {open ? 'Hide details' : 'Details'}
      </button>
      {open && (
        <aside className="pr-details" aria-label={`Details: ${kicker}`}>
          <DetailsBody envs={envs}>{details}</DetailsBody>
        </aside>
      )}
    </section>
  )
}

/* 1 ─ Title */
export function TitleScreen({ d, ...p }) {
  const l = d.cat.env?.data.layers
  return (
    <Screen id="title" kicker="Final presentation"
      headline="Domlur, Bengaluru: flood simulation under an incomplete drainage map"
      context="One proposed study catchment (decision D-002). Everything that follows is a synthetic experiment."
      envs={[d.cat.env]} state={[d.cat]} {...p}>
      {l && (
        <div className="pr-row3">
          <BigNum value={l.nodes} label="nodes" />
          <BigNum value={l.links} label="mapped drains" />
          <BigNum value={l.inferred_connections} label="proposed connectors" />
        </div>
      )}
    </Screen>
  )
}

/* 2 ─ The map is incomplete */
export function EvidenceScreen({ d, mode, setMode, ...p }) {
  const counts = d.cat.env?.data.link_evidence_status ?? {}
  const total = Object.values(counts).reduce((a, b) => a + b, 0)
  const supported = (counts.SUPPORTED ?? 0) + (counts.VERIFIED ?? 0)
  const order = ['DISPUTED', 'SUPPORTED', 'UNVERIFIED', 'VERIFIED'].filter((k) => counts[k] > 0)
  const mapOk = d.nodes.env && d.links.env && d.conns.env
  return (
    <Screen id="evidence" kicker="The map is incomplete" wide
      headline={`Only ${supported} of ${total} mapped drains have supporting evidence`}
      context="Evidence status is a category from terrain and imagery, not a probability that a drain works."
      envs={[d.cat.env, d.links.env, d.conns.env]} state={[d.cat, d.links, d.nodes, d.conns]} {...p}
      details={<p className="pr-note">A terrain mismatch means inconsistent and worth investigating. It never means a drain is missing or blocked. Proposed connectors are traced from terrain; they are not mapped drains.</p>}>
      <div className="pr-split">
        <div className="pr-visual pr-anim">
          <div className="pr-seg" role="group" aria-label="Network view">
            <button aria-pressed={mode === 'mapped_only'} onClick={(e) => { e.currentTarget.blur(); setMode('mapped_only') }}>Mapped drains only</button>
            <button aria-pressed={mode === 'with_all_connectors'} onClick={(e) => { e.currentTarget.blur(); setMode('with_all_connectors') }}>With proposed connectors</button>
          </div>
          {mapOk && <PresentMap nodes={d.nodes.env.data.features} links={d.links.env.data.features} connectors={d.conns.env.data.features}
            boundary={d.bound.env?.data.features} showConnectors={mode === 'with_all_connectors'} />}
          <MapLegend connectors={mode === 'with_all_connectors'} />
        </div>
        <div className="pr-side pr-anim">
          <div className="pr-evbar" role="img" aria-label={`Evidence status of ${total} mapped links`}>
            {order.map((k) => <div key={k} className={`ev ev-${k}`} style={{ flex: counts[k] }} />)}
          </div>
          <ul className="pr-evlist">
            {order.map((k) => (
              <li key={k}><i className={`ev-${k}`} /><b>{counts[k]}</b> {k === 'VERIFIED' ? 'verified' : k.toLowerCase()}</li>
            ))}
          </ul>
        </div>
      </div>
    </Screen>
  )
}

/* 3 ─ What an 80 mm storm does */
export function StormScreen({ d, ...p }) {
  const sc = d.scen.env?.data.scenarios?.mapped_only
  const mapOk = d.nodes.env && d.links.env && d.conns.env
  return (
    <Screen id="storm" kicker="What an 80 mm storm does" wide
      headline={sc ? `An 80 mm storm floods ${sc.flooded_node_count} of ${sc.n_nodes ?? 69} nodes in the simulation` : 'An 80 mm storm in the simulation'}
      context="80 mm design storm on the mapped network only. Disc size shows SWMM node flooding volume."
      envs={[d.scen.env, d.runNodes.env, d.links.env]} state={[d.scen, d.links, d.nodes, d.conns]} {...p}
      details={<p className="pr-note">The extent and depth map needs the separate surface-spreading step; this screen shows node flooding only.</p>}>
      <div className="pr-split">
        <div className="pr-visual pr-anim">
          {mapOk && <PresentMap nodes={d.nodes.env.data.features} links={d.links.env.data.features} connectors={d.conns.env.data.features}
            boundary={d.bound.env?.data.features} floodByNode={d.floodByNode} showFlood byEvidence={false} />}
          <MapLegend flood evidence={false} />
          <p className="pr-caption">Node flooding, not a flood map.</p>
        </div>
        {sc && (
          <div className="pr-side">
            <BigNum value={sc.flooded_node_count} unit={`of ${sc.n_nodes ?? 69}`} label="nodes flooded" />
            <BigNum value={sc.total_flood_volume_m3 / 1e6} decimals={2} unit="million m³" label="node flooding volume" />
            <BigNum value={sc.continuity_errors.flow_routing_pct} decimals={3} unit="%" label="continuity error" />
          </div>
        )}
      </div>
    </Screen>
  )
}

/* 4 ─ What changes the flooding: one diverging bar chart, one amber finding */
const FACTOR_LABEL = {
  unblock_disputed: 'Clear blockage on disputed drains',
  restore_disputed_capacity: 'Restore capacity on disputed drains',
  connectors_on: 'Switch on the 5 proposed connectors',
  rain_reference: 'Bring rainfall back to the reference',
  clean_conduits: 'Clean the conduits',
}

export function ChangesScreen({ d, ...p }) {
  const dd = d.inter.env?.data
  const cf = dd?.counterfactuals ?? []
  const con = cf.find((c) => c.factor === 'connectors_on')
  const ix = (dd?.interactions ?? [])[0]
  const lim = Math.max(1, ...cf.flatMap((c) => [c.delta_flood_m3_p05, c.delta_flood_m3_p95, c.delta_flood_m3_median].map((v) => Math.abs(v ?? 0)))) * 1.08
  const x = (v) => `${50 + (v / lim) * 50}%`
  const worseN = con ? Math.round((1 - (con.fraction_decreased ?? 0)) * con.n) : 0
  const conWorse = con && con.delta_flood_m3_envelope_max < 0
  return (
    <Screen id="changes" kicker="What changes the flooding" wide
      headline={conWorse ? 'Most single fixes trim the flooding a little; the proposed connectors made it worse' : 'Each single change moves the simulated flood volume by a different amount'}
      context="The factors interact, so no single cause is named."
      envs={[d.inter.env]} state={[d.inter]} {...p}
      details={dd && (
        <>
          <h4>Counterfactuals, SWMM runs over {dd.n_scenarios} ensemble members</h4>
          <table className="pr-table">
            <thead><tr><th>Change</th><th>Median change in flood volume</th><th>p05 to p95</th><th>Members with less flooding</th><th>n</th></tr></thead>
            <tbody>
              {cf.map((c) => (
                <tr key={c.factor}>
                  <td>{FACTOR_LABEL[c.factor] ?? c.factor}</td>
                  <td>{fmt(Math.abs(c.delta_flood_m3_median))} m³ {c.delta_flood_m3_median > 0 ? 'less' : 'more'}</td>
                  <td>{fmt(c.delta_flood_m3_p05)} to {fmt(c.delta_flood_m3_p95)} m³</td>
                  <td>{pctInt(c.fraction_decreased)}</td>
                  <td>{c.n}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {ix && (
            <p className="pr-note">
              Full factorial of all 5 factors ({ix.statistic}): sum of the single effects {fmt(Object.values(ix.individual_effects_m3).reduce((a, b) => a + b, 0))} m³,
              interaction term {fmt(ix.interaction_effect_m3)} m³, combined effect {fmt(ix.combined_effect_m3)} m³ (sign convention as reported by the API).
              The sum of single effects does not equal the combined effect, so the factors interact.
              Only {dd.n_scenarios} members: this shows how the method works, it is not an uncertainty result. p05 and p95 are a scenario envelope, not guaranteed bounds.
            </p>
          )}
        </>
      )}>
      {dd && (
        <>
          <div className="pr-chart pr-anim" role="img" aria-label="Median change in total flood volume for each action, with p05 to p95 envelope">
            <div className="pr-axis"><span>← more flooding</span><span>less flooding →</span></div>
            {cf.map((c) => {
              const m = c.delta_flood_m3_median
              const lo = Math.min(c.delta_flood_m3_p05, c.delta_flood_m3_p95)
              const hi = Math.max(c.delta_flood_m3_p05, c.delta_flood_m3_p95)
              const worse = m < 0
              return (
                <div className="pr-crow" key={c.factor}>
                  <div className="pr-clabel">{FACTOR_LABEL[c.factor] ?? c.factor}<small>n = {c.n}</small></div>
                  <div className="pr-track">
                    <span className="zero" />
                    <span className={`bar ${worse ? 'worse' : 'better'}`} style={worse ? { left: x(m), right: '50%' } : { left: '50%', right: `${100 - parseFloat(x(m))}%` }} />
                    <span className="env" style={{ left: x(lo), right: `${100 - parseFloat(x(hi))}%` }} />
                  </div>
                  <div className={`pr-cval ${worse ? 'worse' : 'better'}`}>{fmt(Math.abs(m))} m³ {worse ? 'more' : 'less'}</div>
                </div>
              )
            })}
            <div className="pr-axis foot">bar = median change in total flood volume · thin line = p05 to p95 envelope across members</div>
          </div>
          {conWorse && (
            <Key>
              <strong>Switching on the 5 proposed connectors made flooding worse in {worseN} of {con.n} members.</strong>{' '}
              The median change was {fmt(Math.abs(con.delta_flood_m3_median))} m³ more flooding.
            </Key>
          )}
        </>
      )}
    </Screen>
  )
}

/* 5 ─ What the data can and cannot pin down */
const PARAM_SHORT = {
  conduit_diameter_m: 'Conduit diameter',
  conduit_manning_n: 'Conduit roughness',
  infiltration_green_ampt_conductivity_mm_per_hr: 'Soil conductivity',
  rainfall_scale: 'Rainfall scale',
  imperviousness: 'Imperviousness',
  status_capacity_factor: 'Capacity of unverified links',
}

export function IdentifiabilityScreen({ d, ...p }) {
  const rows = d.cal.env?.data.reconciled_identifiability ?? []
  const strong = rows.filter((r) => r.identifiability === 'STRONGLY_CONSTRAINED')
  const only = strong.length === 1 ? strong[0] : null
  const unsurveyed = only && only.provenance !== 'SURVEYED' && only.provenance !== 'OBSERVED'
  const name = (r) => (PARAM_SHORT[r.parameter] ?? PARAM_LABELS[r.parameter] ?? r.parameter.replaceAll('_', ' '))
  const sorted = [...rows].sort((a, b) => a.range_ratio - b.range_ratio)
  return (
    <Screen id="identifiability" kicker="What the data can and cannot pin down" wide
      headline={only
        ? `${name(only)} is the one parameter the data constrains${unsurveyed ? ', and no surveyed diameters exist' : ''}`
        : 'Which parameters the synthetic data can pin down'}
      context="Weakly constrained is a result, not a failure: the synthetic data cannot tell these values apart."
      envs={[d.cal.env]} state={[d.cal]} {...p}
      details={<><h4>Identifiability table</h4><Identifiability rows={rows} /></>}>
      <div className="pr-chart pr-anim" role="img" aria-label="Accepted parameter range as a share of the prior range, per parameter">
        <div className="pr-axis"><span>prior range, low</span><span>prior range, high</span></div>
        {sorted.map((r) => {
          const span = r.prior_max - r.prior_min
          const left = ((r.accepted_p05 - r.prior_min) / span) * 100
          const right = ((r.accepted_p95 - r.prior_min) / span) * 100
          const med = ((r.accepted_median - r.prior_min) / span) * 100
          const strongRow = r.identifiability === 'STRONGLY_CONSTRAINED'
          return (
            <div className="pr-crow id" key={r.parameter}>
              <div className="pr-clabel">{name(r)}<small>{r.provenance.toLowerCase()}</small></div>
              <div className="pr-track">
                <span className={`span ${strongRow ? 'strong' : 'weak'}`} style={{ left: `${left}%`, width: `${Math.max(1.2, right - left)}%` }} />
                <span className={`dot ${strongRow ? 'strong' : 'weak'}`} style={{ left: `${med}%` }} />
              </div>
              <div className={`pr-cval ${strongRow ? 'better' : 'weak'}`}>{r.identifiability === 'STRONGLY_CONSTRAINED' ? 'strongly constrained' : r.identifiability === 'WEAKLY_CONSTRAINED' ? 'weakly constrained' : r.identifiability.replaceAll('_', ' ').toLowerCase()}</div>
            </div>
          )
        })}
        <div className="pr-axis foot">each track is the parameter’s prior range · filled span = accepted p05 to p95 · dot = median</div>
      </div>
    </Screen>
  )
}

/* 6 ─ The GNN as a fast first-pass screen */
export function GnnScreen({ d, ...p }) {
  const g = d.gnn.env?.data
  const unseen = (g?.targets ?? []).filter((t) => t.split === 'heldout_event')
  const base = unseen.find((t) => t.variant === 'baseline') ?? unseen[0]
  const seen = (g?.seen_storm_accuracy_at_1600 ?? []).find((s) => s.variant === 'baseline')
  const be = g?.break_even
  const bv = be?.by_variant_at_n_train_1600 ?? {}
  const be_all = [be?.n_constant_verification, be?.n_scaled_verification, ...Object.values(bv).map((v) => v.break_even_n)].filter((v) => v != null)
  const eSeen = seen?.total_volume_rel_error_median
  const eUnseen = base?.relative_error
  const top = Math.max(eSeen ?? 0, eUnseen ?? 0, 0.0001)
  return (
    <Screen id="gnn" kicker="The GNN as a fast first-pass screen" wide
      headline="Fast, but only for storms like those it was trained on, and SWMM verifies"
      context={g?.reverification ? `${g.reverification.n_sampled} screened scenarios re-checked in SWMM agreed in ${pctInt(g.reverification.agreement_fraction)}.` : null}
      envs={[d.gnn.env]} state={[d.gnn]} {...p}
      details={g && (
        <>
          <h4>Cost and break-even</h4>
          <table className="pr-table">
            <tbody>
              <tr><td>One SWMM run</td><td>{fmt(g.timing?.t_single_swmm_s, 2)} s</td></tr>
              <tr><td>One GNN prediction</td><td>{fmt(g.timing?.t_inference_s_per_scenario * 1000, 2)} ms</td></tr>
              <tr><td>Training data generation</td><td>{fmt(g.timing?.t_training_data_s)} s</td></tr>
              <tr><td>Training</td><td>{fmt(g.timing?.t_training_s)} s</td></tr>
              <tr><td>Break-even</td><td>{fmt(Math.min(...be_all))} to {fmt(Math.max(...be_all))} scenarios</td></tr>
              <tr><td>Test scenarios, unseen storm</td><td>{base?.n_test}</td></tr>
            </tbody>
          </table>
          <p className="pr-note">The break-even range covers the verification-cost assumption and the baseline versus physics-term model. Synthetic storms, one laptop, one training seed per point (about ±0.5 percentage points run to run). The GNN only screens scenarios; every counterfactual and engineering conclusion comes from SWMM.</p>
        </>
      )}>
      {g && (
        <div className="pr-split gnn">
          <div className="pr-chart pr-anim" role="img" aria-label="Median error on total flood volume, seen versus unseen storms">
            <div className="pr-bar2">
              <div className="lab">Storms it was trained on</div>
              <div className="trk"><span className="b ok" style={{ width: `${(eSeen / top) * 100}%` }} /></div>
              <div className="val">{pct(eSeen)}</div>
            </div>
            <div className="pr-bar2">
              <div className="lab">A storm it has not seen</div>
              <div className="trk"><span className="b bad" style={{ width: `${(eUnseen / top) * 100}%` }} /></div>
              <div className="val">{pct(eUnseen)}</div>
            </div>
            <div className="pr-axis foot">median error on total flood volume</div>
          </div>
          <div className="pr-side">
            <BigNum value={g.speedup_per_scenario} unit="×" label="faster than SWMM per scenario" />
          </div>
        </div>
      )}
    </Screen>
  )
}

/* 7 ─ Real-rainfall replay (hidden entirely when the endpoint is unavailable) */
function RainBars({ hourly, windowStart }) {
  const W = 600
  const H = 190
  const max = Math.max(1, ...hourly.map((h) => h.mm))
  const bw = W / hourly.length
  const ws = hourly.findIndex((h) => h.t_start_utc >= windowStart)
  const peak = hourly.reduce((a, h, i) => (h.mm > hourly[a].mm ? i : a), 0)
  return (
    <div className="pr-rain">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" preserveAspectRatio="none"
        aria-label={`Hourly rainfall, ${hourly.length} hours, peak ${hourly[peak].mm} mm in one hour`}>
        {hourly.map((h, i) => {
          const bh = (h.mm / max) * (H - 6)
          return <rect key={h.t_start_utc} x={i * bw + 0.8} width={Math.max(1, bw - 1.6)} y={H - bh} height={Math.max(h.mm > 0 ? 2 : 0, bh)} fill={i >= ws ? '#38bdf8' : '#64748b'} />
        })}
        {ws > 0 && <line x1={ws * bw} x2={ws * bw} y1="0" y2={H} stroke="#fbbf24" strokeWidth="2" strokeDasharray="5 4" vectorEffect="non-scaling-stroke" />}
      </svg>
      <div className="pr-rainax"><span>{HOUR(hourly[0].t_start_utc)}</span><span>peak {fmt(hourly[peak].mm, 1)} mm in one hour</span><span>{HOUR(hourly[hourly.length - 1].t_start_utc)} UTC</span></div>
    </div>
  )
}

export function ReplayScreen({ d, ...p }) {
  const r = d.replay.env?.data
  return (
    <Screen id="replay" kicker="Real-rainfall replay" wide
      headline="We replayed two real events with real hourly rainfall, but coarse reanalysis rainfall captures only part of each event, so this is a plausibility check, not validation"
      context="Bars: Open-Meteo hourly reanalysis (CC BY 4.0); grey is the 24 h before the event window. Reported figures: IMD, as quoted in news."
      envs={[d.replay.env]} state={[d.replay]} {...p}
      details={r && (
        <>
          <h4>Per event</h4>
          <table className="pr-table">
            <thead><tr><th>Event</th><th>Reanalysis rain in window</th><th>Reported rainfall</th><th>Peak hour</th><th>Flooded nodes</th><th>Node flooding volume</th><th>Reported localities</th></tr></thead>
            <tbody>
              {r.events.map((ev) => (
                <tr key={ev.event_id}>
                  <td>{dayLabel(ev.event_id)}</td>
                  <td>{fmt(ev.rainfall.total_mm_in_window, 1)} mm</td>
                  <td>{ev.rainfall.reported ? `${fmt(ev.rainfall.reported.headline.mm, ev.rainfall.reported.headline.mm % 1 ? 1 : 0)} mm (${ev.rainfall.reported.headline.label}); ${ev.rainfall.reported.provenance}` : 'none found'}</td>
                  <td>{fmt(ev.rainfall.peak_hourly_mm, 1)} mm</td>
                  <td>{ev.run.flooded_node_count} of {ev.run.n_nodes}</td>
                  <td>{fmt(ev.run.total_flood_volume_m3)} m³</td>
                  <td>{localities(ev).map((l) => `${l.locality} (${l.n}): ${l.flooded_nodes_within_near_m} of ${l.nodes_within_near_m} nodes within ${fmt(r.near_distance_m)} m flood`).join('; ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {r.events.map((ev) => <p className="pr-note" key={ev.event_id}>{dayLabel(ev.event_id)}: {ev.statement}{ev.rainfall.reported && <> Reported rainfall source: {ev.rainfall.reported.source_name}, {ev.rainfall.reported.source_url}. {ev.rainfall.reported.note}</>}</p>)}
          <p className="pr-note">Weather data by Open-Meteo.com (CC BY 4.0), reanalysis, provenance ESTIMATED. No skill score, no calibration, and the held-out event is not used.</p>
        </>
      )}>
      {r && (
        <div className="pr-events">
          {r.events.map((ev) => {
            const loc = localities(ev)
            const rep = ev.rainfall.reported
            return (
              <div className="pr-event pr-anim" key={ev.event_id}>
                <h3>{dayLabel(ev.event_id)}</h3>
                <RainBars hourly={ev.rainfall.hourly} windowStart={ev.event_window_utc[0].replace('+00:00', '')} />
                <div className="pr-evnums">
                  <div className="pr-big"><div className="pr-num">{ev.run.flooded_node_count}<span className="pr-unit">of {ev.run.n_nodes}</span></div><div className="pr-lbl">nodes flooded in the simulation</div></div>
                </div>
                <p className="pr-evline">{fmt(ev.run.total_flood_volume_m3)} m³ node flooding</p>
                <p className="pr-evline">
                  {rep ? (
                    <>Same 24 h: reanalysis {fmt(rep.reanalysis_same_24h_mm, 1)} mm, reported {fmt(rep.headline.mm, rep.headline.mm % 1 ? 1 : 0)} mm ({rep.headline.label}); reanalysis captured about {fmt(rep.headline.reanalysis_pct_of_reported)} %.</>
                  ) : (
                    <>Reanalysis rainfall {fmt(ev.rainfall.total_mm_in_window, 1)} mm in the event window.</>
                  )}
                </p>
                <p className="pr-evline dim">
                  Reported locality: {loc.length ? loc.map((l) => `${l.locality} (${l.n} low-confidence report${l.n > 1 ? 's' : ''})`).join(', ') : 'none'}
                </p>
              </div>
            )
          })}
        </div>
      )}
    </Screen>
  )
}

function localities(ev) {
  return Object.values(
    ev.reported_localities.reduce((m, c) => {
      const g = m[c.locality] ?? { ...c, n: 0 }
      g.n += 1
      m[c.locality] = g
      return m
    }, {}),
  )
}

/* 8 ─ What's next */
export function NextScreen(p) {
  const steps = [
    ['Gate 1', 'Event-level 15-minute rainfall and flood observations for the study area'],
    ['Calibration', 'Fit the model to those events, with at least one event frozen out'],
    ['Held-out event test', 'Run the frozen event once, with no tuning on it'],
    ['Validation', 'Only then report skill, with the uncertainty that goes with it'],
  ]
  return (
    <Screen id="next" kicker="What’s next" wide
      headline="The next step is real flood observations, not more simulation"
      envs={[]} state={[]} {...p}>
      <ol className="pr-steps">
        {steps.map(([t, s], i) => (
          <li key={t} className="pr-anim"><span className="n">{i + 1}</span><div><b>{t}</b><span>{s}</span></div></li>
        ))}
      </ol>
      <Key><strong>Nothing shown here is validated yet.</strong> Every result is a synthetic experiment or a plausibility check.</Key>
    </Screen>
  )
}
