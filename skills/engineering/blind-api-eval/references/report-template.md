# Consolidated Blind Eval Report Templates

## Round 1 Baseline Report

```markdown
# Blind External API Evaluation - Round 1 (`<runTag>`)

- **Target**: `<API_BASE_URL>` + `<DOCS_URL>`
- **Date / Commit**: `<YYYY-MM-DD>` (`<sha>`)
- **Result**: `<N>/5` E2E Pass | **Average DX Score**: `<X.X>/10`
- **Cleanup & Residue Audit**: `<PASS - 0 residual rows>`

## Panel Summary

| Persona | Model | Start Balance | E2E Verdict | DX Score | Key Finding |
|---|---|---|---|---|---|
| Vibe-Coder | ... | $1.00 | PASS | X/10 | ... |
| Cold-Start Non-JS | ... | $0.00 | PASS | X/10 | ... |
| Production Architect | ... | $1.00 | PASS | X/10 | ... |
| Security Auditor | ... | $1.00 | PASS | X/10 | ... |
| Indie Founder | ... | $0.00 | PASS | X/10 | ... |

## P0 Findings (Fix Before Shipping)

### P0-1: <Short concrete title>
- **Reported by**: <Personas>
- **Repro**: `<METHOD> <PATH>` -> `<HTTP status>`
- **Observed**: `<exact excerpt>`
- **Expected**: `<contract>`
- **Owning layer**: API / SDK / Docs

## P1 Findings (High-Impact DX & Contract Gaps)
...

## P2 Findings (Polish & Nice-to-Haves)
...

## What Worked Well (Preserve)
- ...
```

---

## Round 2 Before/After Delta Report

```markdown
# Blind External API Evaluation - Round 2 Comparison (`<runTagR1>` vs `<runTagR2>`)

- **Baseline Commit**: `<sha1>` (`<runTagR1>`) -> **Hardened Commit**: `<sha2>` (`<runTagR2>`)
- **Average DX Score**: **`<R1>/10` -> `<R2>/10`** (`+<delta>`)
- **Open P0s**: **`<N_R1>` -> `<N_R2>`**
- **Cleanup & Residue Audit**: `<PASS - 0 residual rows>`

## Scoreboard Delta

| Persona | Model | Round 1 | Round 2 | Delta | Key Verification |
|---|---|---|---|---|---|
| Vibe-Coder | ... | X/10 | Y/10 | +Z | ... |
| Cold-Start Non-JS | ... | X/10 | Y/10 | +Z | ... |
| Production Architect | ... | X/10 | Y/10 | +Z | ... |
| Security Auditor | ... | X/10 | Y/10 | +Z | ... |
| Indie Founder | ... | X/10 | Y/10 | +Z | ... |

## P0/P1 Verification Matrix

| ID | Round 1 Issue | Round 2 Live Verification | Status |
|---|---|---|---|
| P0-1 | ... | Verified by Architect (exact 1:1 ledger match) | FIXED |
...

## Remaining P2 / Follow-Ups
- ...
```
