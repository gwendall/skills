---
name: anti-ai-slop-design
description: Design guardrails and mechanical linter to eliminate ugly AI-generated UI ("AI slop") across web and mobile apps. Enforces concrete visual anti-patterns starting with (1) banning single-side colored borders on rounded cards and (2) enforcing a strict, legible 2-3 size typography scale with zero microscopic text. Triggers on "anti ai slop", "anti-ai-slop", "design slop", "fix ugly ai design", "audit ui design slop", or before shipping any new frontend UI.
compatibility: Works with any HTML, CSS, Tailwind, React, Next.js, Vue, Svelte, or React Native codebase. Ships a zero-dependency Python 3 scanner (`scripts/slop_check.py`).
metadata: {"version":"0.1.0","updated":"2026-12-10","openclaw":{"emoji":"🎨","requires":{"bins":["python3"]}}}
---

# Anti-AI-Slop Design

AI coding agents default to recognizable, ugly visual crutches ("AI slop") that make otherwise solid apps look cheap, cluttered, and obviously machine-generated.

This skill is a **living rulebook + deterministic scanner** (`scripts/slop_check.py`) to catch and eliminate those visual anti-patterns **before** code ships. Follow every rule below when designing, building, or reviewing any UI.

---

## Rulebook

### Rule 1 — Never Combine a Single-Side Colored Accent Border with Rounded Corners

**The AI slop tell:** Putting a thick colored border on one edge (usually `border-l-4 border-emerald-500` or `border-left: 3px solid ...`) on a **rounded** card, list item, callout, or active state (`rounded-lg`, `rounded-xl`, `rounded-2xl`, `border-radius: 12px`).

**Why it fails:** When a single-side border bends into a `border-radius`, CSS renders an ugly curved/tapered wedge at the top-left and bottom-left corners. It visually screams generic AI template.

- **DON'T:**
  ```tsx
  {/* UGLY: thick colored left border fighting rounded-xl corners */}
  <div className="rounded-xl border border-white/10 border-l-4 border-l-emerald-400 bg-zinc-900 p-4">
    Active item
  </div>
  ```
  ```css
  /* UGLY: single-side border on a rounded card */
  .card-active {
    border-radius: 12px;
    border-left: 4px solid #34d399;
  }
  ```

- **DO (pick one clean pattern instead):**
  1. **Uniform perimeter highlight + subtle tint** (cleanest for active cards/rows):
     ```tsx
     <div className="rounded-xl border border-emerald-400/35 bg-emerald-400/10 p-4">
       Active item
     </div>
     ```
  2. **Inset vertical pill bar** (if you truly want a left indicator, detach it from the outer border radius using padding):
     ```tsx
     <div className="relative flex items-stretch gap-3 rounded-xl border border-white/10 bg-zinc-900 p-4">
       <span className="w-1 shrink-0 rounded-full bg-emerald-400" aria-hidden="true" />
       <div>Active item</div>
     </div>
     ```
  3. **Minimal dot / icon / background elevation** (for sidebar active states and selectable rows):
     ```tsx
     <a className="flex items-center gap-2 rounded-lg bg-white/10 px-3 py-2 font-medium text-white">
       <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
       Overview
     </a>
     ```
  4. **Pure square editorial rail** (only for text blockquotes where `border-radius: 0` on the bordered edge — never a rounded card):
     ```css
     blockquote {
       border-left: 2px solid var(--accent);
       border-radius: 0;
       padding-left: 1rem;
     }
     ```

---

### Rule 2 — Strict, Legible Type Scale (Max 2–3 Core Sizes, Zero Microscopic Text)

**The AI slop tell:** Inventing 8 to 15 arbitrary pixel sizes on one page (`text-[10px]`, `text-[10.5px]`, `text-[11px]`, `text-[11.5px]`, `text-[12px]`, `text-[12.5px]`, `text-[13px]`, `text-[13.5px]`, `text-[14.5px]`, `text-[15.5px]`, `text-[16.5px]`) and shrinking labels, metadata, and nav items to `10–11.5px` that strain human eyes.

**Why it fails:** Arbitrary micro-variations break typographic rhythm and hierarchy, while sub-`12px` text hurts readability and accessibility on real screens.

- **Strict normalization budget:**
  - Standardize every UI around **2 to 3 core text sizes** (plus optional hero/page display title on marketing pages):
    1. **Heading / Title** (e.g. `text-2xl` / `text-3xl` for section headings; one display size for hero `h1`).
    2. **Body (default)** — **`16px` (`1rem` / `text-base`)** for primary copy, inputs, and main reading content.
    3. **Secondary / UI Chrome** — **`14px` (`0.875rem` / `text-sm`)** for nav links, buttons, table cells, metadata, and captions.
  - **Create hierarchy through weight (`400` / `500` / `600`), color contrast (`ink` vs `ink-muted`), and whitespace** — NOT by inventing a new pixel size for every component.
- **Hard legibility floor:**
  - **Zero text under `12px`** anywhere in the UI (ban `text-[9px]`, `text-[10px]`, `text-[10.5px]`, `text-[11px]`, `text-[11.5px]`, `font-size: 0.65rem`–`0.72rem`).
  - Keep `12px` (`text-xs`) strictly for rare, non-critical tokens (like a keyboard shortcut `<kbd>⌘K</kbd>` or compact badge) — never for navigation, descriptions, table content, or form labels.
- **Ban arbitrary fractional pixel sprawl:**
  - Never write `text-[12.5px]`, `text-[13.5px]`, `text-[14.5px]`, `text-[15.5px]`, `text-[16.5px]`. Snap every size to the normalized design tokens (`text-sm`, `text-base`, `text-xl`, etc.).

---

## Workflow (Design & Audit Loop)

### Step 1 — Run the Mechanical Slop Scanner

Scan any frontend directory (`src/`, `app/`, `components/`, `site/src/`) to get an exact inventory of violations before reviewing visually:

```bash
python3 scripts/slop_check.py scan --targets src/
```

Optional JSON output for CI or scripts:

```bash
python3 scripts/slop_check.py scan --targets src/ --max-sizes 4 --json
```

The scanner checks:
- **`single-side-rounded-border`** (Rule 1): flags JSX/HTML classes combining `border-[ltrb]-...` with `rounded-...` (excluding `rounded-none`), and CSS blocks combining `border-left`/`border-right`/`border-top`/`border-bottom` with `border-radius` on the same element.
- **`micro-font-size`** (Rule 2): flags any font size `< 12px` (`< 0.75rem`) in Tailwind arbitrary classes (`text-[11px]`, `text-[10.5px]`) or CSS `font-size`.
- **`fractional-font-size`** (Rule 2): flags arbitrary fractional sizes (`text-[12.5px]`, `text-[13.5px]`, `text-[14.5px]`, `text-[15.5px]`) that break scale normalization.
- **`font-size-proliferation`** (Rule 2): reports every distinct font size used across the scanned target and flags when the total exceeds `--max-sizes` (default `5`, counting 2–3 core UI sizes + up to 2 heading/display sizes).

### Step 2 — Refactor Violations to Clean Tokens

1. Replace single-side rounded card borders with uniform borders + tint, inset pills, or crisp active backgrounds.
2. Collapse all scattered font sizes into a documented 2–3 size core scale (`text-sm` / `text-base` / heading) with zero text below `12px` (and `14px+` for all readable UI copy).
3. Re-run `python3 scripts/slop_check.py scan --targets <dir>` until exit code is `0`.

### Step 3 — Extend the Rulebook Over Time

Whenever a new recurring AI design anti-pattern shows up in real reviews, add it as **Rule N** in this `SKILL.md` AND add a matching deterministic check + regression test in `scripts/slop_check.py`.
