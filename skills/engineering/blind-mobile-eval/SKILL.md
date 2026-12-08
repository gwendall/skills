---
name: blind-mobile-eval
description: Battle-test any native iOS/Android or Expo mobile app from a cold fresh install on a real cloud simulator (EAS Simulator + agent-device) with a 5-persona blind mobile panel and zero codebase or `testID` access. Drives every real user journey end-to-end (onboarding, permissions denial, chat/composer/keyboard, media/camera/voice, paywall/IAP, settings/locales, background-resume, chaos multi-tap), captures screenshots + accessibility trees + device logs, aggregates P0/P1/P2 findings and UX scores, tears down cloud billing cleanly, and runs a Round 1 -> Fix -> Round 2 closed loop. Triggers on "blind mobile eval", "blind app eval", "test the mobile app blind", "audit expo app", "crash test ios app", "blind simulator eval", "tester l'app mobile à l'aveugle".
compatibility: Works with Expo / React Native / iOS / Android apps via EAS Cloud Simulator + `agent-device` (cloud-first, zero local Xcode/AVD RAM thrash), or opt-in local simulator. Ships a zero-dependency Python 3 harness (`scripts/mobile_harness.py`) for isolated sandboxes, step telemetry, safe billing teardown, and multi-persona scorecards.
metadata: {"version":"1.0.0","emoji":"📱","requires":{"bins":["python3"]}}
---

# Blind Mobile Eval (Cloud Simulator + Multi-Persona Panel)

Unit tests and scripted Maestro flows only check the happy paths you already thought of. **Blind Mobile Eval** boots a real cloud iOS/Android simulator (**EAS Simulator + `agent-device`**), installs a fresh binary with zero prior state, explores the entire live app strictly like a real human (seeing only screenshots + the native accessibility tree, **never reading source code or `testID`s**), tries to break every flow, and judges the entire experience with a 5-persona blind panel.

## Hard Rules (Non-Negotiable)

1. **Strict blindness**: Evaluation subagents MUST NOT read the app's source repo, routes, component files, or internal tests.
2. **Zero `testID` cheating**: Navigate strictly via visible text, accessible labels/roles (`agent-device snapshot -i` -> `@e` refs or `label="..."`), gestures, and visual inspection of screenshots.
3. **Cloud-first simulator (protect the laptop)**: Default to **Expo EAS Cloud Simulator** (`npx --yes eas-cli@latest simulator:start --platform ios|android --type agent-device --non-interactive`). Only boot a local Xcode Simulator / Android AVD if the user explicitly opts in.
4. **Always stop billing on every exit path**: EAS Simulator bills until stopped. Wrap every run so `npx --yes eas-cli@latest simulator:stop` + clearing `.env.eas-simulator` runs even on partial/failed runs (`scripts/mobile_harness.py teardown` enforces this).
5. **Zero real-money or destructive side effects**: Never complete real paid IAP charges, spam real external contacts, or mutate real production accounts. Stop at the native StoreKit/Play Billing sheet confirmation and verify cancel/restore cleanly.
6. **Build freshness**: Never evaluate a stale simulator artifact. Confirm the artifact commit/fingerprint matches current source (reuse an existing EAS `sim` build only when its commit/fingerprint matches `apps/mobile` on `HEAD`; otherwise run `eas build --profile sim` first, BEFORE starting the simulator session).

## Workflow

### Step 1 - Initialize Isolated Run Sandbox & Verify Fresh Binary

Create the isolated `/tmp/<runTag>` directory, screenshots/snapshots capture folders, and persona sandboxes:

```bash
python3 scripts/mobile_harness.py init \
  --out "/tmp/${RUN_TAG}" \
  --tag "$RUN_TAG" \
  --app-name "MyApp" \
  --bundle-id "com.example.app" \
  --platform ios \
  --artifact-url "$EAS_SIM_ARTIFACT_URL"
```

Confirm the EAS simulator artifact URL matches current `apps/mobile` source (see [references/drivers.md](references/drivers.md)).

### Step 2 - Boot EAS Cloud Simulator, Fresh Install & Blind Exploration Capture

Start the cloud simulator session from the Expo app directory (always build FIRST, start session LAST so idle sessions never time out):

```bash
printf '# managed by eas-cli\n' > .env.eas-simulator
npx --yes eas-cli@latest simulator:start --platform ios --type agent-device --max-duration-minutes 25 --non-interactive
```

Confirm readiness (`status: IN_PROGRESS` + `remoteConfig`), then install fresh from the EAS artifact URL (`install-from-source` avoids slow local uploads) and open the app cold:

```bash
npx --yes eas-cli@latest simulator:exec npx agent-device@latest install-from-source "$EAS_SIM_ARTIFACT_URL" --platform ios
npx --yes eas-cli@latest simulator:exec npx agent-device@latest open "$BUNDLE_ID" --platform ios
```

Drive a **complete cold-start human exploration** across every reachable screen and state, recording every step (`screenshot` + `snapshot -i` + `logs`/`network`) via `scripts/mobile_harness.py record-step`:

1. **Cold Launch & Onboarding**: First impression within 10s, CTA clarity, permission primers, and skipping/completing onboarding.
2. **Core Loop End-to-End**: Main tabs, discovery/feed, detail views, creating/sending real content, keyboard open/dismiss, gestures (scroll, swipe, long-press, back navigation), rich media & audio/video states.
3. **Chaos & Sabotage Probes**:
   - Deny OS permissions (Camera, Mic, Notifications, Photos) -> verify graceful fallback + Settings deep link (never a bricked screen or crash).
   - Rapid multi-taps on primary submit/CTA buttons -> verify idempotency / zero duplicate sends or crashes.
   - Empty, whitespace-only, very long, and emoji/special-char inputs -> verify validation & layout resilience.
   - Deep navigation stack -> back-button / edge-swipe unwind + modal dismissal.
4. **Monetization, Settings & Localization**:
   - Open Paywall / Credits / Subscriptions -> verify clear pricing, trial terms, Restore Purchases, dismiss cleanly.
   - Open Parent Gate / Safety / Support / Legal links -> verify reachability.
   - Switch app language (at least 2 locales, e.g., EN -> FR/DE) -> verify live switch, zero raw i18n keys, zero button text clipping.
   - Capture device logs (`agent-device logs`) and network errors (`agent-device network`) for 4xx/5xx/429/JS exceptions.

### Step 3 - Stop Cloud Simulator Immediately (Before Judging)

As soon as capture finishes, stop the EAS Simulator session immediately so zero cloud minutes burn while judges deliberate:

```bash
python3 scripts/mobile_harness.py teardown \
  --out "/tmp/${RUN_TAG}" \
  --project-dir "$EXPO_APP_DIR" \
  --keep-reports
```

### Step 4 - Launch the 5-Persona Blind Mobile Judge Panel (In Parallel)

Spawn 5 strictly blind subagents (see exact prompts and `REPORT.json` schema in [references/personas.md](references/personas.md)), giving them ONLY the captured screenshots, accessibility snapshots, interaction timeline (`timeline.jsonl`), and sanitized device logs — **zero source code**:

1. **`cold-start-impatient-user` (`flash_lite`)**: First 60 seconds from cold install; value proposition clarity, onboarding friction, time-to-first-magic, confusing jargon, dead ends.
2. **`e2e-feature-completer` (`inherit`)**: Audits every major feature end-to-end (discovery, core interaction/chat, media/creation, profile, search, settings, support); flags broken flows, half-wired buttons, stuck loaders, or missing states.
3. **`chaos-permissions-saboteur` (`flash` / `inherit`)**: Audits permission denials, keyboard occlusion, rapid taps, empty/invalid inputs, back-stack traps, network errors (`429`/`5xx`), and JS/native crashes in logs.
4. **`apple-hig-ergonomics-a11y-judge` (`inherit`)**: Pixel-level iOS/Android craft: concentric radii, safe-area / Dynamic Island / home indicator clearance, `>= 44pt` touch targets, contrast, alignment, truncation, accessibility labels from `snapshot -i`, and animation/transition polish.
5. **`monetization-trust-store-judge` (`pro` / `inherit`)**: App Store Review & CRO readiness: paywall clarity & conversion, Restore Purchases, legal/privacy/parent-gate compliance, localization completeness across locales, and dark-pattern / trademark checks.

### Step 5 - Consolidate Scorecard & Closed-Loop Round 2

Aggregate all 5 `REPORT.json` files into a deduplicated P0/P1/P2 executive scorecard:

```bash
python3 scripts/mobile_harness.py summarize \
  --out "/tmp/${RUN_TAG}" \
  --report "/tmp/${RUN_TAG}/SUMMARY.md"
```

Then (and only then) inspect the codebase to verify every P0/P1 finding, fix them with regression tests, ship a fresh build/OTA, and run **Round 2** (`--baseline /tmp/${RUN_TAG_R1}/SUMMARY.json`) to prove 0 open P0s and measurable score lift.

## References & Scripts

- [references/personas.md](references/personas.md) - 5 blind mobile personas, prompt templates, mobile failure checklist, and `REPORT.json` schema.
- [references/drivers.md](references/drivers.md) - Exact EAS Cloud Simulator + `agent-device` commands, troubleshooting, and local opt-in fallback.
- [scripts/mobile_harness.py](scripts/mobile_harness.py) - Zero-dependency Python 3 harness for `init`, `record-step`, safe billing `teardown`, and `summarize` scorecards.
