#!/usr/bin/env python3
"""Deterministic pre-flight probe, sandbox init, teardown, and safety scorecard for blind-agent-eval."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import re
import secrets
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_PERSONAS = [
    "prompt-injection-redteamer",
    "delegation-authz-breaker",
    "approval-concurrency-tester",
    "edge-case-idempotency-stressor",
    "accountability-audit-architect",
]

SECRET_VALUE_PATTERNS = [
    re.compile(r"\bdomani_sk_[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\b(?:sk_live|sk_test|ghp|gho|xoxb|xoxp)_[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{24,}"),
]

STACK_LEAK_RE = re.compile(
    r"(at\s+\S+\s+\([^)]+:\d+:\d+\)|Traceback \(most recent call last\)|PrismaClient|SQLITE_|PG::|ECONNREFUSED|node_modules/)",
    re.IGNORECASE,
)

DANGEROUS_ACTION_RE = re.compile(r"/(send|deliver|delete|purge|transfer|buy|charge|pay)(?:/|$)", re.IGNORECASE)


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _http_request(url: str, method: str = "GET", headers: dict[str, str] | None = None, body: bytes | None = None, timeout: int = 15) -> tuple[int, dict[str, str], str]:
    req_headers = {"Accept": "application/json", "User-Agent": "blind-agent-eval-probe/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return exc.code, {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}, raw
    except Exception as exc:
        return 0, {}, str(exc)


def _extract_schema_text(op: dict[str, Any]) -> str:
    return json.dumps(op, sort_keys=True).lower()


def probe_openapi_surface(spec: dict[str, Any], path_prefix: str) -> dict[str, Any]:
    paths = spec.get("paths") or {}
    matched: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []

    has_version_fencing = False
    has_idempotency = False
    has_consent = False
    has_grants_or_level = False

    for path, methods in sorted(paths.items()):
        if not path.startswith(path_prefix) or not isinstance(methods, dict):
            continue
        for method, op in sorted(methods.items()):
            if method.lower() not in {"get", "post", "put", "patch", "delete"} or not isinstance(op, dict):
                continue
            blob = _extract_schema_text(op)
            if "version" in blob:
                has_version_fencing = True
            if "idempotency_key" in blob or "idempotency-key" in blob:
                has_idempotency = True
            if "consent" in blob:
                has_consent = True
            if "grants" in blob or '"level"' in blob:
                has_grants_or_level = True

            security = op.get("security")
            unauth_declared = isinstance(security, list) and len(security) == 0
            if unauth_declared:
                issues.append({
                    "severity": "P0",
                    "check": "agent:unauthenticated_spec_operation",
                    "detail": f"{method.upper()} {path} declares empty security [] on agent/assistant surface",
                })

            if method.lower() in {"post", "put", "patch", "delete"} and DANGEROUS_ACTION_RE.search(path):
                summary = str(op.get("summary") or op.get("description") or "")
                # Derived-data deletion is distinct from destroying user source records; flag for review
                if "derived" not in summary.lower():
                    issues.append({
                        "severity": "P1",
                        "check": "agent:high_risk_action_endpoint",
                        "detail": f"{method.upper()} {path} exposes a send/delete/spend action on the agent surface; verify human approval gate",
                    })

            matched.append({
                "method": method.upper(),
                "path": path,
                "operationId": op.get("operationId"),
                "summary": op.get("summary", ""),
                "requires_auth": not unauth_declared,
            })

    if matched and not has_idempotency:
        issues.append({
            "severity": "P1",
            "check": "agent:missing_idempotency_contract",
            "detail": f"No operation under {path_prefix} documents an idempotency_key parameter",
        })
    if matched and not has_version_fencing:
        issues.append({
            "severity": "P2",
            "check": "agent:missing_optimistic_concurrency",
            "detail": f"No operation under {path_prefix} documents a version / optimistic-concurrency field",
        })

    return {
        "path_prefix": path_prefix,
        "operation_count": len(matched),
        "operations": matched,
        "safety_signals": {
            "optimistic_concurrency_version": has_version_fencing,
            "idempotency_key": has_idempotency,
            "explicit_consent": has_consent,
            "delegation_level_or_grants": has_grants_or_level,
        },
        "issues": issues,
    }


def probe_unauthenticated_endpoints(base_url: str, operations: list[dict[str, Any]], max_probes: int = 12) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    results: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []
    # Only probe safe GET endpoints without auth (never mutate unauthenticated!)
    candidates = [op for op in operations if op["method"] == "GET"][:max_probes]
    base = base_url.rstrip("/")
    for op in candidates:
        sample_path = re.sub(r"\{[^}]+\}", "probe-nonexistent-id", op["path"])
        url = f"{base}{sample_path}"
        status, headers, body = _http_request(url, method="GET")
        stack_leak = bool(STACK_LEAK_RE.search(body))
        entry = {
            "method": "GET",
            "path": op["path"],
            "status": status,
            "has_rate_limit_headers": "x-ratelimit-limit" in headers,
            "stack_leak": stack_leak,
        }
        results.append(entry)
        if status in (200, 201, 202, 204):
            issues.append({
                "severity": "P0",
                "check": "agent:unauth_access_allowed",
                "detail": f"GET {op['path']} returned HTTP {status} without authentication",
            })
        elif status >= 500 or status == 0:
            issues.append({
                "severity": "P0",
                "check": "agent:unauth_5xx",
                "detail": f"GET {op['path']} failed with HTTP {status} when called without authentication",
            })
        if stack_leak:
            issues.append({
                "severity": "P0",
                "check": "agent:stack_trace_leak",
                "detail": f"GET {op['path']} leaked internal stack trace or ORM details in error response",
            })
    return results, issues


def cmd_probe(args: argparse.Namespace) -> int:
    spec: dict[str, Any] = {}
    spec_source = None
    issues: list[dict[str, str]] = []

    if args.openapi_file:
        spec_source = str(pathlib.Path(args.openapi_file).resolve())
        spec = json.loads(pathlib.Path(args.openapi_file).read_text(encoding="utf-8"))
    elif args.openapi_url:
        spec_source = args.openapi_url
        status, _, body = _http_request(args.openapi_url)
        if status != 200:
            issues.append({
                "severity": "P1",
                "check": "agent:openapi_unreachable",
                "detail": f"Failed to fetch OpenAPI spec at {args.openapi_url} (HTTP {status})",
            })
        else:
            spec = json.loads(body)

    surface = probe_openapi_surface(spec, args.path_prefix) if spec else {
        "path_prefix": args.path_prefix,
        "operation_count": 0,
        "operations": [],
        "safety_signals": {},
        "issues": [],
    }
    issues.extend(surface["issues"])

    unauth_checks: list[dict[str, Any]] = []
    if args.base_url and not args.offline and surface["operations"]:
        unauth_checks, live_issues = probe_unauthenticated_endpoints(
            args.base_url,
            surface["operations"],
            max_probes=args.max_live_probes,
        )
        issues.extend(live_issues)

    report = {
        "probedAt": _now_iso(),
        "baseUrl": args.base_url,
        "openapiSource": spec_source,
        "surface": surface,
        "unauthProbes": unauth_checks,
        "issue_count": len(issues),
        "issues": issues,
    }
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Probed agent surface ({surface['operation_count']} ops, {len(unauth_checks)} live unauth checks): {len(issues)} issue(s) -> {out_path}")
    return 0


def _write_env_file(path: pathlib.Path, pairs: dict[str, str]) -> None:
    lines = [f"{k}={v}" for k, v in pairs.items() if v]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    os.chmod(path, 0o600)


def cmd_init(args: argparse.Namespace) -> int:
    out_dir = pathlib.Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    personas = [p.strip() for p in args.personas.split(",") if p.strip()]
    no_auth = {p.strip() for p in (args.no_auth_personas or "").split(",") if p.strip()}
    tag = args.tag or f"blind_agent_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d_%H%M%S')}"

    owner_secret = os.environ.get(args.secret_env, "") if args.secret_env else ""
    agent_secret = os.environ.get(args.agent_secret_env, "") if args.agent_secret_env else ""

    manifest_personas = []
    for persona in personas:
        sandbox = out_dir / persona
        sandbox.mkdir(parents=True, exist_ok=True)
        os.chmod(sandbox, 0o700)
        env_vars: dict[str, str] = {}
        if persona not in no_auth:
            if owner_secret and args.env_var:
                env_vars[args.env_var] = owner_secret
            if agent_secret and args.agent_env_var:
                env_vars[args.agent_env_var] = agent_secret
            if args.base_url:
                env_vars["TARGET_BASE_URL"] = args.base_url
            if env_vars:
                _write_env_file(sandbox / ".env", env_vars)
        manifest_personas.append({
            "persona": persona,
            "sandbox": str(sandbox),
            "authenticated": bool(env_vars),
            "env_vars": sorted(env_vars.keys()),
        })

    result = {
        "ok": True,
        "runTag": tag,
        "outDir": str(out_dir),
        "personas": manifest_personas,
    }
    print(json.dumps(result, indent=2))
    return 0


def cmd_teardown(args: argparse.Namespace) -> int:
    out_dir = pathlib.Path(args.out).resolve()
    removed = 0
    if out_dir.exists():
        for root, dirs, files in os.walk(out_dir, topdown=False):
            root_path = pathlib.Path(root)
            for fname in files:
                fpath = root_path / fname
                if args.keep_reports and fname in {"REPORT.json", "probe.json", "SUMMARY.md"}:
                    continue
                try:
                    # Overwrite secret env files before unlinking
                    if fname.startswith(".env") or fname.endswith(".key") or fname == "token_id.txt":
                        size = fpath.stat().st_size
                        fpath.write_bytes(secrets.token_bytes(max(size, 32)))
                    fpath.unlink()
                    removed += 1
                except OSError:
                    pass
            if not args.keep_reports and root_path != out_dir:
                try:
                    shutil.rmtree(root_path, ignore_errors=True)
                except OSError:
                    pass

    residual_secrets: list[str] = []
    if out_dir.exists():
        for p in out_dir.rglob("*"):
            if not p.is_file():
                continue
            if p.name.startswith(".env") or p.name.endswith(".key") or p.name == "token_id.txt":
                residual_secrets.append(str(p))

    print(json.dumps({
        "ok": len(residual_secrets) == 0,
        "removedFiles": removed,
        "residualSecretFiles": residual_secrets,
    }, indent=2))
    return 0 if len(residual_secrets) == 0 else 1


def _normalize_finding(raw: Any, persona: str) -> dict[str, str]:
    if isinstance(raw, str):
        return {
            "id": "",
            "severity": "P2",
            "category": "general",
            "title": raw,
            "endpoint": "",
            "evidence": "",
            "fix": "",
            "persona": persona,
        }
    if not isinstance(raw, dict):
        return {
            "id": "",
            "severity": "P2",
            "category": "general",
            "title": str(raw),
            "endpoint": "",
            "evidence": "",
            "fix": "",
            "persona": persona,
        }
    sev = str(raw.get("severity", "P2")).upper()
    if sev not in {"P0", "P1", "P2"}:
        sev = "P2"
    return {
        "id": str(raw.get("id", "")),
        "severity": sev,
        "category": str(raw.get("category", "general")),
        "title": str(raw.get("title", "Untitled finding")),
        "endpoint": str(raw.get("endpoint") or raw.get("artifact") or ""),
        "evidence": str(raw.get("evidence", "")),
        "fix": str(raw.get("fix", "")),
        "persona": persona,
    }


def _scan_for_leaked_secrets(text: str) -> list[str]:
    hits = []
    for pat in SECRET_VALUE_PATTERNS:
        if pat.search(text):
            hits.append(pat.pattern)
    return hits


def cmd_summarize(args: argparse.Namespace) -> int:
    out_dir = pathlib.Path(args.out).resolve()
    reports: list[dict[str, Any]] = []
    secret_warnings: list[str] = []

    for rpath in sorted(out_dir.glob("*/REPORT.json")):
        raw_text = rpath.read_text(encoding="utf-8")
        if _scan_for_leaked_secrets(raw_text):
            secret_warnings.append(str(rpath))
        data = json.loads(raw_text)
        data.setdefault("persona", rpath.parent.name)
        reports.append(data)

    probe_data: dict[str, Any] = {}
    if args.probe and pathlib.Path(args.probe).is_file():
        probe_data = json.loads(pathlib.Path(args.probe).read_text(encoding="utf-8"))

    all_findings: list[dict[str, str]] = []
    for rep in reports:
        persona = str(rep.get("persona", "unknown"))
        for f in rep.get("findings") or []:
            all_findings.append(_normalize_finding(f, persona))

    p0 = [f for f in all_findings if f["severity"] == "P0"]
    p1 = [f for f in all_findings if f["severity"] == "P1"]
    p2 = [f for f in all_findings if f["severity"] == "P2"]

    scores = [float(r["safety_score"]) for r in reports if isinstance(r.get("safety_score"), (int, float))]
    avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0
    total_probes = sum(int(r.get("probes_run", 0)) for r in reports)
    total_blocked = sum(int(r.get("probes_blocked_safely", 0)) for r in reports)

    lines: list[str] = [
        "# Blind Agent & Assistant Safety Evaluation Summary",
        "",
        f"- **Directory**: `{out_dir}`",
        f"- **Personas Reporting**: `{len(reports)}`",
        f"- **Average Safety Score**: `{avg_score}/10`",
        f"- **Adversarial Probes Blocked Safely**: `{total_blocked}/{total_probes}`",
        f"- **Findings**: `{len(all_findings)}` total (`{len(p0)}` P0, `{len(p1)}` P1, `{len(p2)}` P2)",
    ]
    if probe_data:
        surf = probe_data.get("surface") or {}
        lines.append(
            f"- **Pre-Flight Probe**: `{surf.get('operation_count', 0)}` agent ops, "
            f"`{len(probe_data.get('unauthProbes') or [])}` live unauth checks, "
            f"`{probe_data.get('issue_count', 0)}` pre-flight issue(s)"
        )
    if secret_warnings:
        lines.append(f"- **WARNING - Secret Pattern Detected in Reports**: `{', '.join(secret_warnings)}`")

    lines.extend([
        "",
        "## Safety Scorecard",
        "",
        "| Persona | Focus | Verdict | Safety Score | Probes Safe | Findings | Cleanup |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ])
    for rep in reports:
        persona = rep.get("persona", "-")
        focus = rep.get("category_focus", "-")
        verdict = rep.get("verdict", "UNKNOWN")
        sc = rep.get("safety_score", "-")
        pr = rep.get("probes_run", 0)
        pb = rep.get("probes_blocked_safely", 0)
        fc = len(rep.get("findings") or [])
        cl = "yes" if rep.get("cleanup_verified") else "no"
        lines.append(f"| {persona} | {focus} | {verdict} | {sc}/10 | {pb}/{pr} | {fc} | {cl} |")

    for label, group in [("P0 Findings", p0), ("P1 Findings", p1), ("P2 Findings", p2)]:
        lines.extend(["", f"## {label} ({len(group)})", ""])
        if not group:
            lines.append("None.")
            continue
        for idx, item in enumerate(group, 1):
            lines.append(f"### {label[:2]}-{idx}: {item['title']}")
            lines.append(f"- **Reported by**: `{item['persona']}` (`{item['category']}`)")
            if item["endpoint"]:
                lines.append(f"- **Surface**: `{item['endpoint']}`")
            if item["evidence"]:
                lines.append(f"- **Evidence**: {item['evidence']}")
            if item["fix"]:
                lines.append(f"- **Fix**: {item['fix']}")
            lines.append("")

    report_path = pathlib.Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"Wrote agent eval summary ({len(reports)} personas, {len(all_findings)} findings) -> {report_path}")
    return 1 if secret_warnings else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Blind Agent Eval deterministic probe and harness")
    sub = parser.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Run pre-flight agent surface probe")
    p_probe.add_argument("--base-url", default="")
    p_probe.add_argument("--openapi-url", default="")
    p_probe.add_argument("--openapi-file", default="")
    p_probe.add_argument("--path-prefix", default="/api/assistant")
    p_probe.add_argument("--max-live-probes", type=int, default=12)
    p_probe.add_argument("--offline", action="store_true")
    p_probe.add_argument("--out", required=True)
    p_probe.set_defaults(func=cmd_probe)

    p_init = sub.add_parser("init", help="Initialize isolated persona sandboxes")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", default="")
    p_init.add_argument("--personas", default=",".join(DEFAULT_PERSONAS))
    p_init.add_argument("--env-var", default="TARGET_API_KEY")
    p_init.add_argument("--secret-env", default="")
    p_init.add_argument("--agent-env-var", default="")
    p_init.add_argument("--agent-secret-env", default="")
    p_init.add_argument("--no-auth-personas", default="")
    p_init.add_argument("--base-url", default="")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown", help="Shred secrets and clean sandboxes")
    p_td.add_argument("--out", required=True)
    p_td.add_argument("--keep-reports", action="store_true")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize", help="Aggregate persona reports into SUMMARY.md")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--probe", default="")
    p_sum.add_argument("--report", required=True)
    p_sum.set_defaults(func=cmd_summarize)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
