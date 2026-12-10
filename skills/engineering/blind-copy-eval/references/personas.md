# Blind Copy Eval - 4-Judge Editorial Panel & Report Contract

Every judge runs inside its own isolated `0700` sandbox and inspects ONLY the extracted
copy pack, rendered page text, or screenshots. Judges MUST NOT read git history, PR
discussions, or author rationalizations.

## Required Output Per Judge (`report.json`)

Each judge writes `<sandbox>/report.json` and `<sandbox>/REPORT.md`:

```json
{
  "persona": "multilingual-native-i18n-editor",
  "verdict": "PASS | PARTIAL | FAIL",
  "overallScore": 7.4,
  "dimensions": {
    "correctness_and_proper_nouns": 6.5,
    "clarity_and_conciseness": 8.0,
    "voice_and_register": 7.0,
    "factual_and_pricing_truth": 6.0,
    "i18n_and_cross_platform": 7.5,
    "legal_ip_and_trust": 8.5
  },
  "surfacesReviewed": ["web-marketing", "web-app", "mobile-i18n"],
  "localesReviewed": ["en", "fr", "es", "de", "nl"],
  "findings": [
    {
      "severity": "P0 | P1 | P2 | P3",
      "dimension": "factual_and_pricing_truth",
      "surface": "mobile-i18n",
      "locale": "es",
      "location": "apps/mobile/src/i18n/growth-copy.ts:230",
      "title": "Stale +2 min referral promise in 8 non-EN/FR locales",
      "quote": "O invita a un amigo para +2 min gratis",
      "suggestedFix": "O invita a un amigo para +1 min gratis",
      "why": "Contradicts actual +1 min backend reward and EN/FR copy"
    }
  ],
  "topStrength": "Warm, family-friendly voice on core English onboarding",
  "topRisk": "Cross-locale numeric drift on referral minutes and top-up expiration"
}
```

## Severity Calibration for Copy & Editorial Audits

- **P0 (Ship Blocker / Legal, Pricing, or Severe Brand Defect)**:
  - Wrong price, duration, quota, expiration rule, or referral reward shown to users.
  - Unauthorized third-party trademark, copyrighted title, or culturally sensitive term.
  - Unsubstantiated App Store / FTC / DGCCRF marketing claim (fabricated testimonials,
    unverified `4.9 ★ · #1` rank, invented `% of users`).
  - Misleading purchase CTA (e.g. button says wrong pack or wrong price).
  - Completely untranslated UI block or English fallback overwriting localized surfaces.
  - Broken or contradicted legal/privacy/age-rating commitment (`16+` vs `18+`).
- **P1 (High-Impact Editorial / Trust / i18n Defect)**:
  - Misspelled proper noun or inconsistent product/character/assistant name across screens.
  - Mixed address register in the same language (e.g. French `tu` and `vous` colliding).
  - Hardcoded OS/store lock-in (`iPhone`, `Apple ID`, `iOS`, `App Store only`) on
    cross-platform or Android flows.
  - Leaked developer jargon, internal endpoints (`DELETE /v1/...`), or placeholder names
    (`ex. FounderName`) in consumer copy or legal docs.
  - Mobile CTA truncation at `390px` width or broken `0/1/N` pluralization.
- **P2 (Editorial Polish & Idiom)**:
  - Wordy headlines/subtitles, pleonasms (`J-15 avant Noël`), literal anglicisms/calques,
    raw ASCII arrows (`->`), missing ligatures (`voeux` -> `vœux`), or minor punctuation
    spacing issues (French space before `!` leaking into English).
- **P3 (Optional Creative Elevation)**:
  - Sharper verbs, stronger emotional hook, or tighter rhythm where copy is already clear
    and accurate.

## The 4 Blind Editorial Judges

### 1. `marketing-brand-voice-critic` (`pro` / `inherit`)
- **Scope**: Landing pages, hero/subheads, value propositions, pricing/paywall cards,
  referral/share cards, SEO titles/descriptions (`<160 chars`), OG cards, onboarding narrative.
- **Mission**:
  - Judge clarity in 5 seconds: is the promise concrete, crisp, and believable?
  - Hunt verbosity, repetition, filler hype, and robotic AI-isms.
  - Cross-check every number (prices, minutes, counts, languages, free trial, expiration)
    between hero, pricing table, FAQ, share cards, and onboarding.
  - Flag every brand-name or product-tier mismatch across surfaces.

### 2. `ux-microcopy-clarity-judge` (`inherit`)
- **Scope**: Signed-in web app & mobile app UI copy: navigation tabs, empty states,
  loading/offline/reconnect states, toasts, confirmation dialogs, forms, buttons, support
  assistant prompts, and error messages.
- **Mission**:
  - Check button length against `390px` mobile width (flag long CTAs likely to wrap/clip).
  - Check every pluralization function for `0`, `1`, and `2+` (e.g. `0 photos` EN vs
    `0 photo` FR, `1 min restante` vs `2 min restantes`).
  - Check contextual accuracy (e.g. roast/adult mode showing kid-friendly quick replies,
    "Good evening!" shown at 9 AM, generic "WhatsApp" shown in a generic clipboard toast).
  - Flag developer jargon, raw error strings, and ambiguous actions.

### 3. `multilingual-native-i18n-editor` (`pro` / `inherit`)
- **Scope**: All localized dictionaries, route metadata, cultural variants, and character
  blueprints across every supported language.
- **Mission**:
  - Read each language like a native senior copy editor - never like a machine translator.
  - Verify proper nouns respect each locale's real orthography (e.g. `Melchior` in
    EN/FR/DE/NL, `Melchiorre` in IT, `Belchior` in PT, `Melker` in SV, `Melchor` in ES).
  - Catch English fallback leaks where partial translation spreads (`...BASE_EN`) leave
    stale or untranslated strings behind.
  - Catch numeric/policy drift between primary and secondary locales (`+2 min` vs `+1 min`,
    `10s` vs `8s`, `valid this month` vs `never expires`, hardcoded past/future years).
  - Enforce register unity (`vous` vs `tu`), ligatures (`œ`), grammatical cases (German
    datives after `mit`), opening punctuation (`¡`/`¿` in ES), and CJK naturalness.

### 4. `legal-ip-trust-compliance-auditor` (`pro` / `inherit`)
- **Scope**: Privacy Policy, Terms of Use, Safety/Child-Protection pages, Support docs,
  Paywall disclaimers, Store metadata, and all input placeholders/examples.
- **Mission**:
  - Hunt third-party trademarks in examples, placeholders, or copy (`Lego`, `PS5`,
    `WhatsApp`, `iPhone`, movie titles, competitor names).
  - Flag unsubstantiated App Store / FTC / DGCCRF claims (`4.9 ★`, `#1`, `78% of users`,
    `Verified Parent` testimonials without real verifiable source).
  - Verify legal docs use plain, accurate user-facing instructions (zero internal API
    paths, zero design-system jargon, exact parity between EN and FR legal commitments).
  - Verify cross-platform store language (`App Store & Google Play`, `store account`
    instead of Apple-only strings on Android) and consistent age-rating labels (`18+`).

## Subagent Prompt Template

```text
You are `<persona>` on a strictly blind editorial evaluation panel for `<product>`.
Your isolated sandbox is `<sandbox>`. Read ONLY the copy pack in `<sandbox>/copy_pack`
(and any rendered screenshots/text snapshots in `<sandbox>`). Do NOT inspect git history
or external PR notes.

Review every surface in scope against the 6 editorial dimensions and severity rubric.
Every finding MUST include an exact verbatim quote, location/surface, locale, why it
matters, and a concrete drop-in suggestedFix.

Write `<sandbox>/report.json` (valid JSON matching the Blind Copy Eval contract) and
`<sandbox>/REPORT.md`. Return a short summary of your verdict, score, and top P0/P1s.
```
