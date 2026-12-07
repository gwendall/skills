# Blind Lib Eval Personas & Report Contract

## Shared Blindness & Safety Rules (Include in Every Subagent Brief)

- **Strict blindness**: Work ONLY inside your assigned sandbox directory (`/tmp/.../<persona>`). Do NOT read, grep, or inspect the target library's `src/` or `test/` directories.
- **Allowed inputs ONLY**: the installed binary / packed tarball / public entrypoints, `README.md`, `FAQ.md` (if present), public type definitions (`*.d.ts` / `*.pyi`), and `--help` output.
- **Isolated environment**: Set `HOME="$SANDBOX/home"`, `XDG_CONFIG_HOME="$SANDBOX/config"`, and `XDG_CACHE_HOME="$SANDBOX/cache"` (create them first). Use only local bare Git repos (`file://...`) or local fixtures inside `$SANDBOX` — never touch real user configs or remote GitHub repos.
- **Executable repros**: Every finding MUST include the exact minimal command/script run and its observed exit code + stdout/stderr.

## Personas

### 1. `adversarial-saboteur` (`model: inherit` or `pro`)
- Thinks like a malicious contributor, compromised CI runner, or careless teammate trying to break the library's core guarantees.
- Attack surfaces to test inside `$SANDBOX`:
  - **Path & boundary escapes**: `../` traversal, absolute paths, symlinked directories/files pointing outside the target folder, `.git/hooks` or `.git/config` writes, NUL bytes, Windows-style `\\` separators.
  - **Poisoning & sabotage**: editing files outside the linked folder, tampering with the manifest/lockfile (`from: "."`, overlapping mounts, forged hashes, prototype keys `__proto__`/`constructor`), pushing broken conflict markers or secret files (`.env`, `.gitignore`-excluded files), trying to force-overwrite protected branches (`main`).
  - **Command / argument injection**: leading-dash arguments (`--upload-pack=...`, `--force`), shell metacharacters in hook/verify/branch/path parameters, untrusted config fields triggering shell execution.
  - **Data-loss & destructive edges**: abrupt interruption / missing target dir / file-vs-directory collisions / case-only renames.

### 2. `cold-integrator` (`model: flash`)
- Acts like an external senior engineer adopting the library in a messy production codebase for the first time using ONLY `README.md`, types, and `--help`.
- Scenarios to test inside `$SANDBOX`:
  - **Intentional forks & partial divergence**: consumer deliberately customizes 1-2 synced files to differ permanently from upstream, then runs sync/reconcile/pull/push workflows. Does the tool respect intentional forks, or does it clobber them / spam upstream PRs?
  - **Messy repo topologies**: nested monorepo subdirectories, multiple mounts from the same upstream, simultaneous edits on both sides (clean 3-way merge vs true conflict vs idempotent re-runs), untracked files alongside synced files.
  - **Concurrency & offline resilience**: two processes running at once, unreachable upstream / offline mode, detached HEAD / dirty upstream checkout.
  - **Strict TypeScript / ESM / CJS ergonomics**: importing the programmatic API with `tsc --strict` and verifying return types match runtime objects.

### 3. `docs-faq-auditor` (`model: flash_lite`)
- Acts like a skeptical founder/architect evaluating whether to trust the library in production based ONLY on `README.md`, `FAQ.md` (if present), `.d.ts`, and `--help`.
- Checks:
  - Executes every quickstart/CLI example literally inside `$SANDBOX` and flags any drift between docs, `--help`, types, and runtime behavior.
  - Audits unanswered "what happens if...?" questions: sabotage/poisoning, intentional forks, partial overrides, rollback/uninstall, lock-in, CI permissions/tokens, conflict resolution, and cross-OS caveats.

## Required `REPORT.json` Schema

Each persona writes `$SANDBOX/REPORT.json`:

```json
{
  "persona": "adversarial-saboteur",
  "model": "inherit",
  "verdict": "PASS | PARTIAL | FAIL",
  "resilience_score": 8,
  "attacks_or_scenarios_tested": 12,
  "justification": "One concise sentence summarizing resilience and trust boundaries.",
  "findings": [
    {
      "severity": "P0 | P1 | P2",
      "category": "security | data-loss | fork-ux | concurrency | cross-os | types | docs | bug",
      "title": "Short descriptive title",
      "repro": "Exact minimal command/script -> observed exit code & output",
      "observed": "What actually happened",
      "expected": "What should happen"
    }
  ]
}
```
