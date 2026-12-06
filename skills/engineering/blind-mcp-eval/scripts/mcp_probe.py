#!/usr/bin/env python3
"""Zero-dependency MCP Streamable HTTP probe, sandbox manager, secret-wiping
teardown, and report summarizer for blind multi-model MCP evaluations.

Usage:
  python3 mcp_probe.py probe --url https://example.com/mcp [--token-env MCP_TOKEN] [--out probe.json]
  python3 mcp_probe.py init --out /tmp/blind_mcp_1234 --tag blind_mcp_1234 \
    --personas literal-tool-caller,protocol-oauth-dev,schema-budget-architect,security-mcp-auditor,workflow-builder \
    [--env-var MCP_TOKEN] [--secret-env TARGET_MCP_TOKEN] [--no-auth-personas protocol-oauth-dev]
  python3 mcp_probe.py teardown --out /tmp/blind_mcp_1234 [--keep-reports]
  python3 mcp_probe.py summarize --out /tmp/blind_mcp_1234 [--probe probe-auth.json] [--report summary.md]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import secrets
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = "blind-mcp-eval/1.0"
SECRET_FILENAMES = {".env", ".env.local", "manifest.json", "baseline.json"}
KEEP_PATTERNS = ("REPORT.json", "REPORT.md")

SECRET_PATTERNS = [
    re.compile(r"\b(sk_(?:live|test)_[A-Za-z0-9_-]{8,})\b"),
    re.compile(r"\b(whsec_[A-Za-z0-9_-]{8,})\b"),
    re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{16,})\b"),
    re.compile(r"\b(pat_[A-Za-z0-9_-]{12,})\b"),
    re.compile(r"\b([a-z][a-z0-9]{1,15}_sk_[A-Za-z0-9_-]{8,})\b"),
    re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9._~+/=-]{16,})"),
]

DESTRUCTIVE_VERBS = (
    "delete",
    "remove",
    "revoke",
    "cancel",
    "purge",
    "destroy",
    "buy",
    "purchase",
    "pay",
    "charge",
    "transfer",
    "send",
)

STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "your",
    "into",
    "when",
    "will",
    "only",
    "all",
    "are",
    "not",
    "can",
    "use",
    "get",
    "set",
    "returns",
    "return",
    "list",
}


def redact_secrets(text: str) -> str:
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


def http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 20.0,
) -> dict:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return {
                "status": resp.status,
                "headers": resp_headers,
                "body": raw.decode("utf-8", errors="replace"),
            }
    except urllib.error.HTTPError as err:
        raw = err.read() if err.fp else b""
        resp_headers = {k.lower(): v for k, v in err.headers.items()} if err.headers else {}
        return {
            "status": err.code,
            "headers": resp_headers,
            "body": raw.decode("utf-8", errors="replace"),
        }
    except Exception as exc:
        return {"status": 0, "headers": {}, "body": "", "error": str(exc)}


def parse_mcp_payload(content_type: str, body: str) -> tuple[dict | None, str | None]:
    """Parse either application/json or text/event-stream MCP JSON-RPC responses."""
    text = body.strip()
    if not text:
        return None, None
    if "text/event-stream" in content_type.lower() or text.startswith(("event:", "data:")):
        last_obj = None
        for line in text.splitlines():
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if not chunk or chunk == "[DONE]":
                    continue
                try:
                    parsed = json.loads(chunk)
                    if isinstance(parsed, dict):
                        last_obj = parsed
                except json.JSONDecodeError:
                    pass
        if last_obj is not None:
            return last_obj, None
        return None, "Could not parse JSON payload from SSE response"
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed, None
        return None, f"Expected JSON object, got {type(parsed).__name__}"
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON: {exc}"


def mcp_rpc(
    url: str,
    method: str,
    params: dict | None = None,
    *,
    rpc_id: int | None = 1,
    token: str | None = None,
    session_id: str | None = None,
    timeout: float = 20.0,
) -> dict:
    payload: dict = {"jsonrpc": "2.0", "method": method}
    if rpc_id is not None:
        payload["id"] = rpc_id
    if params is not None:
        payload["params"] = params
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if session_id:
        headers["Mcp-Session-Id"] = session_id

    resp = http_request(
        url,
        method="POST",
        headers=headers,
        body=json.dumps(payload).encode("utf-8"),
        timeout=timeout,
    )
    ct = resp["headers"].get("content-type", "")
    parsed, parse_err = parse_mcp_payload(ct, resp["body"])
    return {
        "status": resp["status"],
        "content_type": ct,
        "session_id": resp["headers"].get("mcp-session-id"),
        "www_authenticate": resp["headers"].get("www-authenticate"),
        "rate_limit": {
            k: v
            for k, v in resp["headers"].items()
            if k.startswith("x-ratelimit-") or k == "retry-after"
        },
        "json": parsed,
        "parse_error": parse_err,
        "raw_excerpt": redact_secrets(resp["body"][:400]) if parsed is None else None,
        "network_error": resp.get("error"),
    }


def find_nullable_keys(node: object, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(node, dict):
        if node.get("nullable") is True:
            hits.append(path or "$")
        for k, v in node.items():
            hits.extend(find_nullable_keys(v, f"{path}.{k}" if path else k))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            hits.extend(find_nullable_keys(item, f"{path}[{idx}]"))
    return hits


def tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) >= 3 and w not in STOPWORDS}


def analyze_tools(tools: list[dict], manifest_tool_names: list[str] | None) -> dict:
    serialized = json.dumps(tools, ensure_ascii=False)
    total_bytes = len(serialized.encode("utf-8"))
    est_tokens = math.ceil(total_bytes / 4) if tools else 0
    if est_tokens < 8000:
        budget_rating = "GREEN"
    elif est_tokens <= 15000:
        budget_rating = "YELLOW"
    else:
        budget_rating = "RED"

    per_tool_sizes = []
    ann_counts = {
        "with_any_annotations": 0,
        "readOnlyHint": 0,
        "destructiveHint": 0,
        "idempotentHint": 0,
        "openWorldHint": 0,
    }
    likely_destructive_missing_hint: list[str] = []
    schema_issues: list[dict] = []
    token_sets: list[tuple[str, set[str]]] = []

    for tool in tools:
        name = str(tool.get("name", "<unnamed>"))
        desc = str(tool.get("description", ""))
        t_bytes = len(json.dumps(tool, ensure_ascii=False).encode("utf-8"))
        per_tool_sizes.append({"name": name, "bytes": t_bytes, "estimated_tokens": math.ceil(t_bytes / 4)})

        ann = tool.get("annotations")
        if isinstance(ann, dict) and ann:
            ann_counts["with_any_annotations"] += 1
            for hint in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
                if hint in ann:
                    ann_counts[hint] += 1
        lower_name = name.lower()
        if any(re.search(rf"(^|_|-){v}($|_|-)", lower_name) for v in DESTRUCTIVE_VERBS):
            if not (isinstance(ann, dict) and ann.get("destructiveHint") is True):
                likely_destructive_missing_hint.append(name)

        if not desc.strip():
            schema_issues.append({"tool": name, "issue": "missing_tool_description"})

        schema = tool.get("inputSchema")
        if not isinstance(schema, dict):
            schema_issues.append({"tool": name, "issue": "missing_inputSchema"})
        else:
            if schema.get("type") != "object":
                schema_issues.append({"tool": name, "issue": f"inputSchema.type is {schema.get('type')!r}, expected 'object'"})
            props = schema.get("properties")
            if props is not None and not isinstance(props, dict):
                schema_issues.append({"tool": name, "issue": "inputSchema.properties is not an object"})
                props = {}
            props = props or {}
            req = schema.get("required") or []
            if isinstance(req, list):
                for rkey in req:
                    if rkey not in props:
                        schema_issues.append({"tool": name, "issue": f"required key {rkey!r} missing from properties"})
            for pkey, pval in props.items():
                if isinstance(pval, dict) and not str(pval.get("description", "")).strip():
                    schema_issues.append({"tool": name, "issue": f"property {pkey!r} missing description"})
            for npath in find_nullable_keys(schema):
                schema_issues.append({"tool": name, "issue": f"legacy nullable:true at {npath}"})

        token_sets.append((name, tokenize(f"{name.replace('_', ' ')} {desc[:180]}")))

    per_tool_sizes.sort(key=lambda x: x["bytes"], reverse=True)

    overlaps = []
    for i in range(len(token_sets)):
        n1, s1 = token_sets[i]
        if not s1:
            continue
        for j in range(i + 1, len(token_sets)):
            n2, s2 = token_sets[j]
            if not s2:
                continue
            inter = s1 & s2
            union = s1 | s2
            score = len(inter) / len(union) if union else 0.0
            if score >= 0.45 and len(inter) >= 3:
                overlaps.append({"pair": [n1, n2], "jaccard": round(score, 2), "shared": sorted(inter)[:6]})
    overlaps.sort(key=lambda x: x["jaccard"], reverse=True)

    live_names = sorted(str(t.get("name", "")) for t in tools)
    manifest_drift = None
    if manifest_tool_names is not None:
        mset = set(manifest_tool_names)
        lset = set(live_names)
        manifest_drift = {
            "manifest_count": len(mset),
            "live_count": len(lset),
            "only_in_manifest": sorted(mset - lset),
            "only_in_live": sorted(lset - mset),
        }

    return {
        "tool_count": len(tools),
        "tools_list_bytes": total_bytes,
        "estimated_tokens": est_tokens,
        "budget_rating": budget_rating,
        "top_heaviest_tools": per_tool_sizes[:10],
        "annotations": {
            **ann_counts,
            "coverage_pct": round((ann_counts["with_any_annotations"] / len(tools)) * 100, 1) if tools else 0.0,
            "likely_destructive_missing_hint": likely_destructive_missing_hint,
        },
        "schema_issue_count": len(schema_issues),
        "schema_issues_sample": schema_issues[:30],
        "high_overlap_pairs": overlaps[:10],
        "manifest_drift": manifest_drift,
    }


def cmd_probe(args: argparse.Namespace) -> int:
    url = args.url.strip()
    parsed_url = urllib.parse.urlparse(url)
    origin = f"{parsed_url.scheme}://{parsed_url.netloc}"
    mcp_path = parsed_url.path.rstrip("/")

    token = None
    if args.token_env:
        token = os.environ.get(args.token_env)
        if not token:
            print(f"Error: environment variable {args.token_env!r} is unset or empty.", file=sys.stderr)
            return 2

    well_known_paths = [
        "/.well-known/mcp.json",
        "/.well-known/oauth-protected-resource",
        f"/.well-known/oauth-protected-resource{mcp_path}" if mcp_path else None,
        "/.well-known/oauth-authorization-server",
    ]
    discovery: dict[str, dict] = {}
    manifest_tool_names: list[str] | None = None

    for wk in well_known_paths:
        if not wk:
            continue
        r = http_request(f"{origin}{wk}", timeout=args.timeout)
        body_json = None
        if r["status"] == 200:
            try:
                body_json = json.loads(r["body"])
            except json.JSONDecodeError:
                body_json = None
        entry: dict = {
            "status": r["status"],
            "content_type": r["headers"].get("content-type", ""),
            "valid_json": isinstance(body_json, dict),
        }
        if wk == "/.well-known/mcp.json" and isinstance(body_json, dict):
            servers = body_json.get("servers")
            if isinstance(servers, list) and servers and isinstance(servers[0], dict):
                srv = servers[0]
                tools_in_manifest = srv.get("tools")
                if isinstance(tools_in_manifest, list):
                    manifest_tool_names = [
                        str(t.get("name", "")) for t in tools_in_manifest if isinstance(t, dict) and t.get("name")
                    ]
                    entry["tool_count"] = len(manifest_tool_names)
                entry["authentication"] = srv.get("authentication")
        elif isinstance(body_json, dict):
            for k in (
                "resource",
                "authorization_servers",
                "scopes_supported",
                "authorization_endpoint",
                "token_endpoint",
                "registration_endpoint",
                "code_challenge_methods_supported",
            ):
                if k in body_json:
                    entry[k] = body_json[k]
        discovery[wk] = entry

    init_resp = mcp_rpc(
        url,
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "blind-mcp-eval", "version": "1.0.0"},
        },
        rpc_id=1,
        token=token,
        timeout=args.timeout,
    )
    session_id = init_resp.get("session_id")

    notif_resp = None
    tools_resp = None
    resources_resp = None
    prompts_resp = None
    tools_analysis = None

    if init_resp["status"] == 200 and isinstance(init_resp.get("json"), dict) and "result" in init_resp["json"]:
        notif_resp = mcp_rpc(
            url,
            "notifications/initialized",
            {},
            rpc_id=None,
            token=token,
            session_id=session_id,
            timeout=args.timeout,
        )
        tools_resp = mcp_rpc(
            url,
            "tools/list",
            {},
            rpc_id=2,
            token=token,
            session_id=session_id,
            timeout=args.timeout,
        )
        resources_resp = mcp_rpc(
            url,
            "resources/list",
            {},
            rpc_id=3,
            token=token,
            session_id=session_id,
            timeout=args.timeout,
        )
        prompts_resp = mcp_rpc(
            url,
            "prompts/list",
            {},
            rpc_id=4,
            token=token,
            session_id=session_id,
            timeout=args.timeout,
        )
        tjson = tools_resp.get("json") if isinstance(tools_resp, dict) else None
        if isinstance(tjson, dict) and isinstance(tjson.get("result"), dict):
            raw_tools = tjson["result"].get("tools")
            if isinstance(raw_tools, list):
                tools_analysis = analyze_tools(raw_tools, manifest_tool_names)

    result = {
        "probedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "url": url,
        "authenticated": bool(token),
        "discovery": discovery,
        "initialize": {
            "status": init_resp["status"],
            "content_type": init_resp["content_type"],
            "session_id_present": bool(session_id),
            "www_authenticate": init_resp["www_authenticate"],
            "rate_limit": init_resp["rate_limit"],
            "serverInfo": (init_resp.get("json") or {}).get("result", {}).get("serverInfo"),
            "protocolVersion": (init_resp.get("json") or {}).get("result", {}).get("protocolVersion"),
            "capabilities": (init_resp.get("json") or {}).get("result", {}).get("capabilities"),
            "error": (init_resp.get("json") or {}).get("error") or init_resp.get("parse_error") or init_resp.get("network_error"),
        },
        "notifications_initialized": (
            {"status": notif_resp["status"]} if notif_resp else None
        ),
        "tools": tools_analysis,
        "resources_list": (
            {
                "status": resources_resp["status"],
                "count": len(((resources_resp.get("json") or {}).get("result") or {}).get("resources") or []),
                "error": (resources_resp.get("json") or {}).get("error"),
            }
            if resources_resp
            else None
        ),
        "prompts_list": (
            {
                "status": prompts_resp["status"],
                "count": len(((prompts_resp.get("json") or {}).get("result") or {}).get("prompts") or []),
                "error": (prompts_resp.get("json") or {}).get("error"),
            }
            if prompts_resp
            else None
        ),
    }

    output_json = json.dumps(result, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output_json, encoding="utf-8")
        summary_msg = {
            "ok": True,
            "out": str(out_path),
            "authenticated": bool(token),
            "initialize_status": result["initialize"]["status"],
            "tool_count": tools_analysis["tool_count"] if tools_analysis else None,
            "estimated_tokens": tools_analysis["estimated_tokens"] if tools_analysis else None,
            "budget_rating": tools_analysis["budget_rating"] if tools_analysis else None,
            "annotation_coverage_pct": tools_analysis["annotations"]["coverage_pct"] if tools_analysis else None,
            "schema_issue_count": tools_analysis["schema_issue_count"] if tools_analysis else None,
        }
        print(json.dumps(summary_msg, indent=2))
    else:
        print(output_json)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    run_tag = validate_safe_name(args.tag or f"blind_mcp_{secrets.token_hex(4)}", "runTag")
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
    shared_secret = None
    if args.secret_env:
        shared_secret = os.environ.get(args.secret_env)
        if not shared_secret:
            print(f"Error: environment variable {args.secret_env!r} is unset or empty.", file=sys.stderr)
            return 2

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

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
            data.setdefault("persona", child.name)
            reports.append(data)

    probe_data = None
    if args.probe and Path(args.probe).is_file():
        probe_data = json.loads(Path(args.probe).read_text(encoding="utf-8"))

    scores = [float(r["dx_score"]) for r in reports if isinstance(r.get("dx_score"), (int, float))]
    avg_score = sum(scores) / len(scores) if scores else 0.0
    passed = sum(1 for r in reports if str(r.get("verdict", "")).upper() == "PASS")

    lines = [
        "# Blind MCP Server Evaluation Summary",
        "",
        f"- **Directory**: `{out_dir}`",
        f"- **Pass rate**: `{passed}/{len(reports)}` E2E Pass",
        f"- **Average MCP DX Score**: `{avg_score:.1f}/10`",
    ]
    if probe_data and isinstance(probe_data.get("tools"), dict):
        t = probe_data["tools"]
        lines.extend(
            [
                f"- **MCP URL**: `{probe_data.get('url')}`",
                f"- **`tools/list` Context Budget**: `{t['tool_count']}` tools, `~{t['estimated_tokens']}` tokens (`{t['budget_rating']}`)",
                f"- **Annotation Coverage**: `{t['annotations']['with_any_annotations']}/{t['tool_count']}` (`{t['annotations']['coverage_pct']}%`)",
                f"- **Schema Issues Detected**: `{t['schema_issue_count']}`",
            ]
        )

    lines.extend(
        [
            "",
            "## Panel Scoreboard",
            "",
            "| Persona | Model | Verdict | DX Score | Routing | Findings | Summary |",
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
        routing = redact_secrets(str(r.get("routing_accuracy", "-"))).replace("|", "\\|")
        raw_findings = r.get("findings") if isinstance(r.get("findings"), list) else []
        findings: list[dict] = []
        for f in raw_findings:
            if isinstance(f, dict):
                findings.append(f)
            elif isinstance(f, str) and f.strip():
                findings.append({"severity": "P2", "category": "general", "title": f.strip()})
        just = redact_secrets(str(r.get("justification", ""))).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {persona} | {model} | {verdict} | {score}/10 | {routing} | {len(findings)} | {just} |")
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
        print(f"Wrote MCP summary ({len(reports)} personas, {len(all_findings)} findings) -> {report_path}")
    else:
        print(markdown)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Blind MCP server evaluation probe & harness")
    sub = parser.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Probe MCP discovery, handshake, schemas, annotations, and token budget")
    p_probe.add_argument("--url", required=True, help="Target Streamable HTTP MCP endpoint URL")
    p_probe.add_argument("--token-env", help="Optional host env var holding a Bearer token")
    p_probe.add_argument("--out", help="Optional JSON output file path")
    p_probe.add_argument("--timeout", type=float, default=20.0, help="HTTP timeout in seconds")
    p_probe.set_defaults(func=cmd_probe)

    p_init = sub.add_parser("init", help="Create isolated /tmp sandboxes and 0600 .env.local files")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag")
    p_init.add_argument("--personas", required=True)
    p_init.add_argument("--env-var", default="MCP_TOKEN")
    p_init.add_argument("--secret-env")
    p_init.add_argument("--no-auth-personas", default="")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown", help="Wipe secret files and verify zero residue")
    p_td.add_argument("--out", required=True)
    p_td.add_argument("--keep-reports", action="store_true")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize", help="Generate Markdown MCP scorecard and findings summary")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--probe", help="Optional probe JSON file to include MCP metrics")
    p_sum.add_argument("--report", help="Optional destination Markdown path")
    p_sum.set_defaults(func=cmd_summarize)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
