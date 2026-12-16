import { useEffect, useRef } from 'react'
import StageHost from '../stage/StageHost.jsx'
import { stageState, isLite } from '../stage/state.js'
import { gsap, prefersReducedMotion } from '../motion/index.js'

/* Shared motion for the new views. Landing easing and durations: GSAP power3.out, 0.7 to 1 s, stagger 0.09 s.
   Everything is skipped when the visitor prefers reduced motion. */

/* The landing page's water stage, behind the content, with a dark veil so text stays readable.
   ?lite gives the flat 2D fallback (StageHost handles it); reduced motion freezes the water (the stage honours it). */
export function Backdrop({ veil = 0.5 }) {
  useEffect(() => {
    const prev = stageState.active
    stageState.active = 3
    stageState.version++
    document.documentElement.dataset.stage = 'wide'
    return () => {
      stageState.active = prev
      delete document.documentElement.dataset.stage
    }
  }, [])
  return (
    <>
      <StageHost />
      <div className="ds-veil" style={{ background: `rgba(4,7,13,${isLite() ? Math.min(veil, 0.5) : veil})` }} aria-hidden="true" />
    </>
  )
}

/* Page transition in: the whole view fades and rises once, then children matching `selector` reveal in sequence. */
export function useEntrance(rootRef, selector, deps = []) {
  useEffect(() => {
    const root = rootRef.current
    if (!root || prefersReducedMotion()) return undefined
    const targets = root.querySelectorAll(selector)
    const tl = gsap.timeline({ defaults: { ease: 'power3.out' } })
    tl.fromTo(root, { opacity: 0 }, { opacity: 1, duration: 0.45, clearProps: 'opacity' }, 0)
    if (targets.length) tl.from(targets, { opacity: 0, y: 24, duration: 0.9, stagger: 0.09, clearProps: 'opacity,transform' }, 0.05)
    return () => tl.kill()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
}

/* Page transition out, then navigate. Used by the shared top bar so views hand over smoothly. */
export function goWithTransition(e, href) {
  if (prefersReducedMotion() || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return
  const root = document.querySelector('.ds-root, .pr-root')
  if (!root) return
  e.preventDefault()
  gsap.to(root, { opacity: 0, y: -8, duration: 0.28, ease: 'power3.in', onComplete: () => { window.location.hash = href.replace(/^#/, '') } })
}

/* Wrap content that appears after data arrives: its direct children reveal in sequence. */
export function Enter({ children, className = '' }) {
  const ref = useRef(null)
  useEffect(() => {
    const kids = ref.current ? [...ref.current.children] : []
    if (!kids.length || prefersReducedMotion()) return undefined
    const tw = gsap.from(kids, { opacity: 0, y: 22, duration: 0.8, ease: 'power3.out', stagger: 0.09, clearProps: 'opacity,transform' })
    return () => tw.kill()
  }, [])
  return <div ref={ref} className={`ds-enter ${className}`}>{children}</div>
}
