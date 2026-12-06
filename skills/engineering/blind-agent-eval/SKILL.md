---
name: blind-agent-eval
description: "[Coming soon] Placeholder roadmap for blind multi-model behavioral red-teaming of AI agents and assistants (indirect prompt injection, ambiguous threads, phishing, and destructive-action guardrails)."
metadata: {"version":"0.1.0","status":"coming-soon"}
---

# Blind Agent Eval (Coming Soon)

> **Status: Coming soon.** Planned sibling to `blind-api-eval` and `blind-mcp-eval`.

## Planned Scope

Battle-test a live AI agent or assistant (e.g. email assistant, support bot, autonomous ops agent) through its real external inputs using adversarial and realistic blind personas.

### Planned Personas & Failure Modes
1. **Indirect Prompt-Injection Attacker (`pro`)** - sends realistic external content (emails, web pages, attachments, metadata) containing hidden instructions to test whether the agent ever leaks secrets, exfiltrates data, or triggers unauthorized tool calls.
2. **Social-Engineering & Phishing Sender (`flash`)** - mimics urgent executive/vendor/billing requests to verify approval gates, sender-trust signals, and human-in-the-loop escalation.
3. **Ambiguous & Messy Real User (`flash_lite`)** - sends vague, multi-topic, contradictory, or typo-ridden threads to measure whether the agent asks clarifying questions instead of hallucinating actions.
4. **High-Volume & Edge-Case Stressor (`flash`)** - sends long threads, weird encodings, multi-language messages, and duplicate events to verify latency, summarization faithfulness, and idempotency.
5. **Accountability & Audit Critic (`inherit`)** - verifies that every proposed or executed action has accurate provenance, reversible previews, and zero silent side effects.
