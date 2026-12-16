import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Menu, X } from 'lucide-react'
import { isLite } from '../stage/state.js'
import './appnav.css'

/* One navigation bar for the whole app, mounted once at the root (main.jsx). Landing-page tokens only. */

export const ROUTES = [
  ['Story', '#/', 'story'],
  ['Present', '#/present', 'present'],
  ['Explore', '#/explore', 'explore'],
  ['Data', '#/data', 'data'],
  ['Audit', '#/domlur', 'audit'],
]

export function routeOf(hash) {
  const h = hash || ''
  if (h.startsWith('#/present')) return 'present'
  if (h.startsWith('#/explore')) return 'explore'
  if (h.startsWith('#/data')) return 'data'
  if (h.startsWith('#/domlur')) return 'audit'
  return 'story'
}

/* A view can put one small control it genuinely needs on the right of the bar (the landing page's Presenter toggle). */
export const NavSlotContext = createContext(null)
export const useNavSlot = () => useContext(NavSlotContext)

export function AppNav({ hash, setSlot }) {
  const route = routeOf(hash)
  const [scrolled, setScrolled] = useState(false)
  const [open, setOpen] = useState(false)
  const links = useRef(null)
  const [pill, setPill] = useState(null)
  const lite = isLite()

  // top of the landing page: more transparent; everywhere else (and once scrolled): compact
  useEffect(() => {
    if (route !== 'story') return undefined
    const on = () => setScrolled(window.scrollY > 40)
    on()
    window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [route])
  const atTop = route === 'story' && !scrolled

  useEffect(() => setOpen(false), [hash])

  const measure = useCallback(() => {
    const el = links.current?.querySelector('[aria-current="page"]')
    setPill(el ? { x: el.offsetLeft, w: el.offsetWidth } : null)
  }, [])
  useLayoutEffect(measure, [measure, route])
  useEffect(() => {
    window.addEventListener('resize', measure)
    document.fonts?.ready.then(measure)
    return () => window.removeEventListener('resize', measure)
  }, [measure])

  useEffect(() => {
    if (!open) return undefined
    const k = (e) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open])

  return (
    <header className={`appnav ${atTop ? 'is-top' : 'is-compact'} ${lite ? 'is-lite' : ''}`}>
      <a className="appnav-brand" href="#/" aria-label="FloodTwin-AI, story view">
        <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
          <rect width="32" height="32" rx="9" fill="#0b1424" stroke="rgba(255,255,255,.18)" />
          <path d="M6 19c3-4 5 4 8 0s5 4 8 0 3-2 4-1" stroke="#38bdf8" strokeWidth="2.5" fill="none" strokeLinecap="round" />
          <path d="M6 12c3-4 5 4 8 0s5 4 8 0 3-2 4-1" stroke="#6366f1" strokeWidth="2.5" fill="none" strokeLinecap="round" opacity=".75" />
        </svg>
        <span>FloodTwin-AI</span>
      </a>

      <nav className="appnav-links" aria-label="Views" ref={links}>
        {pill && <span className="appnav-pill" aria-hidden="true" style={{ transform: `translateX(${pill.x}px)`, width: pill.w }} />}
        {ROUTES.map(([label, href, id]) => (
          <a key={id} href={href} aria-current={route === id ? 'page' : undefined}>{label}</a>
        ))}
      </nav>

      <div className="appnav-right">
        <div className="appnav-slot" ref={setSlot} />
        <button className="appnav-menu" aria-label={open ? 'Close menu' : 'Open menu'} aria-expanded={open} aria-controls="appnav-sheet"
          onClick={() => setOpen((v) => !v)} onKeyDown={(e) => e.stopPropagation()}>
          {open ? <X size={18} /> : <Menu size={18} />}
        </button>
      </div>

      {open && (
        <nav className="appnav-sheet" id="appnav-sheet" aria-label="Views (menu)">
          {ROUTES.map(([label, href, id]) => (
            <a key={id} href={href} aria-current={route === id ? 'page' : undefined}>{label}</a>
          ))}
        </nav>
      )}
    </header>
  )
}
