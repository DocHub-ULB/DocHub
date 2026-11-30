<!-- Hallmark · studied: yes · DNA-source: local file (own work)
     macrostructure: Marquee Hero → Workbench · theme: custom "Papier, cooled" -->

# Design — DocHub

Locked design system for the DocHub visual refresh. This is the source of
truth: `static/styles/foundation.css` `:root` implements it, and future work (the
remaining screens, any contributor) should defer to it. Amend intentionally —
the file is the rule, not a snapshot.

The small `style.css` entry point loads three cascade layers: foundation
(tokens and a base reset), components, then pages. There is no CSS framework.
Colours are plain hex on purpose — no build step, readable by newcomers.

## System
- Genre · editorial voice (serif display) on a modern-minimal cool surface
- Macrostructure · Marquee Hero feeding a two-column Workbench (feed left, sticky rail right)
- Theme · custom — "Papier, cooled": production's royal blue + hand-made warmth, on a cool near-white paper
- Axes · light paper / high-contrast serif display / cyan-blue accent
- Lineage · production DocHub was Bootstrap royal-blue on cool white with serif headings; this keeps that identity and adds the "made by students" character.

## Tokens (`static/styles/foundation.css` `:root` is the source of truth)
```css
:root {
  /* Surface — cool, faint blue tint. Paper is light (L≈97%). */
  --bg:            #f4f6fa;   /* page paper            */
  --bg-raised:     #ffffff;   /* cards, topbar, inputs */
  --bg-sunk:       #e8ecf3;   /* recessed fills        */
  --ink:           #1b1e24;   /* primary text (cool near-black) */
  --ink-soft:      #4c535d;   /* secondary text        */
  --ink-faint:     #828b98;   /* meta / eyebrows (cool grey) */
  --rule:          #dde2ea;   /* hairlines             */
  --rule-strong:   #c1c8d3;   /* stronger dividers     */
  --paper-dot:     rgba(90, 115, 150, 0.12); /* ambient dot texture — decorative, non-aligning */

  /* Accent — the one recognisable DocHub blue. Buttons, links, active, doodles. */
  --brand-blue:      #0d6efd;
  --brand-blue-soft: #6ea8fe;
  --brand-blue-tint: #cfe2ff;
  --accent:          #0d6efd;
  --accent-soft:     #cfe2ff;
  --accent-ink:      #ffffff; /* white on blue — AA ~4.5:1 */

  /* Highlight — the one warm note. Staff-picks, marker-stroke, sticky notes. */
  --highlight:      #ffd84d;
  --highlight-soft: #fff2b8;
  --highlight-ink:  #5a4410;

  /* Semantic (votes) — deliberately off-palette, warm. */
  --positive: #6f8c3a;  /* upvote  */
  --negative: #c55c3a;  /* downvote */
  --danger:   #b43a2a;

  /* Type — four families, each quarantined to a job. */
  --font-display: "Instrument Serif", "Times New Roman", serif; /* headings; italic = emphasis words only */
  --font-body:    "DM Sans", -apple-system, sans-serif;         /* 15px / 28px */
  --font-mono:    "JetBrains Mono", ui-monospace, monospace;    /* course codes, meta */
  --font-hand:    "Caveat", cursive;                            /* taglines + doodle labels ONLY */

  /* Rhythm & shape. --grid is a 14px spacing/line-height unit, NOT a baseline
     the layout must snap to (the notebook grid was removed for that reason). */
  --grid: 14px;                 /* body line-height = calc(--grid * 2) = 28px */
  --radius-sm: 4px;  --radius: 6px;  --radius-lg: 10px;
  --shadow:      0 1px 0 rgba(43,35,26,.06), 0 4px 14px -6px rgba(43,35,26,.12);
  --shadow-card: 0 1px 0 rgba(43,35,26,.05), 0 8px 22px -10px rgba(43,35,26,.14);
}
```

## Type roles
- Sizes · only the eleven `--text-*` steps of the type scale in `foundation.css` (11, 12, 13, 14, 15, 18, 22, 28, 34, 44 and 64px). They are in rem, so text follows the reader's browser setting. A size between two steps takes the nearer one.
- Line heights · each step has a `--leading-*` token next to it. A rule that sets a line height uses the token of its step: 1.5 for small text, 28px for body text and 22px titles, 1.2 for display titles, 1.15 for the hero. Only a single glyph or number in a fixed box uses 1.
- Hero h1 · Instrument Serif · `--text-5xl` (64px) / `--leading-5xl` (1.15) · wt 400 · `-0.02em` · name gets a yellow marker-stroke (gradient behind text, not a box)
- Page and section titles · Instrument Serif · `--text-3xl` (34px) · wt 400
- List/doc titles · Instrument Serif · `--text-base` (15px) · wt 500
- Eyebrow · the `.eyebrow` class · DM Sans · `--text-2xs` (11px) · wt 600 · uppercase · `0.12em` · `--ink-faint`
- Meta (course codes, counts) · JetBrains Mono · `--text-2xs` to `--text-sm` (11–13px)
- Headings are always roman. Italic survives only as emphasis inside a heading or as body emphasis.

## Components
- Nav · N1b masthead — brand-left, centre search with ⌘K chip, actions-right ("Déposer" blue button). Sticky, white, hairline bottom rule.
- Footer · Ft3 index columns + one Ft5 statement column (tilted yellow sticky-note CTA), with account utilities (admin and sign-out) in the bottom rail.
- Cards / list rows · `--bg-raised` or `--bg`, opaque, `--radius`, `--shadow-card`, `--rule` hairlines.
- Votes · up/down arrows, `--positive` / `--negative` on cast.
- Icons · three sizes. 12px next to the counts in a meta row (likes, views, downloads), 16px next to other text or in a button, 20px at the start of a notice or alone. Each file in `www/templates/icons/` holds its usual size; pass `width` and `height` only to get another one.

## CTA voice
- Primary · `--accent` fill · `--accent-ink` text · `--radius` · hover darkens 10%
- Secondary · ghost / outline on `--rule` · same radius

## Treatments (the identity)
- Ambient **dot texture** on `.main` (`--paper-dot`, 22px radial) — replaces the old baseline grid; decorative, nothing aligns to it.
- Hand-drawn **doodles** — `--brand-blue` at 0.06–0.15 opacity, `aria-hidden`, `pointer-events:none`, small.
- **Marker-stroke** highlight + tilted **sticky notes** in `--highlight`.

## Motion stance
- Silent success over toasts; optimistic vote/follow with un-toggle.
- Reduced-motion fallback · ≤150ms opacity crossfade.

## Provenance
- Source · local stylesheets (`static/styles/` + `design_handoff_dochub_refresh/`), user's own work
- Extracted · 2026-08-11 via `hallmark study`
- Confidence · tokens are exact (read from shipped CSS); fonts are exact (declared in `base.html`). Reconciled from the Papier handoff: blue reverted to production royal `#0d6efd`, neutrals cooled from warm cream, notebook grid replaced by dot texture.

## Notes — anti-patterns to keep out
- Cards/rows on the dotted `.main` must stay **opaque** — dots must not bleed through them.
- **Caveat is quarantined** to taglines/doodles. It must never label real UI.
- Doodles stay low-contrast, `aria-hidden`, non-interactive — texture, not UI.
- Document viewer keeps the **compact action bar above the PDF**, not a sidebar (long-PDF fix). The bar scrolls away normally; a slim **`.viewer-pinbar`** (title + download) then **slides down** as a fixed overlay so download stays reachable — the `sticky-bar` controller toggles it. It's a fixed overlay (no reserved space) precisely so nothing below reflows and slow scrolling never jumps. On the viewer the **topbar is deliberately non-sticky** (`body:has(.viewer-bar) .topbar`) so it scrolls away and the PDF keeps the vertical space.
- Do **not** reintroduce a baseline-locked grid; `--grid` is a spacing unit only.

## Exports
`static/styles/foundation.css` `:root` is the source of truth (plain hex, no build
step — the project's intentional constraint). For Tailwind `@theme`, DTCG
`tokens.json`, or shadcn/ui variables, ask *"extend design.md with <format>
exports"*.
