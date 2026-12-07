#!/usr/bin/env python3
"""
Zero-dependency Agent Skill & Plugin structure/budget/self-containment probe +
sandbox/teardown/A/B summary harness for the `blind-skill-eval` skill.

Subcommands:
  probe     - Audit SKILL.md frontmatter, token budget, links, paths, ZIP & plugin manifests
  init      - Provision isolated 0600 sandboxes per persona
  teardown  - Delete all secret files & scratch artifacts with zero-residue verification
  summarize - Aggregate persona REPORT.json files + A/B delta + probe into Markdown
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"(domani_sk_|domani_tok_|whsec_|sk_live_|sk_test_|example_sk_)[A-Za-z0-9_\-]{12,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{20,}", re.IGNORECASE),
    re.compile(r"(eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"),
]
PLACEHOLDER_SUBSTRINGS = ("xxx", "your_", "example", "placeholder", "fixture", "test_", "123456", "abcdef")
SECRET_FILENAMES = {".env", ".env.local", "manifest.json"}
KEEP_PATTERNS = {"REPORT.json", "REPORT.md", "SUMMARY.md"}
HOST_PATH_RE = re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Z]:\\Users\\[A-Za-z0-9._-]+\\)")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")


def redact_secrets(text: str) -> str:
    out = text
    for pat in SECRET_PATTERNS:
        out = pat.sub(
            lambda m: (m.group(1) + "[REDACTED]") if m.lastindex and m.group(1).lower().startswith("bearer") else "[REDACTED]",
            out,
        )
    return out


def write_private_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(path, 0o600)


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        end = text.find("\n---", 4)
        if end == -1:
            return {}, text
    raw = text[4:end]
    body = text[end + 5 :] if text[end : end + 5] == "\n---\n" else text[end + 4 :]
    fm: dict[str, str] = {}
    for line in raw.splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, body


def budget_rating(tokens: int) -> str:
    if tokens <= 3000:
        return "GREEN"
    if tokens <= 6000:
        return "YELLOW"
    return "RED"


def check_unclosed_fences(text: str) -> bool:
    fence_lines = [ln for ln in text.splitlines() if ln.strip().startswith("```")]
    return len(fence_lines) % 2 == 1


def find_suspicious_secrets(text: str) -> list[str]:
    hits: list[str] = []
    for pat in SECRET_PATTERNS:
        for m in pat.finditer(text):
            val = m.group(0)
            lower = val.lower()
            if any(ph in lower for ph in PLACEHOLDER_SUBSTRINGS):
                continue
            hits.append(val[:14] + "...[REDACTED]")
    return hits


def audit_skill_dir(skill_dir: Path) -> dict:
    issues: list[dict] = []
    skill_md = None
    for candidate in ("SKILL.md", "skill.md"):
        p = skill_dir / candidate
        if p.is_file():
            skill_md = p
            break
    if not skill_md:
        return {"present": False, "error": f"No SKILL.md or skill.md found in {skill_dir}", "issues": [{"severity": "P0", "check": "skill:missing", "detail": f"Missing SKILL.md in {skill_dir}"}]}

    raw_text = skill_md.read_text(encoding="utf-8", errors="replace")
    fm, _body = parse_frontmatter(raw_text)
    skill_tokens = round(len(raw_text) / 4)
    rating = budget_rating(skill_tokens)

    if not fm:
        issues.append({"severity": "P1", "check": "skill:frontmatter", "detail": f"{skill_md.name} is missing YAML frontmatter (--- name/description ---)"})
    else:
        if not fm.get("name"):
            issues.append({"severity": "P1", "check": "skill:frontmatter_name", "detail": "Frontmatter missing 'name'"})
        desc = fm.get("description", "")
        if not desc:
            issues.append({"severity": "P1", "check": "skill:frontmatter_description", "detail": "Frontmatter missing 'description'"})
        elif len(desc) < 40:
            issues.append({"severity": "P2", "check": "skill:description_short", "detail": f"Frontmatter description is very short ({len(desc)} chars); may hurt trigger recall"})

    if rating == "RED":
        issues.append(
            {
                "severity": "P1",
                "check": "skill:context_budget",
                "detail": f"{skill_md.name} is ~{skill_tokens} tokens ({len(raw_text)} chars, RED > 6,000); split detailed references into references/*.md for progressive disclosure",
            }
        )
    elif rating == "YELLOW":
        issues.append(
            {
                "severity": "P2",
                "check": "skill:context_budget",
                "detail": f"{skill_md.name} is ~{skill_tokens} tokens (YELLOW 3,001-6,000); consider moving secondary sections to references/",
            }
        )

    if check_unclosed_fences(raw_text):
        issues.append({"severity": "P1", "check": "skill:unclosed_fence", "detail": f"{skill_md.name} has an odd number of ``` code fences"})

    all_md_files = sorted(p for p in skill_dir.rglob("*.md") if p.is_file())
    total_chars = 0
    per_file: list[dict] = []
    broken_links: list[str] = []
    leaked_host_paths: list[str] = []
    secret_hits: list[str] = []

    for md_file in all_md_files:
        txt = md_file.read_text(encoding="utf-8", errors="replace")
        rel = str(md_file.relative_to(skill_dir))
        total_chars += len(txt)
        per_file.append({"path": rel, "chars": len(txt), "estimated_tokens": round(len(txt) / 4)})

        for host_match in HOST_PATH_RE.findall(txt):
            leaked_host_paths.append(f"{rel}: {host_match}")

        secret_hits.extend(f"{rel}: {s}" for s in find_suspicious_secrets(txt))

        # Check relative markdown links outside fenced code blocks
        in_fence = False
        for line in txt.splitlines():
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for target in MD_LINK_RE.findall(line):
                if target.startswith(("http://", "https://", "mailto:", "#", "/")):
                    continue
                resolved = (md_file.parent / target).resolve()
                if not resolved.exists():
                    broken_links.append(f"{rel} -> {target}")

    if broken_links:
        issues.append({"severity": "P1", "check": "skill:broken_links", "detail": f"{len(broken_links)} broken relative link(s): {broken_links[:8]}"})
    if leaked_host_paths:
        issues.append({"severity": "P1", "check": "skill:host_paths", "detail": f"{len(leaked_host_paths)} hardcoded local host path(s): {leaked_host_paths[:5]}"})
    if secret_hits:
        issues.append({"severity": "P0", "check": "skill:secrets", "detail": f"Possible live secret(s) detected: {secret_hits[:5]}"})

    return {
        "present": True,
        "entry_file": skill_md.name,
        "frontmatter": fm,
        "skill_md_chars": len(raw_text),
        "skill_md_estimated_tokens": skill_tokens,
        "budget_rating": rating,
        "markdown_file_count": len(all_md_files),
        "total_bundle_chars": total_chars,
        "total_bundle_estimated_tokens": round(total_chars / 4),
        "files": per_file,
        "broken_links": broken_links,
        "leaked_host_paths": leaked_host_paths,
        "issues": issues,
    }


def audit_zip_bundle(zip_path: Path) -> dict:
    issues: list[dict] = []
    if not zip_path.is_file():
        return {"present": False, "error": f"ZIP not found: {zip_path}", "issues": []}
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            unsafe = [n for n in names if n.startswith("/") or ".." in Path(n).parts]
            junk = [n for n in names if "__MACOSX" in n or Path(n).name == ".DS_Store"]
            roots = {Path(n).parts[0] for n in names if Path(n).parts}
            has_skill_md = any(Path(n).name.lower() == "skill.md" for n in names)
            if unsafe:
                issues.append({"severity": "P0", "check": "zip:path_traversal", "detail": f"Unsafe ZIP paths: {unsafe[:5]}"})
            if junk:
                issues.append({"severity": "P2", "check": "zip:os_junk", "detail": f"OS junk entries in ZIP: {junk[:5]}"})
            if not has_skill_md:
                issues.append({"severity": "P0", "check": "zip:missing_skill_md", "detail": "ZIP bundle contains no SKILL.md / skill.md"})
            return {
                "present": True,
                "size_bytes": zip_path.stat().st_size,
                "entry_count": len(names),
                "top_level_roots": sorted(roots),
                "has_skill_md": has_skill_md,
                "unsafe_entries": unsafe,
                "os_junk_entries": junk,
                "entries": names,
                "issues": issues,
            }
    except zipfile.BadZipFile as exc:
        issues.append({"severity": "P0", "check": "zip:corrupt", "detail": str(exc)})
        return {"present": True, "error": str(exc), "issues": issues}


def audit_plugin_dir(plugin_dir: Path) -> dict:
    issues: list[dict] = []
    if not plugin_dir.is_dir():
        return {"present": False, "error": f"Plugin dir not found: {plugin_dir}", "issues": []}

    manifests: dict[str, dict] = {}
    versions: dict[str, str] = {}
    candidates = [
        ".claude-plugin/plugin.json",
        ".codex-plugin/plugin.json",
        ".cursor-plugin/plugin.json",
        ".mcp.json",
        "mcp.json",
    ]
    for rel in candidates:
        p = plugin_dir / rel
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            manifests[rel] = data
            if isinstance(data, dict) and isinstance(data.get("version"), str):
                versions[rel] = data["version"]
            # Check for hardcoded secrets inside MCP configs
            raw = p.read_text(encoding="utf-8")
            hits = find_suspicious_secrets(raw)
            if hits:
                issues.append({"severity": "P0", "check": f"plugin:secret:{rel}", "detail": f"Suspicious secret in {rel}: {hits}"})
        except json.JSONDecodeError as exc:
            issues.append({"severity": "P0", "check": f"plugin:json:{rel}", "detail": f"Invalid JSON in {rel}: {exc}"})

    unique_versions = set(versions.values())
    if len(unique_versions) > 1:
        issues.append({"severity": "P1", "check": "plugin:version_drift", "detail": f"Plugin manifests disagree on version: {versions}"})

    # Audit bundled skills inside plugin_dir/skills/*
    bundled_skills: list[dict] = []
    skills_root = plugin_dir / "skills"
    if skills_root.is_dir():
        for child in sorted(skills_root.iterdir()):
            if child.is_dir():
                res = audit_skill_dir(child)
                res["dir"] = str(child.relative_to(plugin_dir))
                bundled_skills.append(res)
                issues.extend(res.get("issues", []))

    return {
        "present": True,
        "manifests_found": sorted(manifests.keys()),
        "versions": versions,
        "bundled_skills": bundled_skills,
        "issues": issues,
    }


def cmd_probe(args: argparse.Namespace) -> int:
    issues: list[dict] = []
    skill_res = audit_skill_dir(Path(args.skill_dir).resolve()) if args.skill_dir else None
    zip_res = audit_zip_bundle(Path(args.zip).resolve()) if args.zip else None
    plugin_res = audit_plugin_dir(Path(args.plugin_dir).resolve()) if args.plugin_dir else None

    for block in (skill_res, zip_res, plugin_res):
        if block and isinstance(block.get("issues"), list):
            issues.extend(block["issues"])

    result = {
        "probedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "skill": skill_res,
        "zip": zip_res,
        "plugin": plugin_res,
        "issue_count": len(issues),
        "issues": issues,
    }
    encoded = json.dumps(result, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(encoded, encoding="utf-8")
        print(f"Probed skill/plugin: {len(issues)} pre-flight issue(s) -> {out_path}")
    else:
        print(encoded)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    personas = [p.strip() for p in args.personas.split(",") if p.strip()]
    no_auth = {p.strip() for p in (args.no_auth_personas or "").split(",") if p.strip()}
    env_var = args.env_var or "SKILL_API_KEY"
    shared_secret = os.environ.get(args.secret_env, "").strip() if args.secret_env else ""
    run_tag = args.tag or f"blind_skill_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d_%H%M%S')}"

    entries = []
    for persona in personas:
        sandbox = out_dir / persona
        sandbox.mkdir(parents=True, exist_ok=True)
        os.chmod(sandbox, 0o700)
        written = False
        if shared_secret and persona not in no_auth:
            write_private_file(sandbox / ".env.local", f"{env_var}={shared_secret}\n")
            written = True
        entries.append(
            {
                "persona": persona,
                "sandbox": str(sandbox),
                "authenticated": written,
                "env_var": env_var if written else None,
            }
        )

    manifest = {
        "runTag": run_tag,
        "createdAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "outDir": str(out_dir),
        "personas": entries,
    }
    write_private_file(out_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"ok": True, "runTag": run_tag, "outDir": str(out_dir), "personas": entries}, indent=2))
    return 0


def cmd_teardown(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    if not out_dir.exists():
        print(json.dumps({"ok": True, "removedFiles": 0, "residualSecretFiles": []}))
        return 0

    removed = 0
    for root, dirs, files in os.walk(out_dir, topdown=False):
        root_path = Path(root)
        for fname in files:
            fpath = root_path / fname
            keep = args.keep_reports and (
                fname in KEEP_PATTERNS or (fname.startswith("probe") and fname.endswith(".json"))
            )
            if fname in SECRET_FILENAMES or not keep:
                fpath.unlink()
                removed += 1
        if not args.keep_reports:
            for dname in dirs:
                shutil.rmtree(root_path / dname, ignore_errors=True)

    if not args.keep_reports:
        shutil.rmtree(out_dir, ignore_errors=True)

    residual: list[str] = []
    if out_dir.exists():
        for root, _, files in os.walk(out_dir):
            for fname in files:
                if fname in SECRET_FILENAMES:
                    residual.append(str(Path(root) / fname))

    ok = len(residual) == 0
    print(json.dumps({"ok": ok, "removedFiles": removed, "residualSecretFiles": residual}, indent=2))
    return 0 if ok else 1


def cmd_summarize(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    if not out_dir.is_dir():
        print(f"Error: directory not found: {out_dir}", file=sys.stderr)
        return 2

    reports = []
    for child in sorted(out_dir.iterdir()):
        if child.is_dir() and (child / "REPORT.json").is_file():
            data = json.loads((child / "REPORT.json").read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("persona", child.name)
                reports.append(data)

    probe_data = None
    if args.probe and Path(args.probe).is_file():
        probe_data = json.loads(Path(args.probe).read_text(encoding="utf-8"))

    scores = [float(r["dx_score"]) for r in reports if isinstance(r.get("dx_score"), (int, float))]
    avg_score = sum(scores) / len(scores) if scores else 0.0
    passed = sum(1 for r in reports if str(r.get("verdict", "")).upper() == "PASS")

    lines = [
        "# Blind Skill & Plugin Evaluation Summary",
        "",
        f"- **Directory**: `{out_dir}`",
        f"- **Pass rate**: `{passed}/{len(reports)}` E2E Pass",
        f"- **Average DX Score**: `{avg_score:.1f}/10`",
    ]
    if probe_data:
        sk = probe_data.get("skill") or {}
        if sk.get("present"):
            lines.append(
                f"- **Root Skill Budget**: `{sk.get('entry_file')}` ~`{sk.get('skill_md_estimated_tokens')}` tokens (`{sk.get('budget_rating')}`), "
                f"total bundle `{sk.get('markdown_file_count')}` md files (~`{sk.get('total_bundle_estimated_tokens')}` tokens)"
            )
        pl = probe_data.get("plugin") or {}
        if pl.get("present"):
            lines.append(
                f"- **Plugin Manifests**: `{len(pl.get('manifests_found') or [])}` found, versions={pl.get('versions')}"
            )
        lines.append(f"- **Pre-Flight Issues**: `{probe_data.get('issue_count', 0)}`")

    # Optional A/B comparison block when control & treatment reports are present
    control = next((r for r in reports if str(r.get("ab_group", "")).lower() == "control"), None)
    treatment = next((r for r in reports if str(r.get("ab_group", "")).lower() == "treatment"), None)
    if control and treatment:
        lines.extend(
            [
                "",
                "## A/B Effectiveness (Control vs Treatment)",
                "",
                "| Metric | Control (No Skill) | Treatment (With Skill) |",
                "| --- | --- | --- |",
                f"| Verdict | `{control.get('verdict', '-')}` | `{treatment.get('verdict', '-')}` |",
                f"| DX Score | `{control.get('dx_score', '-')}/10` | `{treatment.get('dx_score', '-')}/10` |",
                f"| Tasks Passed | `{control.get('tasks_passed', '-')}/{control.get('tasks_total', '-')}` | `{treatment.get('tasks_passed', '-')}/{treatment.get('tasks_total', '-')}` |",
                f"| HTTP Calls | `{control.get('http_calls', '-')}` | `{treatment.get('http_calls', '-')}` |",
                f"| Failed Calls | `{control.get('failed_calls', '-')}` | `{treatment.get('failed_calls', '-')}` |",
            ]
        )

    lines.extend(
        [
            "",
            "## Panel Scoreboard",
            "",
            "| Persona | Model | Group | Verdict | DX Score | Findings | Summary |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    severity_rank = {"P0": 0, "P1": 1, "P2": 2}
    all_findings: list[tuple[int, str, dict]] = []
    for r in reports:
        persona = str(r.get("persona", "unknown"))
        model = str(r.get("model", "-"))
        grp = str(r.get("ab_group") or "-")
        verdict = str(r.get("verdict", "UNKNOWN")).upper()
        score = r.get("dx_score", "-")
        raw_findings = r.get("findings") if isinstance(r.get("findings"), list) else []
        findings: list[dict] = []
        for f in raw_findings:
            if isinstance(f, dict):
                findings.append(f)
            elif isinstance(f, str) and f.strip():
                findings.append({"severity": "P2", "category": "general", "title": f.strip()})
        just = redact_secrets(str(r.get("justification", ""))).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {persona} | {model} | {grp} | {verdict} | {score}/10 | {len(findings)} | {just} |")
        for f in findings:
            sev = str(f.get("severity", "P2")).upper()
            all_findings.append((severity_rank.get(sev, 3), persona, f))

    all_findings.sort(key=lambda item: (item[0], str(item[2].get("category", "")), str(item[2].get("title", ""))))

    for sev in ("P0", "P1", "P2"):
        bucket = [item for item in all_findings if str(item[2].get("severity", "P2")).upper() == sev]
        lines.extend(["", f"## {sev} Findings ({len(bucket)})", ""])
        if not bucket:
            lines.append("None.")
            continue
        for idx, (_, persona, f) in enumerate(bucket, 1):
            title = redact_secrets(str(f.get("title", "Untitled finding")))
            cat = str(f.get("category", "general"))
            repro = redact_secrets(str(f.get("repro", "")))
            observed = redact_secrets(str(f.get("observed", "")))
            expected = redact_secrets(str(f.get("expected", "")))
            lines.append(f"### {sev}-{idx}: {title}")
            lines.append(f"- **Reported by**: `{persona}` (`{cat}`)")
            if repro:
                lines.append(f"- **Repro**: `{repro}`")
            if observed:
                lines.append(f"- **Observed**: {observed}")
            if expected:
                lines.append(f"- **Expected**: {expected}")
            lines.append("")

    markdown = "\n".join(lines).rstrip() + "\n"
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(markdown, encoding="utf-8")
        print(f"Wrote skill eval summary ({len(reports)} personas, {len(all_findings)} findings) -> {report_path}")
    else:
        print(markdown)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Blind Skill & Plugin evaluation probe and A/B harness.")
    sub = p.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Audit SKILL.md, ZIP bundle, and plugin manifests")
    p_probe.add_argument("--skill-dir", default="", help="Path to directory containing SKILL.md / skill.md")
    p_probe.add_argument("--zip", default="", help="Path to packaged skill .zip bundle")
    p_probe.add_argument("--plugin-dir", default="", help="Path to agent plugin directory")
    p_probe.add_argument("--out", default="", help="Write JSON probe report to file")
    p_probe.set_defaults(func=cmd_probe)

    p_init = sub.add_parser("init", help="Provision isolated 0600 sandboxes per persona")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", default="")
    p_init.add_argument("--personas", default="control-no-skill,treatment-with-skill,trigger-evaluator,plugin-auditor,skill-security-drift-architect")
    p_init.add_argument("--env-var", default="SKILL_API_KEY")
    p_init.add_argument("--secret-env", default="")
    p_init.add_argument("--no-auth-personas", default="trigger-evaluator,plugin-auditor")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown", help="Wipe secrets and scratch files")
    p_td.add_argument("--out", required=True)
    p_td.add_argument("--keep-reports", action="store_true")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize", help="Aggregate REPORT.json files + A/B delta + probe into Markdown")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--probe", default="")
    p_sum.add_argument("--report", default="")
    p_sum.set_defaults(func=cmd_summarize)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
