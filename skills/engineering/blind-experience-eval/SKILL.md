---
name: blind-experience-eval
description: >-
  Evaluate the real end-to-end human product experience (UX, comprehension, perceived
  value, cross-surface continuity, trust, and delight) of any live consumer or agentic
  product using strictly blind multi-persona human missions with zero source-code or
  `data-testid` access. Complements `blind-ui-eval` (which checks DOM/layout/a11y
  mechanics) by answering: "Does a normal person understand this without a tutorial,
  accomplish their real goal, and want to come back?" Triggers on "blind ux eval",
  "blind experience eval", "experience eval", "consumer ux eval", "test the user
  experience blind", "tester l'expérience utilisateur", "audit ux consommateur".
compatibility: >-
  Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity)
  against any live web app, consumer AI agent, real-time stream, or cross-surface
  workflow (chat -> live screen -> deep link). Ships a zero-dependency Python 3
  sandbox/teardown/scorecard harness (`scripts/experience_probe.py`).
metadata: {"version":"1.0.0","emoji":"🧭","requires":{"bins":["python3"]}}
---

# Blind Experience Eval (End-to-End Consumer UX)

Battle-test how a real human actually experiences a live product from start to finish:
**strictly blind from the live running experience alone**, with **zero access to source
code and zero `data-testid` selectors**.

## Why `blind-experience-eval` Exists Alongside `blind-ui-eval`

- **`blind-ui-eval`** asks: *"Is the interface technically broken?"* (responsive overflow,
  focus rings, ARIA labels, console errors, security headers).
- **`blind-experience-eval`** asks: *"Does this product actually make sense, deliver real
  value, and feel effortless to a normal human doing a real mission?"*

A page can pass every responsive and accessibility check and still fail real humans
because it leaks developer jargon (`kpl_`, `Door 4`, `WebSocket ticket`), leaves the user
staring at a blank loading box, breaks context on a Telegram-to-web deep link, or shows a
fake button that doesn't actually work.

## Five Scored Experience Dimensions (0-10 each)

Every persona scores the experience across five concrete dimensions with verbatim
evidence (screenshots, visible copy, timings, network/state observations):

1. **Zero-Tutorial Comprehension (`comprehension`)**: Within 10 seconds, does a non-technical
   person understand what they are seeing, what the product/agent is doing, and what every
   visible button does? Any leaked internal/developer jargon on a consumer surface is a **P1**.
2. **Real Mission Value (`mission_value`)**: Could the user actually accomplish their
   stated real-world goal (e.g. talk to an agent, watch its live screen, understand its
   progress, or recover from a gated/empty state)?
3. **Perceived Responsiveness & Feedback (`feedback_latency`)**: Are loading, connecting,
   live-streaming, empty, and error states immediately clear? Zero silent black boxes, zero
   mysterious spinners, zero raw JSON error dumps.
4. **Cross-Surface Continuity (`continuity`)**: Navigating Profile -> Chat -> Live Screen
   -> Deep Link (`?next=...`) -> Reload -> Back keeps identity, context, and orientation
   intact with zero friction.
5. **Trust, Honesty & Delight (`trust_and_delight`)**: Boundaries are honest (e.g., view-only
   vs interactive clearly stated, zero placebo buttons, unauthorized strangers cleanly
   blocked without leaking data), and the experience feels genuinely useful — not a demo.

## Hard Rules (Non-Negotiable)

1. **Strict blindness**: Subagents MUST NOT read the target app's source repository, routes,
   components, API handlers, or internal tests.
2. **Zero test-ID cheating**: Locate controls strictly by visible text, accessible role +
   name, or screenshot inspection — never `data-testid` or source-derived selectors.
3. **Real human missions**: Always test at least one **authenticated consumer journey**
   (using disposable test credentials provisioned into `0600` sandbox env files) alongside
   at least one **unauthenticated / stranger boundary check**.
4. **Zero destructive side effects**: Never spend real money, spam external inboxes, or
   modify real users' data. Use disposable accounts and clean up created artifacts.
5. **Secret hygiene**: Provision session cookies/tokens ONLY via
   `scripts/experience_probe.py init` (`0700` sandbox, `0600` `env.sh`). Never print raw
   cookies/tokens into prompts, stdout, screenshots, or reports. Run `teardown` immediately
   after the panel finishes and verify `"residualSecretFiles": []`.

## Workflow

### Step 1 - Define the Consumer Mission & Provision Isolated Sandboxes

```bash
python3 scripts/experience_probe.py init \
  --out /tmp/blind_ux_r1 \
  --tag blind_ux_r1 \
  --url http://127.0.0.1:3000 \
  --mission "Visit /dave, start or open chat, watch Dave's live screen, verify deep links and recovery" \
  --personas cold-consumer-first-timer,mission-completer-with-agent,mobile-commuter-interrupted,cross-surface-handoff-tester,trust-and-product-critic \
  --env-file /tmp/blind_ux_r1/creds.env \
  --no-auth-personas cold-consumer-first-timer
```

### Step 2 - Launch the 5-Persona Blind Experience Panel (In Parallel)

Read [references/personas.md](references/personas.md) for the exact persona briefs and
`report.json` schema. Spawn all 5 blind personas in parallel across model tiers:

1. **`cold-consumer-first-timer` (`flash_lite`)**: Logged-out non-technical consumer landing
   cold on desktop + mobile. Tests zero-jargon comprehension, value proposition, and what
   happens when clicking gated features (sign-in prompt + `?next=` preservation).
2. **`mission-completer-with-agent` (`inherit`)**: Signed-in consumer running the full
   happy-path mission end-to-end (Profile -> Chat -> Live Screen / Agent action -> Return),
   capturing live state transitions and screenshots.
3. **`mobile-commuter-interrupted` (`flash`)**: `390x844` mobile touch user testing
   ergonomics, screen drawer readability on a phone, mid-flow reload, reconnect recovery,
   and empty/unavailable state clarity.
4. **`cross-surface-handoff-tester` (`flash`)**: Simulates arriving from an external link
   (Telegram / Discord / WhatsApp deep link directly to `/<agent>/computer` or `/<agent>/chat`)
   both logged out and logged in, checking auth preservation, back navigation, and zero dead ends.
5. **`trust-and-product-critic` (`pro`)**: Audits permission boundaries (stranger vs
   authorized consumer, read-only vs interactive honesty), checks for leaked jargon or raw
   errors, and delivers a brutal "would a real human use this twice?" product verdict.

### Step 3 - Teardown & Experience Scorecard

Immediately tear down all secret files and generate the multi-dimension scorecard:

```bash
python3 scripts/experience_probe.py teardown --out /tmp/blind_ux_r1 --keep-reports
python3 scripts/experience_probe.py summarize --out /tmp/blind_ux_r1 --out-md /tmp/blind_ux_r1/SUMMARY.md
```

Verify `"residualSecretFiles": []` before reporting results. Fix all P0/P1 findings and
re-run Round 2 (`--compare /tmp/blind_ux_r1/summary.json`) to prove the UX delta.
