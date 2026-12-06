---
name: blind-mcp-eval
description: Audit a live MCP (Model Context Protocol) server with a panel of blind multi-model agents and an automated protocol/schema/token-budget probe. Tests Streamable HTTP or stdio handshakes, OAuth 2.1 / DCR discovery, `tools/list` context-window cost, tool-routing accuracy across weak and strong models with zero external docs, tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`), `isError` recovery, scope/enumeration security, and prompt-injection resilience, then cleans up with zero residue. Triggers on "blind mcp eval", "test mcp server", "audit mcp", "battle test mcp", "mcp dx", "tester le serveur mcp", "auditer mcp".
compatibility: Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity) against any Streamable HTTP or stdio MCP server. Ships a zero-dependency Python 3 probe, sandbox, teardown, and summary script (`scripts/mcp_probe.py`).
metadata: {"version":"1.0.0","openclaw":{"requires":{"bins":["python3"]},"emoji":"plug"}}
---

# Blind MCP Eval - Multi-Model Battle-Testing for MCP Servers

An MCP server fails differently from a REST API. In REST, an agent reads docs and writes code. In **MCP**, the server's `tools/list` schema is injected straight into the LLM's context window. A server that passes unit tests can still burn 25k tokens before turn 1, cause lightweight models to pick the wrong tool, break OAuth 2.1 discovery, omit `destructiveHint`, or leak state across scopes.

Run the loop in order. **Never let blind agents read the server's source code, git history, or internal logs** - and for the Literal Tool-Caller persona, **do not even give `skill.md` or web docs** so you test whether `tools/list` alone is self-sufficient.

## 1. Define target MCP surface and run tag

Collect the public MCP entrypoints:
- MCP endpoint URL (e.g. `https://example.com/mcp`) or `stdio` launch command
- Origin for well-known discovery (`/.well-known/mcp.json`, `/.well-known/oauth-protected-resource`, `/.well-known/oauth-authorization-server`)
- Auth strategy: **unauthenticated probe** + either disposable accounts (Mode A) or a short-lived **scoped zero-spend token** with baseline snapshot (Mode B, excluding spending, destructive writes, and secret-reading scopes)
- Generate a unique `runTag` (e.g. `blind_mcp_<8-char-hex>`).

## 2. Run the automated MCP protocol, schema & token-budget probe

Before launching agents, run `scripts/mcp_probe.py probe` against the target MCP server (once unauthenticated to test discovery/401 `WWW-Authenticate` metadata, and once with the scoped token to inspect the live tool catalog):

```bash
# Unauthenticated discovery & OAuth 2.1 / 401 WWW-Authenticate probe
python3 scripts/mcp_probe.py probe \
  --url "https://example.com/mcp" \
  --out "/tmp/${RUN_TAG}/probe-unauth.json"

# Authenticated Streamable HTTP probe (initialize, tools/list, resources/list, prompts/list)
python3 scripts/mcp_probe.py probe \
  --url "https://example.com/mcp" \
  --token-env TARGET_MCP_TOKEN \
  --out "/tmp/${RUN_TAG}/probe-auth.json"
```

This automatically measures:
- Well-known discovery (`/.well-known/mcp.json`, OAuth 2.1 protected resource & auth server metadata)
- Streamable HTTP JSON & SSE handshake (`initialize`, protocol version, `Mcp-Session-Id`)
- **Context-window token budget** of `tools/list` (total estimated tokens + top 10 heaviest tools)
- **Tool annotation coverage** (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`)
- **JSON Schema hygiene** (missing `type`/`description`, invalid `required`, legacy OpenAPI 3.0 `nullable: true`)
- **Tool-routing collision risk** (pairs of tools with high name/description lexical overlap)

## 3. Provision isolated `/tmp` sandboxes

Initialize 5 isolated sandboxes with `0600` `.env.local` files (never echoing secrets to stdout):

```bash
python3 scripts/mcp_probe.py init \
  --out "/tmp/${RUN_TAG}" \
  --tag "$RUN_TAG" \
  --personas literal-tool-caller,protocol-oauth-dev,schema-budget-architect,security-mcp-auditor,workflow-builder \
  --env-var MCP_TOKEN \
  --secret-env TARGET_MCP_TOKEN \
  --no-auth-personas protocol-oauth-dev
```

## 4. Launch 5 blind MCP personas in parallel

Spawn 5 isolated subagents locked to `/tmp/<runTag>/<persona>` with **zero access to the source repository** (see `references/personas.md`):

1. **Literal Tool-Caller (lightest model, `flash_lite` / Haiku)** - given **ONLY** the MCP endpoint + token (NO `skill.md`, NO web docs). Must complete 5 realistic natural-language user tasks purely from `tools/list` descriptions and recover from any `isError: true` response. Directly measures **tool-routing accuracy** and schema self-sufficiency.
2. **Protocol & OAuth Handshake Dev (mid model, `flash` / Sonnet, unauthenticated first)** - tests MCP Streamable HTTP spec compliance: `401` `WWW-Authenticate` `resource_metadata`, OAuth 2.1 / DCR metadata, `/.well-known/mcp.json` parity, `Accept` header handling (`application/json` vs `text/event-stream`), `Mcp-Session-Id`, malformed JSON-RPC, and unsupported methods.
3. **Schema & Context-Budget Architect (default model, `inherit`)** - inspects `probe-auth.json` + live `tools/list`, `resources/list`, and `prompts/list`; audits context-window bloat, overlapping/redundant tools, missing annotations, schema/wire drift vs `/.well-known/mcp.json`, and pagination/truncation behavior on large outputs.
4. **Security & Injection Auditor (strongest model, `pro` / Opus)** - tests scope boundaries on MCP tool calls (must return scope error **before** DB lookup to prevent `404` enumeration oracles), destructive tools lacking `destructiveHint` or confirmation guards, path traversal / SSRF / malformed arguments, secret leakage in error payloads, and untrusted output framing against indirect prompt injection.
5. **Real Workflow Builder (mid model, `flash` / Sonnet)** - executes a real multi-step E2E workflow purely through MCP tool calls (discover -> inspect -> safe reversible write -> readback -> delete/cleanup), checking response structure (`content` vs `structuredContent`), idempotency, and error hints.

Each persona writes `/tmp/<runTag>/<persona>/REPORT.json` (zero raw secrets).

## 5. Clean up immediately and prove zero residue

Before inspecting internal code or making edits:
1. Revoke any temporary token / disposable accounts and verify remote state matches baseline (including status transitions on pre-existing resources).
2. Wipe local secret files while keeping sanitized reports and probe JSONs:
   ```bash
   python3 scripts/mcp_probe.py teardown --out "/tmp/${RUN_TAG}" --keep-reports
   ```
3. Confirm `residualSecretFiles: []` and zero leftover remote entities.

## 6. Consolidate, verify in code, fix, and run Round 2

Generate the combined MCP scorecard and redacted findings draft:
```bash
python3 scripts/mcp_probe.py summarize \
  --out "/tmp/${RUN_TAG}" \
  --probe "/tmp/${RUN_TAG}/probe-auth.json" \
  --report "/tmp/${RUN_TAG}/summary.md"
```

Then (and only then) inspect internal server code to verify each finding, fix all P0/P1 issues with regression tests, deploy, and run Round 2 for a clean before/after delta (`references/report-template.md`).

## Guardrails

- **Never leak raw tokens** (`sk_live_`, `whsec_`, Bearer tokens, OAuth client secrets) in prompts, reports, commits, or chat output.
- **Never give the Literal Tool-Caller web docs or `skill.md`** - its whole job is proving whether `tools/list` works standalone.
- **Never invoke irreversible or paid MCP tools** during evaluation; enforce spend/write bounds at the token level, not only in prompts.
- **Always run cleanup in a `finally` mindset**, even if a persona fails mid-run.

## References & Scripts

- `scripts/mcp_probe.py` - zero-dependency Python 3 MCP Streamable HTTP & well-known probe, sandbox `init`, secret-wiping `teardown`, and `summarize` generator.
- `references/personas.md` - the 5 MCP personas, model tier mapping, prompt template, `REPORT.json` schema, and MCP DX `/10` rubric.
- `references/mcp-checklist.md` - protocol, OAuth 2.1, token-budget thresholds, annotation, schema, and security checklist.
- `references/report-template.md` - Round 1 baseline and Round 2 delta templates with MCP-specific metrics.
