import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useApi } from '../api/client.js'
import { gsap, prefersReducedMotion } from '../motion/index.js'
import { FOOTER_NOTE } from '../copy/index.js'
import './present.css'
import {
  ChangesScreen, EvidenceScreen, GnnScreen, IdentifiabilityScreen, ReplayScreen, StormScreen, TitleScreen,
} from './screens.jsx'

const CID = 'domlur_a25_b13'

/* #/present: full-screen, presenter-driven story built only from the read-only API. The audit view (#/domlur)
   keeps the run registry and file hashes. */
export default function PresentView() {
  const [mode, setMode] = useState('mapped_only')
  const [idx, setIdx] = useState(0)
  const [openId, setOpenId] = useState(null)
  const root = useRef(null)
  const idxRef = useRef(0)
  const seen = useRef(new Set())

  const cat = useApi(`/v1/catchments/${CID}`)
  const nodes = useApi(`/v1/catchments/${CID}/layers/nodes`)
  const links = useApi(`/v1/catchments/${CID}/layers/links`)
  const conns = useApi(`/v1/catchments/${CID}/layers/inferred_connections`)
  const bound = useApi(`/v1/catchments/${CID}/layers/catchment`)
  const scen = useApi('/v1/scenarios')
  const cal = useApi('/v1/calibration')
  const inter = useApi('/v1/interactions')
  const gnn = useApi('/v1/gnn-benchmark')
  const replay = useApi('/v1/real-rain-replay')
  // the same source as the Explorer: reports/tables/scenario_library.json, so a fresh clone (no results/ registry) still shows the discs
  const lib = useApi('/v1/scenario-library/d080_mapped_none')

  const floodByNode = useMemo(() => {
    return lib.env?.data.scenario?.node_flood_volume_m3 ?? {}
  }, [lib.env])
  const [stormVisit, setStormVisit] = useState(0)

  const d = { cat, nodes, links, conns, bound, scen, cal, inter, gnn, replay, lib, floodByNode, stormVisit }
  const unreachable = [cat, scen].find((r) => r.status === 'error' && r.error.status === 0)

  // The replay screen is hidden cleanly unless the endpoint answered, or a validator refused its file (HTTP 502).
  const showReplay = replay.status === 'ok' || (replay.status === 'error' && replay.error.status === 502)

  const screens = [
    ['title', TitleScreen], ['evidence', EvidenceScreen], ['storm', StormScreen], ['changes', ChangesScreen],
    ['identifiability', IdentifiabilityScreen], ['gnn', GnnScreen], ...(showReplay ? [['replay', ReplayScreen]] : []),
  ]
  const n = screens.length
  const stormI = screens.findIndex(([id]) => id === 'storm')
  // the flooding animation plays once per visit to screen 3, and again whenever it is re-entered
  useEffect(() => {
    if (idx === stormI) setStormVisit((v) => v + 1)
  }, [idx, stormI])

  const sections = () => Array.from(root.current?.querySelectorAll('.pr-screen') ?? [])
  const go = useCallback((i) => {
    const list = sections()
    const k = Math.max(0, Math.min(list.length - 1, i))
    root.current?.scrollTo({ top: list[k]?.offsetTop ?? 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' })
  }, [])

  // which screen is in view
  useEffect(() => {
    const el = root.current
    if (!el) return undefined
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (!e.isIntersecting) return
          const i = sections().indexOf(e.target)
          if (i >= 0) {
            idxRef.current = i
            setIdx(i)
            setOpenId(null)
          }
        })
      },
      { root: el, threshold: 0.6 },
    )
    sections().forEach((s) => io.observe(s))
    return () => io.disconnect()
  }, [n, unreachable])

  // calm entrance: each screen's parts fade up once, the first time it is reached
  useEffect(() => {
    const s = sections()[idx]
    if (!s || seen.current.has(s.dataset.screen)) return
    seen.current.add(s.dataset.screen)
    s.classList.add('seen')
    if (prefersReducedMotion()) return
    gsap.fromTo(s.querySelectorAll('.pr-anim'), { autoAlpha: 0, y: 22 }, { autoAlpha: 1, y: 0, duration: 0.9, ease: 'power3.out', stagger: 0.09, clearProps: 'all' })
  }, [idx, n])
  // content that arrives after its screen was first reached must not stay hidden
  useEffect(() => {
    sections().forEach((s) => seen.current.has(s.dataset.screen) && s.classList.add('seen'))
  })

  useEffect(() => {
    const onKey = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const t = e.target
      const native = t instanceof HTMLElement && /^(BUTTON|A|INPUT|SELECT|TEXTAREA)$/.test(t.tagName) && t.matches(':focus-visible')
      const i = idxRef.current
      if (e.key === 'Escape') {
        e.preventDefault()
        if (openIdRef.current) setOpenId(null)
        else window.location.hash = '#/'
      } else if (e.key === 'ArrowRight' || e.key === 'ArrowDown' || e.key === 'PageDown' || (e.key === ' ' && !e.shiftKey && !native)) {
        e.preventDefault()
        go(i + 1)
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp' || e.key === 'PageUp' || (e.key === ' ' && e.shiftKey && !native)) {
        e.preventDefault()
        go(i - 1)
      } else if (e.key === 'Home') {
        e.preventDefault()
        go(0)
      } else if (e.key === 'End') {
        e.preventDefault()
        go(1e6)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [go])

  const openIdRef = useRef(null)
  openIdRef.current = openId

  // the page behind must not scroll; this view owns the viewport
  useEffect(() => {
    document.documentElement.classList.add('pr-lock')
    return () => document.documentElement.classList.remove('pr-lock')
  }, [])

  return (
    <div className="pr-root pr-js" ref={root} tabIndex={-1}>
      {unreachable ? (
        <section className="pr-screen seen">
          <div className="pr-inner">
            <h2 className="pr-head">The API is not reachable</h2>
            <div className="pr-err" role="alert">
              <strong>This view reads every figure from the read-only FloodTwin API.</strong>
              <span>{unreachable.error.message}. Start the API (see DEMO-RUNBOOK.md), then reload.</span>
            </div>
          </div>
        </section>
      ) : (
        screens.map(([id, C]) => (
          <C key={id} d={d} mode={mode} setMode={setMode} open={openId === id}
            onToggle={() => setOpenId((o) => (o === id ? null : id))} />
        ))
      )}

      <nav className="pr-dots" aria-label="Screens">
        {screens.map(([id], i) => (
          <button key={id} aria-label={`Screen ${i + 1} of ${n}`} aria-current={idx === i} onClick={(e) => { e.currentTarget.blur(); go(i) }} />
        ))}
      </nav>
      <p className="pr-foot">{FOOTER_NOTE}</p>
      <div className="pr-hint">{idx + 1} / {n} · arrow keys, space or PageUp/PageDown · Esc: landing page</div>
    </div>
  )
}
