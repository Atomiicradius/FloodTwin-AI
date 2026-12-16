import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { apiGet, useApi } from '../api/client.js'
import { gsap, prefersReducedMotion } from '../motion/index.js'
import { project, pathOf } from '../present/parts.jsx'
import { BigNumber, Card, Chip, DetailsDrawer, NavBar, SectionHeading, StatusBadge, statusColor } from '../design/index.jsx'
import { Backdrop, useEntrance } from '../design/fx.jsx'
import './explore.css'

const CID = 'domlur_a25_b13'
const ACTION_LABEL = { none: 'No action', restore_capacity: 'Restore capacity on disputed drains', clear_blockage: 'Clear blockage on disputed drains' }
const fmt = (v, d = 0) => (v == null ? '–' : Number(v).toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: d }))

/* every scenario's full record (per-node volumes), loaded once from the read-only API */
function useLibraryDetails(rows) {
  const [map, setMap] = useState({})
  const [err, setErr] = useState(null)
  useEffect(() => {
    if (!rows) return undefined
    const ctl = new AbortController()
    Promise.all(rows.map((r) => apiGet(`/v1/scenario-library/${r.scenario_id}`, ctl.signal).then((e) => [r.scenario_id, e.data.scenario])))
      .then((pairs) => setMap(Object.fromEntries(pairs)))
      .catch((e) => e.name !== 'AbortError' && setErr(e))
    return () => ctl.abort()
  }, [rows])
  return { map, err }
}

const W = 760
const H = 520

/* Map: discs are tweened imperatively (GSAP) so scenario changes glide without re-rendering 69 nodes per frame. */
function ExploreMap({ nodes, links, connectors, boundary, values, diff, maxAbs, showConnectors, selected, onSelect }) {
  const pr = useMemo(() => project([...(boundary ?? []), ...links], W, H), [boundary, links])
  const discs = useRef({})
  const cur = useRef({})
  useEffect(() => {
    const ids = nodes.map((f) => f.properties.node_id)
    const from = { ...cur.current }
    const apply = (t) => {
      ids.forEach((id) => {
        const v = (from[id] ?? 0) * (1 - t) + (values[id] ?? 0) * t
        cur.current[id] = v
        const el = discs.current[id]
        if (!el) return
        const mag = Math.abs(v) / (maxAbs || 1)
        el.setAttribute('r', mag > 0.0005 ? (4 + 34 * Math.sqrt(mag)).toFixed(2) : '0')
        const worse = v > 0
        el.setAttribute('fill', diff ? (worse ? 'rgba(251,191,36,.32)' : 'rgba(52,211,153,.32)') : 'rgba(56,189,248,.30)')
        el.setAttribute('stroke', diff ? (worse ? 'var(--color-amber)' : 'var(--color-mint)') : '#7dd3fc')
      })
    }
    if (prefersReducedMotion()) {
      apply(1)
      return undefined
    }
    const proxy = { t: 0 }
    const tw = gsap.to(proxy, { t: 1, duration: 0.7, ease: 'power3.out', onUpdate: () => apply(proxy.t), onComplete: () => apply(1) })
    return () => tw.kill()
  }, [values, diff, maxAbs, nodes])
  return (
    <div className="ex-map">
      <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Domlur drainage network. Discs show simulated node flooding; press Enter on a node to inspect it." preserveAspectRatio="xMidYMid meet">
        {boundary?.map((f, i) => <path key={i} d={pathOf(f.geometry, pr)} fill="rgba(56,189,248,.05)" stroke="rgba(141,155,179,.5)" strokeDasharray="5 5" />)}
        {links.map((f) => (
          <path key={f.properties.link_id} d={pathOf(f.geometry, pr)} fill="none" strokeLinecap="round"
            stroke={statusColor(f.properties.evidence_status)} strokeWidth={f.properties.hierarchy === 'primary' ? 4 : 2.4} opacity=".5" />
        ))}
        {showConnectors && connectors.map((f, i) => (
          <path key={i} d={pathOf(f.geometry, pr)} fill="none" stroke="var(--color-violet)" strokeWidth="2.6" strokeDasharray="6 5" strokeLinecap="round" />
        ))}
        {nodes.map((f) => {
          const id = f.properties.node_id
          const [x, y] = pr(f.geometry.coordinates)
          const out = f.properties.node_type === 'outfall'
          return (
            <g key={id}>
              <circle ref={(el) => { discs.current[id] = el }} cx={x} cy={y} r="0" strokeWidth="1.4" style={{ pointerEvents: 'none' }} />
              <circle cx={x} cy={y} r={out ? 5 : 2.8} fill={out ? 'var(--background)' : 'var(--foreground)'} stroke={out ? 'var(--foreground)' : 'none'} strokeWidth="2" style={{ pointerEvents: 'none' }} />
              {selected === id && <circle cx={x} cy={y} r="9" fill="none" stroke="var(--primary)" strokeWidth="2.2" style={{ pointerEvents: 'none' }} />}
              <circle className="hit" cx={x} cy={y} r="13" tabIndex={0} role="button" aria-label={`Node ${id}`} aria-pressed={selected === id}
                onClick={() => onSelect(id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(id) } }} />
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export default function ExploreView() {
  const mainRef = useRef(null)
  useEntrance(mainRef, '.ds-heading, .ex-col > .ds-card, .ex-centre > .glass', [])
  const lib = useApi('/v1/scenario-library')
  const rows = lib.env?.data.scenarios
  const { map: detail, err: detErr } = useLibraryDetails(rows)
  const nodes = useApi(`/v1/catchments/${CID}/layers/nodes`)
  const links = useApi(`/v1/catchments/${CID}/layers/links`)
  const conns = useApi(`/v1/catchments/${CID}/layers/inferred_connections`)
  const bound = useApi(`/v1/catchments/${CID}/layers/catchment`)

  const axes = lib.env?.data.axes
  const baselineId = lib.env?.data.baseline_id
  const [di, setDi] = useState(null) // index into axes.depth_mm
  const [connectors, setConnectors] = useState(false)
  const [action, setAction] = useState('none')
  const [pinned, setPinned] = useState(null)
  const [sel, setSel] = useState(null)

  const depths = axes?.depth_mm
  useEffect(() => {
    if (depths && di == null) setDi(depths.indexOf(lib.env.data.base_depth_mm))
  }, [depths, di, lib.env])

  const idOf = useCallback((d, c, a) => rows?.find((r) => r.depth_mm === d && r.connectors === c && r.capacity_action === a)?.scenario_id, [rows])
  const curId = depths && di != null ? idOf(depths[di], connectors, action) : null
  const cur = detail[curId]
  const base = detail[baselineId]
  const pin = pinned ? detail[pinned] : null
  const comparing = pin && pinned !== curId

  // keyboard: left/right change the storm depth (not while a form control has focus)
  useEffect(() => {
    const k = (e) => {
      if (!depths || /^(SELECT|INPUT|TEXTAREA)$/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return
      if (e.key === 'ArrowRight') setDi((i) => Math.min(depths.length - 1, (i ?? 0) + 1))
      if (e.key === 'ArrowLeft') setDi((i) => Math.max(0, (i ?? 0) - 1))
      if (e.key === 'Escape') window.location.hash = '#/'
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [depths])

  const nodeFeats = nodes.env?.data.features
  const values = useMemo(() => {
    if (!cur) return {}
    if (!comparing) return cur.node_flood_volume_m3
    return Object.fromEntries(Object.keys(cur.node_flood_volume_m3).map((id) => [id, cur.node_flood_volume_m3[id] - pin.node_flood_volume_m3[id]]))
  }, [cur, pin, comparing])
  const maxAbs = useMemo(() => {
    const all = Object.values(detail)
    if (!all.length) return 1
    if (comparing) return Math.max(1, ...Object.values(values).map(Math.abs))
    return Math.max(1, ...all.flatMap((s) => Object.values(s.node_flood_volume_m3)))
  }, [detail, comparing, values])

  const err = [lib, nodes, links, conns].find((r) => r.status === 'error')
  const ready = lib.env && nodeFeats && links.env && conns.env && cur && base

  const nodeLinks = useMemo(() => (sel && links.env ? links.env.data.features.filter((f) => f.properties.from_node === sel || f.properties.to_node === sel) : []), [sel, links.env])
  const nodeSeries = useMemo(() => (sel && depths ? depths.map((d) => ({ d, v: detail[idOf(d, connectors, action)]?.node_flood_volume_m3[sel] })) : []), [sel, depths, detail, idOf, connectors, action])
  const seriesMax = Math.max(1, ...nodeSeries.map((s) => s.v ?? 0))

  const dTotal = cur && base ? cur.total_flood_volume_m3 - base.total_flood_volume_m3 : 0
  const pct = cur && base && base.total_flood_volume_m3 ? (dTotal / base.total_flood_volume_m3) * 100 : 0
  const more = (v) => (v > 0 ? 'more' : 'less')

  return (
    <div className="ds-root" aria-live="off">
      <Backdrop />
      <NavBar current="Explore" />
      <main className="ex-main" ref={mainRef}>
        <div className="ex-col" tabIndex={0}>
          <SectionHeading kicker="Synthetic scenarios" title="Domlur Flood Explorer" level={1} />
          <Card title="Scenario">
            {!depths ? <p className="ds-hint">Loading from the API…</p> : (
              <div className="ex-stats">
                <div className="ds-field">
                  <span className="lbl" id="lbl-depth">Storm depth</span>
                  <div className="ds-step" role="group" aria-labelledby="lbl-depth">
                    <button className="btn" aria-label="Lighter storm" disabled={di === 0} onClick={() => setDi((i) => Math.max(0, i - 1))}>−</button>
                    <output aria-live="polite">{depths[di] ?? '–'}<small>mm</small></output>
                    <button className="btn" aria-label="Heavier storm" disabled={di === depths.length - 1} onClick={() => setDi((i) => Math.min(depths.length - 1, i + 1))}>+</button>
                  </div>
                  <span className="ds-hint hide-short">Left and right arrow keys also step the depth.</span>
                </div>
                <div className="ds-field">
                  <span className="lbl" id="lbl-conn">Proposed connectors</span>
                  <div className="ds-seg" role="group" aria-labelledby="lbl-conn">
                    <button aria-pressed={!connectors} onClick={() => setConnectors(false)}>Off</button>
                    <button aria-pressed={connectors} onClick={() => setConnectors(true)}>On</button>
                  </div>
                </div>
                <div className="ds-field">
                  <label htmlFor="ex-action">Capacity action</label>
                  <select id="ex-action" className="ds-select" value={action} onChange={(e) => setAction(e.target.value)}>
                    {axes.capacity_action.map((a) => <option key={a} value={a}>{ACTION_LABEL[a] ?? a}</option>)}
                  </select>
                </div>
              </div>
            )}
          </Card>
          <Card title="Compare">
            <p className="ds-hint hide-short" style={{ marginBottom: 10 }}>Pin a scenario as A, then change the controls: the map shows B minus A, node by node.</p>
            <div className="ex-row">
              <button className="btn btn-primary" disabled={!curId} onClick={() => setPinned(curId)}>Pin this as A</button>
              <button className="btn" disabled={!pinned} onClick={() => setPinned(null)}>Clear</button>
            </div>
          </Card>
          <div><DetailsDrawer title="Explorer details">
            {lib.env && (
              <>
                <p>{lib.env.data.parameters_note}</p>
                <p>network_version {lib.env.provenance.network_version} · seed {lib.env.data.seed} · {lib.env.exp_class}</p>
                <p>Source: {lib.env.provenance.source}</p>
                <ul style={{ margin: 0, paddingLeft: 22, listStyle: 'disc', display: 'grid', gap: 8 }}>{lib.env.provenance.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
              </>
            )}
          </DetailsDrawer></div>
        </div>

        <div className="ex-centre">
          <Card>
            {ready ? (
              <>
                <ExploreMap nodes={nodeFeats} links={links.env.data.features} connectors={conns.env.data.features} boundary={bound.env?.data.features}
                  values={values} diff={!!comparing} maxAbs={maxAbs} showConnectors={connectors} selected={sel} onSelect={setSel} />
                <div className="ex-legend">
                  {comparing ? (
                    <>
                      <span><i className="disc" style={{ background: 'var(--color-amber)' }} />More flooding than A</span>
                      <span><i className="disc" style={{ background: 'var(--color-mint)' }} />Less flooding than A</span>
                    </>
                  ) : <span><i className="disc" style={{ background: 'var(--primary)' }} />Node flooding volume (SWMM), not a flood map</span>}
                  {['SUPPORTED', 'DISPUTED', 'UNVERIFIED'].map((s) => <span key={s}><i style={{ background: statusColor(s) }} />{s.toLowerCase()} drain</span>)}
                  {connectors && <span><i className="dash" />proposed connector</span>}
                </div>
              </>
            ) : err ? (
              <div className="ex-pad ex-err" role="alert"><strong>{err.error.status === 502 ? 'This result was refused by its validator (HTTP 502), so it is not shown.' : err.error.status === 0 ? 'The API is not reachable.' : `The API returned an error (HTTP ${err.error.status}).`}</strong> {err.error.message}</div>
            ) : detErr ? (
              <div className="ex-pad ex-err" role="alert">{detErr.message}</div>
            ) : <p className="ds-hint ex-pad">Loading from the API…</p>}
          </Card>
        </div>

        <div className="ex-col" tabIndex={0}>
          {ready && (
            <Card title={comparing ? 'B compared with A' : 'Result'}>
              <div className="ex-stats">
                <p className="ex-plain">
                  <b>{cur.flooded_node_count} of {cur.n_nodes} nodes flood, {fmt(cur.total_flood_volume_m3 / 1e6, 2)} million m³</b> ({depths[di]} mm, {connectors ? 'with' : 'without'} the proposed connectors, {ACTION_LABEL[action].toLowerCase()}).
                  {!comparing && curId !== baselineId && <> That is {fmt(Math.abs(dTotal))} m³ {more(dTotal)} than the baseline{base.total_flood_volume_m3 ? ` (${fmt(Math.abs(pct))} %)` : ''}, and {Math.abs(cur.flooded_node_count - base.flooded_node_count)} {cur.flooded_node_count >= base.flooded_node_count ? 'more' : 'fewer'} nodes.</>}
                  {!comparing && curId === baselineId && <> This is the baseline ({lib.env.data.base_depth_mm} mm, mapped drains only, no action).</>}
                </p>
                {comparing && (() => {
                  const d = cur.total_flood_volume_m3 - pin.total_flood_volume_m3
                  return (
                    <p className="ex-plain">
                      A: {pin.flooded_node_count} of {pin.n_nodes} nodes, {fmt(pin.total_flood_volume_m3)} m³. B: {cur.flooded_node_count} of {cur.n_nodes} nodes, {fmt(cur.total_flood_volume_m3)} m³.
                      B is <b>{fmt(Math.abs(d))} m³ {more(d)}</b> than A{pin.total_flood_volume_m3 ? ` (${fmt(Math.abs((d / pin.total_flood_volume_m3) * 100))} %)` : ''}.
                    </p>
                  )
                })()}
                <BigNumber label="Nodes flooded" value={cur.flooded_node_count} unit={`of ${cur.n_nodes}`} />
                <BigNumber label="Node flooding" value={cur.total_flood_volume_m3 / 1e6} decimals={2} unit="million m³" tone={comparing ? '' : curId === baselineId ? '' : dTotal > 0 ? 'warn' : 'good'} />
                <p className="ds-hint">Routing continuity error {fmt(cur.continuity_errors.flow_routing_pct, 3)} %. One parameter set and seed, so no uncertainty is shown.</p>
              </div>
            </Card>
          )}
          <Card title="Node inspector">
            {!sel ? <p className="ds-hint">Click a node on the map, or tab to it and press Enter.</p> : (
              <div className="ex-stats">
                <div className="ex-row"><Chip>{sel}</Chip><button className="btn btn-ghost" onClick={() => setSel(null)}>Clear</button></div>
                <div className="ex-bars" role="img" aria-label={`Flood volume at ${sel} across the six storm depths`}>
                  {nodeSeries.map((s) => (
                    <div key={s.d} className={`ex-bar ${s.d === depths[di] ? 'cur' : ''}`}>
                      <span>{s.d} mm</span>
                      <div className="trk"><span style={{ width: `${((s.v ?? 0) / seriesMax) * 100}%` }} /></div>
                      <span>{fmt(s.v)} m³</span>
                    </div>
                  ))}
                </div>
                <div className="ds-field">
                  <span className="lbl">Connected mapped drains (evidence status)</span>
                  <div className="ex-drains">
                    {nodeLinks.length === 0 && <span className="ds-hint">No mapped drain touches this node.</span>}
                    {nodeLinks.map((f) => (
                      <div key={f.properties.link_id}><span>{f.properties.link_id}</span><StatusBadge status={f.properties.evidence_status} /></div>
                    ))}
                  </div>
                  <span className="ds-hint">Evidence status is a category, not a probability that a drain works.</span>
                </div>
              </div>
            )}
          </Card>
        </div>
      </main>
    </div>
  )
}
