# Blind Copy Eval - High-Signal Defect Checklist & Regression Recipe

Distilled from real multi-surface, 10-language web + mobile production audits. Check every
category explicitly during Round 1 and lock every discovered invariant into CI.

## 1. Cross-Locale Numeric & Policy Drift (Most Common Silent P0)

When product pricing, quotas, or durations change, primary locales (`en`, `fr`) get updated
while secondary locales (`es`, `de`, `it`, `nl`, `pt`, `sv`, `ja`, `ko`) silently rot:

- Referral bonuses (`+2 min` left in 8 locales after changing to `+1 min`).
- Loading/default UI fallbacks (`profile?.reward ?? 2`, `profile?.max ?? 5` contradicting
  live backend caps `1` and `3`).
- Credit expiration promises (`valid all December` in 8 locales vs `never expires` in EN/FR).
- Media durations (`10s` in ES/DE/JA/KO vs `8s` in EN/FR).
- Cast/feature counts (`5 characters` vs `18 companions`, `10 languages & 16 traditions`).
- Age ratings (`16+`, `PG-13`, and `18+` colliding across web, mobile, and legal docs).
- Hardcoded years in badges (`CHRISTMAS 2026`) that go stale next season.

## 2. Proper Nouns, Cultural Names & Assistant Identity

- **Localized proper nouns**: Verify exact target-language spelling (e.g. `Melchior` in
  EN/FR/DE/NL vs `Melchor` strictly in ES; `Melchiorre` IT, `Belchior` PT, `Melker` SV).
- **Character / persona collisions**: Never reuse a support assistant's name for an
  unrelated mascot or mix localized clerk names (`Barnaby` in EN vs `Archibald` in FR).
- **Sensitive cultural figures**: Review regional traditions carefully to avoid prohibited
  or controversial caricatures (e.g. Dutch Sinterklaas copy focusing on `Pakjesboot` /
  `Pakjesavond` rather than sensitive helper references).
- **Fallback overwrite bugs**: Watch for gallery/list components that merge a partial
  `en`/`fr` translation map over a richer 10-language route table, silently reverting
  ES/DE/IT/PT/JA/KO/SV cards back to English.

## 3. Multilingual Grammar, Register & Typography

- **French (`fr`)**:
  - Pick ONE register (`vous` for parent/consumer apps) and eliminate stray `tu`/`ton`/`ta`.
  - Use real ligatures (`vœux`, `vœu`, `cœur`), correct ordinals (`1re`, not `1ère`),
    non-breaking space before `%`, `?`, `!`, `:`, and proper definite articles before
    character titles (`avec le Père Noël`, `Appelez le Roi Mage Melchior`).
  - Zero `0` plural bugs (`0 photo`, `1 photo`, `2 photos`; `0 min restante`, `2 min restantes`).
  - Eliminate French space-before-`!` leaking into English (`+50 pts !` -> `+50 pts!` in EN).
- **German (`de`)**: Correct dative inflection after `mit` (`mit Pip, dem Schneemann`),
  natural compound words (`Live-Werkstatt`, `Live-Roast-Anruf`).
- **Spanish (`es`)**: Opening exclamation/question marks (`¡`, `¿`) on every exclamatory
  or interrogative sentence; consistent character & pack names (`Pack Inicio` everywhere).
- **Swedish (`sv`)**: Watch compound linking `-s-` (`samtalsminuter`, not `samtalminuter`).
- **Japanese (`ja`) & Korean (`ko`)**: Audit katakana loanwords (`ハンバグ`, not `ハングバグ`),
  natural verb endings (`막 다 말랐어요`), and brand-free placeholder examples.

## 4. Legal, IP, Trademarks & Store-Review Compliance

- **Zero unauthorized third-party brands** in copy, examples, or input placeholders:
  avoid `Lego`, `PS5`, `PlayStation`, `WhatsApp`, movie titles (`Bad Santa`), or
  trademarked holiday franchises (`Scout Elf`, `Elf on the Shelf`, `Grinch`, `Rudolph`).
- **Zero unsubstantiated marketing claims** (App Store Guideline 2.3 / FTC / DGCCRF):
  replace unverified `4.9 ★ · #1`, `78% of families pick this`, or fabricated
  `Sarah M. · Verified Parent` quotes with verifiable factual strengths (`18 Living
  Companions · 10 Languages`, `Most Popular · Best Value`, `Built for Parents`).
- **Cross-platform honesty**: Replace hardcoded `iPhone`, `Apple ID`, `iOS`, or
  `App Store`-only wording with `your device`, `store account`, `the system`, or
  `App Store & Google Play` wherever Android or Web users can see the string.
- **Clean legal docs**: Zero internal REST routes (`DELETE /v1/world`), zero design-system
  jargon (`la DA`, `design tokens`), zero raw ASCII arrows (`->`; use `→`), and strict
  parity between EN and FR legal numbers, notice periods, and addresses.
- **No leaked placeholders or time-of-day traps**: Replace founder names (`ex. Gwendall`)
  with neutral examples (`ex. Alex`) and avoid time-bound greetings (`Good evening!`,
  `Bonsoir !`) in always-on help widgets (use `Welcome!` / `Bienvenue !`).

## 5. Starter Permanent Regression Test Pattern

After fixing Round 1 findings, commit a fast unit test that runs on every PR so editorial
drift fails CI immediately:

```ts
// Example: editorial-copy-audit.test.ts (Vitest / Jest)
const FORBIDDEN: Array<{ label: string; regex: RegExp }> = [
  { label: "em-dash", regex: /\u2014|&mdash;/ },
  { label: "third-party toys/consoles", regex: /\b(Lego|PS5)\b|レゴ|레고/i },
  { label: "stale age rating", regex: /\b16\+/ },
  { label: "unsubstantiated star rank", regex: /4[.,]9\s*★/ },
  { label: "unsubstantiated percentage claim", regex: /78\s?%/ },
  { label: "raw ASCII arrow in copy", regex: /->/ },
];
```

Add explicit assertions for:
1. Proper nouns per locale (`Melchior` in EN/FR/DE/NL, `Melchor` in ES).
2. 100% translation of nested sub-objects in secondary locales (`FR.companion.*`).
3. Canonical referral/pricing numbers (zero stale `+2 min` in reward files).
4. Zero raw endpoints or ASCII arrows in legal document renderers.
