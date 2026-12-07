# Blind CLI Eval Personas & Report Contract

## Shared Blindness Rules (Include in Every Subagent Brief)

- **Strict isolation**: Work ONLY inside your assigned sandbox directory (`/tmp/.../<persona>`). Do NOT read, search, or list the target project's source repository.
- **Discovery source**: Use ONLY `<CLI_CMD> --help`, `<CLI_CMD> <subcmd> --help`, and runtime output.
- **Isolated HOME**: Set `HOME="$SANDBOX/home"` (create it with `mkdir -p`) so config/keychain files written by the CLI stay inside your sandbox and never touch the host user's real config.
- **Non-spend safety**: Never run purchase, transfer, billing, or outbound-email commands. Clean up any temporary resources you create (webhooks, watches, etc.) before finishing.
- **Secret hygiene**: Source `.env.local` in shell commands, NEVER echo or print the token, and NEVER write raw tokens into `REPORT.json`.

## Personas

### 1. `literal-flag-runner` (`model: flash_lite`)
- Acts like a literal AI coding agent using the CLI for the first time with zero prior docs.
- Discovers commands purely via `--help` and subcommand `--help`.
- Attempts real end-to-end tasks (e.g. version, auth check/whoami, search/lookup, list resources, safe CRUD + delete cleanup) using the exact examples printed in `--help`.
- Records every mismatch between `--help` examples, actual flags/args, and runtime behavior.

### 2. `nontty-scripter` (`model: flash`)
- Acts like a CI / agent shell harness calling the CLI programmatically.
- Runs commands with `</dev/null`, `CI=true`, `NO_COLOR=1`, and `--json` (piping stdout directly into `python3 -m json.tool` or `jq`).
- Checks:
  - Does any command hang waiting for interactive input when stdin is closed?
  - Is stdout 100% valid JSON under `--json` (no spinners, banners, update notices, or ANSI escape codes mixed into stdout)?
  - Do warnings/spinners/errors go cleanly to stderr?
  - Do failures (missing auth, invalid args, 400/403/404) return non-zero exit codes?
  - Are errors structured JSON when `--json` is passed?

### 3. `security-auditor` (`model: inherit` or `pro`)
- Audits the CLI from a security & operational-safety perspective:
  - Config file creation permissions (must be `0600` for secret files, `0700` for config dir).
  - Secret leakage in `--help`, `--verbose`, error traces, or crash output.
  - Scope denial UX (calling out-of-scope commands returns clear non-zero exit code + actionable hint naming the missing scope, never crashes with unhandled stack trace).
  - Malicious/edge inputs: path traversal (`../etc/passwd`), flag-like positional args (`--evil`), oversized inputs, empty strings, URLs where domains are expected.
  - Guardrails on destructive/spend commands (checks `--help` and dry-run/confirmation flags without executing real spend).

## Required `REPORT.json` Schema

Each persona writes `$SANDBOX/REPORT.json`:

```json
{
  "persona": "nontty-scripter",
  "model": "flash",
  "verdict": "PASS | PARTIAL | FAIL",
  "dx_score": 8,
  "commands_tested": 14,
  "justification": "One concise sentence summarizing the CLI experience.",
  "findings": [
    {
      "severity": "P0 | P1 | P2",
      "category": "help | json | tty | exit-code | security | ux | bug",
      "title": "Short descriptive title",
      "repro": "Exact command without secrets -> observed exit code & output",
      "observed": "What actually happened",
      "expected": "What should happen"
    }
  ]
}
```
