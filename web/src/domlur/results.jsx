import { Panel, Stat, fmt } from './panels.jsx'

const FACTOR_LABEL = {
  unblock_disputed: 'Clear blockage on disputed links',
  restore_disputed_capacity: 'Restore capacity on disputed links',
  connectors_on: 'Switch on the 5 proposed connectors',
  rain_reference: 'Bring rainfall back to the reference',
  clean_conduits: 'Clean conduits (Manning n = 0.013)',
}
const pct = (v, d = 1) => (v == null ? '–' : `${(v * 100).toFixed(d)}%`)

/* Factorial interactions and counterfactuals. delta = baseline - counterfactual (API field delta_convention). */
export function InteractionsPanel({ env }) {
  const d = env.data
  const cf = d.counterfactuals ?? []
  const con = cf.find((c) => c.factor === 'connectors_on')
  const ix = (d.interactions ?? [])[0]
  const lim = Math.max(1, ...cf.flatMap((c) => [c.delta_flood_m3_p05, c.delta_flood_m3_p95].map((v) => Math.abs(v ?? 0))))
  return (
    <Panel className="dl-col-12" title="Interactions: which changes help, which hurt" envs={[env]} n={d.n_scenarios}
      nTitle="Ensemble members in the 2^5 factorial (n_scenarios from the API)"
      sub="Each row switches one factor, run in SWMM over 8 ensemble members. Bars show the change in total flood volume: right = less flooding, left = more.">
      {con && con.delta_flood_m3_envelope_max < 0 && (
        <div className="dl-note" role="note" style={{ border: '1px solid rgba(251,113,133,.5)', borderRadius: 12, padding: '10px 14px', margin: '4px 0 12px' }}>
          <strong>Switching on the 5 proposed connectors made flooding worse in {Math.round((1 - (con.fraction_decreased ?? 0)) * con.n)} of {con.n} members</strong>
          {' '}(median {fmt(Math.abs(con.delta_flood_m3_median))} m³ more flooded volume; downstream nodes worsened in{' '}
          {Math.round((con.fraction_downstream_worsened ?? 0) * con.n)} of {con.n} members, {con.n_downstream_worsened_nodes} nodes).
          This is a synthetic-model result for a proposed, not mapped, set of connectors; it is not a statement about the real drains.
        </div>
      )}
      <table className="dl-table" aria-label="Counterfactual effect of each factor">
        <thead><tr><th>Change</th><th>Median change in flood volume</th><th>p05 to p95 (envelope)</th><th>Members with less flooding</th><th>n</th></tr></thead>
        <tbody>
          {cf.map((c) => {
            const m = c.delta_flood_m3_median
            return (
              <tr key={c.factor}>
                <td title={c.note}>{FACTOR_LABEL[c.factor] ?? c.factor}</td>
                <td style={{ color: m < 0 ? '#fda4af' : '#6ee7b7' }}>{m > 0 ? '−' : '+'}{fmt(Math.abs(m))} m³ {m > 0 ? 'less' : 'more'}</td>
                <td>{fmt(c.delta_flood_m3_p05)} to {fmt(c.delta_flood_m3_p95)}
                  <div aria-hidden style={{ height: 4, background: 'rgba(255,255,255,.08)', marginTop: 4, position: 'relative' }}>
                    <span style={{ position: 'absolute', top: 0, bottom: 0, left: `${50 + (Math.min(c.delta_flood_m3_p05, c.delta_flood_m3_p95) / lim) * 50}%`, width: `${(Math.abs(c.delta_flood_m3_p95 - c.delta_flood_m3_p05) / lim) * 50}%`, background: '#c4b5fd' }} />
                  </div>
                </td>
                <td>{pct(c.fraction_decreased, 0)}</td>
                <td>{c.n}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {ix && (
        <>
          <p className="sub" style={{ marginTop: 14 }}>
            Full factorial of all 5 factors ({ix.statistic}): the sum of the single effects does not equal the combined effect,
            so the factors interact. No single dominant cause is named (P12).
          </p>
          <div className="dl-stats">
            <Stat label="Sum of single effects" value={fmt(Object.values(ix.individual_effects_m3).reduce((a, b) => a + b, 0))} unit="m³" />
            <Stat label="Interaction term" value={fmt(ix.interaction_effect_m3)} unit="m³" />
            <Stat label="Combined effect" value={fmt(ix.combined_effect_m3)} unit="m³" />
          </div>
        </>
      )}
      <p className="sub" style={{ color: '#fcd34d' }}>
        Only {d.n_scenarios} members: this shows how the method works, it is not an uncertainty result. The p05 and p95 are a
        scenario envelope, not guaranteed bounds. Synthetic design storm; not validation.
      </p>
    </Panel>
  )
}

/* GNN benchmark: the surrogate only screens; SWMM decides. The unseen-storm failure is stated first. */
export function GnnPanel({ env }) {
  const d = env.data
  const unseen = (d.targets ?? []).filter((t) => t.split === 'heldout_event')
  const base = unseen.find((t) => t.variant === 'baseline') ?? unseen[0]
  const seen = (d.seen_storm_accuracy_at_1600 ?? []).find((s) => s.variant === 'baseline')
  const be = d.break_even
  const bv = be?.by_variant_at_n_train_1600 ?? {}
  const rangeLo = Math.min(...[be?.n_constant_verification, be?.n_scaled_verification, ...Object.values(bv).map((v) => v.break_even_n)].filter((x) => x != null))
  const rangeHi = Math.max(...[be?.n_constant_verification, be?.n_scaled_verification, ...Object.values(bv).map((v) => v.break_even_n)].filter((x) => x != null))
  return (
    <Panel className="dl-col-12" title="GNN surrogate benchmark (screening only)" envs={[env]}
      n={base?.n_test} nTitle="Test scenarios in the held-out unseen-storm test"
      sub="A graph neural network trained on SWMM runs. It is only used to rank scenarios quickly; every counterfactual and engineering conclusion comes from SWMM.">
      <div className="dl-note" role="note" style={{ border: '1px solid rgba(251,113,133,.5)', borderRadius: 12, padding: '10px 14px', margin: '4px 0 12px' }}>
        <strong>It fails on a storm it has not seen.</strong> Median error on total flood volume is about {pct(base?.relative_error, 0)} on the held-out
        storm, against about {pct(seen?.total_volume_rel_error_median, 0)} on storms like those it was trained on. An unseen storm is not safe to
        screen with this model; it needs SWMM.
      </div>
      <div className="dl-stats">
        <Stat label="Error, seen storms" value={pct(seen?.total_volume_rel_error_median)} unit="median" />
        <Stat label="Error, unseen storm" value={pct(base?.relative_error)} unit="median" />
        <Stat label="Speed-up per scenario" value={`${fmt(d.speedup_per_scenario)}×`} unit="vs SWMM" />
        <Stat label="Break-even" value={`${fmt(rangeLo)}–${fmt(rangeHi)}`} unit="scenarios" />
      </div>
      <p className="sub" style={{ marginTop: 12 }}>
        One SWMM run takes {fmt(d.timing?.t_single_swmm_s, 2)} s; one GNN prediction {fmt(d.timing?.t_inference_s_per_scenario * 1000, 2)} ms. Generating the training
        data took {fmt(d.timing?.t_training_data_s)} s and training {fmt(d.timing?.t_training_s)} s, so the GNN only pays off after about
        {' '}{fmt(be?.n_constant_verification)} scenarios (the range covers the verification-cost assumption and the baseline vs physics-term model).
        Re-checking {d.reverification?.n_sampled} screened scenarios in SWMM agreed in {pct(d.reverification?.agreement_fraction, 0)} of cases.
      </p>
      <p className="sub" style={{ color: '#fcd34d' }}>
        Synthetic storms, one laptop, one training seed per point (about ±0.5 percentage points run to run). Not validation.
      </p>
    </Panel>
  )
}
