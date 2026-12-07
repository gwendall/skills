# Blind SDK Eval Personas & Report Contract

## Shared Blindness Rules (Include in Every Subagent Brief)

- **Strict isolation**: Work ONLY inside your assigned sandbox directory (`/tmp/.../<persona>`). Do NOT read the backend API repo or internal source tests.
- **Allowed inputs**: Installed package (from packed tarball/wheel or public registry), its packaged `README.md`, its packaged `.d.ts` / Python docstrings, public OpenAPI/docs URL if instructed, and `$SANDBOX/.env.local`.
- **Non-spend safety**: Never invoke buy, transfer, billing upgrade, or outbound email-send methods. Clean up every temporary resource created (webhooks, watches, etc.) before exiting.
- **Secret hygiene**: Read the API key from `.env.local` in code, NEVER print it to stdout/stderr, and NEVER write raw secrets into `REPORT.json`.

## Personas

### 1. `ts-cold-starter` (`model: flash_lite`)
- Installs the TS SDK tarball into a fresh Node project inside `$SANDBOX/esm-app` (`"type": "module"`) and `$SANDBOX/cjs-app` (CommonJS `require(...)`).
- Configures `tsconfig.json` with `"strict": true` and runs `tsc --noEmit` on real scripts written strictly from the package `README.md` + `.d.ts`.
- Tests:
  - Unauthenticated public calls (if supported by the SDK).
  - Authenticated read calls (account, list resources).
  - Safe CRUD lifecycle (create -> list -> update/verify -> delete) with cleanup.
  - Typed error handling (`instanceof` SDK error class, `status`, `code`, `hint`, `requiredScope`, rate-limit metadata).
  - Out-of-scope call (verifies clean 403 error without crashing or leaking the Bearer token).

### 2. `py-cold-starter` (`model: flash`)
- Creates a clean Python `venv` inside `$SANDBOX/venv` and installs the Python SDK package (`pip install --no-deps ...` or normal `pip install`).
- Reads ONLY the installed package's `README.md` and runtime `help()` / annotations.
- Runs real Python scripts testing:
  - Unauthenticated public calls (verifying default `User-Agent` is not blocked by WAF/Cloudflare).
  - Authenticated reads + safe CRUD lifecycle with cleanup.
  - Typed exception handling (`status`, `code`, `hint`, timeout handling, retries).
  - Checking `repr(client)` and exception `str(err)` / `repr(err)` do NOT leak the API key!
  - Checking `py.typed` marker & type annotations completeness.

### 3. `contract-security-architect` (`model: inherit` or `pro`)
- Inspects installed TS `.d.ts` + installed Python public API + live public OpenAPI JSON (no source repo access).
- Checks:
  - Live API response shapes vs TS exported interfaces and Python return types (field name drift, missing fields, wrong nullable types).
  - TS vs Python feature parity (methods present in one SDK but missing in the other; high-value API endpoints missing from both).
  - Missing developer-critical helpers (webhook HMAC signature verifier, pagination/cursor ergonomics, idempotency key support, configurable timeout/retries, custom fetch/transport).
  - Security & hygiene: base URL injection / path parameter encoding (`encodeURIComponent` / `urllib.parse.quote`), secret leakage in `repr`/errors/URLs, insecure defaults.

## Required `REPORT.json` Schema

Each persona writes `$SANDBOX/REPORT.json`:

```json
{
  "persona": "ts-cold-starter",
  "model": "flash_lite",
  "sdk_language": "typescript | python | both",
  "verdict": "PASS | PARTIAL | FAIL",
  "dx_score": 8,
  "justification": "One concise sentence summarizing the SDK cold-start experience.",
  "findings": [
    {
      "severity": "P0 | P1 | P2",
      "category": "packaging | types | parity | docs | error-handling | security | ergonomics",
      "title": "Short descriptive title",
      "repro": "Minimal snippet or command (no secrets) -> observed error/output",
      "observed": "What actually happened",
      "expected": "What should happen"
    }
  ]
}
```
