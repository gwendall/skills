#!/usr/bin/env python3
"""Zero-dependency local sandbox, secret-wiping teardown, and report summarizer
for blind multi-model API evaluations.

Usage:
  python3 harness.py init --out /tmp/blind_abcd1234 --tag blind_abcd1234 \
    --personas vibe-coder,cold-start-python,prod-architect,security-auditor,dx-critic \
    [--env-var API_KEY] [--secret-env TARGET_API_KEY | --manifest accounts.json] \
    [--no-auth-personas dx-critic]

  python3 harness.py teardown --out /tmp/blind_abcd1234 [--keep-reports]

  python3 harness.py summarize --out /tmp/blind_abcd1234 [--report /tmp/blind_abcd1234/summary.md]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import secrets
import shutil
import stat
import sys
from pathlib import Path

SECRET_FILENAMES = {".env", ".env.local", "manifest.json", "baseline.json"}
REPORT_FILENAMES = {"REPORT.json", "REPORT.md"}

SECRET_PATTERNS = [
    re.compile(r"\b(sk_(?:live|test)_[A-Za-z0-9_-]{8,})\b"),
    re.compile(r"\b(whsec_[A-Za-z0-9_-]{8,})\b"),
    re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{16,})\b"),
    re.compile(r"\b(pat_[A-Za-z0-9_-]{12,})\b"),
    re.compile(r"\b([a-z][a-z0-9]{1,15}_sk_[A-Za-z0-9_-]{8,})\b"),
    re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9._~+/=-]{16,})"),
]


def redact_secrets(text: str) -> str:
    """Redact common API key / Bearer token patterns before writing reports."""
    out = text
    for pat in SECRET_PATTERNS:
        if pat.groups == 2:
            out = pat.sub(lambda m: f"{m.group(1)}[REDACTED]", out)
        else:
            out = pat.sub(lambda m: f"{m.group(1)[:8]}...[REDACTED]", out)
    return out


def validate_safe_name(name: str, label: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name):
        raise ValueError(f"Invalid {label}: {name!r}")
    return name


def write_private_file(path: Path, content: str) -> None:
    """Create or overwrite a file with 0600 permissions."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def cmd_init(args: argparse.Namespace) -> int:
    run_tag = validate_safe_name(args.tag or f"blind_{secrets.token_hex(4)}", "runTag")
    env_var = validate_safe_name(args.env_var, "env-var")
    personas = [
        validate_safe_name(p.strip(), "persona")
        for p in args.personas.split(",")
        if p.strip()
    ]
    if not personas:
        print("Error: --personas must contain at least one persona.", file=sys.stderr)
        return 2

    no_auth = {
        validate_safe_name(p.strip(), "no-auth persona")
        for p in (args.no_auth_personas or "").split(",")
        if p.strip()
    }

    per_persona_keys: dict[str, str] = {}
    shared_secret: str | None = None

    if args.manifest:
        manifest_data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        for acct in manifest_data.get("accounts", []):
            p_name = acct.get("persona")
            p_key = acct.get("key")
            if p_name and p_key:
                per_persona_keys[p_name] = str(p_key)
    elif args.secret_env:
        shared_secret = os.environ.get(args.secret_env)
        if not shared_secret:
            print(
                f"Error: environment variable {args.secret_env!r} is unset or empty.",
                file=sys.stderr,
            )
            return 2

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    manifest_entries = []
    for persona in personas:
        sandbox = out_dir / persona
        sandbox.mkdir(parents=True, exist_ok=True)
        os.chmod(sandbox, 0o700)
        key = None if persona in no_auth else per_persona_keys.get(persona, shared_secret)
        env_written = False
        if key:
            write_private_file(sandbox / ".env.local", f"{env_var}={key}\n")
            env_written = True
        manifest_entries.append(
            {
                "persona": persona,
                "sandbox": str(sandbox),
                "authenticated": env_written,
                "env_var": env_var if env_written else None,
            }
        )

    manifest = {
        "runTag": run_tag,
        "createdAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "outDir": str(out_dir),
        "personas": manifest_entries,
    }
    write_private_file(out_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")

    print(
        json.dumps(
            {
                "ok": True,
                "runTag": run_tag,
                "outDir": str(out_dir),
                "manifest": str(out_dir / "manifest.json"),
                "personas": manifest_entries,
            },
            indent=2,
        )
    )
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
            if fname in SECRET_FILENAMES or not (args.keep_reports and fname in REPORT_FILENAMES):
                fpath.unlink()
                removed += 1
        if not args.keep_reports:
            for dname in dirs:
                dpath = root_path / dname
                shutil.rmtree(dpath, ignore_errors=True)

    if not args.keep_reports:
        shutil.rmtree(out_dir, ignore_errors=True)

    # Independent zero-residue check for any remaining secret files
    residual: list[str] = []
    if out_dir.exists():
        for root, _, files in os.walk(out_dir):
            for fname in files:
                if fname in SECRET_FILENAMES:
                    residual.append(str(Path(root) / fname))

    ok = len(residual) == 0
    print(
        json.dumps(
            {
                "ok": ok,
                "outDir": str(out_dir),
                "keepReports": bool(args.keep_reports),
                "removedFiles": removed,
                "residualSecretFiles": residual,
            },
            indent=2,
        )
    )
    return 0 if ok else 1


def load_persona_reports(out_dir: Path) -> list[dict]:
    reports: list[dict] = []
    for child in sorted(out_dir.iterdir()):
        if not child.is_dir():
            continue
        json_path = child / "REPORT.json"
        if json_path.is_file():
            data = json.loads(json_path.read_text(encoding="utf-8"))
            data.setdefault("persona", child.name)
            reports.append(data)
    return reports


def cmd_summarize(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    if not out_dir.is_dir():
        print(f"Error: directory not found: {out_dir}", file=sys.stderr)
        return 2

    reports = load_persona_reports(out_dir)
    scores = [
        float(r["dx_score"])
        for r in reports
        if isinstance(r.get("dx_score"), (int, float))
    ]
    avg_score = sum(scores) / len(scores) if scores else 0.0
    passed = sum(1 for r in reports if str(r.get("verdict", "")).upper() == "PASS")

    lines = [
        "# Blind API Evaluation Summary",
        "",
        f"- **Directory**: `{out_dir}`",
        f"- **Pass rate**: `{passed}/{len(reports)}` E2E Pass",
        f"- **Average DX Score**: `{avg_score:.1f}/10`",
        "",
        "## Panel Scoreboard",
        "",
        "| Persona | Model | Verdict | DX Score | Findings | Summary |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    severity_rank = {"P0": 0, "P1": 1, "P2": 2}
    all_findings: list[tuple[int, str, dict]] = []

    for r in reports:
        persona = str(r.get("persona", "unknown"))
        model = str(r.get("model", "-"))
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
        lines.append(f"| {persona} | {model} | {verdict} | {score}/10 | {len(findings)} | {just} |")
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
        print(f"Wrote summary report ({len(reports)} personas, {len(all_findings)} findings) -> {report_path}")
    else:
        print(markdown)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Blind API eval local sandbox harness")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Create isolated /tmp sandboxes and 0600 .env.local files")
    p_init.add_argument("--out", required=True, help="Output run directory (e.g. /tmp/blind_abcd1234)")
    p_init.add_argument("--tag", help="Unique run tag (default: blind_<random hex>)")
    p_init.add_argument("--personas", required=True, help="Comma-separated persona IDs")
    p_init.add_argument("--env-var", default="API_KEY", help="Env var name written to .env.local")
    p_init.add_argument("--secret-env", help="Host env var holding a shared scoped zero-spend token")
    p_init.add_argument("--manifest", help="Mode A JSON manifest with per-persona keys")
    p_init.add_argument("--no-auth-personas", default="", help="Comma-separated personas that stay unauthenticated")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown", help="Wipe local secret files and temp sandboxes")
    p_td.add_argument("--out", required=True, help="Output run directory")
    p_td.add_argument("--keep-reports", action="store_true", help="Keep REPORT.json and REPORT.md files")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize", help="Generate Markdown scoreboard and findings report")
    p_sum.add_argument("--out", required=True, help="Output run directory containing persona folders")
    p_sum.add_argument("--report", help="Destination Markdown path (defaults to stdout)")
    p_sum.set_defaults(func=cmd_summarize)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
