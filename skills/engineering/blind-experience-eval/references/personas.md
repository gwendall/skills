# Blind Experience Eval - Persona Panel & Report Contract

Every persona runs strictly inside its own isolated `0700` sandbox, with ZERO access to
the target source repository and ZERO `data-testid` selectors.

## Required Output Per Persona (`report.json`)

Each persona writes `<sandbox>/report.json` and `<sandbox>/REPORT.md`:

```json
{
  "persona": "mission-completer-with-agent",
  "verdict": "PASS | PARTIAL | FAIL",
  "overallScore": 8.2,
  "dimensions": {
    "comprehension": 8.5,
    "mission_value": 8.0,
    "feedback_latency": 8.0,
    "continuity": 8.5,
    "trust_and_delight": 8.0
  },
  "wouldUseAgain": true,
  "stepsCompleted": 12,
  "findings": [
    {
      "severity": "P0 | P1 | P2 | P3",
      "dimension": "comprehension | mission_value | feedback_latency | continuity | trust_and_delight",
      "surface": "desktop | mobile | deep-link | api-boundary",
      "title": "Short factual title",
      "evidence": "Exact visible text, status code, timing, or screenshot observation"
    }
  ],
  "topDelight": "Single best moment of the experience",
  "topFriction": "Single biggest friction or confusion point"
}
```

## Severity Calibration for Consumer Experience

- **P0 (Broken Experience / Security Breach)**: Crash, dead-end with no recovery, infinite
  spinner/blank screen, unauthorized user accessing another user's private live screen, or
  secret leaked to browser/UI.
- **P1 (Consumer Dealbreaker)**: Confusing developer jargon shown to normal users (`kpl_`,
  `Door 4`, `ticket_observe`, raw JSON/HTTP error), broken primary mission step, lost
  deep-link destination after sign-in, unreadable live screen on mobile, or dishonest/fake
  control.
- **P2 (Noticeable Friction)**: Extra clicks, awkward layout transition, unclear reconnect
  status, missing back navigation, or wording that feels robotic.
- **P3 (Polish)**: Micro-copy improvements, subtle spacing/visual hierarchy refinements.

## The 5 Personas

### 1. `cold-consumer-first-timer` (`flash_lite`, unauthenticated)
- Arrives cold with zero prior knowledge of the product.
- Checks: first 10 seconds comprehension, visible jargon scan, what happens when clicking
  into gated consumer views (`/<agent>/computer`, `/<agent>/chat`), sign-in CTA clarity,
  and whether `?next=` destination is preserved cleanly.

### 2. `mission-completer-with-agent` (`inherit`, authenticated consumer)
- Signs in via the provisioned session cookie and executes the complete happy-path mission:
  Profile -> Chat -> open Live Screen (both inside Chat drawer and dedicated `/<agent>/computer`
  page) -> verify real live stream/frame arrival -> return cleanly to Chat/Profile.
- Checks: does it actually work end-to-end, are states honest and clear, does the live
  screen visibly connect and render real frames?

### 3. `mobile-commuter-interrupted` (`flash`, authenticated consumer on `390x844`)
- Executes the experience on a mobile viewport (`390x844`): touch targets (`>=44px`),
  horizontal overflow (`0px`), live screen readability in portrait mobile, opening/closing
  the in-chat screen drawer with tap & `Escape`, reloading mid-flow, clicking Reconnect,
  and testing unavailable/offline recovery states.

### 4. `cross-surface-handoff-tester` (`flash`, tests deep links both logged out & logged in)
- Simulates clicking a link shared in Telegram/Discord/WhatsApp directly to `/<agent>/computer`
  and `/<agent>/chat`.
- Checks: smooth handoff without losing destination, tab switching between Live Screen and
  Files & Apps (when present), back navigation to `/<agent>`, and zero orphaned modals or
  broken URLs.

### 5. `trust-and-product-critic` (`pro`, authenticated + stranger/security probe)
- Audits real consumer trust & safety:
  - Stranger/unauthorized user cannot access private agent live screen (`403` with clear human copy).
  - Anonymous session cannot mint a live screen ticket (`403 sign_in_required`).
  - Read-only browser session (`observeOnly: true`) genuinely cannot execute privileged shell commands.
  - Zero raw tokens/secrets in DOM, URLs, or network payloads.
  - Honest product verdict: would a real consumer understand this and use it again?
