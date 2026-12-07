---
name: blind-sdk-eval
description: Audit published or pre-release SDKs (TypeScript/JavaScript on npm, Python on PyPI, or local package tarballs) with a deterministic packaging/typing/OpenAPI-drift probe and a panel of blind cold-start multi-model agents that receive only the package install, README, and public type definitions (zero server/repo access). Tests ESM + CJS strict TypeScript imports, Python 3 typing (`py.typed`), unauthenticated public calls, live CRUD + error classes, webhook signature verification helpers, secret redaction in `repr`/errors, and OpenAPI endpoint coverage drift, then tears down with zero residue. Triggers on "blind sdk eval", "test the sdk blind", "audit sdk", "battle test sdk", "sdk dx", "tester le sdk", "auditer le sdk".
compatibility: Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity) against TypeScript/JS and Python SDK packages. Ships a zero-dependency Python 3 packaging/OpenAPI-parity probe, sandbox, teardown, and summary script (`scripts/sdk_probe.py`).
metadata: {"version":"1.0.0","emoji":"package","requires":{"bins":["python3"]}}
---

# Blind SDK Eval

Audit your TypeScript and Python SDKs the way an external developer actually experiences them: **cold install from package/tarball + README + exported types only**, zero internal codebase access.

## Hard Rules (Non-Negotiable)

1. **Strict blindness**: Subagents MUST NOT read the backend API repo or internal SDK source tests. They install a packed tarball / wheel (or published registry package) into an isolated `/tmp/...` project and rely strictly on `README.md`, `.d.ts` / type stubs, and live runtime errors.
2. **Real compile + real runtime**: TypeScript agents must run `tsc --noEmit` with `"strict": true` AND execute live calls in both ESM (`"type": "module"`) and CJS (`require(...)`) if supported. Python agents must install into a fresh `venv` and execute real calls.
3. **Zero spend / zero mutation leakage**: Use a scoped zero-spend test token (no buy/transfer/billing/email-send scopes). Delete every test resource created before finishing.
4. **Secret hygiene**: Provision secrets only via `scripts/sdk_probe.py init` (`0600` `.env.local`), never print tokens in stdout/reports, and run `teardown` + revoke temporary tokens immediately after the panel finishes.

## Workflow

### Step 1 - Deterministic Packaging, Typing & OpenAPI Drift Probe

Run the bundled zero-dependency probe before launching agents:

```bash
python3 scripts/sdk_probe.py probe \
  --ts-dir /path/to/sdk/ts \
  --py-dir /path/to/sdk/python \
  --openapi https://api.example.com/.well-known/openapi.json \
  --out /tmp/blind_sdk_run1/probe.json
```

This audits:
- **TypeScript/JS**: `exports` map, `main`/`module`/`types`, `files` allowlist, `.d.ts` presence, ESM vs CJS declaration hygiene, runtime dependency count, `repository.url`, README code blocks.
- **Python**: `pyproject.toml` metadata, `py.typed` (PEP 561), public classes/methods via AST (no code execution), secret leakage heuristics in `__repr__`/`__str__`, runtime dependencies.
- **OpenAPI parity**: exact diff between live OpenAPI paths and paths referenced in the TS and Python SDKs (missing endpoints, stale/dead SDK paths that no longer exist in OpenAPI, TS vs Python parity gaps).

### Step 2 - Provision Isolated Sandboxes

```bash
export TARGET_SDK_TOKEN="..."
python3 scripts/sdk_probe.py init \
  --out /tmp/blind_sdk_run1 \
  --tag blind_sdk_r1 \
  --personas ts-cold-starter,py-cold-starter,contract-security-architect \
  --env-var MY_API_KEY \
  --secret-env TARGET_SDK_TOKEN
```

### Step 3 - Launch the Blind Multi-Model Panel (In Parallel)

Read [references/personas.md](references/personas.md) for the exact persona prompts and `REPORT.json` schema. Spawn 3-4 subagents in parallel:
- **TypeScript Strict Cold-Starter (`flash_lite`)**: installs the TS SDK tarball into fresh ESM & CJS projects with `strict: true`, compiles & runs README quickstart + real CRUD + error handling.
- **Python Cold-Starter (`flash`)**: installs the Python SDK in a fresh `venv`, runs README quickstart + real CRUD + error classes + unauthenticated public calls + type-check/IDE introspection.
- **Contract, Parity & Security Architect (`pro` / `inherit`)**: audits TS vs Python parity, live response shape vs exported types, missing high-value helpers (e.g. webhook signature verification, retries/timeouts, pagination), and secret hygiene in `repr()` / error objects / stack traces.

### Step 4 - Teardown, Revoke & Summarize

```bash
python3 scripts/sdk_probe.py teardown \
  --out /tmp/blind_sdk_run1 \
  --keep-reports

python3 scripts/sdk_probe.py summarize \
  --out /tmp/blind_sdk_run1 \
  --probe /tmp/blind_sdk_run1/probe.json \
  --report /tmp/blind_sdk_run1/SUMMARY.md
```

Verify `"ok": true` and `"residualSecretFiles": []`, and revoke the temporary API token.

### Step 5 - Fix & Round 2 Verification

Fix P0 -> P1 -> P2 findings across the SDKs (types, packaging, parity, error classes, helpers, docs), add unit & package-smoke tests, rebuild, and re-run `probe` + verification.
