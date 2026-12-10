---
name: blind-copy-eval
description: >-
  Audit every user-facing word across a product (marketing pages, web app, native mobile
  i18n, onboarding, paywalls, notifications, share cards, legal/privacy docs, and store
  metadata) using a deterministic mechanical copy probe plus a 4-judge blind editorial
  panel (Brand & Voice, UX Microcopy, Native Multilingual i18n, and Legal/IP/Trust).
  Catches spelling and proper-noun mistakes, cross-locale pricing or number drift,
  untranslated fallback keys, register clashes (tu/vous), verbosity, third-party
  trademark leaks, and unsubstantiated App Store/FTC/DGCCRF claims, then drives a fix,
  permanent regression test, and Round 2 delta loop. Triggers on "blind copy eval",
  "blind copywriting eval", "blind copyright eval", "editorial eval", "copy audit",
  "audit copywriting", "i18n copy audit", "proofread the whole app", "relire tout le
  texte", "audit éditorial".
compatibility: >-
  Works with any web, mobile, monorepo, or multi-language codebase and any agent runtime
  supporting subagents (Claude Code, Codex, Antigravity). Ships a zero-dependency Python 3
  mechanical scanner, sandbox builder, and Round 1 vs Round 2 scorecard harness
  (`scripts/copy_probe.py`).
metadata: {"version":"1.0.0","emoji":"✍️","requires":{"bins":["python3"]}}
---

# Blind Copy Eval (Editorial, Multilingual i18n & IP Compliance)

Authors go nose-blind to their own strings. Automated UI tests check that a button renders,
never that it says the right thing, in the right register, with the right price, in all
languages, without leaking a trademark or an unsubstantiated claim.

**Blind Copy Eval** pairs a deterministic mechanical probe (`scripts/copy_probe.py scan`)
with a **4-judge blind editorial panel** that evaluates extracted user-facing copy and
rendered surfaces with zero knowledge of author intent or PR history.

## Why `blind-copy-eval` Exists Alongside `blind-ui-eval` & `blind-experience-eval`

- **`blind-ui-eval`** checks layout, responsiveness, overflow, and accessibility mechanics.
- **`blind-experience-eval`** checks end-to-end human comprehension and mission value.
- **`blind-copy-eval`** checks every word the user reads or hears: orthography, proper
  nouns, voice consistency, conciseness, cross-locale factual/numeric parity, native i18n
  idiom, legal accuracy, and trademark/store-review compliance.

## Six Scored Editorial Dimensions (0-10 each)

Every judge scores its assigned dimensions with verbatim quotes and file/surface evidence:

1. **Correctness & Proper Nouns (`correctness_and_proper_nouns`)**: Spelling, grammar,
   accents/ligatures (`œ`, `¿`/`¡`, umlauts), grammatical case inflection, and culturally
   authentic proper nouns per locale (e.g. `Melchior` in EN/FR/DE/NL vs `Melchor` in ES).
2. **Clarity & Conciseness (`clarity_and_conciseness`)**: Scannable headlines, tight CTAs
   that fit a `390px` screen without truncation, zero walls of text, zero pleonasms, and
   zero ambiguous labels.
3. **Voice & Register (`voice_and_register`)**: Cohesive brand personality across surfaces,
   one consistent address register per locale (e.g. French `vous` everywhere instead of
   mixing `tu`/`vous`), and natural native phrasing instead of literal translations.
4. **Factual & Pricing Truth (`factual_and_pricing_truth`)**: Exact agreement on prices,
   free-trial lengths, referral rewards, expiration rules, feature counts, age ratings,
   and durations across every screen, legal doc, and locale.
5. **Multilingual i18n & Cross-Platform (`i18n_and_cross_platform`)**: Zero English
   fallback leaks, zero raw translation keys, accurate `0/1/N` pluralization, locale-aware
   punctuation spacing, and platform-inclusive wording (zero `iPhone`/`Apple ID`/`iOS`
   hardcoded on shared or Android flows).
6. **Legal, IP & Trust (`legal_ip_and_trust`)**: Zero unauthorized third-party trademarks
   in UI copy or placeholders, zero unsubstantiated ratings or social-proof claims
   (App Store Review / FTC / DGCCRF safe), honest AI disclosures, and zero leaked internal
   endpoints or jargon in Legal/Privacy docs.

## Hard Rules (Non-Negotiable)

1. **Deterministic scan before judging**: Always run `scripts/copy_probe.py scan` first so
   mechanical traps are caught with 100% recall before spending judge tokens.
2. **Blind editorial judgment**: Give judges ONLY extracted copy packs, rendered page text,
   or screenshots - never PR descriptions, commit messages, or "why we wrote it this way"
   justifications.
3. **Cover every surface**: Include marketing/SEO/OG, signed-in web app, native mobile
   i18n/screens, share/referral/notification templates, and legal/privacy/support copy.
4. **Lock every fix in code**: Never stop at one-off copy edits. Add or update an automated
   editorial regression test enforcing the project's canon so drift cannot return.
5. **Check native runtime fingerprints on mobile**: Before editing native config files
   (`app.json` / `Info.plist`) purely for copy tweaks, verify whether the change alters the
   OTA `runtimeVersion` fingerprint; defer native plist wording tweaks to the next binary
   release if OTA compatibility must be preserved.

## Workflow

### Step 1 - Run the Deterministic Mechanical Copy Probe

Scan all user-facing copy directories for mechanical defects (em-dashes if disallowed,
raw ASCII `->`, unsubstantiated ratings/percentages, platform lock-in strings, internal
endpoint leaks, and custom forbidden trademarks):

```bash
python3 scripts/copy_probe.py scan \
  --targets src/lib src/app packages/contracts/src apps/mobile/src/i18n \
  --out /tmp/blind_copy_r1/scan.json \
  --out-md /tmp/blind_copy_r1/SCAN.md \
  --forbid-trademarks "Lego,PS5,WhatsApp,Scout Elf,Elf on the Shelf"
```

**Done when**: `scan.json` and `SCAN.md` exist with every mechanical hit categorized by
file, line, rule, and verbatim excerpt.

### Step 2 - Assemble the Copy Pack & Initialize Isolated Judge Sandboxes

Create isolated `0700` sandboxes for the 4 blind judges and place the target copy files or
rendered text snapshots inside `/tmp/blind_copy_r1/copy_pack`:

```bash
python3 scripts/copy_probe.py init \
  --out /tmp/blind_copy_r1 \
  --tag blind_copy_r1 \
  --product "MyApp" \
  --surfaces "web-marketing,web-app,mobile-i18n,legal-and-share" \
  --locales "en,fr,es,de,it,nl,pt,sv,ja,ko" \
  --personas marketing-brand-voice-critic,ux-microcopy-clarity-judge,multilingual-native-i18n-editor,legal-ip-trust-compliance-auditor
```

**Done when**: `manifest.json` lists all 4 judge sandboxes and every surface/locale in
scope is present in the copy pack.

### Step 3 - Launch the 4-Judge Blind Editorial Panel (In Parallel)

Read [references/personas.md](references/personas.md) for the exact judge briefs and
`report.json` schema, and [references/checklist.md](references/checklist.md) for the
high-signal defect catalog. Spawn all 4 blind judges in parallel:

1. **`marketing-brand-voice-critic` (`pro` / `inherit`)**: Audits landing pages, SEO/OG
   metadata, pricing/paywalls, referral/share copy, and onboarding narratives for clarity,
   punch, verbosity, voice cohesion, and factual alignment.
2. **`ux-microcopy-clarity-judge` (`inherit`)**: Audits signed-in web & mobile app flows
   (navigation, empty states, loaders, toasts, errors, modals, buttons at `390px` width,
   singular/plural `0/1/N`, and help/support assistants).
3. **`multilingual-native-i18n-editor` (`pro` / `inherit`)**: Audits every supported locale
   as a native editor: spelling, proper nouns, ligatures/accents, grammatical cases,
   `tu`/`vous` register unity, English fallback leaks, and cross-locale numeric drift
   (e.g. `+2 min` vs `+1 min`, `10s` vs `8s`, `valid all month` vs `never expires`).
4. **`legal-ip-trust-compliance-auditor` (`pro` / `inherit`)**: Audits Privacy/Terms/Safety
   docs, third-party trademarks in copy/placeholders, App Store Review / FTC / DGCCRF
   claim safety (fake testimonials, unverified ratings/percentages), age-rating alignment,
   platform-neutral store wording, and AI disclosure honesty.

**Done when**: all 4 judges have written valid `<sandbox>/report.json` and `REPORT.md`
files with verbatim quotes and `P0`/`P1`/`P2`/`P3` severity ratings.

### Step 4 - Consolidate the Editorial Scorecard & Establish the Product Canon

Aggregate all judge reports and mechanical scan findings into one deduplicated scorecard:

```bash
python3 scripts/copy_probe.py summarize \
  --out /tmp/blind_copy_r1 \
  --scan /tmp/blind_copy_r1/scan.json \
  --out-md /tmp/blind_copy_r1/SUMMARY.md
```

Write down the single-source-of-truth **Product Copy Canon** before editing a single file:
canonical brand/character names per locale, exact numbers (prices, durations, referral
rewards, caps, counts, age ratings), address register per locale, and forbidden terms.

**Done when**: `SUMMARY.md` and `summary.json` are generated and every P0/P1 finding maps
to an explicit canonical rule.

### Step 5 - Fix All P0/P1s, Lock a Regression Test & Verify Round 2

1. Fix all P0 and P1 findings (plus high-value P2 polish) wave by wave: Shared Contracts &
   Legal -> Web Marketing/SEO -> Web App -> Native Mobile i18n.
2. Add a permanent automated regression test (e.g. `editorial-copy-audit.test.ts` or
   `pytest`) that fails CI on any forbidden brand/term, proper-noun regression, missing
   locale key, stale number, or punctuation rule violation.
3. Re-run `scripts/copy_probe.py scan` (confirm `0` mechanical P0/P1 hits), run the full
   project test/build suite, and run **Round 2** (`--compare /tmp/blind_copy_r1/summary.json`)
   to publish the before/after score delta.

**Done when**: mechanical probe reports 0 blocking hits, automated editorial regression
tests pass in CI, and Round 2 confirms 0 open P0s with measurable dimension score lift.

## References & Scripts

- [references/personas.md](references/personas.md) - The 4 blind editorial judge briefs,
  `report.json` contract, and P0/P1/P2/P3 editorial severity calibration.
- [references/checklist.md](references/checklist.md) - High-signal copy, i18n, proper-noun,
  numeric-parity, and legal/IP defect checklist plus starter regression test pattern.
- [scripts/copy_probe.py](scripts/copy_probe.py) - Zero-dependency Python 3 CLI for
  mechanical `scan`, isolated `init`, and deduplicated `summarize` with Round 1 vs Round 2
  `--compare` deltas.
