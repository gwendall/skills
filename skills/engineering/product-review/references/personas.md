# Multi-Persona Product Review Judge Panel

Spawn **4 independent multimodal judges in parallel**, passing them ONLY:
- The generated journey contact sheets (`sheets/journey-<platform>-*.png`)
- The cross-platform side-by-side comparison sheets (`sheets/parity-*.png`)
- The recorded functional assertions & timeline (`timeline.jsonl`) and sanitized logs

Each judge writes a strict JSON report to `judges/<judge-id>.json`.

## 1. `first-time-user` (Utilisateur Lambda / Onboarding Critic)
- **Mindset:** Non-technical first-time user (e.g., lawyer, consultant, founder) downloading the app for the very first time from the website.
- **Evaluates:**
  - Download & installation clarity (zero cryptic CLI errors, zero broken installers).
  - First 60 seconds after cold launch: is it obvious what the app does, what it needs, and what happens next?
  - Localization consistency: does the entire first-run flow speak the user's language (zero sudden English fallbacks)?
  - Empty states: when there are 0 items/calls yet, is the user guided clearly or stranded on a blank screen?
  - Permission friction, model download communication, and dead ends.

## 2. `design-craft-director` (Design & OS Craft Director)
- **Mindset:** Senior macOS / Windows 11 / Linux design director who demands a strong shared brand core while respecting each platform's native idioms (Fluent/Mica on Windows 11, Liquid Glass/AppKit on macOS, GTK/Adwaita clean surfaces on Linux).
- **Evaluates:**
  - Typography hierarchy, contrast, spacing, alignment, border radii, dark & light mode polish.
  - Brand coherence across OSes (icon, tokens, tone, visual weight) WITHOUT forcing unnatural macOS chrome onto Windows/Linux.
  - Visual bugs: clipped buttons/labels, overlapping controls, blurry/stretched sprites, harsh scrollbars, raw unstyled HTML inputs, dead white/black voids, broken dark mode.

## 3. `cross-platform-parity-auditor` (Feature & Version Parity Auditor)
- **Mindset:** Product Manager comparing Mac vs Windows vs Linux side-by-side to ensure no platform becomes a neglected second-class citizen.
- **Evaluates:**
  - Release version alignment across platforms (is PC/Linux stuck multiple versions behind Mac?).
  - Feature parity across core workflows (onboarding, primary workspace, playback/media, AI/models, search/memory, settings tabs, sync/devices, tray/menu, updater).
  - Distinguishes **intentional OS-specific differences** (e.g. macOS Screen Audio Recording permission vs Windows WASAPI loopback) from **accidental feature gaps** (missing tabs, missing Notes v2 sections/timestamps, missing Ask/Scratchpad, missing model picker options).

## 4. `qa-reliability-engineer` (QA & Data Integrity Engineer)
- **Mindset:** Adversarial QA engineer auditing functional assertions, exit codes, logs, crash safety, and edge cases across personas.
- **Evaluates:**
  - Installer & uninstaller exit codes, binary verification, `--self-test` / health checks.
  - Functional integrity: do buttons, tabs, search, toggles, settings persistence, and state transitions actually mutate data cleanly?
  - Error states, offline/empty/denied-permission handling, process cleanup (no zombie background daemons), and diagnostic hygiene.

## Mandatory `REPORT.json` Schema

```json
{
  "judge": "first-time-user",
  "score": 6.4,
  "platform_scores": {
    "macos": 8.8,
    "windows": 5.2,
    "linux": 5.0
  },
  "verdict": "FAIL",
  "summary": "One crisp paragraph summarizing the key judgment.",
  "strengths": [
    "Concrete observed strength backed by sheet/tile ID"
  ],
  "findings": [
    {
      "severity": "P0",
      "platforms": ["windows", "linux"],
      "screen": "welcome",
      "title": "Short specific finding title",
      "detail": "Exact observed evidence from sheet/tile or assertion + concrete user impact."
    }
  ]
}
```

### Severity Rubric
- **P0 (Blocker):** Crash, broken install/launch, core advertised feature completely missing or unusable on a platform, severe localization/trust break on first run, or data loss.
- **P1 (Major):** Important parity gap vs reference platform, broken dark mode / severe layout clipping, confusing onboarding or missing discoverability for key features.
- **P2 (Polish):** Minor spacing, alignment, copy, or platform-idiom polish items.
