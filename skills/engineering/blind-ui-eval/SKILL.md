---
name: blind-ui-eval
description: Battle-test any visual or interactive UI across every form factor - desktop web, mobile web, native iOS/Android mobile, smartwatch (watchOS/Wear OS), smart TV (10-foot D-pad), and spatial VR/AR/MR headsets (visionOS/Quest/WebXR) - using a deterministic multi-surface probe, rendered browser/ergonomics audit, and a blind multi-model persona panel with zero codebase or `data-testid` access. Triggers on "blind ui eval", "test the ui blind", "audit ui", "battle test ui", "ux audit", "mobile ui audit", "watch ui eval", "tv ui eval", "vr ar ui eval", "spatial ui eval", "tester l'interface", "auditer l'ui".
compatibility: Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity) against any live web URL, PWA, mobile app simulator/device, smartwatch, TV, or spatial/WebXR surface. Ships a zero-dependency Python 3 multi-surface probe/sandbox/teardown/scorecard (`scripts/ui_probe.py`) and a portable Playwright rendered-DOM ergonomics auditor (`scripts/browser_audit.mjs`).
metadata: {"version":"1.0.0","emoji":"🖥️","requires":{"bins":["python3"]}}
---

# Blind UI Eval (Multi-Surface)

Battle-test a live user interface the way real people experience it on their actual hardware: **strictly blind from the live UI alone**, with **zero access to the source repo and zero `data-testid` / `testID` selectors**. Agents navigate strictly by what a human sees, hears, taps, scrolls, points, or gazes at.

## Supported UI Surfaces (`--surfaces`)

Think in terms of **physical surface + input modality**, not just screen width. Select one or more surfaces for each evaluation (full specs and driver commands in [references/surfaces.md](references/surfaces.md)):

| Surface | Form Factor & Safe Area | Input Modality | Key Failure Modes Caught |
| --- | --- | --- | --- |
| `web-desktop` | `1440x900`, `1280x720`, 200% zoom | Mouse + full keyboard | Buried CTAs, focus traps, missing ARIA/landmarks, console/network errors, broken locale strings |
| `web-mobile` | `390x844`, `360x800`, landscape, `768x1024` | Touch (`>=44px`), virtual keyboard | Horizontal overflow, clipped modals/sticky bars, `<16px` iOS auto-zoom inputs, `100vh` keyboard bugs, hover-only traps |
| `native-mobile` | iOS / Android phone & tablet, Dynamic Type 200%, notch/Dynamic Island | Touch, VoiceOver/TalkBack, system Back, deep links | Missing accessibility labels, Dynamic Type clipping, permission denial dead-ends, background-resume state loss, broken Universal/App Links |
| `watch` | `205x251` rect (watchOS) / `227x227` circle (Wear OS) | Digital Crown/rotary, coarse touch (`>=44pt`), voice | >5s comprehension, circular bezel corner clipping, text truncation, multi-step flows that belong on phone, missing handoff/offline queue |
| `tv` | `1920x1080` / 4K, 5% overscan (`96x54px` margin) | 5-way D-pad remote ONLY (`Arrow`/`Enter`/`Back`), zero mouse | Invisible focus at 3m, D-pad dead-ends/traps, overscan clipping, `<24px` unreadable text, mandatory password typing (missing QR/device-code auth) |
| `spatial` | VR/AR/MR window (`1280x720` / 3D FOV), passthrough glass | Eye-gaze + pinch, direct hand poke, 6DoF raycast, voice | `<60pt` / `<2deg` targets causing gaze mis-pinch, `<16pt` target crowding, illegible glass on bright/dark passthrough, motion sickness / head-locked HUD |

## Hard Rules (Non-Negotiable)

1. **Strict blindness**: Subagents MUST NOT read the target app's source repository, component code, CSS files, or internal tests.
2. **Zero test-ID cheating**: Never locate elements via `data-testid`, `testID`, internal CSS class hashes, or XPath derived from source code. Locate elements strictly by visible text, accessible role + name (`getByRole`, `getByLabel`, VoiceOver/TalkBack label, D-pad focus traversal), or visual screenshot inspection.
3. **Zero destructive side effects**: Never submit real credit cards, complete paid checkouts, spam third-party emails, or delete real user accounts/data. Use disposable test accounts or read-only/guest flows when testing live production, and clean up every created test artifact.
4. **Cloud-first native emulators (protect the local machine)**: For Expo / React Native / iOS / Android / watchOS / tvOS / visionOS apps (`native-mobile`, `watch`, `tv`, `spatial`), **prefer cloud emulators and cloud device farms** (Expo **EAS Workflows**, **Maestro Cloud**, **BrowserStack App Automate**, **Firebase Test Lab**, **AWS Device Farm**, or **CI macOS runners**) instead of booting local Xcode Simulators, Android AVDs, or heavy Metro builds on a developer workstation. Only use a local simulator when the user explicitly opts in and sufficient free RAM is confirmed.
5. **Secret hygiene**: Provision optional auth credentials only via `scripts/ui_probe.py init` (`0700` sandbox, `0600` `.env`). Never print cookies, session tokens, or passwords in stdout, screenshots, or `REPORT.json`. Run `teardown` immediately after the panel finishes and confirm `"residualSecretFiles": []`.

## Workflow

### Step 1 - Deterministic Multi-Surface Pre-Flight Probe

Run the zero-dependency HTTP/HTML/surface-metadata probe across your target URL, routes, locales, and surfaces:

```bash
python3 scripts/ui_probe.py probe \
  --url https://app.example.com \
  --surfaces web-desktop,web-mobile \
  --routes /,/pricing,/docs,/login \
  --locales en,fr \
  --out /tmp/blind_ui_run1/probe.json
```

For web, responsive mobile, 10-foot TV, circular-watch, or WebXR spatial surfaces, also run the rendered Playwright DOM ergonomics auditor (point `NODE_PATH` at any installed `playwright` package):

```bash
NODE_PATH=/path/to/node_modules node scripts/browser_audit.mjs \
  --url https://app.example.com \
  --surfaces web-desktop,web-mobile \
  --routes /,/pricing,/docs,/login \
  --screenshots-dir /tmp/blind_ui_run1/screenshots \
  --out /tmp/blind_ui_run1/browser_audit.json
```

For native surfaces (`native-mobile`, `watch`, `tv`, `spatial` native apps), follow the driver setup in [references/surfaces.md](references/surfaces.md) (`xcrun simctl`, `adb`, Maestro, Appium, or XR capture) and feed findings through the same persona `REPORT.json` contract.

### Step 2 - Provision Isolated Sandboxes

```bash
python3 scripts/ui_probe.py init \
  --out /tmp/blind_ui_run1 \
  --tag blind_ui_r1 \
  --url https://app.example.com \
  --surfaces web-desktop,web-mobile \
  --personas first-impression-impatient-visitor,viewport-ergonomics-auditor,input-modality-a11y-navigator,e2e-lifecycle-and-state-completer,locale-trust-and-surface-architect
```

If testing authenticated flows, pass `--env-var TARGET_SESSION_COOKIE --secret-env MY_SESSION_COOKIE --no-auth-personas first-impression-impatient-visitor` so cold-visitor personas stay strictly logged out.

### Step 3 - Launch the 5-Persona Blind UI Panel (In Parallel)

Read [references/personas.md](references/personas.md) for exact prompts, surface-adaptive test matrices, and the `REPORT.json` schema. Spawn 5 blind subagents across model tiers in parallel:

1. **`first-impression-impatient-visitor` (`flash_lite`)**: Lands cold with zero context; tests comprehension speed (<10s desktop/mobile, <5s watch/TV), primary CTA clarity, pricing/value honesty, broken links, and onboarding friction.
2. **`viewport-ergonomics-auditor` (`flash`)**: Tests surface physics: responsive breakpoints, horizontal overflow, touch/gaze target sizing, safe-area / overscan / circular-bezel clipping, iOS `<16px` input zoom, sticky-bar occlusion, and hover-only traps.
3. **`input-modality-a11y-navigator` (`flash`)**: Navigates strictly with the surface's non-pointer modality - keyboard-only on web (`Tab`/`Enter`/`Escape`, focus rings, 200% zoom, ARIA), D-pad 5-way on TV, VoiceOver/TalkBack + Dynamic Type on native mobile, Digital Crown on watch, gaze+pinch + motion comfort on spatial.
4. **`e2e-lifecycle-and-state-completer` (`inherit`)**: Executes a full user journey across empty, loading, optimistic, validation-error, slow/offline network, mid-flow refresh, and cancel/undo states while monitoring console errors and failed network requests.
5. **`locale-trust-and-surface-architect` (`pro` / `inherit`)**: Audits multi-locale rendering (untranslated keys, CJK/RTL/long-string overflow), pricing/terms/cancellation transparency, cross-surface handoff (Universal/App Links, QR/device-code login, phone<->watch/TV continuity), and client bundle/network secret & security-header hygiene.

### Step 4 - Teardown & Multi-Surface Scorecard

```bash
python3 scripts/ui_probe.py teardown \
  --out /tmp/blind_ui_run1 \
  --keep-reports

python3 scripts/ui_probe.py summarize \
  --out /tmp/blind_ui_run1 \
  --probe /tmp/blind_ui_run1/probe.json \
  --browser-audit /tmp/blind_ui_run1/browser_audit.json \
  --report /tmp/blind_ui_run1/SUMMARY.md
```

Verify `"ok": true` and `"residualSecretFiles": []`, and revoke any disposable test accounts or session tokens.

### Step 5 - Fix, Regress & Re-Verify

Fix P0 -> P1 -> P2 findings with automated tests locking layout invariants, a11y labels, responsive overflow, locale parity, security headers, and zero console/network errors, then re-run `ui_probe.py probe` and `browser_audit.mjs` to confirm the delta before merging.
