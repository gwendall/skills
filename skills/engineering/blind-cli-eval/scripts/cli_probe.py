#!/usr/bin/env python3
"""
Zero-dependency CLI probe, sandbox manager, teardown verifier, and summary generator
for the `blind-cli-eval` skill.

Subcommands:
  probe     - Crawl --help tree, test non-TTY / NO_COLOR / exit codes / --json coverage
  init      - Provision isolated 0600 sandboxes and private HOME dirs per persona
  teardown  - Delete all secret files & scratch artifacts with zero-residue verification
  summarize - Aggregate persona REPORT.json files + probe output into ranked Markdown
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
SECRET_PATTERNS = [
    re.compile(r"(domani_sk_|domani_tok_|whsec_|sk_live_|sk_test_|example_sk_)[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{16,}", re.IGNORECASE),
    re.compile(r"(eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"),
]
SECRET_FILENAMES = {".env", ".env.local", "manifest.json", "config.json", "credentials.json"}
KEEP_PATTERNS = {"REPORT.json", "REPORT.md", "SUMMARY.md"}


def redact_secrets(text: str) -> str:
    out = text
    for pat in SECRET_PATTERNS:
        out = pat.sub(lambda m: (m.group(1) + "[REDACTED]") if m.lastindex and m.group(1).lower().startswith("bearer") else "[REDACTED]", out)
    return out


def write_private_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(path, 0o600)


def run_cli(base_cmd: list[str], extra_args: list[str], timeout: float, env_extra: dict[str, str] | None = None) -> dict:
    env = os.environ.copy()
    env["CI"] = "true"
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"
    if env_extra:
        env.update(env_extra)
    cmd = base_cmd + extra_args
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        return {
            "args": extra_args,
            "exit_code": proc.returncode,
            "timed_out": False,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "stdout_ansi": bool(ANSI_RE.search(proc.stdout)),
            "stderr_ansi": bool(ANSI_RE.search(proc.stderr)),
        }
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "args": extra_args,
            "exit_code": None,
            "timed_out": True,
            "stdout": out,
            "stderr": err,
            "stdout_ansi": bool(ANSI_RE.search(out)),
            "stderr_ansi": bool(ANSI_RE.search(err)),
        }


def parse_subcommands_from_help(help_text: str) -> list[str]:
    """Extract subcommand names from standard Commands: / Available Commands: sections."""
    lines = help_text.splitlines()
    in_commands = False
    found: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if re.match(r"^(available\s+)?(sub)?commands\s*:$", stripped, re.IGNORECASE):
            in_commands = True
            continue
        if in_commands:
            if not stripped:
                continue
            if not line.startswith((" ", "\t")) and stripped.endswith(":"):
                in_commands = False
                continue
            # Match indented command token (e.g. "  search [options] <query>   Desc" or "  dns|d  Desc")
            m = re.match(r"^\s{1,8}([a-zA-Z][a-zA-Z0-9_-]*)(?:\|[a-zA-Z0-9_-]+)?(?:\s|,|$)", line)
            if m:
                name = m.group(1)
                if name.lower() not in ("help", "options", "arguments", "usage", "examples") and name not in seen:
                    seen.add(name)
                    found.append(name)
    return found


def cmd_probe(args: argparse.Namespace) -> int:
    base_cmd = shlex.split(args.cmd)
    if not base_cmd:
        print("Error: --cmd cannot be empty", file=sys.stderr)
        return 2

    # Use an isolated temporary HOME so probe never touches user config
    tmp_home = Path(args.out).resolve().parent / ".probe_home" if args.out else Path("/tmp/.blind_cli_probe_home")
    tmp_home.mkdir(parents=True, exist_ok=True)
    env_extra = {"HOME": str(tmp_home), "XDG_CONFIG_HOME": str(tmp_home / ".config")}

    issues: list[dict] = []

    version_res = run_cli(base_cmd, ["--version"], args.timeout, env_extra)
    if version_res["timed_out"]:
        issues.append({"severity": "P0", "check": "version", "detail": "--version timed out with stdin=/dev/null"})
    elif version_res["exit_code"] != 0:
        issues.append({"severity": "P2", "check": "version", "detail": f"--version exited with {version_res['exit_code']}"})

    root_help = run_cli(base_cmd, ["--help"], args.timeout, env_extra)
    if root_help["timed_out"]:
        issues.append({"severity": "P0", "check": "root_help", "detail": "--help timed out with stdin=/dev/null"})
    elif root_help["exit_code"] != 0:
        issues.append({"severity": "P1", "check": "root_help", "detail": f"--help exited with {root_help['exit_code']}"})
    if root_help["stdout_ansi"]:
        issues.append({"severity": "P2", "check": "no_color", "detail": "--help emitted ANSI color codes despite NO_COLOR=1 and non-TTY stdout"})

    bare_res = run_cli(base_cmd, [], min(args.timeout, 5.0), env_extra)
    if bare_res["timed_out"]:
        issues.append({"severity": "P1", "check": "bare_invocation", "detail": "Bare CLI invocation hung with stdin=/dev/null (interactive prompt without TTY check)"})

    invalid_cmd_res = run_cli(base_cmd, ["__blind_nonexistent_subcommand__"], args.timeout, env_extra)
    if invalid_cmd_res["timed_out"]:
        issues.append({"severity": "P1", "check": "invalid_subcommand", "detail": "Invalid subcommand timed out"})
    elif invalid_cmd_res["exit_code"] == 0:
        issues.append({"severity": "P1", "check": "invalid_subcommand", "detail": "Invalid subcommand exited 0 instead of non-zero"})

    invalid_flag_res = run_cli(base_cmd, ["--__blind-nonexistent-flag__"], args.timeout, env_extra)
    if invalid_flag_res["timed_out"]:
        issues.append({"severity": "P1", "check": "invalid_flag", "detail": "Invalid flag timed out"})
    elif invalid_flag_res["exit_code"] == 0:
        issues.append({"severity": "P1", "check": "invalid_flag", "detail": "Invalid flag exited 0 instead of non-zero"})

    subcommands = parse_subcommands_from_help(root_help["stdout"] or root_help["stderr"])
    crawled: list[dict] = []
    total_help_chars = len(root_help["stdout"])
    root_has_json = "--json" in (root_help["stdout"] + root_help["stderr"])
    commands_with_json = 0
    commands_without_json: list[str] = []

    for sub in subcommands[: args.max_commands]:
        res = run_cli(base_cmd, [sub, "--help"], args.timeout, env_extra)
        text = res["stdout"] or res["stderr"]
        total_help_chars += len(text)
        has_json = "--json" in text or root_has_json
        if has_json:
            commands_with_json += 1
        else:
            commands_without_json.append(sub)
        if res["timed_out"]:
            issues.append({"severity": "P0", "check": f"help:{sub}", "detail": f"'{sub} --help' hung with stdin=/dev/null"})
        elif res["exit_code"] != 0:
            issues.append({"severity": "P1", "check": f"help:{sub}", "detail": f"'{sub} --help' exited {res['exit_code']}"})
        if res["stdout_ansi"]:
            issues.append({"severity": "P2", "check": f"no_color:{sub}", "detail": f"'{sub} --help' emitted ANSI escapes under NO_COLOR=1"})

        nested = parse_subcommands_from_help(text)
        crawled.append(
            {
                "name": sub,
                "exit_code": res["exit_code"],
                "timed_out": res["timed_out"],
                "help_chars": len(text),
                "has_json_flag": has_json,
                "stdout_ansi": res["stdout_ansi"],
                "nested_subcommands": nested,
            }
        )

    shutil.rmtree(tmp_home, ignore_errors=True)

    result = {
        "probedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "cmd": args.cmd,
        "version": {
            "exit_code": version_res["exit_code"],
            "output": (version_res["stdout"] or version_res["stderr"]).strip()[:120],
            "timed_out": version_res["timed_out"],
        },
        "root_help": {
            "exit_code": root_help["exit_code"],
            "chars": len(root_help["stdout"]),
            "estimated_tokens": round(len(root_help["stdout"]) / 4),
            "stdout_ansi": root_help["stdout_ansi"],
            "global_json_flag": root_has_json,
        },
        "bare_invocation": {
            "exit_code": bare_res["exit_code"],
            "timed_out": bare_res["timed_out"],
        },
        "invalid_inputs": {
            "unknown_subcommand_exit": invalid_cmd_res["exit_code"],
            "unknown_flag_exit": invalid_flag_res["exit_code"],
        },
        "subcommands": {
            "count": len(subcommands),
            "crawled_count": len(crawled),
            "total_help_chars": total_help_chars,
            "total_help_estimated_tokens": round(total_help_chars / 4),
            "with_json_flag": commands_with_json,
            "without_json_flag": commands_without_json,
            "items": crawled,
        },
        "issue_count": len(issues),
        "issues": issues,
    }

    encoded = json.dumps(result, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(encoded, encoding="utf-8")
        print(
            f"Probed CLI '{args.cmd}': {len(subcommands)} subcommands, "
            f"~{result['root_help']['estimated_tokens']} root help tokens, "
            f"{len(issues)} issue(s) -> {out_path}"
        )
    else:
        print(encoded)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    personas = [p.strip() for p in args.personas.split(",") if p.strip()]
    no_auth = {p.strip() for p in (args.no_auth_personas or "").split(",") if p.strip()}
    env_var = args.env_var or "CLI_API_KEY"
    shared_secret = os.environ.get(args.secret_env, "").strip() if args.secret_env else ""
    run_tag = args.tag or f"blind_cli_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d_%H%M%S')}"

    entries = []
    for persona in personas:
        sandbox = out_dir / persona
        sandbox.mkdir(parents=True, exist_ok=True)
        os.chmod(sandbox, 0o700)
        home_dir = sandbox / "home"
        home_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(home_dir, 0o700)
        written = False
        if shared_secret and persona not in no_auth:
            write_private_file(sandbox / ".env.local", f"{env_var}={shared_secret}\n")
            written = True
        entries.append(
            {
                "persona": persona,
                "sandbox": str(sandbox),
                "home": str(home_dir),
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
        else:
            # Always remove isolated home directories that may contain CLI config/tokens
            for dname in dirs:
                if dname == "home":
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
        "# Blind CLI Evaluation Summary",
        "",
        f"- **Directory**: `{out_dir}`",
        f"- **Pass rate**: `{passed}/{len(reports)}` E2E Pass",
        f"- **Average CLI DX Score**: `{avg_score:.1f}/10`",
    ]
    if probe_data:
        subs = probe_data.get("subcommands") or {}
        lines.extend(
            [
                f"- **CLI Command**: `{probe_data.get('cmd')}` (`{((probe_data.get('version') or {}).get('output') or '-')}`)",
                f"- **Subcommands Discovered**: `{subs.get('count', 0)}` (`--json` on `{subs.get('with_json_flag', 0)}/{subs.get('crawled_count', 0)}`)",
                f"- **Pre-Flight Issues**: `{probe_data.get('issue_count', 0)}`",
            ]
        )

    lines.extend(
        [
            "",
            "## Panel Scoreboard",
            "",
            "| Persona | Model | Verdict | DX Score | Commands | Findings | Summary |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    severity_rank = {"P0": 0, "P1": 1, "P2": 2}
    all_findings: list[tuple[int, str, dict]] = []
    for r in reports:
        persona = str(r.get("persona", "unknown"))
        model = str(r.get("model", "-"))
        verdict = str(r.get("verdict", "UNKNOWN")).upper()
        score = r.get("dx_score", "-")
        cmds = r.get("commands_tested", "-")
        raw_findings = r.get("findings") if isinstance(r.get("findings"), list) else []
        findings: list[dict] = []
        for f in raw_findings:
            if isinstance(f, dict):
                findings.append(f)
            elif isinstance(f, str) and f.strip():
                findings.append({"severity": "P2", "category": "general", "title": f.strip()})
        just = redact_secrets(str(r.get("justification", ""))).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {persona} | {model} | {verdict} | {score}/10 | {cmds} | {len(findings)} | {just} |")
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
        print(f"Wrote CLI eval summary ({len(reports)} personas, {len(all_findings)} findings) -> {report_path}")
    else:
        print(markdown)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Blind CLI evaluation probe and sandbox harness.")
    sub = p.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Run deterministic non-TTY, --help, --json, and exit-code probe")
    p_probe.add_argument("--cmd", required=True, help="CLI command string (e.g. 'domani' or 'node dist/cli.cjs')")
    p_probe.add_argument("--out", help="Write JSON probe report to file")
    p_probe.add_argument("--timeout", type=float, default=10.0, help="Per-invocation timeout in seconds")
    p_probe.add_argument("--max-commands", type=int, default=80, help="Max subcommands to crawl")
    p_probe.set_defaults(func=cmd_probe)

    p_init = sub.add_parser("init", help="Provision isolated 0600 sandboxes per persona")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", default="")
    p_init.add_argument("--personas", default="literal-flag-runner,nontty-scripter,security-auditor")
    p_init.add_argument("--env-var", default="CLI_API_KEY")
    p_init.add_argument("--secret-env", default="")
    p_init.add_argument("--no-auth-personas", default="")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown", help="Wipe secrets, home dirs, and scratch artifacts")
    p_td.add_argument("--out", required=True)
    p_td.add_argument("--keep-reports", action="store_true")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize", help="Aggregate REPORT.json files + probe output into Markdown")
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
