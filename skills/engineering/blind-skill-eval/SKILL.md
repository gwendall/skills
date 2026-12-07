---
name: blind-skill-eval
description: Audit an agent skill (`SKILL.md` + `references/` + `scripts/` or `.zip` bundle) or cross-runtime agent plugin (`.claude-plugin`, `.codex-plugin`, `.cursor-plugin`, `.mcp.json`) with a deterministic structure/budget/self-containment probe and a blind multi-model A/B panel. Measures `SKILL.md` context-window token cost, progressive disclosure, broken relative links, leaked absolute paths, ZIP integrity, trigger recall/precision, A/B task performance (Control without skill vs Treatment with skill), plugin manifest parity, and safety/freshness drift against live APIs/CLIs, then tears down with zero residue. Triggers on "blind skill eval", "test the skill blind", "audit skill.md", "audit plugin", "battle test skill", "skill a/b test", "tester la skill", "auditer le plugin".
compatibility: Works with any agent runtime supporting subagents (Claude Code, Codex, Antigravity) against any local skill directory, `.zip` skill bundle, or multi-runtime plugin folder. Ships a zero-dependency Python 3 probe, sandbox, teardown, and A/B summary script (`scripts/skill_probe.py`).
metadata: {"version":"1.0.0","emoji":"sparkles","requires":{"bins":["python3"]}}
---

# Blind Skill Eval

Audit an agent skill or plugin the way an external coding agent actually consumes it: **only the packaged `SKILL.md`, `references/`, `scripts/`, and plugin manifests**, zero access to the author's source repository.

## Hard Rules (Non-Negotiable)

1. **Strict blindness**: Subagents MUST NOT read the target product's source code repository or internal tests. They receive only the packaged skill/plugin artifacts (plus live public endpoints if testing live workflows).
2. **True A/B evaluation**: Run the **exact same tasks** on the **exact same lightweight model (`flash_lite`)** in two isolated sandboxes:
   - `control-no-skill`: no `SKILL.md` / no `references/`.
   - `treatment-with-skill`: pre-loaded with the packaged `SKILL.md` + `references/`.
   A good skill must measurably reduce wasted calls/errors or raise pass rate without blowing the context window.
3. **Zero spend / zero mutation leakage**: Use a scoped zero-spend test token (no spend/transfer/billing/send scopes). Clean up any test resource created before teardown.
4. **Secret hygiene**: Provision credentials only via `scripts/skill_probe.py init` (`0600` `.env.local`), never print tokens in stdout or reports, and run `teardown` + revoke temporary tokens immediately after the panel completes.

## Workflow

### Step 1 - Deterministic Skill & Plugin Pre-Flight Probe

Run the bundled zero-dependency probe before launching agents:

```bash
python3 scripts/skill_probe.py probe \
  --skill-dir /path/to/skill \
  --zip /path/to/skill.zip \
  --plugin-dir /path/to/plugin \
  --out /tmp/blind_skill_run1/probe.json
```

This deterministically audits:
- **Frontmatter & metadata**: YAML `name`, `description`, version/metadata presence, trigger phrasing.
- **Context-window token budget**: `SKILL.md` chars/tokens (`GREEN` <= 3,000, `YELLOW` <= 6,000, `RED` > 6,000), per-reference token sizes, and total bundle cost.
- **Self-containment & link integrity**: broken relative Markdown links (`references/...`, `scripts/...`), leaked local host paths (`/Users/...`, `/home/...`, `C:\...`), unclosed code fences, and accidental real secret patterns.
- **ZIP hygiene**: zip-slip (`..` / absolute entry names), OS junk (`.DS_Store`, `__MACOSX`), and root-folder consistency.
- **Plugin manifests**: JSON validity and cross-manifest version parity across `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`, `.mcp.json`, and `mcp.json`.

### Step 2 - Provision Isolated Sandboxes

```bash
export TARGET_SKILL_TOKEN="..."
python3 scripts/skill_probe.py init \
  --out /tmp/blind_skill_run1 \
  --tag blind_skill_r1 \
  --personas control-no-skill,treatment-with-skill,trigger-evaluator,plugin-auditor,skill-security-drift-architect \
  --env-var MY_API_KEY \
  --secret-env TARGET_SKILL_TOKEN \
  --no-auth-personas trigger-evaluator,plugin-auditor
```

### Step 3 - Launch the Blind Multi-Model Panel (In Parallel)

Read [references/personas.md](references/personas.md) for the exact persona prompts and `REPORT.json` schema. Spawn 4-5 subagents in parallel:
- **`control-no-skill` (`flash_lite`)** vs **`treatment-with-skill` (`flash_lite`)**: same tasks, same model -> measures real A/B delta (steps, errors, pass rate, DX score).
- **`trigger-evaluator` (`flash`)**: evaluates recall & precision on positive, near-miss, and unrelated user prompts using ONLY the frontmatter description alongside distractors.
- **`plugin-auditor` (`flash`)**: audits `.claude-plugin`, `.codex-plugin`, `.cursor-plugin`, `.mcp.json`, `server.json` for broken paths, version drift, unsafe defaults, and cross-runtime portability.
- **`skill-security-drift-architect` (`pro` / `inherit`)**: cross-checks every endpoint, CLI command/flag, scope, code snippet, and safety guardrail in `SKILL.md` + `references/` + plugin against live behavior and OpenAPI.

### Step 4 - Teardown, Revoke & Summarize

```bash
python3 scripts/skill_probe.py teardown \
  --out /tmp/blind_skill_run1 \
  --keep-reports

python3 scripts/skill_probe.py summarize \
  --out /tmp/blind_skill_run1 \
  --probe /tmp/blind_skill_run1/probe.json \
  --report /tmp/blind_skill_run1/SUMMARY.md
```

Verify `"ok": true` and `"residualSecretFiles": []`, and revoke the temporary API token.

### Step 5 - Fix & Round 2 Verification

Fix P0 -> P1 -> P2 findings (trim monolithic `SKILL.md` via progressive disclosure into `references/`, fix stale commands/flags/endpoints, sync plugin manifests, tighten safety guardrails), regenerate bundles, and re-run `probe` to confirm 0 pre-flight issues and improved A/B delta.
