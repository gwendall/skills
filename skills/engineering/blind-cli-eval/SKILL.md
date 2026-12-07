---
name: blind-cli-eval
description: Audit any agent-facing or developer CLI (`npm`, Homebrew, Cargo, Go, Python, standalone binary) with a deterministic non-TTY/help/exit-code probe and a panel of blind multi-model agents that receive only the binary and `--help` (zero web docs, zero source access). Tests `--help` discoverability, non-TTY execution (`stdin=/dev/null`, `CI=true`), `--json` stdout purity vs stderr, exit codes, `NO_COLOR`, composable `jq` pipelines, config/keychain permissions (`0600`), destructive confirmation guards, and secret hygiene, then tears down with zero residue. Triggers on "blind cli eval", "test the cli blind", "audit cli", "battle test cli", "cli dx", "tester le cli", "auditer le cli".
compatibility: Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity) against any installed or local CLI binary. Ships a zero-dependency Python 3 probe, sandbox, teardown, and summary script (`scripts/cli_probe.py`).
metadata: {"version":"1.0.0","emoji":"terminal","requires":{"bins":["python3"]}}
---

# Blind CLI Eval

Audit a CLI the way an external coding agent or CI script actually experiences it: **binary + `--help` only**, no repository access, no web docs, closed stdin, piped stdout.

## Hard Rules (Non-Negotiable)

1. **Strict blindness**: Subagents MUST NOT read the target CLI's source repo, tests, or internal docs. They only run the target binary (or an isolated packed tarball/install) inside their own `/tmp/...` sandbox.
2. **Non-TTY first**: Every automated check and agent workflow must verify non-interactive behavior (`</dev/null`, `CI=true`, `NO_COLOR=1`). Interactive prompts that hang when stdin is closed are P0/P1 agent blockers.
3. **Zero spend / zero mutation leakage**: Use a scoped zero-spend test token (no buy/transfer/billing/send scopes). Any test resource created during the run must be uniquely tagged and deleted before teardown.
4. **Secret hygiene**: Write secrets only via `scripts/cli_probe.py init` (`0600` `.env.local` or isolated `HOME` inside the sandbox). Never pass API keys in argv flags, never commit them, never print them, and run `teardown` + revoke temporary tokens immediately after the panel finishes.
5. **Multi-model panel**: Mix a fast/literal model (`flash_lite`), a mid-tier scripter (`flash`), and a strong reasoning/security model (`inherit` / `pro`).

## Workflow

### Step 1 - Deterministic CLI Pre-Flight Probe

Run the bundled zero-dependency probe before launching agents:

```bash
python3 scripts/cli_probe.py probe \
  --cmd "my-cli" \
  --out /tmp/blind_cli_run1/probe.json
```

This checks `--version`, crawls the `--help` subcommand tree with `stdin=DEVNULL` and `NO_COLOR=1`, detects interactive hangs, measures `--help` token footprint, verifies `--json` flag coverage, checks non-zero exit codes on invalid subcommands/flags, and detects ANSI escape leakage on piped stdout.

### Step 2 - Provision Isolated Sandboxes

Export a disposable scoped test token (never echo it) and initialize per-persona sandboxes with isolated `HOME` / `.env.local`:

```bash
export TARGET_CLI_TOKEN="..."
python3 scripts/cli_probe.py init \
  --out /tmp/blind_cli_run1 \
  --tag blind_cli_r1 \
  --personas literal-flag-runner,nontty-scripter,pipeline-builder,security-auditor \
  --env-var MY_CLI_API_KEY \
  --secret-env TARGET_CLI_TOKEN
```

### Step 3 - Launch the Blind Multi-Model Panel (In Parallel)

Read [references/personas.md](references/personas.md) for the exact persona prompts and `REPORT.json` schema. Spawn 3-4 subagents in parallel:
- **Literal Flag-Runner (`flash_lite`)**: discovers everything strictly from `--help`, executes core read + CRUD workflows.
- **Non-TTY Automation Scripter (`flash`)**: runs every command with `</dev/null`, `CI=true`, `NO_COLOR=1`, `--json`; checks stdout purity (`jq`), stderr separation, and exit codes.
- **CLI Security & Secret-Hygiene Auditor (`pro` / `inherit`)**: audits config file modes (`0600`), secret redaction in error/debug output, argument injection / path traversal, scope denial UX, and spend/destructive guardrails (`--yes`, `--max-price`, `--dry-run`).

### Step 4 - Teardown, Revoke & Summarize

Immediately after the panel completes:

```bash
python3 scripts/cli_probe.py teardown \
  --out /tmp/blind_cli_run1 \
  --keep-reports
```

Verify `"ok": true` and `"residualSecretFiles": []`, revoke the temporary API token, then generate the ranked Markdown report:

```bash
python3 scripts/cli_probe.py summarize \
  --out /tmp/blind_cli_run1 \
  --probe /tmp/blind_cli_run1/probe.json \
  --report /tmp/blind_cli_run1/SUMMARY.md
```

### Step 5 - Fix & Round 2 Verification

Fix P0 -> P1 -> P2 findings with regression tests, rebuild/repack the CLI, and re-run `probe` + a verification panel to prove the before/after delta.
