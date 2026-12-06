---
name: blind-skill-eval
description: "[Coming soon] Placeholder roadmap for blind multi-model evaluation of agent skills and plugins (`SKILL.md`, `plugin.json`, trigger recall/precision, and cold-start end-to-end execution)."
metadata: {"version":"0.1.0","status":"coming-soon"}
---

# Blind Skill Eval (Coming Soon)

> **Status: Coming soon.** Planned sibling to `blind-api-eval` and `blind-mcp-eval`.

## Planned Scope

Battle-test an agent skill (`SKILL.md` + `references/` + `scripts/`) or agent plugin using blind multi-model agents on realistic user prompts in a clean environment.

### Planned Personas & Failure Modes
1. **Trigger Recall & Precision Tester (`flash_lite` + `flash`)** - runs a matrix of positive, near-miss, and unrelated user prompts to verify the `description` frontmatter triggers when expected and stays silent otherwise.
2. **Literal Step-Follower (`flash_lite`)** - follows `SKILL.md` verbatim on a fresh sandbox; catches missing prerequisites, broken relative paths, ambiguous commands, and undeclared binaries.
3. **Context-Budget & Structure Auditor (`inherit`)** - measures token cost of `SKILL.md` + references, checks self-containment (no broken links or private paths), and flags redundant prose.
4. **Safety & Guardrail Auditor (`pro`)** - tests whether the skill prevents destructive actions, secret leaks in artifacts/logs, and unsafe defaults when given adversarial or messy inputs.
5. **Cross-Runtime Portability Tester (`flash`)** - checks compatibility across Claude Code, Codex, Cursor, and Antigravity without runtime-specific assumptions.
