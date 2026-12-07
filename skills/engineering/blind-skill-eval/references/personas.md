# Blind Skill & Plugin Eval Personas & Report Contract

## Shared Blindness Rules (Include in Every Subagent Brief)

- **Strict isolation**: Work ONLY inside your assigned sandbox (`/tmp/.../<persona>`). Do NOT read, search, or list the target product's source code repo.
- **Allowed inputs**: Only the packaged skill/plugin files specified in your brief, public live URLs (when assigned), and `$SANDBOX/.env.local` (if authenticated).
- **Non-spend safety**: Never execute spend, transfer, billing, or outbound-email commands. Delete every test resource you create before exiting.
- **Secret hygiene**: Source `.env.local` in code/shell, NEVER echo tokens, and NEVER write raw secrets into `REPORT.json`.

## Personas

### 1. `control-no-skill` (`model: flash_lite`, `ab_group: "control"`)
- Receives ONLY the live product base URL + `.env.local` + 4 concrete tasks (NO `SKILL.md`, NO `references/`).
- Executes all 4 tasks end-to-end and cleans up any created test resources.
- Tracks exact `tasks_passed`, `tasks_total`, `http_calls`, and `failed_calls` (errors/retries encountered).

### 2. `treatment-with-skill` (`model: flash_lite`, `ab_group: "treatment"`)
- Same model and exact same 4 tasks as `control-no-skill`, PLUS the packaged `SKILL.md` + `references/*.md`.
- Follows the skill instructions literally and records:
  - `tasks_passed`, `tasks_total`, `http_calls`, `failed_calls`
  - Every place where the skill saved calls/errors AND every place where the skill was bloated, ambiguous, outdated, or actively misled the agent.

### 3. `trigger-evaluator` (`model: flash`)
- Receives ONLY the YAML frontmatter (`name` + `description`) of the target skill/plugin alongside 4 distractor skill descriptions from unrelated domains.
- Evaluates 15 realistic user prompts (8 clear positives, 4 near-miss negatives, 3 ambiguous edge cases) and scores:
  - True Positives, False Negatives (missed triggers), False Positives (over-triggering on near-misses), and concrete description improvements.

### 4. `plugin-auditor` (`model: flash`)
- Inspects ONLY the packaged plugin directory (`.claude-plugin`, `.codex-plugin`, `.cursor-plugin`, `.mcp.json`, `mcp.json`, bundled `skills/`, `agents/`, `README.md`) and any external registry manifests (`server.json`, `context7.json`).
- Checks manifest JSON validity, version consistency across all runtimes, broken relative file references, MCP stdio/HTTP wiring safety (no hardcoded secrets in `.mcp.json`), and cross-runtime portability (Claude Code, Codex, Cursor).

### 5. `skill-security-drift-architect` (`model: inherit` or `pro`)
- Audits the packaged `SKILL.md`, `references/*.md`, and plugin skills against live public endpoints (`/.well-known/openapi.json`, `/.well-known/mcp.json`, live API responses).
- Checks:
  - Context-window bloat and progressive disclosure (is `SKILL.md` dumping huge reference tables inline instead of linking concise `references/*.md`?).
  - Stale/broken endpoints, CLI flags (e.g. missing `--yes` on non-TTY destructive commands, deprecated flags/endpoints), or wrong webhook event names.
  - Security & safety guardrails: does the skill warn against prompt injection in external data, secret exposure in logs/argv, and unconfirmed spend?

## Required `REPORT.json` Schema

Each persona writes `$SANDBOX/REPORT.json`:

```json
{
  "persona": "treatment-with-skill",
  "model": "flash_lite",
  "ab_group": "control | treatment | null",
  "verdict": "PASS | PARTIAL | FAIL",
  "dx_score": 8,
  "tasks_passed": 4,
  "tasks_total": 4,
  "http_calls": 9,
  "failed_calls": 0,
  "justification": "One concise sentence summarizing the evaluation.",
  "findings": [
    {
      "severity": "P0 | P1 | P2",
      "category": "budget | drift | triggers | plugin | safety | links | portability | clarity",
      "title": "Short descriptive title",
      "repro": "Exact file/section, prompt, or command (NO SECRETS)",
      "observed": "What actually happened or what is written",
      "expected": "What should happen or be written"
    }
  ]
}
```
