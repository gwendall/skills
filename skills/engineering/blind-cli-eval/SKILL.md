---
name: blind-cli-eval
description: "[Coming soon] Placeholder roadmap for blind multi-model evaluation of agent-facing CLIs (`--help`-only discovery, non-TTY execution, `--json` contracts, exit codes, and secret hygiene)."
metadata: {"version":"0.1.0","status":"coming-soon"}
---

# Blind CLI Eval (Coming Soon)

> **Status: Coming soon.** Planned sibling to `blind-api-eval` and `blind-mcp-eval`.

## Planned Scope

Audit any published CLI (`npm`, Homebrew, standalone binary) using blind multi-model agents that receive **only the binary and `--help`** (zero web docs, zero source code).

### Planned Personas & Failure Modes
1. **Literal Flag-Runner (`flash_lite`)** - discovers commands purely from `--help`; catches misleading help text, undocumented required flags, and broken examples.
2. **Non-TTY Automation Scripter (`flash`)** - runs every command with stdin closed (`</dev/null`), `CI=true`, and `--json`; catches interactive prompts that hang agents, ANSI/spinner pollution on stdout, and exit code `0` on failure.
3. **Composable Pipeline Builder (`inherit`)** - chains multi-command workflows via pipes + `jq`; verifies idempotency, pagination flags, and consistent JSON schemas across subcommands.
4. **CLI Security & Secret-Hygiene Auditor (`pro`)** - verifies config file permissions (`0600`), keychain migration, zero secrets in argv/stdout/stderr/crash logs, and safe confirmation guards on destructive flags.
5. **Cross-Platform Cold-Start Installer (`flash`)** - installs from scratch in an empty `/tmp` sandbox and tests upgrade/version checks, offline/network errors, and teardown.
