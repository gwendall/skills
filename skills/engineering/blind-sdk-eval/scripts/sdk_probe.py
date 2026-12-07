#!/usr/bin/env python3
"""
Zero-dependency SDK packaging, typing, and OpenAPI parity probe + sandbox/teardown/summary
harness for the `blind-sdk-eval` skill.

Subcommands:
  probe     - Inspect TS/JS & Python SDK packages and diff API path coverage vs OpenAPI
  init      - Provision isolated 0600 sandboxes per persona
  teardown  - Delete secret files and scratch projects with zero-residue verification
  summarize - Aggregate persona REPORT.json files + probe output into ranked Markdown
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"(domani_sk_|domani_tok_|whsec_|sk_live_|sk_test_|example_sk_)[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{16,}", re.IGNORECASE),
    re.compile(r"(eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"),
]
SECRET_FILENAMES = {".env", ".env.local", "manifest.json"}
KEEP_PATTERNS = {"REPORT.json", "REPORT.md", "SUMMARY.md"}
API_PATH_RE = re.compile(r"""['"`](/api/[A-Za-z0-9_{}$/.\-]+)""")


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


def normalize_api_path(raw: str) -> str:
    """Normalize template interpolation like /api/domains/${domain}/dns or /api/domains/{domain}/dns -> /api/domains/{}/dns."""
    path = raw.split("?", 1)[0].rstrip("/")
    # Strip JS ${...} and Python {...} interpolations to canonical {}
    path = re.sub(r"\$\{[^}]+\}", "{}", path)
    path = re.sub(r"\{[^}]+\}", "{}", path)
    return path


def extract_api_paths_from_files(root: Path, extensions: tuple[str, ...]) -> set[str]:
    paths: set[str] = set()
    if not root.is_dir():
        return paths
    for p in root.rglob("*"):
        if not p.is_file() or p.suffix not in extensions:
            continue
        if any(part in ("node_modules", "dist", "__pycache__", ".venv", "venv", "__tests__", "tests") for part in p.parts):
            continue
        if ".test." in p.name or p.name.startswith("test_"):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in API_PATH_RE.findall(text):
            norm = normalize_api_path(match)
            if norm.startswith("/api/"):
                paths.add(norm)
    return paths


def inspect_ts_sdk(ts_dir: Path) -> dict:
    issues: list[dict] = []
    pkg_path = ts_dir / "package.json"
    if not pkg_path.is_file():
        return {"present": False, "error": f"package.json not found in {ts_dir}"}

    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    exports = pkg.get("exports")
    pkg_type = pkg.get("type", "commonjs")
    has_esm_export = False
    has_cjs_export = False
    if isinstance(exports, dict):
        root_exp = exports.get(".") if "." in exports else exports
        if isinstance(root_exp, dict):
            has_esm_export = "import" in root_exp or (pkg_type == "module" and "default" in root_exp)
            has_cjs_export = "require" in root_exp or (pkg_type != "module" and "default" in root_exp)
    elif pkg.get("main"):
        has_cjs_export = pkg_type != "module"
        has_esm_export = pkg_type == "module"

    if not (has_esm_export and has_cjs_export):
        issues.append(
            {
                "severity": "P2",
                "check": "ts:dual_esm_cjs",
                "detail": f"TS package only advertises {'ESM' if has_esm_export else 'CJS'} (type={pkg_type}, exports={exports}); consider dual ESM+CJS exports",
            }
        )

    files_list = pkg.get("files")
    if isinstance(files_list, list) and "README.md" not in files_list and not (ts_dir / "README.md").is_file():
        issues.append({"severity": "P2", "check": "ts:readme", "detail": "No README.md found inside TS SDK directory"})

    dist_dir = ts_dir / "dist"
    dts_files = sorted(str(p.relative_to(ts_dir)) for p in dist_dir.rglob("*.d.ts")) if dist_dir.is_dir() else []
    if not dts_files:
        issues.append({"severity": "P1", "check": "ts:dts", "detail": "No built .d.ts files found in dist/ (run build before packaging)"})

    deps = pkg.get("dependencies") or {}
    readme_path = ts_dir / "README.md"
    readme_text = readme_path.read_text(encoding="utf-8", errors="ignore") if readme_path.is_file() else ""
    code_blocks = len(re.findall(r"```[a-zA-Z]*\n", readme_text))

    api_paths = extract_api_paths_from_files(ts_dir / "src" if (ts_dir / "src").is_dir() else ts_dir, (".ts", ".js", ".mjs"))

    # Check if URL path parameters are encoded
    src_root = ts_dir / "src" if (ts_dir / "src").is_dir() else ts_dir
    unencoded_interpolations: list[str] = []
    for p in src_root.rglob("*.ts"):
        if ".test." in p.name or "__tests__" in p.parts:
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"`(/api/[^`]*\$\{(?!encodeURIComponent)([A-Za-z0-9_.]+)\}[^`]*)`", txt):
            unencoded_interpolations.append(f"{p.name}: {m.group(1)[:80]}")
    if unencoded_interpolations:
        issues.append(
            {
                "severity": "P2",
                "check": "ts:path_encoding",
                "detail": f"{len(unencoded_interpolations)} API template(s) interpolate path params without encodeURIComponent (sample: {unencoded_interpolations[0]})",
            }
        )

    return {
        "present": True,
        "name": pkg.get("name"),
        "version": pkg.get("version"),
        "type": pkg_type,
        "has_esm_export": has_esm_export,
        "has_cjs_export": has_cjs_export,
        "runtime_dependencies": list(deps.keys()),
        "dts_files": dts_files,
        "readme_exists": readme_path.is_file(),
        "readme_code_blocks": code_blocks,
        "repository": pkg.get("repository"),
        "api_path_count": len(api_paths),
        "api_paths": sorted(api_paths),
        "unencoded_path_interpolations_count": len(unencoded_interpolations),
        "issues": issues,
    }


def inspect_py_sdk(py_dir: Path) -> dict:
    issues: list[dict] = []
    pyproject = py_dir / "pyproject.toml"
    if not pyproject.is_file():
        return {"present": False, "error": f"pyproject.toml not found in {py_dir}"}

    toml_text = pyproject.read_text(encoding="utf-8", errors="ignore")
    name_m = re.search(r'^name\s*=\s*"([^"]+)"', toml_text, re.MULTILINE)
    ver_m = re.search(r'^version\s*=\s*"([^"]+)"', toml_text, re.MULTILINE)
    req_py_m = re.search(r'^requires-python\s*=\s*"([^"]+)"', toml_text, re.MULTILINE)

    py_typed = list(py_dir.rglob("py.typed"))
    if not py_typed:
        issues.append({"severity": "P2", "check": "py:py_typed", "detail": "Missing PEP 561 py.typed marker file for type checkers (mypy/pyright)"})

    public_classes: list[str] = []
    public_methods: list[str] = []
    has_custom_repr = False
    for p in py_dir.rglob("*.py"):
        if any(part in ("tests", "__pycache__", ".venv", "venv", "build", "dist") for part in p.parts):
            continue
        if p.name.startswith("test_"):
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError as exc:
            issues.append({"severity": "P0", "check": f"py:syntax:{p.name}", "detail": str(exc)})
            continue
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                public_classes.append(node.name)
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if item.name == "__repr__":
                            has_custom_repr = True
                        elif not item.name.startswith("_"):
                            public_methods.append(f"{node.name}.{item.name}")

    readme_path = py_dir / "README.md"
    readme_text = readme_path.read_text(encoding="utf-8", errors="ignore") if readme_path.is_file() else ""
    code_blocks = len(re.findall(r"```[a-zA-Z]*\n", readme_text))

    api_paths = extract_api_paths_from_files(py_dir, (".py",))

    # Check if User-Agent is set in stdlib urllib calls (default Python-urllib often triggers WAF 403)
    all_py_src = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in py_dir.rglob("*.py")
        if not any(part in ("tests", "__pycache__", ".venv", "venv") for part in p.parts)
    )
    uses_urllib = "urllib.request" in all_py_src
    sets_user_agent = bool(re.search(r"user-agent", all_py_src, re.IGNORECASE))
    if uses_urllib and not sets_user_agent:
        issues.append(
            {
                "severity": "P1",
                "check": "py:user_agent",
                "detail": "Uses urllib.request without setting a custom User-Agent (Cloudflare/WAF often rejects default Python-urllib)",
            }
        )

    return {
        "present": True,
        "name": name_m.group(1) if name_m else None,
        "version": ver_m.group(1) if ver_m else None,
        "requires_python": req_py_m.group(1) if req_py_m else None,
        "has_py_typed": bool(py_typed),
        "has_custom_repr": has_custom_repr,
        "uses_urllib": uses_urllib,
        "sets_user_agent": sets_user_agent,
        "public_classes": sorted(set(public_classes)),
        "public_method_count": len(public_methods),
        "readme_exists": readme_path.is_file(),
        "readme_code_blocks": code_blocks,
        "api_path_count": len(api_paths),
        "api_paths": sorted(api_paths),
        "issues": issues,
    }


def load_openapi(source: str) -> dict | None:
    if not source:
        return None
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": "blind-sdk-eval/1.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    p = Path(source)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def cmd_probe(args: argparse.Namespace) -> int:
    ts_info = inspect_ts_sdk(Path(args.ts_dir).resolve()) if args.ts_dir else None
    py_info = inspect_py_sdk(Path(args.py_dir).resolve()) if args.py_dir else None

    issues: list[dict] = []
    if ts_info and isinstance(ts_info.get("issues"), list):
        issues.extend(ts_info["issues"])
    if py_info and isinstance(py_info.get("issues"), list):
        issues.extend(py_info["issues"])

    openapi_diff = None
    if args.openapi:
        spec = load_openapi(args.openapi)
        if isinstance(spec, dict) and isinstance(spec.get("paths"), dict):
            spec_paths = {normalize_api_path(p) for p in spec["paths"].keys()}
            ts_paths = set(ts_info.get("api_paths", [])) if ts_info and ts_info.get("present") else set()
            py_paths = set(py_info.get("api_paths", [])) if py_info and py_info.get("present") else set()

            ts_stale = sorted(p for p in ts_paths if p not in spec_paths)
            py_stale = sorted(p for p in py_paths if p not in spec_paths)
            ts_only = sorted(ts_paths - py_paths) if (ts_info and py_info) else []
            py_only = sorted(py_paths - ts_paths) if (ts_info and py_info) else []

            if ts_stale:
                issues.append(
                    {
                        "severity": "P1",
                        "check": "openapi:ts_stale_paths",
                        "detail": f"TS SDK references {len(ts_stale)} path(s) absent from OpenAPI: {ts_stale[:10]}",
                    }
                )
            if py_stale:
                issues.append(
                    {
                        "severity": "P1",
                        "check": "openapi:py_stale_paths",
                        "detail": f"Python SDK references {len(py_stale)} path(s) absent from OpenAPI: {py_stale[:10]}",
                    }
                )
            openapi_diff = {
                "source": args.openapi,
                "openapi_path_count": len(spec_paths),
                "ts_matched_count": len(ts_paths & spec_paths),
                "py_matched_count": len(py_paths & spec_paths),
                "ts_stale_paths": ts_stale,
                "py_stale_paths": py_stale,
                "ts_only_vs_py": ts_only,
                "py_only_vs_ts": py_only,
                "missing_from_both_count": len(spec_paths - (ts_paths | py_paths)),
            }

    result = {
        "probedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "typescript": ts_info,
        "python": py_info,
        "openapi_parity": openapi_diff,
        "issue_count": len(issues),
        "issues": issues,
    }
    encoded = json.dumps(result, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(encoded, encoding="utf-8")
        print(f"Probed SDKs: {len(issues)} pre-flight issue(s) -> {out_path}")
    else:
        print(encoded)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    personas = [p.strip() for p in args.personas.split(",") if p.strip()]
    no_auth = {p.strip() for p in (args.no_auth_personas or "").split(",") if p.strip()}
    env_var = args.env_var or "SDK_API_KEY"
    shared_secret = os.environ.get(args.secret_env, "").strip() if args.secret_env else ""
    run_tag = args.tag or f"blind_sdk_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d_%H%M%S')}"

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
        for dname in dirs:
            if not args.keep_reports or dname in ("node_modules", "venv", ".venv", "esm-app", "cjs-app"):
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
        "# Blind SDK Evaluation Summary",
        "",
        f"- **Directory**: `{out_dir}`",
        f"- **Pass rate**: `{passed}/{len(reports)}` E2E Pass",
        f"- **Average SDK DX Score**: `{avg_score:.1f}/10`",
    ]
    if probe_data:
        ts_p = probe_data.get("typescript") or {}
        py_p = probe_data.get("python") or {}
        oa = probe_data.get("openapi_parity") or {}
        if ts_p.get("present"):
            lines.append(
                f"- **TypeScript SDK**: `{ts_p.get('name')}@{ts_p.get('version')}` "
                f"(ESM={ts_p.get('has_esm_export')}, CJS={ts_p.get('has_cjs_export')}, `{ts_p.get('api_path_count')}` API paths)"
            )
        if py_p.get("present"):
            lines.append(
                f"- **Python SDK**: `{py_p.get('name')}@{py_p.get('version')}` "
                f"(py.typed={py_p.get('has_py_typed')}, `{py_p.get('api_path_count')}` API paths)"
            )
        if oa:
            lines.append(
                f"- **OpenAPI Parity**: `{oa.get('openapi_path_count')}` spec paths | "
                f"TS matched `{oa.get('ts_matched_count')}` (stale `{len(oa.get('ts_stale_paths') or [])}`), "
                f"PY matched `{oa.get('py_matched_count')}` (stale `{len(oa.get('py_stale_paths') or [])}`)"
            )
        lines.append(f"- **Pre-Flight Issues**: `{probe_data.get('issue_count', 0)}`")

    lines.extend(
        [
            "",
            "## Panel Scoreboard",
            "",
            "| Persona | Language | Model | Verdict | DX Score | Findings | Summary |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    severity_rank = {"P0": 0, "P1": 1, "P2": 2}
    all_findings: list[tuple[int, str, dict]] = []
    for r in reports:
        persona = str(r.get("persona", "unknown"))
        lang = str(r.get("sdk_language", "-"))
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
        lines.append(f"| {persona} | {lang} | {model} | {verdict} | {score}/10 | {len(findings)} | {just} |")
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
        print(f"Wrote SDK eval summary ({len(reports)} personas, {len(all_findings)} findings) -> {report_path}")
    else:
        print(markdown)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Blind SDK evaluation probe and sandbox harness.")
    sub = p.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Inspect TS/JS and Python SDK packaging, typing, and OpenAPI parity")
    p_probe.add_argument("--ts-dir", default="", help="Path to TypeScript/JS SDK directory")
    p_probe.add_argument("--py-dir", default="", help="Path to Python SDK directory")
    p_probe.add_argument("--openapi", default="", help="URL or file path to OpenAPI JSON spec")
    p_probe.add_argument("--out", default="", help="Write JSON probe report to file")
    p_probe.set_defaults(func=cmd_probe)

    p_init = sub.add_parser("init", help="Provision isolated 0600 sandboxes per persona")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", default="")
    p_init.add_argument("--personas", default="ts-cold-starter,py-cold-starter,contract-security-architect")
    p_init.add_argument("--env-var", default="SDK_API_KEY")
    p_init.add_argument("--secret-env", default="")
    p_init.add_argument("--no-auth-personas", default="")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown", help="Wipe secrets and scratch directories")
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
