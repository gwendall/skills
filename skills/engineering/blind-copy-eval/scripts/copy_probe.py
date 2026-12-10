#!/usr/bin/env python3
"""Zero-dependency harness for Blind Copy Eval (scan, init, summarize, compare)."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
from pathlib import Path
from typing import Any

DIMENSIONS = (
    "correctness_and_proper_nouns",
    "clarity_and_conciseness",
    "voice_and_register",
    "factual_and_pricing_truth",
    "i18n_and_cross_platform",
    "legal_ip_and_trust",
)

DEFAULT_EXTS = {".ts", ".tsx", ".js", ".jsx", ".json", ".md", ".mdx", ".txt", ".html"}
DEFAULT_EXCLUDES = (
    "*.test.*",
    "*.spec.*",
    "*__tests__*",
    "*node_modules*",
    "*.next*",
    "*dist*",
    "*.git*",
)

# Built-in mechanical rules that catch high-signal editorial, IP, and compliance traps
BUILTIN_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "em_dash",
        "severity": "P2",
        "dimension": "voice_and_register",
        "title": "Em-dash found in user-facing copy",
        "pattern": re.compile(r"\u2014|&mdash;"),
        "default_enabled": True,
    },
    {
        "id": "ascii_arrow_in_string",
        "severity": "P2",
        "dimension": "clarity_and_conciseness",
        "title": "Raw ASCII arrow (->) inside quoted user copy",
        "pattern": re.compile(r"""["'`][^"'`\n]*\s->\s[^"'`\n]*["'`]"""),
        "default_enabled": True,
    },
    {
        "id": "unsubstantiated_star_rank",
        "severity": "P0",
        "dimension": "legal_ip_and_trust",
        "title": "Unsubstantiated star rating or #1 claim in copy",
        "pattern": re.compile(r"4[.,][5-9]\s*★|★\s*·\s*(?:#1|N°\s*1|N\.\s*º\s*1|Nr\.?\s*1|No\.?\s*1)", re.IGNORECASE),
        "default_enabled": True,
    },
    {
        "id": "unsubstantiated_verified_parent",
        "severity": "P0",
        "dimension": "legal_ip_and_trust",
        "title": "Potentially fabricated 'Verified Parent/User' testimonial claim",
        "pattern": re.compile(
            r"Verified\s+(?:Parent|Mom|Dad|Customer|User)|Maman\s+vérifiée|Parent\s+vérifié|Verifizierte\s+Mutter|Madre\s+verificada|Mamma\s+verificata",
            re.IGNORECASE,
        ),
        "default_enabled": True,
    },
    {
        "id": "raw_api_endpoint_in_copy",
        "severity": "P1",
        "dimension": "legal_ip_and_trust",
        "title": "Raw REST endpoint leaked into user-facing or legal copy",
        "pattern": re.compile(r"""["'`][^"'`\n]*\b(?:GET|POST|PUT|PATCH|DELETE)\s+/v\d+/[a-zA-Z0-9_/-]+"""),
        "default_enabled": True,
    },
    {
        "id": "apple_lockin_in_copy",
        "severity": "P1",
        "dimension": "i18n_and_cross_platform",
        "title": "Hardcoded Apple-only term (Apple ID / iPhone) in shared string",
        "pattern": re.compile(
            r"""["'`][^"'`\n]*\b(?:Apple ID|identifiant Apple|Apple-ID|compte Apple)\b[^"'`\n]*["'`]""",
            re.IGNORECASE,
        ),
        "default_enabled": True,
    },
    {
        "id": "stale_todo_placeholder",
        "severity": "P1",
        "dimension": "clarity_and_conciseness",
        "title": "Lorem ipsum or unfinished placeholder leaked into copy",
        "pattern": re.compile(r"\b(?:lorem ipsum|TBD|TODO_COPY|FIXME_COPY)\b", re.IGNORECASE),
        "default_enabled": True,
    },
)


def _is_excluded(rel_path: str, excludes: tuple[str, ...]) -> bool:
    norm = rel_path.replace("\\", "/")
    parts = norm.split("/")
    for pat in excludes:
        if fnmatch.fnmatch(norm, pat) or any(fnmatch.fnmatch(p, pat) for p in parts):
            return True
    return False


def _is_comment_line(line: str) -> bool:
    stripped = line.strip()
    return (
        stripped.startswith("//")
        or stripped.startswith("/*")
        or stripped.startswith("*")
        or stripped.startswith("#")
    )


def _collect_files(targets: list[str], exts: set[str], excludes: tuple[str, ...]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in targets:
        p = Path(raw).resolve()
        if not p.exists():
            continue
        if p.is_file():
            if p.suffix.lower() in exts and not _is_excluded(p.name, excludes):
                if p not in seen:
                    seen.add(p)
                    found.append(p)
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = sorted(d for d in dirs if not _is_excluded(d, excludes))
            for fname in sorted(files):
                fpath = Path(root) / fname
                rel = str(fpath.relative_to(p))
                if fpath.suffix.lower() not in exts or _is_excluded(rel, excludes):
                    continue
                if fpath not in seen:
                    seen.add(fpath)
                    found.append(fpath)
    return found


def cmd_scan(args: argparse.Namespace) -> None:
    exts = (
        {e if e.startswith(".") else f".{e}" for e in args.include_ext.split(",") if e.strip()}
        if args.include_ext
        else set(DEFAULT_EXTS)
    )
    excludes = tuple(
        list(DEFAULT_EXCLUDES) + [p.strip() for p in (args.exclude_glob or "").split(",") if p.strip()]
    )

    rules: list[dict[str, Any]] = []
    for r in BUILTIN_RULES:
        if r["id"] == "em_dash" and args.allow_em_dash:
            continue
        rules.append(r)

    if args.forbid_trademarks:
        brands = [b.strip() for b in args.forbid_trademarks.split(",") if b.strip()]
        if brands:
            escaped = "|".join(re.escape(b) for b in brands)
            rules.append(
                {
                    "id": "forbidden_trademark",
                    "severity": "P0",
                    "dimension": "legal_ip_and_trust",
                    "title": "Forbidden third-party brand or trademark in copy",
                    "pattern": re.compile(rf"(?<!\w)(?:{escaped})(?!\w)", re.IGNORECASE),
                }
            )

    if args.forbid_regex:
        for idx, raw_rx in enumerate(args.forbid_regex, start=1):
            rules.append(
                {
                    "id": f"custom_regex_{idx}",
                    "severity": "P1",
                    "dimension": "correctness_and_proper_nouns",
                    "title": f"Custom editorial rule violation ({raw_rx})",
                    "pattern": re.compile(raw_rx),
                }
            )

    files = _collect_files(args.targets, exts, excludes)
    findings: list[dict[str, Any]] = []
    counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}

    for fpath in files:
        try:
            text = fpath.read_text(encoding="utf-8")
        except Exception:
            continue
        is_code_file = fpath.suffix.lower() in {".ts", ".tsx", ".js", ".jsx"}
        for lineno, line in enumerate(text.splitlines(), start=1):
            if is_code_file and _is_comment_line(line):
                continue
            # Ignore explicit em-dash sanitizer regexes in code
            if ".replace(" in line and "\\u2014" in line or ".replace(/[—–]" in line:
                continue
            for rule in rules:
                m = rule["pattern"].search(line)
                if not m:
                    continue
                sev = rule["severity"]
                counts[sev] = counts.get(sev, 0) + 1
                findings.append(
                    {
                        "ruleId": rule["id"],
                        "severity": sev,
                        "dimension": rule["dimension"],
                        "location": f"{fpath}:{lineno}",
                        "title": rule["title"],
                        "match": m.group(0),
                        "excerpt": line.strip()[:220],
                    }
                )

    result = {
        "ok": counts["P0"] == 0,
        "filesScanned": len(files),
        "severityCounts": counts,
        "totalFindings": len(findings),
        "findings": findings,
    }

    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    if args.out_md:
        md_lines = [
            "# Mechanical Copy Probe Report",
            "",
            f"- **Files scanned**: {len(files)}",
            f"- **Findings**: P0={counts['P0']}, P1={counts['P1']}, P2={counts['P2']}, P3={counts['P3']}",
            "",
        ]
        if findings:
            md_lines += ["## Mechanical Hits", ""]
            for f in findings:
                md_lines.append(
                    f"- **[{f['severity']}] `{f['ruleId']}`** at `{f['location']}` - {f['title']} (`{f['match']}`)"
                )
        else:
            md_lines.append("Zero mechanical copy defects detected.")
        md_path = Path(args.out_md).resolve()
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(json.dumps({"ok": result["ok"], "filesScanned": len(files), "severityCounts": counts, "totalFindings": len(findings)}, indent=2))


def cmd_init(args: argparse.Namespace) -> None:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    copy_pack = out_dir / "copy_pack"
    copy_pack.mkdir(exist_ok=True)

    personas = [p.strip() for p in args.personas.split(",") if p.strip()]
    surfaces = [s.strip() for s in (args.surfaces or "").split(",") if s.strip()]
    locales = [l.strip() for l in (args.locales or "en").split(",") if l.strip()]

    manifest: dict[str, Any] = {
        "tag": args.tag,
        "product": args.product,
        "surfaces": surfaces,
        "locales": locales,
        "copyPackDir": str(copy_pack),
        "personas": [],
    }

    for persona in personas:
        sandbox = out_dir / persona
        sandbox.mkdir(parents=True, exist_ok=True)
        os.chmod(sandbox, 0o700)
        manifest["personas"].append(
            {
                "persona": persona,
                "sandbox": str(sandbox),
                "reportJson": str(sandbox / "report.json"),
                "reportMd": str(sandbox / "REPORT.md"),
            }
        )

    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, **manifest}, indent=2))


def _dedupe_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[tuple[str, str, str], dict[str, Any]] = {}
    sev_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    for f in findings:
        key = (
            str(f.get("dimension", "")).strip().lower(),
            str(f.get("locale", "")).strip().lower(),
            re.sub(r"\s+", " ", str(f.get("title", "")).strip().lower()),
        )
        if key not in seen:
            entry = dict(f)
            entry["reportedBy"] = [f.get("persona", "scanner")]
            seen[key] = entry
        else:
            existing = seen[key]
            who = f.get("persona", "scanner")
            if who not in existing["reportedBy"]:
                existing["reportedBy"].append(who)
            if sev_rank.get(str(f.get("severity", "P2")), 2) < sev_rank.get(str(existing.get("severity", "P2")), 2):
                existing["severity"] = f.get("severity")
    ordered = sorted(
        seen.values(),
        key=lambda item: (
            sev_rank.get(str(item.get("severity", "P2")), 2),
            -len(item.get("reportedBy", [])),
            str(item.get("title", "")),
        ),
    )
    return ordered


def cmd_summarize(args: argparse.Namespace) -> None:
    out_dir = Path(args.out).resolve()
    reports: list[dict[str, Any]] = []
    for child in sorted(out_dir.iterdir()):
        rpath = child / "report.json"
        if child.is_dir() and rpath.exists():
            try:
                reports.append(json.loads(rpath.read_text(encoding="utf-8")))
            except Exception:
                continue

    if not reports:
        print(json.dumps({"ok": False, "error": "No judge report.json files found"}))
        return

    dim_totals: dict[str, list[float]] = {d: [] for d in DIMENSIONS}
    overall_scores: list[float] = []
    raw_findings: list[dict[str, Any]] = []

    for r in reports:
        overall_scores.append(float(r.get("overallScore", 0)))
        dims = r.get("dimensions") or {}
        for d in DIMENSIONS:
            if d in dims and isinstance(dims[d], (int, float)):
                dim_totals[d].append(float(dims[d]))
        for f in r.get("findings") or []:
            raw_findings.append({"persona": r.get("persona", "judge"), **f})

    if args.scan:
        scan_path = Path(args.scan).resolve()
        if scan_path.exists():
            scan_data = json.loads(scan_path.read_text(encoding="utf-8"))
            for sf in scan_data.get("findings") or []:
                raw_findings.append(
                    {
                        "persona": "mechanical-probe",
                        "severity": sf.get("severity", "P2"),
                        "dimension": sf.get("dimension", "correctness_and_proper_nouns"),
                        "surface": "mechanical-scan",
                        "locale": "all",
                        "location": sf.get("location", ""),
                        "title": sf.get("title", ""),
                        "quote": sf.get("excerpt", sf.get("match", "")),
                    }
                )

    deduped = _dedupe_findings(raw_findings)
    counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
    for f in deduped:
        sev = str(f.get("severity", "P2")).upper()
        if sev in counts:
            counts[sev] += 1

    avg_overall = round(sum(overall_scores) / len(overall_scores), 2)
    avg_dims = {
        d: (round(sum(vals) / len(vals), 2) if vals else None) for d, vals in dim_totals.items()
    }

    delta: dict[str, Any] | None = None
    if args.compare:
        base_path = Path(args.compare).resolve()
        if base_path.exists():
            base = json.loads(base_path.read_text(encoding="utf-8"))
            base_avg = float(base.get("averageScore", 0))
            base_dims = base.get("dimensions") or {}
            base_counts = base.get("severityCounts") or {}
            delta = {
                "baselineAverageScore": base_avg,
                "averageScoreDelta": round(avg_overall - base_avg, 2),
                "dimensionDeltas": {
                    d: (
                        round(avg_dims[d] - float(base_dims[d]), 2)
                        if avg_dims[d] is not None and isinstance(base_dims.get(d), (int, float))
                        else None
                    )
                    for d in DIMENSIONS
                },
                "p0Delta": counts["P0"] - int(base_counts.get("P0", 0)),
                "p1Delta": counts["P1"] - int(base_counts.get("P1", 0)),
            }

    summary = {
        "judgeCount": len(reports),
        "averageScore": avg_overall,
        "dimensions": avg_dims,
        "severityCounts": counts,
        "judges": [
            {
                "persona": r.get("persona"),
                "verdict": r.get("verdict"),
                "overallScore": r.get("overallScore"),
                "topStrength": r.get("topStrength"),
                "topRisk": r.get("topRisk"),
            }
            for r in reports
        ],
        "findings": deduped,
        "delta": delta,
    }

    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        f"# Blind Copy Eval Summary ({out_dir.name})",
        "",
        f"- **Average Editorial Score**: **{avg_overall} / 10**",
        f"- **Deduplicated Findings**: P0={counts['P0']}, P1={counts['P1']}, P2={counts['P2']}, P3={counts['P3']}",
    ]
    if delta:
        sign = "+" if delta["averageScoreDelta"] >= 0 else ""
        md_lines.append(
            f"- **Delta vs Baseline**: {sign}{delta['averageScoreDelta']} pts (P0 delta: {delta['p0Delta']:+d}, P1 delta: {delta['p1Delta']:+d})"
        )

    md_lines += [
        "",
        "## Editorial Dimensions",
        "| Dimension | Avg Score |" + (" Delta |" if delta else ""),
        "| --- | --- |" + (" --- |" if delta else ""),
    ]
    for d in DIMENSIONS:
        score_str = f"{avg_dims[d]} / 10" if avg_dims[d] is not None else "n/a"
        if delta:
            dd = delta["dimensionDeltas"].get(d)
            d_str = f"{dd:+.2f}" if isinstance(dd, (int, float)) else "n/a"
            md_lines.append(f"| `{d}` | {score_str} | {d_str} |")
        else:
            md_lines.append(f"| `{d}` | {score_str} |")

    md_lines += [
        "",
        "## Judge Verdicts",
        "| Judge | Verdict | Score | Top Risk |",
        "| --- | --- | --- | --- |",
    ]
    for j in summary["judges"]:
        md_lines.append(
            f"| `{j['persona']}` | {j['verdict']} | {j['overallScore']}/10 | {j['topRisk'] or '-'} |"
        )

    if deduped:
        md_lines += ["", "## Deduplicated Findings", ""]
        for f in deduped:
            by = ", ".join(f.get("reportedBy", []))
            loc = f.get("location") or f.get("surface") or "-"
            md_lines.append(
                f"- **[{f.get('severity')}] ({f.get('dimension')} · {f.get('locale', 'all')} · {by})** {f.get('title')} (`{loc}`)"
            )

    md_out = Path(args.out_md) if args.out_md else (out_dir / "SUMMARY.md")
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": counts["P0"] == 0,
                "summaryJson": str(out_dir / "summary.json"),
                "summaryMd": str(md_out),
                "averageScore": avg_overall,
                "severityCounts": counts,
                "delta": delta,
            },
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Blind Copy Eval mechanical probe & scorecard harness")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan")
    p_scan.add_argument("--targets", nargs="+", required=True)
    p_scan.add_argument("--out")
    p_scan.add_argument("--out-md")
    p_scan.add_argument("--include-ext")
    p_scan.add_argument("--exclude-glob")
    p_scan.add_argument("--forbid-trademarks")
    p_scan.add_argument("--forbid-regex", action="append")
    p_scan.add_argument("--allow-em-dash", action="store_true")
    p_scan.set_defaults(func=cmd_scan)

    p_init = sub.add_parser("init")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", required=True)
    p_init.add_argument("--product", required=True)
    p_init.add_argument("--surfaces", required=True)
    p_init.add_argument("--locales", default="en")
    p_init.add_argument("--personas", required=True)
    p_init.set_defaults(func=cmd_init)

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--scan")
    p_sum.add_argument("--compare")
    p_sum.add_argument("--out-md")
    p_sum.set_defaults(func=cmd_summarize)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
