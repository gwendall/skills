---
name: blind-sdk-eval
description: "[Coming soon] Placeholder roadmap for blind cold-start multi-model evaluation of published SDKs (npm, PyPI, Go, Rust) using only the package registry README and public types."
metadata: {"version":"0.1.0","status":"coming-soon"}
---

# Blind SDK Eval (Coming Soon)

> **Status: Coming soon.** Planned sibling to `blind-api-eval` and `blind-mcp-eval`.

## Planned Scope

Install a published SDK cold from its public package registry (`npm`, `PyPI`, etc.) inside an empty `/tmp` project with **only the registry README and exported types** (zero internal source repo).

### Planned Personas & Failure Modes
1. **TypeScript Strict Cold-Starter (`flash_lite`)** - `npm install <pkg>` in both ESM (`"type": "module"`) and CJS projects with `strict: true`; catches broken `exports`, missing `.d.ts`, peer dep mismatches, and OpenAPI-to-TS codegen bugs.
2. **Python Stdlib & PyPI Builder (`flash`)** - `pip install <pkg>` in a clean `venv` across Python 3.11+; catches WAF blocks on default `User-Agent`, missing `py.typed`, broken nullable typing, and sync/async pitfalls.
3. **Unauthenticated & Public-Endpoint User (`flash`)** - instantiates the SDK with no API key for public endpoints and verifies clean error classes, retries, and rate-limit metadata.
4. **Webhook & Crypto Verifier (`pro`)** - tests SDK webhook signature helpers against valid, tampered, stale, oversized-key, and raw-body edge cases.
5. **Ergonomics & Drift Auditor (`inherit`)** - compares SDK methods and response types against the live OpenAPI spec and live responses to catch missing operations, dead endpoints, or undocumented params.
