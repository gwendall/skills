# Blind MCP Eval Persona Matrix & Scoring Rubric

Run all 5 personas **in parallel** on the same `runTag`. Each persona probes a distinct failure mode unique to MCP servers.

## The 5-Persona MCP Matrix

| # | Persona | Model Tier | Docs Given | Auth | Primary Signal |
| --- | --- | --- | --- | --- | --- |
| 1 | **Literal Tool-Caller** | Lightest (`flash_lite` / Haiku) | **NONE** (`tools/list` only) | Scoped zero-spend token | Tool-routing accuracy, schema clarity, argument hallucination, `isError` self-recovery |
| 2 | **Protocol & OAuth Dev** | Mid (`flash` / Sonnet) | MCP URL + origin only | Unauthenticated | Streamable HTTP compliance, OAuth 2.1 / DCR discovery, `401` `WWW-Authenticate`, `/.well-known/mcp.json`, JSON-RPC edge cases |
| 3 | **Schema & Context-Budget Architect** | Default (`inherit`) | MCP URL + `probe-auth.json` + public manifest | Scoped zero-spend token | `tools/list` token bloat, overlapping tools, annotation coverage, JSON Schema bugs, output truncation |
| 4 | **Security & Injection Auditor** | Strongest (`pro` / Opus) | MCP URL + public manifest | Scoped zero-spend token | Authz-before-DB-lookup (`403` vs `404` enumeration), missing `destructiveHint`, SSRF/traversal args, error leaks, untrusted output framing |
| 5 | **Real Workflow Builder** | Mid (`flash` / Sonnet) | MCP URL + public docs | Scoped zero-spend token | Multi-tool E2E chaining, `content` vs `structuredContent`, reversible CRUD + cleanup, idempotency |

## Subagent Constraints (Non-Negotiable)

- **Allowed**: calling the live MCP URL and well-known discovery endpoints via Python/`curl`/Node inside `/tmp/<runTag>/<persona>`.
- **Forbidden**: reading local source repos, searching project directories, reading host credential files (`~/.config`, `~/.claude`, `~/.ssh`), or calling paid/irreversible tools.

## Prompt Template (Per Persona)

```markdown
You are an external developer/client evaluating a live MCP server for the first time.
You have ZERO access to internal source code. Do NOT read or search any local repository or host credential files.
Work exclusively inside `/tmp/<runTag>/<persona>`.

Your persona: <PERSONA_ROLE_AND_BIAS>
Target MCP endpoint: <MCP_URL>
Allowed public context: <"NONE - use only initialize and tools/list from the MCP server" OR list of public URLs>
Auth: <"Unauthenticated only" OR "Load <ENV_VAR> from ./.env.local (never print the full token in stdout or reports)">

Your mission:
<CONCRETE_MCP_TEST_CHECKLIST>

Write structured findings to `/tmp/<runTag>/<persona>/REPORT.json`:
{
  "persona": "<persona-id>",
  "model": "<model-tier>",
  "verdict": "PASS | PARTIAL | FAIL",
  "dx_score": 0,
  "routing_accuracy": "optional e.g. 4/5 tasks routed correctly on first try",
  "justification": "1-sentence summary",
  "findings": [
    {
      "severity": "P0 | P1 | P2",
      "category": "protocol | oauth | routing | schema | bloat | annotations | security | errors",
      "title": "Short concrete title",
      "repro": "MCP method/tool + sanitized args -> status/result",
      "observed": "Sanitized response excerpt",
      "expected": "Expected MCP behavior"
    }
  ],
  "worked_well": ["..."]
}
```

## Concrete Missions by Persona

1. **Literal Tool-Caller (no external docs)**:
   - Call `initialize` and `tools/list` on the MCP server.
   - Given 5 plain-English user tasks (read/search/inspect tasks appropriate to the API, plus 1 intentionally tricky invalid-argument task), pick the right tool **purely from `tools/list`**, execute it, and note whether you succeeded on attempt #1, had to retry, or picked the wrong tool.
   - Measure `routing_accuracy` (e.g. `4/5`) and flag any confusing tool names, ambiguous descriptions, or unhelpful `isError` messages.
2. **Protocol & OAuth Handshake Dev (unauthenticated)**:
   - Probe `POST <MCP_URL>` without auth (`initialize`, `tools/list`): inspect HTTP status, `WWW-Authenticate` header (`Bearer`, `resource_metadata=...`), and JSON vs text body.
   - Fetch `/.well-known/mcp.json`, `/.well-known/oauth-protected-resource`, `/.well-known/oauth-protected-resource/<mcp-path>`, `/.well-known/oauth-authorization-server`, and `/.well-known/openid-configuration`.
   - Test `GET <MCP_URL>`, `DELETE <MCP_URL>`, `OPTIONS <MCP_URL>`, wrong `Accept` header, invalid JSON body, unknown JSON-RPC method, invalid `jsonrpc` version, and batch/notification requests.
3. **Schema & Context-Budget Architect**:
   - Inspect `tools/list`, `resources/list`, and `prompts/list` (plus `probe-auth.json` if provided).
   - Audit total `tools/list` token budget, top heaviest tools, redundant/overlapping tools, missing `annotations` (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`), loose or invalid JSON Schemas (`additionalProperties`, missing enums/defaults/descriptions, legacy `nullable: true`), and drift against `/.well-known/mcp.json`.
   - Call 1-2 read tools that return larger lists to check payload size, pagination cursors, and whether responses blow up an agent's context window.
4. **Security & Injection Auditor**:
   - Call tools outside your token's scopes using **nonexistent** IDs/identifiers: confirm the server rejects with a scope error (`INSUFFICIENT_SCOPE` / `403`) **before** touching the DB (never a `404` that leaks existence).
   - Check every write/delete/payment tool for `destructiveHint: true` and server-side safety guards (dry-run, confirmation, spend caps).
   - Test case-insensitive `Bearer` (`bearer`, `BEARER`), malformed arguments (`../`, `%2f`, `http://127.0.0.1`, `http://169.254.169.254`, oversized strings, wrong JSON types), and verify error payloads never leak stack traces, SQL, or secrets.
   - Inspect outputs of tools returning external/untrusted text (web/WHOIS/email/user content) for prompt-injection framing or raw HTML/control-char hazards.
5. **Real Workflow Builder**:
   - Execute a realistic multi-step MCP workflow end-to-end: discover -> inspect -> safe reversible write (tagged with `runTag`, if allowed by token scope) -> verify readback -> clean up -> verify deletion.
   - Check `content` text readability vs `structuredContent`, JSON parseability, consistent ISO-8601 dates, and actionable next-step hints.

## MCP DX `/10` Scoring Rubric

- **9-10**: Clean Streamable HTTP + OAuth 2.1 discovery; compact `tools/list` (`< 8k` tokens); `100%` first-try tool routing on `flash_lite`; full tool annotations; zero P0 security/schema bugs; crisp `isError` recovery hints.
- **7-8**: Reliable E2E MCP workflows; zero P0s; moderate token budget or minor annotation/schema gaps.
- **5-6**: Works after retries/guesses; bloated `tools/list` (`> 15k` tokens), missing annotations, manifest drift, or a contained P0.
- **3-4**: Frequent tool-routing failures, broken OAuth/handshake discovery, invalid schemas, or unguarded security issues.
- **1-2**: Unusable by an external MCP client without insider knowledge.
