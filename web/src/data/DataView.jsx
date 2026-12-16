import { useMemo, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import { useApi } from '../api/client.js'
import { project, pathOf } from '../present/parts.jsx'
import { Card, DataTable, DetailsDrawer, NavBar, SectionHeading, StatusBadge, TableTag, downloadCsv } from '../design/index.jsx'
import { Backdrop, Enter, useEntrance } from '../design/fx.jsx'
import './data.css'

const CID = 'domlur_a25_b13'
const TABS = [
  ['rainfall', 'Rainfall'],
  ['stations', 'Stations'],
  ['network', 'Drainage network'],
  ['reports', 'Flood reports'],
  ['library', 'Scenario library'],
  ['provenance', 'Provenance'],
]
const short = (h) => (h ? `${h.slice(0, 10)}…` : '–')
const fmtDate = (s) => (s ? String(s).slice(0, 10) : '–')

function Failure({ r }) {
  if (r.status === 'loading' || r.status === 'idle') return <p className="ds-hint">Loading from the API…</p>
  const e = r.error
  return (
    <div className="ex-err" role="alert">
      <strong>{e.status === 502 ? 'This table was refused by its validator (HTTP 502), so it is not shown.' : e.status === 0 ? 'The API is not reachable.' : `The API returned an error (HTTP ${e.status}).`}</strong> {e.message}
    </div>
  )
}

/* One table: tag, title, source line, optional search, CSV download, sortable table. */
function TableBlock({ id, title, tag, source, columns, rows, searchKeys, extra, csv, initialSort, breakAll }) {
  const [q, setQ] = useState('')
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase()
    return t && searchKeys ? rows.filter((r) => searchKeys.some((k) => String(r[k] ?? '').toLowerCase().includes(t))) : rows
  }, [rows, q, searchKeys])
  return (
    <section className="dr-block" aria-labelledby={`h-${id}`}>
      <div className="dr-bar">
        <h2 id={`h-${id}`}>{title}</h2>
        <TableTag tag={tag} />
        <span className="grow" />
        {searchKeys && <input className="dr-search" type="search" placeholder="Search…" aria-label={`Search ${title}`} value={q} onChange={(e) => setQ(e.target.value)} />}
        {extra}
        <button className="btn" onClick={() => downloadCsv(csv ?? `${id}.csv`, columns, shown)}><Download size={14} /> Download CSV</button>
      </div>
      <div className="dr-src">{shown.length} of {rows.length} rows · {source}</div>
      <div className="dr-cap"><DataTable columns={columns} rows={shown} initialSort={initialSort} caption={title} breakAll={breakAll} /></div>
    </section>
  )
}

function Link({ href, children }) {
  return href ? <a href={href} target="_blank" rel="noreferrer noopener" style={{ color: 'var(--primary)' }}>{children}</a> : <>{children}</>
}

/* ---- rainfall ---- */
function HourlyChart({ hourly }) {
  const W = 860, H = 190, L = 40, B = 24
  const max = Math.max(...hourly.map((h) => h.mm), 0.1)
  const bw = (W - L) / hourly.length
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Hourly reanalysis rainfall, millimetres per hour">
      <line x1={L} x2={W} y1={H - B} y2={H - B} stroke="var(--hairline-2)" />
      <text x={4} y={14}>{max} mm/h</text>
      <text x={4} y={H - B}>0</text>
      {hourly.map((h, i) => (
        <rect key={h.t_start_utc} x={L + i * bw + 1} width={Math.max(1, bw - 2)} y={H - B - (h.mm / max) * (H - B - 22)} height={(h.mm / max) * (H - B - 22)} rx="2" fill="var(--primary)" opacity=".8">
          <title>{`${h.t_start_utc.slice(0, 16)} UTC: ${h.mm} mm`}</title>
        </rect>
      ))}
      <text x={L} y={H - 6}>{hourly[0].t_start_utc.slice(0, 13).replace('T', ' ')} UTC</text>
      <text x={W - 150} y={H - 6}>{hourly[hourly.length - 1].t_start_utc.slice(0, 13).replace('T', ' ')} UTC</text>
    </svg>
  )
}
function Rainfall() {
  const r = useApi('/v1/data-room/rainfall')
  if (!r.env) return <Failure r={r} />
  const d = r.env.data
  return (
    <Enter>
      {d.events.map((e) => {
        const rep = e.reported
        const cols = [{ key: 't_start_utc', label: 'Interval start (UTC)' }, { key: 'mm', label: 'Rain (mm)', num: true }]
        return (
          <div key={e.event_id} className="dr-block">
            <div className="dr-bar"><h2>{e.event_id.replace('_bengaluru', '')}</h2><TableTag tag="REAL INPUT" /><span className="ds-hint">hourly reanalysis, {e.series_provenance.toLowerCase()}, not a gauge</span></div>
            <div className="dr-two">
              <Card title="Hourly rainfall">
                <div className="dr-chart"><HourlyChart hourly={e.series.hourly} /></div>
                <p className="dr-src">{e.series.station} · total {e.series.total_mm_in_window} mm in window · peak {e.series.peak_hourly_mm} mm/h · {e.forcing_note}</p>
              </Card>
              <Card title="Reported by press (quoting IMD)">
                {rep ? (
                  <div className="dr-notes">
                    <p><strong>{rep.headline.label}: {rep.headline.mm} mm</strong> ({rep.provenance.toLowerCase()})</p>
                    <p>“{rep.headline.as_quoted}”</p>
                    {rep.others.map((o) => <p key={o.label}>{o.label}: {o.mm} mm</p>)}
                    <p>Reanalysis in the model window is {rep.headline.reanalysis_pct_of_reported} % of the headline figure; the accumulation windows differ, so the two are not directly comparable. {rep.note}</p>
                    <p>Source: <Link href={rep.source_url}>{rep.source_name}</Link></p>
                  </div>
                ) : <p className="ds-hint">No reported figure on file.</p>}
                <p className="dr-src" style={{ marginTop: 10 }}>Series source: {e.source.title} · {e.source.publisher} · licence {e.source.licence} · retrieved {fmtDate(e.source.retrieved_utc)} · sha256 <span className="dr-hash">{short(e.source.sha256)}</span> · <Link href={e.source.dataset_page}>dataset page</Link></p>
              </Card>
            </div>
            <TableBlock id={`rain-${e.event_id}`} title="Hourly series" tag="REAL INPUT" source={`${e.source.id}, ${e.series.interval_min}-minute interval stamped at its start`} columns={cols} rows={e.series.hourly} csv={`rainfall_${e.event_id}.csv`} />
          </div>
        )
      })}
      <ul className="dr-notes" style={{ paddingLeft: 20, listStyle: 'disc' }}>{d.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
    </Enter>
  )
}

/* ---- stations ---- */
function StationMap({ located, boundary, highlight }) {
  const W = 620, H = 440
  const pr = useMemo(() => project(located.map((s) => ({ geometry: { type: 'Point', coordinates: [s.lon, s.lat] } })), W, H), [located])
  const cat = useMemo(() => (boundary ?? []).map((f) => pathOf(f.geometry, pr)).join(''), [boundary, pr])
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Located rain gauges across Bengaluru with the Domlur catchment outlined" style={{ width: '100%', height: 'auto' }}>
      <path d={cat} fill="rgba(56,189,248,.18)" stroke="var(--primary)" strokeWidth="1.6" />
      {located.map((s) => {
        const [x, y] = pr([s.lon, s.lat])
        const on = highlight.has(s.station_id)
        return <circle key={s.station_id} cx={x} cy={y} r={on ? 6 : 3.4} fill={on ? 'var(--color-amber)' : 'var(--foreground)'} opacity={on ? 1 : 0.75}><title>{s.name}</title></circle>
      })}
    </svg>
  )
}
function Stations() {
  const r = useApi('/v1/data-room/stations')
  const bound = useApi(`/v1/catchments/${CID}/layers/catchment`)
  const [q, setQ] = useState('')
  if (!r.env) return <Failure r={r} />
  const d = r.env.data
  const t = q.trim().toLowerCase()
  const tracked = t ? d.tracked.filter((x) => [x.location, x.hobli, x.taluk, x.district].some((v) => v.toLowerCase().includes(t))) : d.tracked
  const located = t ? d.located.filter((x) => x.name.toLowerCase().includes(t) || x.station_id.toLowerCase().includes(t)) : d.located
  const hi = new Set(t ? d.located.filter((s) => s.name.toLowerCase().includes(t)).map((s) => s.station_id) : [])
  const cols = [{ key: 'sl_no', label: 'No.', num: true }, { key: 'location', label: 'Location' }, { key: 'hobli', label: 'Hobli' }, { key: 'taluk', label: 'Taluk' }, { key: 'district', label: 'District' }, { key: 'commissioned', label: 'Commissioned' }]
  const lcols = [{ key: 'station_id', label: 'Station id' }, { key: 'name', label: 'Name' }, { key: 'lat', label: 'Lat', num: true }, { key: 'lon', label: 'Lon', num: true }]
  return (
    <Enter>
      <div className="dr-bar">
        <input className="dr-search" type="search" placeholder="Search stations…" aria-label="Search stations" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="ds-hint">Searching highlights matching located gauges on the map.</span>
      </div>
      <div className="dr-two">
        <TableBlock id="aws" title="Tracked gauges (KSNDMC)" tag="REAL INPUT" source="data/raw/ksndmc_aws_bengaluru_list (names only, no coordinates)" columns={cols} rows={tracked} csv="ksndmc_tracked_gauges.csv" />
        <Card title="Located gauges vs the catchment">
          <StationMap located={d.located} boundary={bound.env?.data.features} highlight={hi} />
          <p className="dr-src">{d.located.length} located gauges. The Domlur catchment is the outlined area. {d.note}</p>
        </Card>
      </div>
      <TableBlock id="located" title="Located gauges" tag="REAL INPUT" source="data/processed/bengaluru/rain_stations.gpkg" columns={lcols} rows={located} csv="ksndmc_located_gauges.csv" />
    </Enter>
  )
}

/* ---- drainage network ---- */
function Network() {
  const nodes = useApi(`/v1/catchments/${CID}/layers/nodes`)
  const links = useApi(`/v1/catchments/${CID}/layers/links`)
  const [ev, setEv] = useState('all')
  if (!nodes.env || !links.env) return <Failure r={nodes.env ? links : nodes} />
  const lrows = links.env.data.features.map((f) => f.properties)
  const nrows = nodes.env.data.features.map((f) => f.properties)
  const statuses = [...new Set(lrows.map((l) => l.evidence_status))].sort()
  const lshown = ev === 'all' ? lrows : lrows.filter((l) => l.evidence_status === ev)
  const lcols = [
    { key: 'link_id', label: 'Link' }, { key: 'from_node', label: 'From' }, { key: 'to_node', label: 'To' }, { key: 'hierarchy', label: 'Class' },
    { key: 'length_m', label: 'Length (m)', num: true, render: (r) => Number(r.length_m).toFixed(1) },
    { key: 'evidence_status', label: 'Evidence status', render: (r) => <StatusBadge status={r.evidence_status} /> },
    { key: 'evidence_score', label: 'Score (not a probability)', num: true, render: (r) => (r.evidence_score == null ? '–' : Number(r.evidence_score).toFixed(2)) },
    { key: 'direction_provenance', label: 'Direction' },
  ]
  const ncols = [
    { key: 'node_id', label: 'Node' }, { key: 'node_type', label: 'Type' },
    { key: 'elev_m', label: 'Elevation (m)', num: true, render: (r) => (r.elev_m == null ? '–' : Number(r.elev_m).toFixed(2)) },
    { key: 'provenance_elev', label: 'Elevation provenance' }, { key: 'degree', label: 'Degree', num: true },
  ]
  const filter = (
    <label className="ds-field" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <span className="lbl">Evidence</span>
      <select className="ds-select" style={{ width: 'auto' }} value={ev} onChange={(e) => setEv(e.target.value)} aria-label="Filter links by evidence status">
        <option value="all">All</option>
        {statuses.map((s) => <option key={s} value={s}>{s.toLowerCase()}</option>)}
      </select>
    </label>
  )
  return (
    <Enter>
      <p className="note note-warn">Evidence status is a category from terrain, imagery and report checks. A terrain mismatch means “inconsistent, worth investigating”, never “this drain is missing or blocked”.</p>
      <TableBlock id="links" title="Links (drains)" tag="DERIVED" source={`${links.env.provenance.source} · network_version ${links.env.provenance.network_version}`} columns={lcols} rows={lshown} searchKeys={['link_id', 'from_node', 'to_node']} extra={filter} csv="network_links.csv" initialSort={{ key: 'link_id', dir: 'asc' }} />
      <TableBlock id="nodes" title="Nodes" tag="DERIVED" source={`${nodes.env.provenance.source} · network_version ${nodes.env.provenance.network_version}`} columns={ncols} rows={nrows} searchKeys={['node_id', 'node_type']} csv="network_nodes.csv" initialSort={{ key: 'node_id', dir: 'asc' }} />
    </Enter>
  )
}

/* ---- flood reports ---- */
function Reports() {
  const r = useApi('/v1/data-room/flood-reports')
  if (!r.env) return <Failure r={r} />
  const d = r.env.data
  const cols = [
    { key: 'event_ref', label: 'Event', nowrap: true }, { key: 'place', label: 'Place (as quoted)' }, { key: 'timestamp_ist', label: 'Published (IST)', nowrap: true },
    { key: 'depth_m_reported', label: 'Depth reported (m)', num: true, render: (x) => (x.depth_m_reported == null ? '–' : x.depth_m_reported) },
    { key: 'depth_note', label: 'Note' },
    { key: 'source_url', label: 'Source', render: (x) => <Link href={x.source_url}>link</Link> },
  ]
  const icols = [{ key: 'obs_id', label: 'Observation', nowrap: true }, { key: 'event_id', label: 'Event', nowrap: true }, { key: 'place', label: 'Place' }, { key: 'confidence', label: 'Confidence' }, { key: 'timestamp_utc', label: 'Time (UTC)' }]
  return (
    <Enter>
      <p className="note">{d.note}</p>
      <TableBlock id="reports" title="Press reports" tag="REAL INPUT" source="data/curated/news_flood_reports.yaml (hand-curated, quoted from the cited article)" columns={cols} rows={d.reports} searchKeys={['place', 'event_ref', 'depth_note']} csv="flood_reports.csv" />
      <TableBlock id="inside" title="Reports located inside the catchment" tag="REAL INPUT" source="data/processed/domlur_a25_b13/flood_observations.parquet" columns={icols} rows={d.inside_catchment} csv="flood_reports_in_catchment.csv" />
    </Enter>
  )
}

/* ---- scenario library (synthetic) ---- */
function Library() {
  const r = useApi('/v1/scenario-library')
  if (!r.env) return <Failure r={r} />
  const d = r.env.data
  const rows = d.scenarios.map((s) => ({
    id: s.scenario_id, scenario_id: s.scenario_id, depth_mm: s.depth_mm, connectors: s.connectors ? 'on' : 'off', capacity_action: s.capacity_action,
    flooded_node_count: s.flooded_node_count, total_flood_volume_m3: s.total_flood_volume_m3, continuity: s.continuity_errors.flow_routing_pct,
  }))
  const cols = [
    { key: 'scenario_id', label: 'Scenario' }, { key: 'depth_mm', label: 'Storm (mm)', num: true }, { key: 'connectors', label: 'Connectors' }, { key: 'capacity_action', label: 'Capacity action' },
    { key: 'flooded_node_count', label: 'Nodes flooded', num: true }, { key: 'total_flood_volume_m3', label: 'Node flooding (m³)', num: true, render: (x) => x.total_flood_volume_m3.toLocaleString('en-US') },
    { key: 'continuity', label: 'Routing continuity (%)', num: true },
  ]
  return (
    <Enter>
      <p className="note note-warn">{d.parameters_note} Synthetic experiment (class B): not validation, and node flooding is not a flood map.</p>
      <TableBlock id="library" title="Explorer scenarios" tag="SYNTHETIC RESULT" source={`${r.env.provenance.source} · network_version ${d.network_version} · seed ${d.seed}`} columns={cols} rows={rows} searchKeys={['scenario_id', 'capacity_action']} csv="scenario_library.csv" />
    </Enter>
  )
}

/* ---- provenance ---- */
function Provenance() {
  const r = useApi('/v1/data-room/provenance')
  if (!r.env) return <Failure r={r} />
  const d = r.env.data
  const cols = [
    { key: 'id', label: 'Source id', nowrap: true }, { key: 'title', label: 'Title' }, { key: 'publisher', label: 'Publisher' }, { key: 'licence', label: 'Licence' },
    { key: 'retrieved_utc', label: 'Retrieved (UTC)', nowrap: true, render: (x) => fmtDate(x.retrieved_utc) },
    { key: 'sha256', label: 'sha256', render: (x) => <span className="dr-hash" title={x.sha256}>{short(x.sha256)}</span> },
    { key: 'bytes', label: 'Bytes', num: true }, { key: 'producing_role', label: 'Produced by' },
    { key: 'dataset_page', label: 'Page', render: (x) => <Link href={x.dataset_page}>link</Link> },
  ]
  return <Enter><TableBlock id="prov" title="Every data source" tag="REAL INPUT" source="data/MANIFEST.yaml with hashes and dates from data/MANIFEST.lock.yaml" columns={cols} rows={d.sources} breakAll searchKeys={['id', 'title', 'publisher', 'licence']} csv="data_provenance.csv" /></Enter>
}

const PANELS = { rainfall: Rainfall, stations: Stations, network: Network, reports: Reports, library: Library, provenance: Provenance }

export default function DataView() {
  const [tab, setTab] = useState(() => (new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('tab') ?? 'rainfall'))
  const refs = useRef({})
  const mainRef = useRef(null)
  useEntrance(mainRef, '.dr-head, .dr-tabs', [])
  const Panel = PANELS[tab] ?? Rainfall
  const onKey = (e) => {
    const i = TABS.findIndex(([k]) => k === tab)
    const n = e.key === 'ArrowRight' ? (i + 1) % TABS.length : e.key === 'ArrowLeft' ? (i + TABS.length - 1) % TABS.length : null
    if (n != null) { e.preventDefault(); setTab(TABS[n][0]); refs.current[TABS[n][0]]?.focus() }
  }
  return (
    <div className="ds-root">
      <Backdrop />
      <NavBar current="Data" />
      <main className="dr-main" ref={mainRef}>
        <div className="dr-head">
          <SectionHeading kicker="Data room" title="What goes in, and where it came from" level={1} />
          <DetailsDrawer title="About these tables">
            <p>Every table carries one tag: REAL INPUT (a published source, unchanged), DERIVED (produced by our pipeline from real inputs) or SYNTHETIC RESULT (a class B experiment output, never validation).</p>
            <p>Only small tracked files are served, read-only, from the API. Download CSV writes exactly the rows and columns shown.</p>
            <p>Rainfall for the replay events is hourly reanalysis (an estimate), not gauge data. No gauge time series drive any model here.</p>
          </DetailsDrawer>
        </div>
        <div className="dr-tabs" role="tablist" aria-label="Data room sections" onKeyDown={onKey}>
          {TABS.map(([k, label]) => (
            <button key={k} role="tab" id={`tab-${k}`} aria-selected={tab === k} aria-controls="dr-panel" tabIndex={tab === k ? 0 : -1} ref={(el) => { refs.current[k] = el }} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
        <div className="dr-panel" id="dr-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}><Panel key={tab} /></div>
      </main>
    </div>
  )
}
