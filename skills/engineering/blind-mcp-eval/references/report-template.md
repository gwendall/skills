# Consolidated Blind MCP Eval Report Templates

## Round 1 Baseline Report

```markdown
# Blind MCP Server Evaluation - Round 1 (`<runTag>`)

- **Target MCP URL**: `<MCP_URL>`
- **Date / Commit**: `<YYYY-MM-DD>` (`<sha>`)
- **Result**: `<N>/5` E2E Pass | **Average MCP DX Score**: `<X.X>/10`
- **Literal Tool-Routing Accuracy (`flash_lite`, no docs)**: `<k>/<m>`
- **`tools/list` Context Budget**: `<tool_count>` tools, `~<est_tokens>` tokens (`<GREEN|YELLOW|RED>`)
- **Tool Annotation Coverage**: `<annotated>/<total>` (`<pct>%`)
- **Cleanup & Residue Audit**: `<PASS - 0 residual rows/secrets>`

## Panel Summary

| Persona | Model | Verdict | DX Score | Key Finding |
| --- | --- | --- | --- | --- |
| Literal Tool-Caller | ... | PASS | X/10 | ... |
| Protocol & OAuth Dev | ... | PASS | X/10 | ... |
| Schema & Budget Architect | ... | PASS | X/10 | ... |
| Security & Injection Auditor | ... | PASS | X/10 | ... |
| Real Workflow Builder | ... | PASS | X/10 | ... |

## Automated Probe Highlights
- Protocol version: `...` | Transport: `...`
- Discovery: `/.well-known/mcp.json` (`200`), OAuth protected resource (`200`), OAuth auth server (`200`)
- Heaviest tools: `tool_a (~N tok)`, `tool_b (~N tok)`
- Schema issues: `...`
- High-overlap tool pairs: `...`

## P0 Findings (Fix Before Shipping)
...

## P1 Findings (High-Impact MCP DX & Contract Gaps)
...

## P2 Findings (Polish & Context Optimization)
...
```

---

## Round 2 Before/After Delta Report

```markdown
# Blind MCP Server Evaluation - Round 2 Comparison (`<runTagR1>` vs `<runTagR2>`)

- **Baseline Commit**: `<sha1>` -> **Hardened Commit**: `<sha2>`
- **Average MCP DX Score**: **`<R1>/10` -> `<R2>/10`** (`+<delta>`)
- **Literal Tool-Routing Accuracy**: **`<R1>` -> `<R2>`**
- **`tools/list` Context Budget**: **`~<tok1>` -> `~<tok2>` tokens**
- **Annotation Coverage**: **`<pct1>%` -> `<pct2>%`**
- **Open P0s**: **`<N1>` -> `<N2>`**
```
