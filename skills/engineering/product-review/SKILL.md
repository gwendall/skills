---
name: product-review
description: >-
  Run a rigorous, isolated, cross-platform Product Review (macOS, Windows, Linux)
  simulating real fresh-install user journeys inside isolated VMs or containers.
  Covers download, install, cold launch, onboarding, 100% of core features and
  settings, dark/light themes, and multiple user personas. Captures both functional
  data assertions and visual screenshots, batches screenshots into token-efficient
  labeled contact sheets (journey sheets + Mac/Windows/Linux side-by-side parity
  sheets), and evaluates everything with a 4-persona adversarial multimodal judge
  panel (First-Time User, Design & Craft Director, Cross-Platform Parity Auditor,
  QA Reliability Engineer). Triggers on "product review", "cross-platform audit",
  "audit windows and linux", "check parity across platforms", "review PC version",
  "revue produit", "audit multi-plateforme".
compatibility: >-
  Works with any multi-platform desktop app (macOS, Windows, Linux) using isolated
  VMs (Tart for macOS/Linux, UTM for Windows 11) or Docker+Xvfb containers. Ships
  a zero-dependency Python 3 + headless Chrome harness (`scripts/product_review.py`).
metadata: {"version":"1.1.0","emoji":"🧭","requires":{"bins":["python3"]}}
---

# Cross-Platform Product Review (Isolated Fresh-Install Journeys + Multi-Persona Panel)

A great macOS harness hides regressions and missing features on Windows and Linux. **Product Review** tests every platform like a real new user inside an isolated VM or container, captures both **functional data assertions** and **screenshots of every screen/state**, compiles them into **token-efficient labeled contact sheets (planches)** + **cross-platform side-by-side parity sheets**, and runs an adversarial **4-persona judge panel** to audit quality, design craft, reliability, and cross-platform feature parity.

## Design Philosophy: Shared Core, Native Idioms

Do NOT demand 100% pixel-identical UI across macOS, Windows, and Linux. Each OS has its own conventions (window chrome, menus, tray vs menu bar, permissions). Instead, enforce:
1. **100% Feature Parity on the Core Product**: Every headline capability, workflow, model option, and setting must exist and work on every supported OS (or explicitly document intentional OS-only exceptions).
2. **Cohesive Brand & Craft Bar**: Consistent typography hierarchy, visual tokens, light/dark polish, localization completeness, and zero broken/raw/clipped controls on every OS.
3. **Fresh-Install Realism**: Always start from the public download URL / installer in a clean isolated environment so broken installers, missing dependencies, unlocalized welcome screens, and empty-state dead ends are caught immediately.

## Workflow

### Step 1 - Initialize the Isolated Review Sandbox

```bash
python3 scripts/product_review.py init \
  --out "/tmp/product-review-${APP}-${DATE}" \
  --app "$APP" \
  --platforms macos,windows,linux
```

### Step 2 - Define the Persona Journeys & 100% Surface Coverage Checklist

Cover **100% of user-facing capabilities** (not only the core domain screens!) across at least 2 personas:
- **Persona A (`first-time-user` / Utilisateur Lambda):** Public website download -> Installer (signed vs SmartScreen/Gatekeeper) -> Cold first launch -> Onboarding/Welcome -> Permission checks -> Model download state -> Empty workspace -> First real task.
- **Persona B (`power-user` / Avocat, Founder, Dev):** Populated multi-item workspace -> Core advanced features (search, playback, templates/AI, people/memory, agents/integrations) -> Every Settings tab -> Tray/menu interactions -> Light & Dark themes -> Non-English locale (e.g. FR) -> Edge cases (missing mic/audio, offline, quit/relaunch).

**Mandatory 100% Product Surface Checklist** (audit against the canonical reference platform):
1. **Installer & First-Run Onboarding**: signed binary/MSI/DMG, cold launch, Welcome copy & localization, inline profile/name setup, background download messaging.
2. **Core Workspace & Empty States**: populated primary view, empty state when 0 items exist, playback/import/export actions, edit/rewrite/ask flows.
3. **Model & AI Management**: every model tier (download progress, SHA-256 verification, RAM gating, upgrade nudge), on-disk model inventory & deleting unused models, voice/auxiliary model download banner, optional BYOK Cloud providers.
4. **Every Settings Tab & Option**: verify every single tab present on the canonical platform (plus mark missing tabs with `--status missing`).
5. **App Updates & System Integration**: current version badge, Auto-Update toggle, manual Check for Updates (both Settings and tray/menu), periodic check, busy-session safety guard, OS login autostart, tray/menu localization.

### Step 3 - Execute Isolated Platform Captures (One VM at a Time)

Follow [references/platforms.md](references/platforms.md) to drive each OS cleanly without exhausting laptop RAM:
- **Windows:** UTM `kit-win` (SSH + interactive desktop session + headless screenshot; null host audio; stop VM after capture).
- **Linux:** Tart `kit-linux` (or Docker + Xvfb + lightweight WM; stop VM/container after capture).
- **macOS:** Tart `kiku-lab-clean` clone or isolated `--render` + sandboxed binary test.

After every step, record BOTH functional assertions AND the screenshot, with an **honest `--capture` provenance tag** (`live` for real VM/OS runtime, `sandbox` for isolated host binary, `render` for deterministic native UI render, `preview` for WebView/browser bundle preview when a VM is blocked):

```bash
python3 scripts/product_review.py record-step \
  --out "$RUN_DIR" \
  --platform windows \
  --persona first-time-user \
  --step "02" \
  --screen "welcome" \
  --title "Welcome onboarding" \
  --theme light \
  --status warn \
  --capture live \
  --screenshot "/tmp/win-welcome.png" \
  --assertions '{"installer_exit":0,"localized_fr":false,"models_progress_visible":true}' \
  --notes "Hardcoded English copy despite FR locale"
```

Never stamp a synthetic preview as `live`: contact sheets automatically display an amber `PREVIEW` or blue `RENDER` badge beside `PASS` so the judge panel audits capture provenance honestly.

When a feature/screen does NOT exist on a platform, still record it with `--status missing` (no screenshot) so parity sheets render an unmistakable `MISSING ON <OS>` red tile!

### Step 4 - Build Token-Efficient Contact Sheets (Planches)

Group individual screenshots into dense, clearly labeled contact sheets so multimodal judges inspect 6-12 screens per image instead of burning tokens on 40 separate images:

```bash
# 1. Per-platform journey planches (6 screens per sheet, with step ID + status badge)
for os in macos windows linux; do
  python3 scripts/product_review.py sheet \
    --out "$RUN_DIR" --mode journey --platform "$os" --cols 3 --max-per-sheet 6
done

# 2. Cross-platform side-by-side parity sheets (Columns: MACOS | WINDOWS | LINUX)
python3 scripts/product_review.py sheet \
  --out "$RUN_DIR" --mode parity \
  --platforms macos,windows,linux \
  --screens welcome,notes-populated,transcript-player,ask-call,scratchpad \
  --theme light --name parity-core-light.png

python3 scripts/product_review.py sheet \
  --out "$RUN_DIR" --mode parity \
  --platforms macos,windows,linux \
  --screens settings-calls,settings-notes,settings-memory,settings-agents,settings-general \
  --theme light --name parity-settings-light.png
```

### Step 5 - Run the 4-Persona Adversarial Judge Panel (In Parallel)

Spawn 4 independent multimodal subagents (see exact prompts & `REPORT.json` schema in [references/personas.md](references/personas.md)):
1. **`first-time-user`** (onboarding friction, empty states, localization, install experience)
2. **`design-craft-director`** (visual polish, light/dark, typography, spacing, OS-native craft)
3. **`cross-platform-parity-auditor`** (Mac vs Windows vs Linux feature & version parity matrix)
4. **`qa-reliability-engineer`** (functional assertions, installer/CLI checks, crashes, broken controls)

Save each judge's structured JSON verdict into `$RUN_DIR/judges/<judge>.json`.

### Step 6 - Aggregate Scorecard & Publish Actionable Report

```bash
python3 scripts/product_review.py summarize \
  --out "$RUN_DIR" \
  --baseline "$PREV_RUN_DIR" \
  --report "$RUN_DIR/SUMMARY.md"
```

Pass `--baseline <previous-run-dir>` on iterative fix sprints (Round 2, Round 3...) to emit automatic Round-over-Round score deltas per platform and per persona. Present the executive scorecard, capture provenance boundaries, cross-platform parity matrix, key contact sheets, and prioritized **P0 / P1 / P2** action plan (with concrete code pointers for every fix).

## References & Scripts

- [scripts/product_review.py](scripts/product_review.py) - Zero-dependency Python 3 + `ffmpeg` harness for `init`, `record-step`, `sheet` (journey & parity), and `summarize`.
- [references/personas.md](references/personas.md) - 4 judge personas, scoring rubric, and `REPORT.json` schema.
- [references/platforms.md](references/platforms.md) - Isolated VM/container recipes for Windows 11 (UTM), Linux (Tart / Docker+Xvfb), and macOS (Tart / sandbox).
