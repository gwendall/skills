---
name: blind-ui-eval
description: "[Coming soon] Placeholder roadmap for blind multi-model browser and UI evaluation (Playwright/computer-use agents navigating a live web app with zero `data-testid` or codebase knowledge)."
metadata: {"version":"0.1.0","status":"coming-soon"}
---

# Blind UI Eval (Coming Soon)

> **Status: Coming soon.** Planned sibling to `blind-api-eval` and `blind-mcp-eval`.

## Planned Scope

Point blind browser/computer-use agents at a live web app URL with real user goals and **zero access to the repo or internal `data-testid` selectors**.

### Planned Personas & Failure Modes
1. **Impatient First-Time Visitor (`flash_lite`)** - lands on `/` and tries to understand the product, find pricing, and complete signup/first action in under 3 minutes; catches buried CTAs, confusing copy, and broken links.
2. **Mobile Viewport & A11y User (`flash`)** - runs core flows at 390x844 mobile viewport and keyboard-only navigation; catches clipped modals, unreachable buttons, missing labels, and horizontal overflow.
3. **End-to-End Task Completer (`inherit`)** - executes a full create -> configure -> verify -> delete/cancel lifecycle; catches silent errors, stuck loaders, stale optimistic UI, and missing empty/error states.
4. **Pricing & Onboarding Skeptic (`pro`)** - compares landing/pricing promises against actual limits, checkout/billing flows, cancellation UX, and account deletion paths.
5. **Locale & Edge-State Tester (`flash`)** - switches locales (`fr`, `es`, `ja`, etc.), tests slow/offline states, refreshes mid-flow, and catches untranslated strings or broken redirects.
