# MCP Server Battle-Test Checklist

Reference rubric for evaluating MCP servers (Streamable HTTP and stdio) from an outside agent's perspective.

## 1. Protocol & Transport (MCP Streamable HTTP)

- `POST /mcp` accepts `Accept: application/json, text/event-stream` and responds cleanly with either `application/json` or `text/event-stream`.
- `initialize` returns valid `protocolVersion`, `capabilities`, and `serverInfo` (`name`, `version`).
- `notifications/initialized` is accepted without error (`202` or `204` or empty body, never `500`).
- `tools/list`, `resources/list`, and `prompts/list` behave cleanly (return empty lists or standard `-32601 Method not found` if unsupported, never `500`).
- Invalid JSON returns `-32700 Parse error`; unknown tool returns `-32602 Invalid params` or `isError: true` with a helpful hint naming similar tools.
- `Mcp-Session-Id` (if stateful) is documented and enforced consistently; stateless servers accept tool calls cleanly without requiring fragile session affinity.

## 2. Discovery & OAuth 2.1 / DCR

- Unauthenticated `POST /mcp` (on auth-required servers) returns `401` with `WWW-Authenticate: Bearer ... resource_metadata="<url>"` per RFC 9728 / MCP Authorization spec.
- `/.well-known/oauth-protected-resource` (and path-specific `/.well-known/oauth-protected-resource/<mcp-path>`) returns valid JSON pointing to `authorization_servers` and `scopes_supported`.
- `/.well-known/oauth-authorization-server` exposes `authorization_endpoint`, `token_endpoint`, `registration_endpoint` (if DCR is enabled), `code_challenge_methods_supported` (`S256`), and valid scopes.
- `/.well-known/mcp.json` (if present) matches the live `tools/list` count, tool names, schemas, and auth endpoints.

## 3. Context-Window Token Budget (`tools/list`)

Heuristic: `estimated_tokens = len(json.dumps(tools)) / 4`.

| Rating | `tools/list` Size | Impact on Agents |
| --- | --- | --- |
| **Green** | `< 8,000` tokens | Lean; leaves full headroom for weak and strong models alike |
| **Yellow** | `8,000 - 15,000` tokens | Noticeable overhead on every turn; trim repetitive prose and consolidate overlapping tools |
| **Red** | `> 15,000` tokens | Severe context tax and higher tool-routing error rate on lightweight models; consider toolsets, dynamic loading, or concise schemas |

## 4. Tool Annotations & Schema Hygiene

- Every tool declares MCP `annotations`:
  - `readOnlyHint`: `true` on pure reads, `false` on mutations
  - `destructiveHint`: `true` on deletes, revocations, irreversible sends, or payments
  - `idempotentHint`: `true` on safe retries (`PUT`, `GET`, idempotent ops)
  - `openWorldHint`: `true` when interacting with external systems/internet
- Every `inputSchema` has `type: "object"`, explicit `properties`, clear `description` on every parameter, valid `required` array (every required key exists in `properties`), and zero legacy OpenAPI 3.0 `nullable: true`.
- Overlapping tools (e.g. `search_x` vs `list_x` vs `check_x`) explicitly state **when to use this tool vs its sibling** in the first sentence of `description`.

## 5. Error Ergonomics & Security

- Recoverable tool errors return `{ isError: true, content: [...] }` with machine-readable `code`, `required_scope` (if authz), and an actionable recovery `hint`.
- Scope checks run **before** DB lookups and input validation so unauthorized tokens never get `404` existence oracles.
- Case-insensitive `Bearer` parsing (RFC 6750) works identically on `/mcp` and REST.
- Paid or destructive tools enforce server-side caps/guards and never rely solely on prompt instructions.
- Tools returning external untrusted content (emails, web pages, WHOIS, user text) bound payload size and avoid leaking secrets or breaking JSON envelopes.
