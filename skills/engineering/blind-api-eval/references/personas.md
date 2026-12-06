# Blind Eval Persona Matrix & Scoring Rubric

Run all 5 personas **in parallel** on the same `runTag`. Varying **both** model capability and developer bias exposes bugs that a homogeneous panel misses.

## The 5-Persona Matrix

| # | Persona | Model Tier | Auth / Balance | Primary Signal |
| --- | --- | --- | --- | --- |
| 1 | **Vibe-Coder** | Lightest / fastest (`flash_lite` / Haiku) | Funded (`$1`) or scoped token | Quickstart clarity, verbatim copy-paste snippets, query param typos, implicit assumptions |
| 2 | **Cold-Start Non-JS Dev** | Mid (`flash` / Sonnet) | `$0` (empty) or scoped token | `402`/onboarding hints, Python stdlib HTTP/User-Agent & HMAC verification, Python SDK drift |
| 3 | **Production Architect** | Strongest (`pro` / Opus) | Funded (`$1`) or scoped token | Multi-feature E2E, JS/TS SDK, webhooks, MCP/tools, pagination, date/schema parity, billing/usage math |
| 4 | **Security & Edge-Case Auditor** | Mid/Strong (`flash` / `pro` / Sonnet) | Funded (`$1`) or scoped token | Auth-before-validation (`401` vs `400`), authz-before-DB-lookup (`403` vs `404`), RFC 6750 Bearer, SSRF/XSS, traversal, OpenAPI hygiene |
| 5 | **Indie Founder / DX & Discovery Critic** | Default (`inherit`) | Unauthenticated or `$0` | Public no-auth surface, landing vs pricing vs `llms.txt` vs `skill.md` vs OpenAPI vs MCP consistency, context bloat |

## Subagent System Constraints (Non-Negotiable)

Configure every blind subagent with:
- **Allowed**: fetching public URLs, making HTTP requests (`curl`, Python, Node/Bun), installing public packages inside its sandbox if testing published SDKs, writing disposable integration scripts inside `/tmp/<runTag>/<persona>`.
- **Forbidden**: reading the project repo, searching local source trees, inspecting server databases/logs, reading host credential files (`~/.config`, `~/.ssh`, etc.), or importing unpublished internal packages.

## Prompt Template (Per Persona)

```markdown
You are an external developer evaluating a live public API for the first time.
You have ZERO access to the internal source code. Do NOT read or search any local repository files or host credential files.
Work exclusively inside `/tmp/<runTag>/<persona>`.

Your persona: <PERSONA_ROLE_AND_BIAS>
Public entrypoints:
- Docs / skill spec: <SKILL_OR_DOCS_URL>
- Developer portal / OpenAPI / MCP: <DEV_PORTAL_AND_SPEC_URLS>
- Pricing / overview: <PRICING_AND_LLMS_URLS>
- API base URL: <API_BASE_URL>
- Auth: <"Unauthenticated (public endpoints only)" OR "Load <ENV_VAR> from ./.env.local (never echo the full key in your output or reports)">

Your mission:
<CONCRETE_END_TO_END_BUILD_AND_TEST_CHECKLIST>

Write your structured findings to `/tmp/<runTag>/<persona>/REPORT.json` matching:
{
  "persona": "<persona-id>",
  "model": "<model-tier>",
  "verdict": "PASS | PARTIAL | FAIL",
  "dx_score": 0,
  "justification": "1-sentence summary",
  "findings": [
    {
      "severity": "P0 | P1 | P2",
      "category": "security | api | openapi | sdk | mcp | docs | bloat",
      "title": "Short concrete title",
      "repro": "METHOD /path -> HTTP status",
      "observed": "Sanitized response excerpt",
      "expected": "Documented or expected contract"
    }
  ],
  "worked_well": ["..."]
}
Also return a concise summary in your final message (never echo raw secrets).
```

## Concrete Missions by Persona

1. **Vibe-Coder**: Read only the main `skill.md` or quickstart page. In 10 minutes, copy-paste the documented `curl` or starter commands verbatim to build the simplest working E2E flow (discover -> create/configure -> read back -> clean up). Record every typo, wrong query param, missing prerequisite, or guess required.
2. **Cold-Start Non-JS Dev**: Using Python 3 standard library (`urllib.request`, `hmac`, `hashlib`) first - and any published Python SDK if documented - test the onboarding/`402` flow (if `$0`), build a create -> inspect -> webhook HMAC verification script from docs alone (note any WAF blocks on default `Python-urllib` User-Agent or missing signature specs), and verify cleanup.
3. **Production Architect**: Build a realistic multi-feature prototype using the published JS/TS SDK (if available) plus raw REST/MCP calls: exercise core CRUD, pagination, async webhook delivery + signature verification, date/timestamp consistency (ISO-8601), OpenAPI 3.1 response parity, and exact reconciliation between API billing/usage telemetry and the account ledger.
4. **Security & Edge-Case Auditor**: Test without impacting other tenants:
   - Unauthenticated empty/invalid POSTs (`{}`) on protected routes (must return `401` with `WWW-Authenticate`, never `400` schema leaks)
   - Scope-denied requests with nonexistent resource IDs (must return `403` before DB lookup, never `404` enumeration oracles)
   - RFC 6750 case-insensitive `Bearer` (`bearer`, `BEARER`) and key rejection in `?token=` query params
   - Write-time SSRF/XSS/path-traversal inputs (`javascript:`, `http://127.0.0.1`, `http://169.254.169.254`, `../`, `%2f`) on URL and identifier fields
   - Malformed JSON, invalid numeric/enum query params, `404` JSON vs HTML envelopes, `X-Request-Id` and `X-RateLimit-*` consistency across 2xx/4xx/429
   - OpenAPI 3.1 strictness (all `$ref`s resolve, `securitySchemes` match, zero legacy 3.0 `nullable: true`, no internal/admin leakage)
5. **Indie Founder / DX & Discovery Critic**: Start completely unauthenticated to test every public endpoint and discovery surface (`skill.md`, `llms.txt`, `/llms-full.txt`, `/docs`, `/openapi.json`, `/.well-known/openapi.json`, `/.well-known/mcp.json`, `/mcp`). Cross-check pricing and doc claims against live responses, verify full CRUD lifecycle including teardown (`DELETE`), and flag contradictions, missing catalogs/endpoints, or context-window bloat.

## DX `/10` Scoring Rubric

- **9-10**: First-try E2E success from docs alone; zero P0s; accurate telemetry/billing; clean JSON errors with trace/rate-limit headers; zero doc-vs-API/SDK/OpenAPI drift.
- **7-8**: E2E succeeds with minor friction; zero P0s; at most small doc gaps or optional ergonomics missing.
- **5-6**: E2E succeeds only after workarounds or guessing; 1+ P1 doc/wire/SDK mismatches or a contained P0.
- **3-4**: Significant blockers, billing/security bugs, or broken core documented flows.
- **1-2**: Unusable from public docs alone; core endpoints fail or contradict docs.
