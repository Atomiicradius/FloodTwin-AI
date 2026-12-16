import { useMemo, useState } from 'react'
import { useApi } from '../api/client.js'
import './domlur.css'
import {
  CfRow, DOMLUR_LABEL, EvidenceBar, FairComparison, FewSamples, Identifiability, NetworkMap, Panel, Pending, RunsTable,
  ScenarioBars, Stat, fmt,
} from './panels.jsx'
import { GnnPanel, InteractionsPanel } from './results.jsx'
import { ReplayPanel } from './replay.jsx'

const CID = 'domlur_a25_b13'
const MODES = { mapped_only: 'Mapped network only', with_all_connectors: 'With proposed connectors' }

function ApiDown({ error }) {
  return (
    <section className="dl-panel dl-error">
      <h2>The API is not reachable</h2>
      <p className="sub">
        This view reads the Domlur class B outputs from the read-only FloodTwin API. {error?.message}
      </p>
      <p className="sub">
        Start it from the repo root with <code>make api</code> (serves http://127.0.0.1:8000), then reload. For a
        deployed build set <code>VITE_API_URL</code> at build time. The story view works without the API.
      </p>
    </section>
  )
}

export default function DomlurView() {
  const [mode, setMode] = useState('mapped_only')
  const cat = useApi(`/v1/catchments/${CID}`)
  const nodes = useApi(`/v1/catchments/${CID}/layers/nodes`)
  const links = useApi(`/v1/catchments/${CID}/layers/links`)
  const conns = useApi(`/v1/catchments/${CID}/layers/inferred_connections`)
  const bound = useApi(`/v1/catchments/${CID}/layers/catchment`)
  const scen = useApi('/v1/scenarios')
  const cfs = useApi('/v1/counterfactuals')
  const cal = useApi('/v1/calibration')
  const inter = useApi('/v1/interactions')
  const gnn = useApi('/v1/gnn-benchmark')
  const replay = useApi('/v1/real-rain-replay')
  const runs = useApi('/v1/runs?limit=12')
  const runId = scen.env?.data.scenarios?.[mode]?.run_id
  const runNodes = useApi(runId ? `/v1/runs/${runId}/nodes?flooded_only=true` : null)

  const floodByNode = useMemo(() => {
    const m = {}
    runNodes.env?.data.forEach((r) => {
      m[r.node_id] = r.flood_volume_m3
    })
    return m
  }, [runNodes.env])

  const cfLim = useMemo(() => {
    const all = Object.values(cfs.env?.data.counterfactuals ?? {}).flatMap((c) => [
      c.median_delta_total_flood_m3 ?? c.delta_total_flood_m3, c.p05_delta_total_flood_m3, c.p95_delta_total_flood_m3,
    ])
    return Math.max(1, ...all.filter((v) => v != null).map(Math.abs)) * 1.1
  }, [cfs.env])

  const cfN = Math.max(0, ...Object.values(cfs.env?.data.counterfactuals ?? {}).map((c) => c.n_scenarios ?? 1))
  const ensN = cal.env?.data.official_heldout_summary.csi.n_ensemble

  const unreachable = [cat, scen].find((r) => r.status === 'error' && r.error.status === 0)
  const loading = [cat, nodes, links, scen, cfs, cal].some((r) => r.status === 'loading' && !r.env)
  const sc = scen.env?.data.scenarios?.[mode]

  return (
    <div className="dl-page">
      <a className="pill dl-back" href="#/">← Story view</a>
      <a className="pill dl-fwd" href="#/present">Presentation view →</a>
      <span className="dl-fwd2"><a className="pill" href="#/explore">Explore →</a><a className="pill" href="#/data">Data →</a></span>
      <header className="dl-head">
        <div className="kicker">Role D · read-only API view</div>
        <h1>{DOMLUR_LABEL}</h1>
        <p>
          Everything on this page is read from the API. The catchment is a proposal (decision D-002), the storms are
          design storms run through the model (experiment class B), and no result here is validation or evidence of
          predictive performance. Nothing is shown for real flood events because none have been modelled yet (Gate 1 is not met).
        </p>
        <div className="dl-chips">
          <span className="dl-chip warn">Proposed catchment · D-002</span>
          <span className="dl-chip b">Class B</span>
          <span className="dl-chip syn">Synthetic experiments</span>
        </div>
      </header>

      {unreachable && <ApiDown error={unreachable.error} />}
      {!unreachable && loading && <p className="dl-head" style={{ color: 'var(--muted-foreground)' }}>Loading from the API…</p>}

      {!unreachable && (
        <main className="dl-grid">
          {links.env && nodes.env && conns.env && (
            <Panel className="dl-col-7" title="Drainage network and simulated node flooding"
              sub="Links are coloured by evidence status (an evidence category, not a probability that a drain works). Dashed lines are proposed connectors traced from terrain; they are not mapped drains. Red discs are SWMM node-flooding volumes from the 80 mm design storm; the extent and depth map needs the surface-spreading step."
              envs={[links.env, scen.env, runNodes.env].filter(Boolean)}
              aside={
                <div className="dl-tabs" role="group" aria-label="Scenario">
                  {Object.entries(MODES).map(([k, label]) => (
                    <button key={k} aria-pressed={mode === k} onClick={() => setMode(k)}>{label}</button>
                  ))}
                </div>
              }>
              <NetworkMap nodes={nodes.env.data.features} links={links.env.data.features}
                connectors={conns.env.data.features} boundary={bound.env?.data.features}
                floodByNode={floodByNode} scenarioLabel={MODES[mode].toLowerCase()} />
            </Panel>
          )}

          <div className="dl-col-5" style={{ display: 'grid', gap: 18, alignContent: 'start' }}>
            {cat.env && (
              <Panel title="Evidence status of mapped links"
                sub="Terrain-scale and imagery evidence only. A terrain mismatch means inconsistent, worth investigating, never that a drain is missing or blocked."
                envs={[cat.env]}>
                <EvidenceBar counts={cat.env.data.link_evidence_status} />
                <div className="dl-stats">
                  <Stat label="Nodes" value={fmt(cat.env.data.layers.nodes)} />
                  <Stat label="Mapped links" value={fmt(cat.env.data.layers.links)} />
                  <Stat label="Proposed connectors" value={fmt(cat.env.data.layers.inferred_connections)} />
                </div>
              </Panel>
            )}
            {scen.env && sc && (
              <Panel title="Baseline scenarios, 80 mm design storm"
                sub="Total node flooding from SWMM. The two scenarios differ only in whether the proposed connectors are included."
                envs={[scen.env]}>
                <ScenarioBars items={Object.entries(scen.env.data.scenarios).map(([k, v], i) => ({
                  label: MODES[k], value: v.total_flood_volume_m3, color: i ? '#a78bfa' : '#38bdf8',
                  sub: `${v.flooded_node_count} of 69 nodes flooded`,
                  sub2: `max ponded depth (surface spreading) ${fmt(v.surface_spreading.max_depth_m, 2)} m`,
                }))} />
                <div className="dl-stats">
                  <Stat label="Flooded nodes" value={sc.flooded_node_count} unit="of 69" />
                  <Stat label="Spread area" value={fmt(sc.surface_spreading.flooded_area_m2 / 10000, 1)} unit="ha" />
                  <Stat label="Routing continuity error" value={fmt(sc.continuity_errors.flow_routing_pct, 3)} unit="%" />
                </div>
              </Panel>
            )}
          </div>

          {cfs.env && (
            <Panel className="dl-col-6" title="Counterfactuals (SWMM only)" n={cfN} nTitle="Sampled scenarios per counterfactual (n_scenarios from the API); the single-link row is one deterministic run"
              sub="Each row changes exactly one factor and re-runs SWMM. Intervals are scenario envelopes over the sampled scenarios, not guaranteed bounds. Restoring capacity upstream can make downstream nodes worse."
              envs={[cfs.env]}>
              {Object.entries(cfs.env.data.counterfactuals).map(([k, v]) => <CfRow key={k} name={k} cf={v} lim={cfLim} />)}
              <p className="sub" style={{ margin: '8px 0 0' }}>All rows share one scale, so a small change really does look small.</p>
              <FewSamples n={cfN} />
            </Panel>
          )}

          {cal.env && (
            <Panel className="dl-col-6" title="Official vs reconciled network, held-out synthetic storm" n={ensN} nTitle={`Ensemble members (n_ensemble from the API); calibration budget ${cal.env?.data.budget_n} draws`}
              sub="Same rainfall, calibration budget and seed for both. The truth is generated by the same model family, so these scores are circular and are not validation."
              envs={[cal.env]}>
              <FairComparison official={cal.env.data.official_heldout_summary} reconciled={cal.env.data.reconciled_heldout_summary} />
              <FewSamples n={ensN} />
            </Panel>
          )}

          {cal.env && (
            <Panel className="dl-col-12" title="Which parameters the synthetic calibration constrains" n={ensN} nTitle={`Accepted ensemble members (n_ensemble from the API); calibration budget ${cal.env?.data.budget_n} draws`}
              sub="Identifiability is a result, not a failure: a weakly constrained parameter means the synthetic data cannot pin it down. Provenance tags show which values are assumed or estimated."
              envs={[cal.env]}>
              <Identifiability rows={cal.env.data.reconciled_identifiability} />
              <FewSamples n={ensN} />
            </Panel>
          )}

          {inter.env ? <InteractionsPanel env={inter.env} /> : !loading && (<Pending title="Interactions and ensemble summary" planned="scenario-ensemble envelopes and a full-factorial interaction analysis, in the format fixed in data-and-contracts.md §6.7 (D-008, proposed)." />)}
          {gnn.env ? <GnnPanel env={gnn.env} /> : !loading && (<Pending title="GNN benchmark" planned="a GNN speed-up benchmark with runtime, error and break-even count (§6.8, D-008, proposed); it only screens scenarios, SWMM decides." />)}
          {replay.env && <ReplayPanel env={replay.env} />}

          {runs.env && (
            <Panel className="dl-col-12" title="Run registry (latest 12)" envs={[runs.env]}
              sub="Every run has a manifest with seed, config hash and git commit. A * after the commit means the tree had uncommitted changes.">
              <RunsTable rows={runs.env.data} />
            </Panel>
          )}
        </main>
      )}
    </div>
  )
}
