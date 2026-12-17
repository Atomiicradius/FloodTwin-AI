import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useApi } from '../api/client.js'
import { gsap, prefersReducedMotion } from '../motion/index.js'
import { FOOTER_NOTE } from '../copy/index.js'
import '../design/design.css'
import './present.css'
import { Backdrop } from '../design/fx.jsx'
import { stageState } from '../stage/state.js'
import {
  ChangesScreen, EvidenceScreen, GnnScreen, IdentifiabilityScreen, ReplayScreen, StormScreen, TitleScreen,
} from './screens.jsx'

const CID = 'domlur_a25_b13'

/* the landing page's water stage behind each screen: camera pose t (0..7, see stage/CameraRig.jsx) and the chapter whose
   rain and network styling it borrows (a). Decorative only; every figure on the screens comes from the API. */
const STAGE = {
  title: { t: 0, a: 0 }, evidence: { t: 0.7, a: 2 }, storm: { t: 3, a: 1 }, changes: { t: 4, a: 3 },
  identifiability: { t: 5, a: 4 }, gnn: { t: 6, a: 6 }, replay: { t: 6.6, a: 1 },
}
const VEIL = 'radial-gradient(130% 100% at 40% 50%, rgba(3,6,12,.93) 0%, rgba(3,6,12,.86) 55%, rgba(3,6,12,.76) 100%)'
// screens that draw a real map: the decorative stage is covered almost completely, so two maps never overlap
const MAP_SCREENS = new Set(['evidence', 'storm'])

/* #/present: full-screen, presenter-driven story built only from the read-only API. The audit view (#/domlur)
   keeps the run registry and file hashes. */
export default function PresentView() {
  const [mode, setMode] = useState('mapped_only')
  const [idx, setIdx] = useState(0)
  const [openId, setOpenId] = useState(null)
  const root = useRef(null)
  const idxRef = useRef(0)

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

  // the stage glides to a new pose for each screen
  const ids = screens.map(([id]) => id).join(',')
  useEffect(() => {
    const st = STAGE[screens[idx]?.[0]] ?? STAGE.title
    stageState.camT = st.t
    stageState.active = st.a
    stageState.version++
    window.dispatchEvent(new Event('stage-update'))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idx, ids])

  // entrance on every visit: parts are reset once a screen has fully left the view, then reveal in sequence as it
  // comes back (kicker slides in, headline rises out of a blur, bars grow from the zero line)
  useEffect(() => {
    const el = root.current
    if (!el) return undefined
    const reduced = prefersReducedMotion()
    const vis = new Map()
    const tls = new Map()
    const enter = (s) => {
      s.classList.add('seen')
      if (reduced) return
      tls.get(s)?.kill()
      const kick = s.querySelector('.pr-kicker')
      const head = s.querySelector('.pr-head')
      const rest = [...s.querySelectorAll('.pr-anim')].filter((x) => x !== kick && x !== head)
      const bars = s.querySelectorAll('.pr-track .bar, .pr-track .span, .pr-evbar .ev')
      const rows = s.querySelectorAll('.pr-crow, .pr-evlist li, .pr-event')
      const tl = gsap.timeline({ defaults: { ease: 'power3.out' } })
      if (kick) tl.fromTo(kick, { autoAlpha: 0, x: -24 }, { autoAlpha: 1, x: 0, duration: 0.8, clearProps: 'transform' }, 0)
      if (head) tl.fromTo(head, { autoAlpha: 0, y: 34, filter: 'blur(10px)' }, { autoAlpha: 1, y: 0, filter: 'blur(0px)', duration: 1.1, clearProps: 'transform,filter' }, 0.08)
      if (rest.length) tl.fromTo(rest, { autoAlpha: 0, y: 26 }, { autoAlpha: 1, y: 0, duration: 0.9, stagger: 0.1, clearProps: 'transform' }, 0.28)
      if (rows.length) tl.from(rows, { opacity: 0, x: -14, duration: 0.7, stagger: 0.06, clearProps: 'opacity,transform' }, 0.42)
      if (bars.length) {
        tl.from(bars, {
          scaleX: 0, duration: 1.1, ease: 'expo.out', stagger: 0.07, clearProps: 'transform',
          transformOrigin: (i, b) => (b.classList.contains('worse') ? 'right center' : 'left center'),
        }, 0.55)
      }
      tls.set(s, tl)
    }
    const hide = (s) => {
      if (reduced) return
      tls.get(s)?.kill()
      gsap.set(s.querySelectorAll('.pr-anim'), { autoAlpha: 0 })
    }
    const io = new IntersectionObserver(
      (entries) => entries.forEach((e) => {
        const was = vis.get(e.target) ?? false
        if (e.isIntersecting && !was) { vis.set(e.target, true); enter(e.target) }
        else if (!e.isIntersecting && was) { vis.set(e.target, false); hide(e.target) }
      }),
      { root: el, threshold: 0.18 },
    )
    sections().forEach((s) => io.observe(s))
    return () => { io.disconnect(); tls.forEach((t) => t.kill()) }
  }, [n, unreachable])

  // between screens: the outgoing screen drifts up and fades while the next one rises into place
  useEffect(() => {
    const el = root.current
    if (!el || prefersReducedMotion()) return undefined
    let raf = 0
    const update = () => {
      raf = 0
      const h = el.clientHeight || 1
      sections().forEach((s) => {
        const inner = s.querySelector('.pr-inner')
        if (!inner) return
        const p = Math.max(-1, Math.min(1, (s.offsetTop - el.scrollTop) / h))
        const a = Math.abs(p)
        inner.style.opacity = a < 0.001 ? '' : String(1 - a * 0.9)
        inner.style.transform = a < 0.001 ? '' : `translate3d(0, ${(p * 80).toFixed(1)}px, 0) scale(${(1 - a * 0.05).toFixed(4)})`
      })
    }
    const on = () => { if (!raf) raf = requestAnimationFrame(update) }
    el.addEventListener('scroll', on, { passive: true })
    window.addEventListener('resize', on)
    update()
    return () => { el.removeEventListener('scroll', on); window.removeEventListener('resize', on); cancelAnimationFrame(raf) }
  }, [n, unreachable])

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
      <Backdrop veil={VEIL} active={0} />
      <div className={`pr-mapveil ${MAP_SCREENS.has(screens[idx]?.[0]) ? 'on' : ''}`} aria-hidden="true" />
      <div className="pr-progress" aria-hidden="true"><span style={{ transform: `scaleX(${(idx + 1) / n})` }} /></div>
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
      <div className="pr-hint"><b>{String(idx + 1).padStart(2, '0')}</b><span>/ {String(n).padStart(2, '0')}</span><em>← → or space · Esc: landing page</em></div>
    </div>
  )
}
