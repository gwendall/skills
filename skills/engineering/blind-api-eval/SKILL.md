---
name: blind-api-eval
description: Audit a live API, SDK, MCP server, or public docs (`skill.md`, `llms.txt`, OpenAPI) with a panel of blind external coding agents across different models and developer personas. Provisions isolated disposable credentials or zero-spend scoped tokens, runs parallel cold-start integrations with zero codebase access, aggregates P0/P1/P2 findings and DX scores, drives a fix-and-deploy loop, re-runs Round 2 for a before/after delta, and verifies zero residue after cleanup. Use whenever you want to dogfood or stress-test a public API, docs, onboarding flow, SDKs, billing/error envelopes, or security posture from a real outsider's perspective. Triggers on "blind eval", "blind agents", "external developer test", "test the API blind", "dogfood the docs", "audit skill.md", "audit OpenAPI DX", "agents aveugles", "tester l'API à l'aveugle".
compatibility: Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity) against any HTTP, SSE, WebSocket, or MCP API. Ships a zero-dependency Python 3 sandbox/teardown/summary harness (`scripts/harness.py`).
metadata: {"version":"1.1.0","openclaw":{"requires":{"bins":["python3"]},"emoji":"detective"}}
---

# Blind API Eval - Outside-In Dogfooding with Multi-Model Agents

Authors are blind to their own docs. Unit tests verify what you thought to check; **blind external agents** verify what an outsider actually hits when reading only your public docs (`skill.md`, `llms.txt`, `/docs`, `/pricing`, OpenAPI, MCP manifests) and talking to your real API.

Run the loop in order. **Never let a blind agent read the codebase, git history, or server logs** - one peek ruins the signal.

## 1. Define the public surface and run tag

Collect the exact public entrypoints an outside developer sees:
- Base API URL (e.g. `https://api.example.com`)
- Public discovery & docs URLs (`skill.md`, `llms.txt`, `/docs`, `/pricing`, OpenAPI JSON, `/.well-known/mcp.json`, published npm/PyPI SDK names)
- Auth model (account key vs scoped token, spend/credit gating, public no-auth endpoints)
- Generate one unique `runTag` (e.g. `blind_<8-char-hex>`) that prefixes **every** synthetic account, resource, and temp folder created during the run.

**Done when**: public URLs are verified reachable (`200`), and `runTag` is fixed.

## 2. Provision isolated credentials and sandboxes

Choose the provisioning mode that matches your access to the target environment (see `references/harness-contract.md`):
- **Mode A (Disposable accounts, preferred when you control staging/backend)**: provision 5 isolated accounts tagged with `runTag` - mix funded accounts (small balance + low daily cap) and `$0` cold-start accounts so credit exhaustion (`402`), starter grants, and onboarding hints are exercised for real.
- **Mode B (Scoped zero-spend token + baseline snapshot, for live APIs without admin DB scripts)**: mint a short-lived (e.g. 1h), narrowly scoped token that excludes spending, destructive writes, and secret-reading scopes, snapshot pre-existing mutable resources (IDs **and** statuses), and pair it with at least one **unauthenticated** persona for the public surface.

Initialize the isolated `/tmp/<runTag>/<persona>` sandboxes and `0600` `.env.local` files via the bundled helper:
```bash
python3 scripts/harness.py init \
  --out "/tmp/${RUN_TAG}" \
  --tag "$RUN_TAG" \
  --personas vibe-coder,cold-start-python,prod-architect,security-auditor,dx-critic \
  --env-var API_KEY \
  --secret-env TARGET_API_KEY \
  --no-auth-personas dx-critic
```

**Done when**: working credentials exist in `0600` files inside isolated `/tmp` sandboxes, with zero secrets printed to stdout, logs, or reports.

## 3. Launch 5 blind agents in parallel

Spawn 5 isolated subagents (each locked to its own empty `/tmp/<runTag>/<persona>` directory) with **web/HTTP + local script execution only** and zero access to internal repositories or host credential files.

Use the **5 orthogonal personas and model tiers** in `references/personas.md`:
1. **Vibe-coder (lightest/fastest model)** - follows docs literally; breaks immediately on copy-paste typos, wrong query params, missing quickstart steps, and ambiguous fields that stronger models silently guess around.
2. **Cold-start non-JS dev (mid model, Python stdlib, `$0` or zero-spend)** - tests `402`/onboarding hints, Python `urllib` WAF/User-Agent handling, webhook HMAC verification from docs alone, and any published Python SDK.
3. **Production architect (strongest model)** - builds a multi-feature E2E integration (published JS/TS SDK, webhooks, MCP/tools, pagination, date/schema consistency, billing/usage reconciliation); catches deep logic bugs.
4. **Security & edge-case auditor (mid/strong model)** - probes auth-before-validation (`401` vs `400`), authz-before-DB-lookup (`403` vs `404` enumeration oracles), RFC 6750 case-insensitive `Bearer`, `WWW-Authenticate` and `X-RateLimit-*` on errors, SSRF/XSS, path traversal, scope boundaries, key rotation, and OpenAPI 3.1 hygiene.
5. **Indie founder / DX & discovery critic (default model, unauthenticated or `$0`)** - audits the no-auth public surface first, then cross-checks landing, pricing, `llms.txt`, `skill.md`, `/docs`, OpenAPI, and MCP manifests against live responses; catches drift, broken `$ref`s, missing lifecycle endpoints, and context bloat.

Give each agent ONLY: its persona mission, the public doc URLs, its sandbox path (which holds `.env.local` if authenticated), and instructions to write a sanitized `REPORT.json` (and optional `REPORT.md`).

**Done when**: all 5 agents return structured reports containing E2E verdict, DX score (`/10`), reproducible evidence (sanitized request, status, raw response, expected vs observed), and prioritized findings (`P0`/`P1`/`P2`).

## 4. Clean up immediately and prove zero residue

**Before** inspecting internal source code or editing fixes, tear down every synthetic artifact from `runTag`:
1. Revoke disposable keys/tokens, delete created remote resources, restore any pre-existing resource whose **status** changed during probing (e.g. a cancelled item reactivated), and purge synthetic accounts/ledger rows (Mode A).
2. Wipe local secrets and temp artifacts while optionally preserving sanitized reports:
   ```bash
   python3 scripts/harness.py teardown --out "/tmp/${RUN_TAG}" --keep-reports
   ```
3. Run an independent **read-only** audit proving **zero residue** (`0` matching accounts/keys/resources, baseline state restored).

Never leave synthetic test accounts or keys alive while working on fixes.

**Done when**: cleanup exits 0, local secret files are gone, and the read-only audit confirms 0 residual records for `runTag`.

## 5. Consolidate findings, verify in code, and rank ruthlessly

Generate the raw scoreboard and deduplicated findings draft:
```bash
python3 scripts/harness.py summarize --out "/tmp/${RUN_TAG}" --report "/tmp/${RUN_TAG}/summary.md"
```

Now (and only now) the orchestrator may inspect internal source code to verify every finding, eliminate false positives, and rank using `references/report-template.md`:
- Deduplicate issues hit by multiple personas (cross-persona hits rank highest).
- Classify strictly:
  - **P0**: data/billing corruption, security flaw (SSRF/XSS/scope leak/enumeration oracle), silent deadlock, auth-after-validation leak, broken core endpoint, or non-JSON error envelope.
  - **P1**: doc-vs-wire mismatch, OpenAPI 3.1/SDK drift, missing lifecycle endpoint (`DELETE`, secret rotation, immediate revoke), undocumented webhook signature spec, opaque `402`/onboarding friction.
  - **P2**: polish, extra language examples, OpenAPI tag hygiene, navigation order, context bloat.
- Compute the baseline average DX score (`/10`).

**Done when**: every finding has a verified reproducer, severity, owning layer (API / OpenAPI / SDK / MCP / Docs), and a single consolidated report exists.

## 6. Fix, deploy, and run Round 2 (closed loop)

A blind eval only pays off when you prove the fixes work from the outside:
1. Fix all P0 and P1 findings with regression tests covering every bug found.
2. Merge and deploy to the same live environment.
3. Generate a fresh `runTag`, re-provision clean credentials, and re-run the **exact same 5-persona matrix** blind.
4. Clean up Round 2 and run the zero-residue audit again.
5. Publish the **Round 1 vs Round 2 comparison table** (pass rate, P0/P1 count, per-persona DX score delta, remaining P2s).

**Done when**: Round 2 confirms 0 open P0s, measurable DX score lift, and 0 synthetic residue in the target environment.

## Guardrails

- **Never print raw secrets** (`sk_live_`, `whsec_`, `pat_`, Bearer tokens, provider keys) in prompts saved to artifacts, markdown reports, commits, or chat replies. Pass secrets only via `0600` sandbox `.env.local` files or ephemeral invocation, and redact prefixes in reports.
- **Never point a blind agent at local source files** or give internal route names, table names, or implementation hints.
- **Always bound spend** (zero-spend scopes or low balance + low daily cap) so a runaway loop cannot spend real money.
- **Always run cleanup even on partial/failed runs** (treat cleanup as `finally`).

## References & Scripts

- `scripts/harness.py` - zero-dependency Python 3 helper for sandbox `init`, secret-wiping `teardown`, and `summarize` scorecards.
- `references/personas.md` - the 5 orthogonal personas, model tier mapping, auth/balance split, subagent prompt template, `REPORT.json` schema, and DX `/10` rubric.
- `references/harness-contract.md` - exact contract for Mode A (disposable accounts) and Mode B (scoped zero-spend token + snapshot/diff) provisioning, cleanup, and zero-residue audits.
- `references/report-template.md` - markdown templates for the Round 1 baseline report and the Round 1 vs Round 2 delta report.
