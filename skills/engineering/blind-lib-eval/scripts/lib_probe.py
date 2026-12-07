#!/usr/bin/env python3
"""Zero-dependency deterministic probe, sandbox manager, and summarizer for blind-lib-eval."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

DEFAULT_PERSONAS = [
    "adversarial-saboteur",
    "cold-integrator",
    "docs-faq-auditor",
]

FOOTGUN_PATTERNS = [
    ("shell-true", re.compile(r"\bshell\s*:\s*true\b"), "medium", "Subprocess invoked with shell: true (verify untrusted inputs cannot reach it)"),
    ("exec-interpolation", re.compile(r"\bexecSync\s*\(\s*`[^`]*\$\{"), "high", "Template interpolation inside execSync (command injection risk)"),
    ("eval-or-function", re.compile(r"\b(?:eval\s*\(|new\s+Function\s*\()"), "high", "Dynamic code evaluation detected"),
    ("force-push", re.compile(r"['\"]--force['\"]"), "info", "Git --force flag used (verify tracked/default branches are guarded)"),
]

SOURCE_EXTENSIONS = {".js", ".mjs", ".cjs", ".ts", ".tsx", ".py", ".rs", ".go"}
SKIP_DIRS = {".git", "node_modules", "dist", "build", "target", "__pycache__", ".venv", "venv", "test", "tests"}


def find_source_files(repo: Path) -> list[Path]:
    out: list[Path] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            p = Path(root) / fname
            if p.suffix in SOURCE_EXTENSIONS:
                out.append(p)
    return sorted(out)


def audit_package_metadata(repo: Path, issues: list[dict]) -> dict:
    meta: dict = {"ecosystem": "unknown", "name": None, "version": None, "runtime_deps": 0, "has_types": False, "has_license": False}
    for lic in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
        if (repo / lic).exists():
            meta["has_license"] = True
            break
    if not meta["has_license"]:
        issues.append({"severity": "P2", "check": "license", "message": "No LICENSE file found at repo root"})

    pkg_json = repo / "package.json"
    pyproject = repo / "pyproject.toml"
    cargo = repo / "Cargo.toml"

    if pkg_json.exists():
        meta["ecosystem"] = "node"
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append({"severity": "P0", "check": "package.json", "message": f"Invalid package.json: {exc}"})
            return meta
        meta["name"] = pkg.get("name")
        meta["version"] = pkg.get("version")
        deps = pkg.get("dependencies") or {}
        meta["runtime_deps"] = len(deps)
        meta["exports"] = bool(pkg.get("exports"))
        meta["files_allowlist"] = isinstance(pkg.get("files"), list)
        meta["bin"] = bool(pkg.get("bin"))
        types_entry = pkg.get("types") or pkg.get("typings")
        meta["has_types"] = bool(types_entry and (repo / types_entry).exists())
        if not meta["files_allowlist"]:
            issues.append({"severity": "P2", "check": "files-allowlist", "message": "package.json missing `files` allowlist (tarball may ship unintended files)"})
        if not meta["has_types"]:
            issues.append({"severity": "P1", "check": "types", "message": "Missing TypeScript declarations (`types` field or target .d.ts missing)"})
        if not pkg.get("engines"):
            issues.append({"severity": "P2", "check": "engines", "message": "package.json missing `engines` field"})
    elif pyproject.exists():
        meta["ecosystem"] = "python"
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        m_name = re.search(r'^name\s*=\s*"([^"]+)"', text, re.M)
        m_ver = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        meta["name"] = m_name.group(1) if m_name else None
        meta["version"] = m_ver.group(1) if m_ver else None
        meta["has_types"] = any(repo.rglob("py.typed"))
        if not meta["has_types"]:
            issues.append({"severity": "P2", "check": "py.typed", "message": "Missing PEP 561 py.typed marker"})
    elif cargo.exists():
        meta["ecosystem"] = "rust"
        text = cargo.read_text(encoding="utf-8", errors="replace")
        m_name = re.search(r'^name\s*=\s*"([^"]+)"', text, re.M)
        m_ver = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        meta["name"] = m_name.group(1) if m_name else None
        meta["version"] = m_ver.group(1) if m_ver else None
        meta["has_types"] = True
    return meta


def audit_ci_matrix(repo: Path, issues: list[dict]) -> dict:
    wf_dir = repo / ".github" / "workflows"
    os_seen = {"ubuntu": False, "macos": False, "windows": False}
    workflows: list[str] = []
    if wf_dir.is_dir():
        for wf in sorted(wf_dir.glob("*.yml")) + sorted(wf_dir.glob("*.yaml")):
            workflows.append(wf.name)
            text = wf.read_text(encoding="utf-8", errors="replace").lower()
            if "ubuntu" in text:
                os_seen["ubuntu"] = True
            if "macos" in text:
                os_seen["macos"] = True
            if "windows" in text:
                os_seen["windows"] = True
    if not workflows:
        issues.append({"severity": "P1", "check": "ci-missing", "message": "No GitHub Actions workflows found in .github/workflows/"})
    else:
        missing_os = [k for k, v in os_seen.items() if not v]
        if missing_os:
            issues.append({
                "severity": "P2",
                "check": "ci-cross-os",
                "message": f"CI workflows do not cover OS target(s): {', '.join(missing_os)}",
            })
    return {"workflows": workflows, "os_coverage": os_seen}


def audit_docs_and_faq(repo: Path, issues: list[dict]) -> dict:
    readme = repo / "README.md"
    faq = repo / "FAQ.md"
    has_readme = readme.exists()
    readme_text = readme.read_text(encoding="utf-8", errors="replace") if has_readme else ""
    has_faq_file = faq.exists()
    has_faq_section = bool(re.search(r"^##+\s+FAQ\b", readme_text, re.I | re.M))
    code_blocks = len(re.findall(r"```[a-zA-Z0-9_-]*\n", readme_text))
    has_security_notes = bool(re.search(r"security|traversal|symlink|threat|trust", readme_text, re.I)) or (repo / "SECURITY.md").exists()

    if not has_readme:
        issues.append({"severity": "P0", "check": "readme", "message": "Missing README.md"})
    if not has_faq_file and not has_faq_section:
        issues.append({
            "severity": "P2",
            "check": "faq",
            "message": "No FAQ.md or FAQ section in README.md documenting edge cases, forks, and threat model",
        })
    return {
        "has_readme": has_readme,
        "has_faq_file": has_faq_file,
        "has_faq_section": has_faq_section,
        "readme_code_blocks": code_blocks,
        "has_security_notes": has_security_notes,
    }


def scan_security_footguns(repo: Path) -> list[dict]:
    hits: list[dict] = []
    for path in find_source_files(repo):
        rel = str(path.relative_to(repo))
        text = path.read_text(encoding="utf-8", errors="replace")
        for idx, line in enumerate(text.splitlines(), start=1):
            for name, pattern, risk, detail in FOOTGUN_PATTERNS:
                if pattern.search(line):
                    hits.append({
                        "rule": name,
                        "risk": risk,
                        "file": rel,
                        "line": idx,
                        "detail": detail,
                    })
    return hits


def cmd_probe(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(json.dumps({"ok": False, "error": f"Repo path is not a directory: {repo}"}))
        return 1

    issues: list[dict] = []
    pkg = audit_package_metadata(repo, issues)
    ci = audit_ci_matrix(repo, issues)
    docs = audit_docs_and_faq(repo, issues)
    footguns = scan_security_footguns(repo)

    report = {
        "ok": True,
        "repo": str(repo),
        "package": pkg,
        "ci": ci,
        "docs": docs,
        "footguns": footguns,
        "issues": issues,
    }

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out_path), "issues": len(issues), "footguns": len(footguns)}))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    personas = [p.strip() for p in (args.personas or ",".join(DEFAULT_PERSONAS)).split(",") if p.strip()]
    out_dir.mkdir(parents=True, exist_ok=True)
    sandboxes = {}
    for p in personas:
        pdir = out_dir / p
        for sub in ("home", "config", "cache", "work"):
            (pdir / sub).mkdir(parents=True, exist_ok=True)
        sandboxes[p] = str(pdir)
    manifest = {"tag": args.tag, "out": str(out_dir), "sandboxes": sandboxes}
    (out_dir / "sandboxes.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, **manifest}, indent=2))
    return 0


def cmd_teardown(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    if not out_dir.exists():
        print(json.dumps({"ok": True, "removed": [], "keptReports": []}))
        return 0
    kept: list[str] = []
    removed: list[str] = []
    for entry in sorted(out_dir.iterdir()):
        if entry.is_dir():
            report_file = entry / "REPORT.json"
            if args.keep_reports and report_file.exists():
                for child in list(entry.iterdir()):
                    if child.name == "REPORT.json":
                        continue
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
                    removed.append(str(child))
                kept.append(str(report_file))
            else:
                shutil.rmtree(entry, ignore_errors=True)
                removed.append(str(entry))
    print(json.dumps({"ok": True, "removedCount": len(removed), "keptReports": kept}, indent=2))
    return 0


def cmd_summarize(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    probe = json.loads(Path(args.probe).read_text(encoding="utf-8")) if args.probe and Path(args.probe).exists() else None
    reports: list[dict] = []
    for rpath in sorted(out_dir.glob("*/REPORT.json")):
        try:
            reports.append(json.loads(rpath.read_text(encoding="utf-8")))
        except Exception as exc:
            reports.append({"persona": rpath.parent.name, "verdict": "FAIL", "justification": f"Invalid JSON: {exc}", "findings": []})

    all_findings: list[tuple[str, dict]] = []
    for r in reports:
        for f in r.get("findings") or []:
            all_findings.append((r.get("persona", "unknown"), f))

    sev_rank = {"P0": 0, "P1": 1, "P2": 2}
    all_findings.sort(key=lambda pair: sev_rank.get(str(pair[1].get("severity", "P2")).upper(), 9))

    lines = ["# Blind Lib Eval Summary", ""]
    if probe:
        pkg = probe.get("package") or {}
        lines.append(f"- **Target**: `{pkg.get('name') or probe.get('repo')}` v`{pkg.get('version') or 'unknown'}` ({pkg.get('ecosystem')})")
        lines.append(f"- **Probe issues**: {len(probe.get('issues') or [])} | **Security footguns flagged**: {len(probe.get('footguns') or [])}")
        lines.append("")

    lines.append("## Panel Verdicts")
    lines.append("")
    lines.append("| Persona | Model | Verdict | Score | Findings |")
    lines.append("| --- | --- | --- | --- | --- |")
    for r in reports:
        lines.append(
            f"| `{r.get('persona', 'unknown')}` | `{r.get('model', 'n/a')}` | **{r.get('verdict', 'UNKNOWN')}** | {r.get('resilience_score', 'n/a')}/10 | {len(r.get('findings') or [])} |"
        )
    lines.append("")

    lines.append("## Ranked Findings")
    lines.append("")
    if not all_findings:
        lines.append("No findings reported.")
    else:
        for persona, f in all_findings:
            lines.append(f"### [{f.get('severity', 'P2')}] {f.get('title', 'Untitled')} (`{persona}` / `{f.get('category', 'general')}`)")
            lines.append(f"- **Observed**: {f.get('observed', '')}")
            lines.append(f"- **Expected**: {f.get('expected', '')}")
            if f.get("repro"):
                lines.append(f"- **Repro**: `{f.get('repro')}`")
            lines.append("")

    report_path = Path(args.report).resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "report": str(report_path), "findings": len(all_findings)}))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic probe and sandbox runner for blind-lib-eval")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_probe = sub.add_parser("probe")
    p_probe.add_argument("--repo", required=True)
    p_probe.add_argument("--out", required=True)
    p_probe.set_defaults(func=cmd_probe)

    p_init = sub.add_parser("init")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", default="blind_lib")
    p_init.add_argument("--personas", default=",".join(DEFAULT_PERSONAS))
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown")
    p_td.add_argument("--out", required=True)
    p_td.add_argument("--keep-reports", action="store_true")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--probe", default=None)
    p_sum.add_argument("--report", required=True)
    p_sum.set_defaults(func=cmd_summarize)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
