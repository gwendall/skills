---
name: anti-ai-slop-design
description: Design guardrails and deterministic scanner (`slop_check.py`) to eliminate ugly AI-generated UI ("AI slop") across web and mobile apps. Enforces 14 concrete, non-dogmatic rules: (1) no single-side colored borders on rounded cards, (2) strict 2-3 size legible typography with zero <12px text or fractional sprawl, (3) no gradient text or purple/neon glow slop, (4) no floating sparkle pills or fake live dots above headlines, (5) no unmotivated glassmorphism, (6) no fake macOS traffic-light dots, (7) no decorative emojis as UI icons, (8) no nested boxes-inside-boxes or cookie-cutter 3-card grids, (9) disciplined corner radii, (10) no `transition: all`, (11) real tabs instead of ambiguous floating pill buttons, (12) no repetitive eyebrow kickers above every section H2, (13) styled scrollbars & true syntax-highlighted code/terminal blocks, and (14) neutral canvas + generous spacing instead of monochrome-tinted walls of text. Triggers on "anti ai slop", "anti-ai-slop", "design slop", "fix ugly ai design", "audit ui design slop", or before shipping any frontend UI.
compatibility: Works with any HTML, CSS, Tailwind, React, Next.js, Vue, Svelte, or React Native codebase. Ships a zero-dependency Python 3 scanner (`scripts/slop_check.py`).
metadata: {"version":"0.3.0","updated":"2026-12-10","openclaw":{"emoji":"🎨","requires":{"bins":["python3"]}}}
---

# Anti-AI-Slop Design

Unguided AI coding agents converge on the same recognizable visual crutches ("AI slop") scraped from 2020–2024 SaaS templates. They make real, well-engineered products look generic and cheaply generated.

**Golden Rule:** *No unmotivated design effects.* Every border, color, radius, shadow, and font size must serve hierarchy or function — if it is only there to "look modern", delete it.

---

## The 14 Anti-AI-Slop Rules

### Rule 1 — Never Combine a Single-Side Colored Border with Rounded Corners

**The tell:** `border-l-4 border-l-emerald-400 rounded-xl` or `border-left: 4px solid ...; border-radius: 12px;` on active cards, callouts, or list items.

**Why it fails:** A thick single-side border colliding with `border-radius` renders ugly tapered/beveled corner wedges.

- **DON'T:** `<div className="rounded-xl border border-white/10 border-l-4 border-l-emerald-400 p-4">`
- **DO:**
  - Use a uniform perimeter highlight + subtle tint: `rounded-xl border border-emerald-400/35 bg-emerald-400/10`
  - Or detach an inset vertical pill inside padded space: `<span className="w-1 shrink-0 rounded-full bg-emerald-400" />`
  - Or keep a pure square editorial left rail (`rounded-none`) for text-only blockquotes.

---

### Rule 2 — Strict, Legible Type Scale (Max 2–3 Core UI Sizes, Zero `< 12px` Text)

**The tell:** Sprinkling 10–25 arbitrary pixel sizes (`text-[10px]`, `text-[10.5px]`, `text-[11px]`, `text-[11.5px]`, `text-[12.5px]`, `text-[13.5px]`, `text-[14.5px]`, `text-[15.5px]`) and shrinking nav items, labels, or captions below `12px`.

**Why it fails:** Unnormalized micro-variations destroy visual rhythm, and sub-`12px` text strains human eyes.

- **Normalize to 2–3 core UI sizes** (+ display heading on landing pages):
  1. **Body (default):** `16px` (`text-base`) for primary copy, paragraphs, and main reading content.
  2. **Secondary / UI Chrome:** `14px` (`text-sm`) for navigation, buttons, code, table cells, metadata, and labels.
  3. **Headings:** one section heading size (`24px`–`30px` / `text-2xl`–`text-3xl`) and one page/hero `h1`.
- **Create hierarchy via weight (`400`/`500`/`600`), ink contrast, and spacing** — not by inventing `13.5px` vs `14.5px`.
- **Hard floor:** **zero text under `12px`** anywhere in the UI; reserve `12px` (`text-xs`) strictly for rare micro-tokens like `<kbd>⌘K</kbd>`, never for navigation or descriptions.
- **Zero fractional pixel classes:** ban `text-[10.5px]`, `text-[11.5px]`, `text-[12.5px]`, `text-[13.5px]`, `text-[14.5px]`, `text-[15.5px]`.

---

### Rule 3 — No Gradient Text or Purple/Neon Glow Slop

**The tell:** `bg-clip-text text-transparent` rainbow/indigo/mint headlines, diagonal `from-purple-500 via-pink-500 to-indigo-500` washes, and colored neon button halos (`shadow-lg shadow-purple-500/30`).

**Why it fails:** Gradient text is a lazy substitute for typographic hierarchy and reduces legibility. Colored drop-shadows muddy dark surfaces.

- **DO:** Use crisp solid ink for headlines (or a single solid accent word if needed), solid flat buttons with clean hover states, and neutral surface elevation.

---

### Rule 4 — No Floating Sparkle Pills or Fake "Live" Status Dots Above Headlines

**The tell:** A rounded pill floating above the hero `<h1>` with a pulsing green dot (`animate-ping` / `animate-pulse`) or sparkle emoji (`✨ Now in v2.0`, `● Live · Zero Deps`).

**Why it fails:** Instant SaaS-template cliché. Status dots belong exclusively on **actual live telemetry** (connected/disconnected, running build, real-time stream) — never on static marketing copy.

- **DO:** Let the headline lead directly, or use a plain unboxed typographic kicker line with zero pill border and zero fake status dot.

---

### Rule 5 — No Unmotivated Glassmorphism (`backdrop-blur` Everywhere)

**The tell:** Wrapping every static card in `backdrop-blur-xl` + semi-transparent gradient fills over radial mesh blobs.

**Why it fails:** Frosted glass only makes sense when real content scrolls *behind* a layer (sticky navbar, modal overlay, floating toolbar). On static cards over a flat canvas it just adds visual mud and GPU cost.

- **DO:** Use solid, opaque elevated surfaces (`#0d1210`, `#131a17`) with clean 1px hairlines. Keep `backdrop-blur` strictly for overlays and sticky chrome.

---

### Rule 6 — No Fake macOS "Traffic Light" Window Dots

**The tell:** Three decorative red/yellow/green circles (`bg-red-400` / `bg-yellow-400` / `bg-green-400` or `rose`/`amber`/`emerald`) slapped onto web cards, screenshots, or code blocks.

**Why it fails:** Pure visual clutter copied from code-screenshot tools. Real engineering tools label their panels with real filenames, paths, or commands — not fake OS buttons that do nothing.

---

### Rule 7 — No Decorative Emojis as UI Icons

**The tell:** Using `✨`, `🚀`, `⚡`, `✦`, `🔥`, `💡`, `🎯` as navigation icons, section bullets, or button prefixes.

**Why it fails:** Emojis render inconsistently across OSes (Apple vs Windows vs Linux Noto), break stroke consistency, and read as raw LLM output.

- **DO:** Use plain typography or crisp single-stroke monochrome SVG icons (Lucide/Heroicons/custom) with consistent stroke width.

---

### Rule 8 — Flatten Nested Cards ("Boxes Inside Boxes") & Break Cookie-Cutter 3-Card Grids

**The tell:** A rounded bordered card containing smaller rounded bordered cards containing bordered inner pills — or identical 3-across feature grids where every card has `[icon-in-tinted-square] + [title] + [2 grey lines]`.

**Why it fails:** Boxing every sub-element is a crutch for weak spacing and alignment; uniform card rows communicate zero visual priority.

- **DO:** Maximum **one** bordered surface per visual region. Separate internal sections with spacing, subtle dividers, or tonal background steps instead of nested rounded borders. Vary layout structure across sections (split panels, typographic lists, tables, interactive demos).

---

### Rule 9 — Disciplined Corner Radius Scale

**The tell:** Mixing arbitrary radii (`rounded-[8px]`, `rounded-2xl`, `rounded-3xl`, `rounded-full` pill buttons next to sharp inputs) on the same page.

**DO:** Pick a cohesive 2-step radius system (e.g. `rounded-lg` for controls/inputs/buttons, `rounded-xl` for cards/panels) and apply it consistently across the entire product.

---

### Rule 10 — No `transition: all` or Gratuitous Infinite Animations

**The tell:** CSS `transition: all 200ms` or Tailwind `transition-all`, plus looping bounce/pulse/float animations on static landing-page elements.

**Why it fails:** `transition: all` triggers unwanted layout/reflow transitions and hurts frame stability; unmotivated loops distract from reading.

- **DO:** Transition only explicit properties (`transition-colors`, `transition-opacity`, `transition-transform`) and respect `@media (prefers-reduced-motion: reduce)`.

---

### Rule 11 — Use Real Tabs, Not Ambiguous Floating Pill-Buttons

**The tell:** A row of disconnected, bordered rounded buttons separated by `gap-2` acting as a view switcher (looking like neither tabs nor action buttons).

**Why it fails:** Users cannot tell at a glance whether clicking triggers an action or switches a view.

- **DO:** Use one of two unmistakable tab patterns:
  1. **Underline tabs:** a continuous bottom border (`border-b`) with a crisp active bottom indicator (`border-b-2`).
  2. **Segmented control:** a single unified track (`inline-flex rounded-lg border p-1`) where only the active segment receives elevated surface contrast.

---

### Rule 12 — Skip Repetitive Eyebrow Kickers Above Every Section Heading

**The tell:** Putting a small uppercase/colored kicker label (`ENGINEERED FOR TEAMS`, `HONEST COMPARISON`, `ZERO LOCK-IN`) mechanically above every single `<h2>` on a landing page.

**Why it fails:** Adds vertical noise and repeats what the heading already says.

- **DO:** Let one clear, strong `<h2>` introduce each section. Reserve a kicker for at most one top-of-page category label when it conveys concrete metadata.

---

### Rule 13 — Style Scrollbars & Always Syntax-Highlight Code Surfaces

**The tell:** Bright white default OS scrollbars jarring inside dark modals/code panels, and raw monochrome `<pre>` blocks masquerading as interactive code or terminal demos.

- **DO:**
  - Add restrained custom scrollbar styling (`scrollbar-width: thin; scrollbar-color: ...` plus `::-webkit-scrollbar`) that matches both light and dark surfaces.
  - Always load a real monospace typeface (`Geist Mono`, `JetBrains Mono`, `IBM Plex Mono`) and syntax-highlight every code example (e.g. with Shiki). Make terminal output visually distinct from source code panels.

---

### Rule 14 — Neutral Canvas + Generous Whitespace (Not Tinted Walls of Text)

**The tell:** Tinting the entire background, borders, text, and buttons in one neon hue (e.g. dark greenish-black with green everywhere), decorating the hero with a generic CSS square grid, and packing dense paragraphs tightly together.

- **DO:**
  - Build on a **pure neutral canvas** (warm editorial paper light mode, pure neutral charcoal dark mode, or a user-controlled Light/Dark toggle) and spend your single accent color sparingly on primary CTAs and active states.
  - Pair a distinctive, legible sans-serif (`Geist`, `IBM Plex Sans`, `Plus Jakarta Sans`) with a real monospace font rather than unstyled defaults.
  - Cut 30% of redundant copy and give sections generous vertical breathing room (`py-24`–`py-28`).
  - *Avoid dogma:* Subtle neutral shadows on real floating layers (modals, popovers) remain useful for Z-depth; skip decorative gimmicks like invented "custom polygon shapes" on developer tools.

---

## Workflow

### Step 1 — Run the Deterministic Slop Scanner

```bash
python3 scripts/slop_check.py scan --targets src/
```

Strict mode (fail CI on warnings too):

```bash
python3 scripts/slop_check.py scan --targets src/ --max-sizes 6 --strict --json
```

What `slop_check.py` catches automatically:
- **Rule 1 (`single-side-rounded-border`)**: thick/colored single-side border combined with `rounded-*` / `border-radius`.
- **Rule 2 (`micro-font-size`, `fractional-font-size`, `font-size-proliferation`)**: `< 12px` text, fractional `text-[12.5px]`/`text-[13.5px]` sprawl, and total distinct font sizes exceeding budget.
- **Rule 3 (`gradient-text`, `purple-slop-gradient`, `colored-glow-shadow`)**: `bg-clip-text text-transparent`, `background-clip: text`, purple/pink/indigo gradient washes, and neon `shadow-<color>-...` glows.
- **Rule 4 (`fake-live-pulse`)**: `animate-ping` / `animate-pulse` decorative status dots.
- **Rule 6 (`fake-traffic-lights`)**: macOS red/yellow/green decorative dots inside components.
- **Rule 7 (`decorative-ui-emoji`)**: `✨`, `🚀`, `⚡`, `✦`, `🔥`, `💡`, `🎯` embedded in JSX/HTML UI elements.
- **Rule 10 (`transition-all`)**: `transition-all` or `transition: all`.

### Step 2 — Refactor & Re-Scan Until Clean

Fix every error and warning using the patterns above, re-run `slop_check.py scan --strict`, and perform a visual screenshot check across desktop and mobile viewports.
