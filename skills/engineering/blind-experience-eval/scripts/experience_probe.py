#!/usr/bin/env python3
"""Zero-dependency harness for Blind Experience Eval (init, teardown, summarize)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any

DIMENSIONS = (
    "comprehension",
    "mission_value",
    "feedback_latency",
    "continuity",
    "trust_and_delight",
)


def cmd_init(args: argparse.Namespace) -> None:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    personas = [p.strip() for p in args.personas.split(",") if p.strip()]
    no_auth = {p.strip() for p in (args.no_auth_personas or "").split(",") if p.strip()}
    auth_env_text = ""
    if args.env_file:
        auth_env_text = Path(args.env_file).read_text(encoding="utf-8")

    manifest = {
        "tag": args.tag,
        "url": args.url,
        "mission": args.mission,
        "personas": [],
    }

    for persona in personas:
        sandbox = out_dir / persona
        sandbox.mkdir(parents=True, exist_ok=True)
        os.chmod(sandbox, 0o700)
        shots = sandbox / "screenshots"
        shots.mkdir(exist_ok=True)

        authenticated = persona not in no_auth and bool(auth_env_text)
        lines = [
            f"export TARGET_URL={json.dumps(args.url)}",
            f"export EVAL_TAG={json.dumps(args.tag)}",
            f"export PERSONA={json.dumps(persona)}",
            f"export SANDBOX_DIR={json.dumps(str(sandbox))}",
        ]
        if authenticated:
            lines.append(auth_env_text.strip())
        env_sh = sandbox / "env.sh"
        env_sh.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.chmod(env_sh, 0o600)

        manifest["personas"].append(
            {
                "persona": persona,
                "sandbox": str(sandbox),
                "envFile": str(env_sh),
                "authenticated": authenticated,
            }
        )

    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, **manifest}, indent=2))


def cmd_teardown(args: argparse.Namespace) -> None:
    out_dir = Path(args.out).resolve()
    removed = 0
    if out_dir.exists():
        for root, dirs, files in os.walk(out_dir):
            for fname in files:
                fpath = Path(root) / fname
                if fname in {"env.sh", ".env", ".env.local", "creds.env", "cookies.json"} or fname.endswith(".env"):
                    fpath.unlink(missing_ok=True)
                    removed += 1
        if not args.keep_reports:
            shutil.rmtree(out_dir, ignore_errors=True)

    residual: list[str] = []
    if out_dir.exists():
        for root, _, files in os.walk(out_dir):
            for fname in files:
                if fname in {"env.sh", ".env", ".env.local", "creds.env", "cookies.json"} or fname.endswith(".env"):
                    residual.append(str(Path(root) / fname))

    print(json.dumps({"ok": len(residual) == 0, "removedFiles": removed, "residualSecretFiles": residual}, indent=2))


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
        print(json.dumps({"ok": False, "error": "No persona report.json files found"}))
        return

    dim_totals = {d: [] for d in DIMENSIONS}
    overall_scores: list[float] = []
    counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
    all_findings: list[dict[str, Any]] = []

    for r in reports:
        score = float(r.get("overallScore", 0))
        overall_scores.append(score)
        dims = r.get("dimensions") or {}
        for d in DIMENSIONS:
            if d in dims and isinstance(dims[d], (int, float)):
                dim_totals[d].append(float(dims[d]))
        for f in r.get("findings") or []:
            sev = str(f.get("severity", "P2")).upper()
            if sev in counts:
                counts[sev] += 1
            all_findings.append({"persona": r.get("persona"), **f})

    avg_overall = round(sum(overall_scores) / len(overall_scores), 2)
    avg_dims = {
        d: (round(sum(vals) / len(vals), 2) if vals else None) for d, vals in dim_totals.items()
    }
    would_use = sum(1 for r in reports if r.get("wouldUseAgain") is True)

    summary = {
        "personaCount": len(reports),
        "averageScore": avg_overall,
        "dimensions": avg_dims,
        "wouldUseAgain": f"{would_use}/{len(reports)}",
        "severityCounts": counts,
        "personas": [
            {
                "persona": r.get("persona"),
                "verdict": r.get("verdict"),
                "overallScore": r.get("overallScore"),
                "wouldUseAgain": r.get("wouldUseAgain"),
                "topDelight": r.get("topDelight"),
                "topFriction": r.get("topFriction"),
            }
            for r in reports
        ],
        "findings": all_findings,
    }

    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        f"# Blind Experience Eval Summary ({out_dir.name})",
        "",
        f"- **Average Experience Score**: **{avg_overall} / 10**",
        f"- **Would Use Again**: **{would_use}/{len(reports)}**",
        f"- **Findings**: P0={counts['P0']}, P1={counts['P1']}, P2={counts['P2']}, P3={counts['P3']}",
        "",
        "## Experience Dimensions",
        "| Dimension | Avg Score |",
        "| --- | --- |",
    ]
    for d in DIMENSIONS:
        md_lines.append(f"| `{d}` | {avg_dims[d] if avg_dims[d] is not None else 'n/a'} / 10 |")

    md_lines += [
        "",
        "## Persona Verdicts",
        "| Persona | Verdict | Score | Would Use Again | Top Friction |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in summary["personas"]:
        md_lines.append(
            f"| `{r['persona']}` | {r['verdict']} | {r['overallScore']}/10 | {r['wouldUseAgain']} | {r['topFriction'] or '-'} |"
        )

    if all_findings:
        md_lines += ["", "## Findings", ""]
        for f in all_findings:
            md_lines.append(
                f"- **[{f.get('severity')}] ({f.get('persona')} · {f.get('dimension')})** {f.get('title')}: {f.get('evidence')}"
            )

    md_out = Path(args.out_md) if args.out_md else (out_dir / "SUMMARY.md")
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "summaryJson": str(out_dir / "summary.json"), "summaryMd": str(md_out), "averageScore": avg_overall, "severityCounts": counts}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Blind Experience Eval harness")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", required=True)
    p_init.add_argument("--url", required=True)
    p_init.add_argument("--mission", required=True)
    p_init.add_argument("--personas", required=True)
    p_init.add_argument("--env-file")
    p_init.add_argument("--no-auth-personas")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown")
    p_td.add_argument("--out", required=True)
    p_td.add_argument("--keep-reports", action="store_true")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--out-md")
    p_sum.set_defaults(func=cmd_summarize)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
