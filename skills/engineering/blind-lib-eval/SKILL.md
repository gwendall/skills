---
name: blind-lib-eval
description: Adversarially battle-test any standalone library, developer tool, or open-source repository (sync engines, Git/filesystem tools, parsers, build tools, state engines, CLIs with programmatic APIs) using a deterministic repo/packaging/security/cross-OS probe and a panel of blind multi-model red-team agents. Tests sandbox escape & sabotage (path traversal, symlink escape, poisoning, option/shell injection, tampering), real-world edge workflows (intentional forks, concurrency, partial failure, crash recovery, cross-OS traps), and docs/FAQ truth vs reality, then tears down with zero residue. Triggers on "blind lib eval", "blind repo eval", "adversarial test library", "red team repo", "stress test library", "auditer la librairie", "tester la librairie".
compatibility: Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity) against any local repository, packed tarball, or wheel. Ships a zero-dependency Python 3 deterministic probe, sandbox, teardown, and summary script (`scripts/lib_probe.py`).
metadata: {"version":"1.0.0","emoji":"shield","requires":{"bins":["python3"]}}
---

# Blind Lib Eval

Battle-test a standalone library, developer tool, or open-source repository the way hostile inputs, weird real-world teams, and cold-start integrators actually break it: **packed artifact / binary + public docs + types only**, zero internal test-suite peeking, adversarial red-team mindset.

Use this alongside `blind-cli-eval` (CLI ergonomics) and `blind-sdk-eval` (HTTP API client SDKs) whenever you are shipping a stateful engine, filesystem/Git utility, parser, build tool, or reusable package whose failure modes are **data loss, silent corruption, security escapes, cross-OS bugs, or unclear mental models**.

## Hard Rules (Non-Negotiable)

1. **Strict blindness**: Subagents MUST NOT read the target repo's internal source (`src/`) or test suite (`test/`). They install/run the packed tarball or compiled binary inside their own `/tmp/...` sandbox and rely strictly on `README.md`, `FAQ.md`, `--help`, and public type definitions (`.d.ts` / `.pyi`).
2. **Real adversarial execution**: Every security or corruption claim MUST be proven with an executable repro script inside the isolated sandbox (never touch real user repos, `~/.config`, or live remotes). Set `HOME="$SANDBOX/home"` and `XDG_CONFIG_HOME="$SANDBOX/config"`.
3. **Zero residue**: Every test repo, bare remote, symlink trap, and temp file stays inside `$SANDBOX` and is wiped by `scripts/lib_probe.py teardown`.
4. **Multi-model adversarial panel**: Combine a strong red-teamer (`inherit` / `pro`), a messy real-world integrator (`flash`), and a literal docs/FAQ verifier (`flash_lite`).
5. **Fix with permanent regressions**: Every P0/P1 finding becomes a permanent regression test AND (when architectural or behavioral) an explicit entry in `FAQ.md`.

## Workflow

### Step 1 - Deterministic Repo, Packaging, Cross-OS & Security Footgun Probe

Run the bundled zero-dependency probe before launching agents:

```bash
python3 scripts/lib_probe.py probe \
  --repo /path/to/library \
  --out /tmp/blind_lib_run1/probe.json
```

This statically audits:
- **Packaging & types**: manifest (`package.json`, `pyproject.toml`, or `Cargo.toml`), `exports`, `files` allowlist, `.d.ts` / `py.typed` presence, zero/minimal runtime dependency hygiene, `engines`, license, repository URL.
- **Cross-OS CI matrix**: scans `.github/workflows/*.yml` to verify Ubuntu + macOS + Windows coverage (catches POSIX-only quoting, path separator, and case-sensitivity blind spots before release).
- **Security footgun scan**: flags risky patterns in library source (`shell: true`, `execSync`/`spawnSync` string interpolation, `eval`/`new Function`, symlink-following writes without `lstatSync` checks, `.git/` writes, option-injection surfaces) for targeted red-team verification.
- **Docs & FAQ completeness**: checks `README.md`, `FAQ.md` (or FAQ section), threat model / limitations documentation, and extracts fenced code blocks for literal verification.

### Step 2 - Provision Isolated Sandboxes

```bash
python3 scripts/lib_probe.py init \
  --out /tmp/blind_lib_run1 \
  --tag blind_lib_r1 \
  --personas adversarial-saboteur,cold-integrator,docs-faq-auditor
```

### Step 3 - Launch the Blind Multi-Model Adversarial Panel (In Parallel)

Read [references/personas.md](references/personas.md) for the exact persona prompts and `REPORT.json` schema. Spawn 3 subagents in parallel:
- **Adversarial Saboteur (`inherit` / `pro`)**: tries to break trust boundaries, poison shared state, escape target directories (`../`, symlinks, `.git/hooks`, option injection `--...`, command injection via flags/config), corrupt manifests/lockfiles, and force destructive overwrites.
- **Messy Real-World Integrator (`flash`)**: installs cold into realistic multi-repo/monorepo layouts; tests intentional consumer forks & partial customizations, dirty trees, concurrent processes, offline/partial network failure, non-ASCII/spaces/case-only renames, and cross-OS shell quoting traps.
- **Docs, FAQ & Mental-Model Auditor (`flash_lite`)**: reads ONLY `README.md`, `FAQ.md`, `.d.ts`, and `--help`; runs every documented example literally; lists every high-stakes "what happens if...?" question left unanswered.

### Step 4 - Teardown & Summarize

```bash
python3 scripts/lib_probe.py teardown \
  --out /tmp/blind_lib_run1 \
  --keep-reports

python3 scripts/lib_probe.py summarize \
  --out /tmp/blind_lib_run1 \
  --probe /tmp/blind_lib_run1/probe.json \
  --report /tmp/blind_lib_run1/SUMMARY.md
```

Verify `"ok": true` and inspect `SUMMARY.md`.

### Step 5 - Harden, Document in FAQ & Re-Verify (Round 2)

1. Fix all P0 -> P1 -> P2 findings with permanent regression tests.
2. Document every intentional design boundary, threat-model limit, and fork/customization workflow in `FAQ.md`.
3. Re-run the full test suite (including cross-OS CI matrix) and a targeted Round 2 verification to confirm every repro is closed.
