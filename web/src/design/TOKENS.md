# Design tokens (source of truth: the landing page, `web/src/index.css`)

Everything in `#/explore` and `#/data` uses only these. Nothing here is new: each value is read from `index.css`
(the landing page and its story components). If a view needs something that is not listed, derive it from a token and
record it under "Derived".

## Colours (CSS variables, `:root`)
| Token | Value | Use |
|---|---|---|
| `--background` | `#04070d` | page |
| `--foreground` | `#e9eff9` | text |
| `--muted-foreground` | `#8d9bb3` | secondary text, labels |
| `--dim` | `#5b6a83` | tertiary text, mono captions |
| `--primary` | `#38bdf8` | accent, focus ring, water |
| `--glass` / `--glass-strong` | `rgba(9,16,30,.58)` / `.82` | cards / drawers |
| `--hairline` / `--hairline-2` | `rgba(255,255,255,.085)` / `.16` | borders |
| `--color-mint` `--color-amber` `--color-coral` `--color-violet` | `#34d399` `#fbbf24` `#fb7185` `#a78bfa` | evidence and status (mint = supported, amber = disputed or key finding, violet = proposed, coral = real errors only) |
| text on cards | `#b9c6db`, `#c3cfe2` | body on glass |
| amber text, violet text | `#fcd34d`, `#c4b5fd` | amber/violet pill text |

Big-number gradient: `linear-gradient(180deg,#fff 20%,hsl(var(--accent-h) 85% 72%))`, `--accent-h: 200`; `good` and `warn` variants as in `.bignum`.

## Fonts
- Display serif: `--font-display` Instrument Serif (400, `letter-spacing:-.012em`, `line-height:1.02`). Headlines, `.display`.
- Sans: `--font-sans` Inter Variable. Body, buttons, chips.
- Mono: `--font-mono` JetBrains Mono Variable. Numbers (`.num`, tabular), kickers and captions.

## Type scale (landing)
- `.kicker`: mono, 11.5px, uppercase, `letter-spacing:.16em`, muted-foreground.
- body 15px/1.55; `.card-title h3`: 11.5px, 600, uppercase, `.14em`; `.chip` 12.5px/600; `.pill` 11.5px/600; `.btn` 12.5px/600; `.note` 12.5px.
- `.bignum .value`: mono, `clamp(58px, 6.2vw, 108px)`, `line-height:.98`, `letter-spacing:-.06em`; unit `small` = 0.3em.
- `.display` headline sizes: chapters 40px+ (`clamp` per section).

## Radii
`99px` (pills, chips, bars), `24px` (`.glass` cards), `18px` (panels, sheets), `14px`, `12px` (notes, inputs), `11px` (buttons), `10px`, `8px`, `50%` dots. No others.

## Borders, glow, shadow
- Card: `1px solid var(--hairline)`, `.glass` = `backdrop-filter: blur(22px) saturate(1.2)`, shadow `0 30px 80px -30px rgba(0,0,0,.7), inset 0 1px 0 rgba(255,255,255,.05)`, soft top-left radial highlight.
- Drawer / popover: `--glass-strong`, `blur(20px)`, border `rgba(56,189,248,.35)`, shadow `0 20px 60px rgba(0,0,0,.55)`.
- Dot glow: `0 0 0 3px rgba(56,189,248,.22)`. Primary button shadow: `0 8px 26px -8px rgba(56,189,248,.7)`.
- Focus: `2px solid var(--primary)`, offset 2px.

## Chips and badges
- `.pill` 26px high, 99px radius, hairline-2 border, `rgba(255,255,255,.04)` fill; `.pill-amber`, `.pill-violet` tints.
- `.chip` 30px high, 99px radius. `.status-badge`: colour `--c`, 13 % fill, 40 % border, dot with 25 % ring.
- `.note` (cyan left rule) and `.note-warn` (amber left rule `var(--color-amber)`): the key-finding style.

## Spacing
Cards padding `26px 28px`; topbar 58px high, `0 28px` padding; grid gaps 10 to 18px; chapter columns max about 1180px.

## Motion
- CSS easing: `cubic-bezier(.22,1,.36,1)` (out-expo-ish) for reveals, bars, sheets; durations `.2s` hover, `.35s` controls, `.45s` sheet/expand, `.7s` reveal fade+rise.
- GSAP: `power3.out` reveals (1 s, stagger `.09`), `power4.out` hero (1.2 to 1.4 s), `CountUp` `power2.out` 1.6 s (0.7 s on update). Reveal = fade + rise 30px.
- Reduced motion: all transitions and animations are cut to `.001ms` (`@media (prefers-reduced-motion: reduce)`), GSAP effects are skipped via `prefersReducedMotion()`.
- Background: the 3D water stage, or the flat `?lite` contour fallback.

## Derived (not new tokens)
- Projector sizing: landing sizes are small-screen sizes. For 1920x1080 views the same families and weights are scaled with `clamp()` (body >= 20px). Colours, radii and fonts are unchanged.
- Flood discs: `--primary` at 30 % fill with a 1.2px stroke of `#7dd3fc` (lighter `--primary`).
