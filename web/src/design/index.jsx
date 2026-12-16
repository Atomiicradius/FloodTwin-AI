import { useState } from 'react'
import { Info } from 'lucide-react'
import { CountUp } from '../motion/primitives.jsx'
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from '@/components/ui/sheet.jsx'
import { goWithTransition } from './fx.jsx'
import './design.css'

/* Shared components. They render the landing page's own classes (index.css) so the look cannot drift. */

export const BANNER_TEXT = 'Synthetic scenarios · not validated against real floods'
export const NAV = [
  ['Story', '#/'],
  ['Present', '#/present'],
  ['Explore', '#/explore'],
  ['Data', '#/data'],
  ['Audit', '#/domlur'],
]

export function Chip({ tone, as: Tag = 'span', className = '', children, ...rest }) {
  const t = tone === 'amber' ? 'pill-amber' : tone === 'violet' ? 'pill-violet' : ''
  return <Tag className={`pill ${t} ${className}`} {...rest}>{children}</Tag>
}

export function Banner({ children = BANNER_TEXT, className = '' }) {
  return <Chip tone="amber" className={`ds-banner ${className}`}>{children}</Chip>
}

export function Card({ title, aside, className = '', children, ...rest }) {
  return (
    <section className={`glass ds-card ${className}`} {...rest}>
      {(title || aside) && (
        <div className="card-title">
          <h3>{title}</h3>
          {aside}
        </div>
      )}
      {children}
    </section>
  )
}

/* value: a number animates with CountUp (decimals), a string is shown as is. */
export function BigNumber({ label, value, decimals = 0, unit, tone = '', caption }) {
  return (
    <div className="bignum ds-big">
      <div className="label">{label}</div>
      <div className={`value ${tone}`}>
        {typeof value === 'number' ? <CountUp value={value} decimals={decimals} /> : value}
        {unit && <small>{unit}</small>}
      </div>
      {caption && <div className="cap">{caption}</div>}
    </div>
  )
}

const STATUS_COLOR = { SUPPORTED: 'var(--color-mint)', DISPUTED: 'var(--color-amber)', UNVERIFIED: 'var(--muted-foreground)', VERIFIED: 'var(--color-violet)', PROPOSED: 'var(--color-violet)' }
export function StatusBadge({ status, children }) {
  return (
    <span className="status-badge" style={{ '--c': STATUS_COLOR[status] ?? 'var(--muted-foreground)' }}>
      <i />
      {children ?? String(status).toLowerCase()}
    </span>
  )
}
export const statusColor = (s) => STATUS_COLOR[s] ?? 'var(--muted-foreground)'

export function SectionHeading({ kicker, title, lead, level = 1 }) {
  const H = level === 1 ? 'h1' : 'h2'
  return (
    <div className="ds-heading">
      {kicker && <div className="kicker">{kicker}</div>}
      <H>{title}</H>
      {lead && <p>{lead}</p>}
    </div>
  )
}

/* The landing page's Sheet (right drawer) with a trigger button. */
export function DetailsDrawer({ title = 'Details', kicker = 'Limitations & provenance', children }) {
  return (
    <Sheet>
      <SheetTrigger asChild>
        <button className="btn btn-ghost"><Info size={14} /> Details</button>
      </SheetTrigger>
      <SheetContent>
        <div className="kicker" style={{ color: '#fcd34d' }}>{kicker}</div>
        <SheetTitle className="display" style={{ fontSize: 40 }}>{title}</SheetTitle>
        <SheetDescription className="muted" style={{ fontSize: 14 }}>Read this before quoting any number on this page.</SheetDescription>
        <div style={{ overflowY: 'auto', display: 'grid', gap: 14, fontSize: 15, color: '#c3cfe2', lineHeight: 1.55 }}>{children}</div>
      </SheetContent>
    </Sheet>
  )
}

/* The same top bar on every new view: brand, five links, the synthetic banner. */
export function NavBar({ current }) {
  return (
    <>
      <header className="topbar solid ds-nav">
        <a className="brandmark" href="#/">
          <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
            <rect width="32" height="32" rx="9" fill="#0b1424" stroke="rgba(255,255,255,.18)" />
            <path d="M6 19c3-4 5 4 8 0s5 4 8 0 3-2 4-1" stroke="#38bdf8" strokeWidth="2.5" fill="none" strokeLinecap="round" />
            <path d="M6 12c3-4 5 4 8 0s5 4 8 0 3-2 4-1" stroke="#6366f1" strokeWidth="2.5" fill="none" strokeLinecap="round" opacity=".75" />
          </svg>
          FloodTwin-AI
        </a>
        <nav aria-label="Views">
          {NAV.map(([label, href]) => (
            <a key={href} className="pill pill-live" href={href} aria-current={current === label ? 'page' : undefined} onClick={(e) => goWithTransition(e, href)}>{label}</a>
          ))}
        </nav>
        <Banner />
      </header>
    </>
  )
}

/* Sortable table. columns: [{key, label, num, render, sort}] ; rows: array of objects. */
export function DataTable({ columns, rows, initialSort, caption, breakAll }) {
  const [sort, setSort] = useState(initialSort ?? null)
  const sorted = sort
    ? [...rows].sort((a, b) => {
        const va = a[sort.key]
        const vb = b[sort.key]
        const c = typeof va === 'number' && typeof vb === 'number' ? va - vb : String(va ?? '').localeCompare(String(vb ?? ''))
        return sort.dir === 'asc' ? c : -c
      })
    : rows
  return (
    <div className="ds-tablewrap">
      <table className={`ds-table ${breakAll ? 'break-all' : ''}`}>
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} aria-sort={sort?.key === c.key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                <button onClick={() => setSort((s) => ({ key: c.key, dir: s?.key === c.key && s.dir === 'asc' ? 'desc' : 'asc' }))}>
                  {c.label}{sort?.key === c.key ? (sort.dir === 'asc' ? ' ↑' : ' ↓') : ''}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r, i) => (
            <tr key={r.id ?? i}>
              {columns.map((c) => <td key={c.key} className={`${c.num ? 'num' : ''} ${c.nowrap ? 'nowrap' : ''}`}>{c.render ? c.render(r) : r[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* Table provenance tag: every Data room table carries exactly one. */
export const TABLE_TAGS = {
  'REAL INPUT': { cls: '', hint: 'Taken from a published source, unchanged.' },
  DERIVED: { cls: 'pill-violet', hint: 'Produced by our pipeline from real inputs.' },
  'SYNTHETIC RESULT': { cls: 'pill-amber', hint: 'Output of a synthetic experiment (class B); not validation.' },
}
export function TableTag({ tag }) {
  return <Chip tone={tag === 'SYNTHETIC RESULT' ? 'amber' : tag === 'DERIVED' ? 'violet' : undefined} title={TABLE_TAGS[tag]?.hint}>{tag}</Chip>
}

/* Client-side CSV of exactly the rows and columns shown (no recomputation). */
export function downloadCsv(name, columns, rows) {
  const esc = (v) => {
    const t = v == null ? '' : String(v)
    return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t
  }
  const body = [columns.map((c) => esc(c.label)).join(','), ...rows.map((r) => columns.map((c) => esc(r[c.key])).join(','))].join('\r\n')
  const url = URL.createObjectURL(new Blob([body], { type: 'text/csv;charset=utf-8' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
