#!/usr/bin/env python3
"""Zero-dependency harness for blind-mobile-eval (init, record-step, teardown, summarize)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_PERSONAS = [
    "cold-start-impatient-user",
    "e2e-feature-completer",
    "chaos-permissions-saboteur",
    "apple-hig-ergonomics-a11y-judge",
    "monetization-trust-store-judge",
]

SEVERITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
SEVERITY_ALIASES = {
    "CRITICAL": "P0",
    "BLOCKER": "P0",
    "HIGH": "P1",
    "MAJOR": "P1",
    "MEDIUM": "P2",
    "MINOR": "P2",
    "LOW": "P3",
    "INFO": "P3",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_severity(raw: Any) -> str:
    s = str(raw or "P2").strip().upper()
    if s in SEVERITY_RANK:
        return s
    return SEVERITY_ALIASES.get(s, "P2")


def normalize_score(raw: Any) -> float | None:
    if raw is None:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if val > 10.0 and val <= 100.0:
        val = round(val / 10.0, 2)
    return max(0.0, min(10.0, round(val, 2)))


def cmd_init(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    for sub in ("screenshots", "snapshots", "logs", "personas"):
        p = out_dir / sub
        p.mkdir(parents=True, exist_ok=True)
        os.chmod(p, 0o700)

    personas = [p.strip() for p in args.personas.split(",") if p.strip()]
    for persona in personas:
        pdir = out_dir / "personas" / persona
        pdir.mkdir(parents=True, exist_ok=True)
        os.chmod(pdir, 0o700)

    manifest = {
        "tag": args.tag,
        "app_name": args.app_name,
        "bundle_id": args.bundle_id,
        "platform": args.platform,
        "artifact_url": args.artifact_url or "",
        "personas": personas,
        "created_at": now_iso(),
    }
    (out_dir / "SESSION.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out_dir / "timeline.jsonl").touch(exist_ok=True)

    print(json.dumps({"ok": True, "out": str(out_dir), "manifest": manifest}, indent=2))
    return 0


def cmd_record_step(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    entry = {
        "ts": now_iso(),
        "step": args.step,
        "screen": args.screen,
        "action": args.action,
        "status": args.status,
        "screenshot": args.screenshot or "",
        "snapshot": args.snapshot or "",
        "notes": args.notes or "",
    }
    with (out_dir / "timeline.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    print(json.dumps({"ok": True, "recorded": entry}))
    return 0


def cmd_teardown(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    stopped_sim = False
    sim_output = ""

    if args.project_dir:
        proj = Path(args.project_dir).resolve()
        dotenv = proj / ".env.eas-simulator"
        if dotenv.exists():
            try:
                proc = subprocess.run(
                    ["npx", "--yes", "eas-cli@latest", "simulator:stop", "--non-interactive"],
                    cwd=str(proj),
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                stopped_sim = proc.returncode == 0
                sim_output = (proc.stdout + "\n" + proc.stderr).strip()[:400]
            except Exception as exc:  # noqa: BLE001
                sim_output = str(exc)
            dotenv.write_text("# managed by eas-cli\n", encoding="utf-8")

    # Wipe any secret .env files inside sandboxes
    residual_secrets: list[str] = []
    if out_dir.exists():
        for env_file in out_dir.rglob(".env*"):
            if env_file.is_file():
                try:
                    env_file.unlink()
                except OSError:
                    residual_secrets.append(str(env_file))
        if not args.keep_reports:
            shutil.rmtree(out_dir, ignore_errors=True)

    print(
        json.dumps(
            {
                "ok": len(residual_secrets) == 0,
                "stopped_eas_simulator": stopped_sim,
                "simulator_stop_note": sim_output,
                "residualSecretFiles": residual_secrets,
            },
            indent=2,
        )
    )
    return 0 if not residual_secrets else 1


def cmd_summarize(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    session_path = out_dir / "SESSION.json"
    session = json.loads(session_path.read_text(encoding="utf-8")) if session_path.exists() else {}

    reports: list[dict[str, Any]] = []
    personas_root = out_dir / "personas"
    if personas_root.exists():
        for report_file in sorted(personas_root.glob("*/REPORT.json")):
            try:
                data = json.loads(report_file.read_text(encoding="utf-8"))
                reports.append(data)
            except Exception as exc:  # noqa: BLE001
                print(f"WARN: failed to parse {report_file}: {exc}", file=sys.stderr)

    all_findings: list[dict[str, Any]] = []
    scores: list[tuple[str, float]] = []
    strengths: list[str] = []

    for rep in reports:
        persona = str(rep.get("persona") or "unknown")
        score = normalize_score(rep.get("ux_score"))
        if score is not None:
            scores.append((persona, score))
        for st in rep.get("strengths") or []:
            if isinstance(st, str) and st.strip():
                strengths.append(f"[{persona}] {st.strip()}")
        for f in rep.get("findings") or []:
            if not isinstance(f, dict):
                continue
            all_findings.append(
                {
                    "persona": persona,
                    "id": str(f.get("id") or ""),
                    "severity": normalize_severity(f.get("severity")),
                    "screen": str(f.get("screen") or ""),
                    "category": str(f.get("category") or ""),
                    "title": str(f.get("title") or "").strip(),
                    "evidence": str(f.get("evidence") or "").strip(),
                    "recommendation": str(f.get("recommendation") or "").strip(),
                }
            )

    all_findings.sort(key=lambda x: (SEVERITY_RANK.get(x["severity"], 9), x["screen"], x["title"]))
    counts = {sev: sum(1 for f in all_findings if f["severity"] == sev) for sev in ("P0", "P1", "P2", "P3")}
    avg_score = round(sum(s for _, s in scores) / len(scores), 2) if scores else None

    timeline_count = 0
    tl_path = out_dir / "timeline.jsonl"
    if tl_path.exists():
        timeline_count = sum(1 for line in tl_path.read_text(encoding="utf-8").splitlines() if line.strip())

    summary_data = {
        "tag": session.get("tag"),
        "app_name": session.get("app_name"),
        "bundle_id": session.get("bundle_id"),
        "platform": session.get("platform"),
        "steps_recorded": timeline_count,
        "personas_completed": len(reports),
        "average_ux_score": avg_score,
        "persona_scores": {p: s for p, s in scores},
        "finding_counts": counts,
        "findings": all_findings,
        "strengths": strengths,
    }

    summary_json_path = out_dir / "SUMMARY.json"
    summary_json_path.write_text(json.dumps(summary_data, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# Blind Mobile Eval Scorecard - {session.get('app_name', 'App')} ({session.get('platform', 'ios')})",
        "",
        f"- **Run Tag:** `{session.get('tag', '')}`",
        f"- **Bundle ID:** `{session.get('bundle_id', '')}`",
        f"- **Steps Captured:** {timeline_count}",
        f"- **Personas Completed:** {len(reports)}",
        f"- **Average UX Score:** **{avg_score if avg_score is not None else 'N/A'} / 10**",
        f"- **Findings:** `{counts['P0']} P0` | `{counts['P1']} P1` | `{counts['P2']} P2` | `{counts['P3']} P3`",
        "",
        "## Per-Persona Scores",
        "| Persona | UX Score |",
        "| --- | :---: |",
    ]
    for p, s in scores:
        lines.append(f"| `{p}` | **{s} / 10** |")

    lines.extend(["", "## Findings (Ranked P0 -> P3)"])
    if not all_findings:
        lines.append("_Zero findings reported._")
    else:
        for f in all_findings:
            lines.append(
                f"- **[{f['severity']}] {f['title']}** (`{f['screen']}`, `{f['persona']}`)"
                + (f"\n  - Evidence: {f['evidence']}" if f["evidence"] else "")
                + (f"\n  - Fix: {f['recommendation']}" if f["recommendation"] else "")
            )

    if strengths:
        lines.extend(["", "## Observed Strengths"])
        for st in strengths[:15]:
            lines.append(f"- {st}")

    report_path = Path(args.report).resolve() if args.report else (out_dir / "SUMMARY.md")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "summary_md": str(report_path), "summary_json": str(summary_json_path), "average_ux_score": avg_score, "finding_counts": counts}, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Blind Mobile Eval harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--tag", required=True)
    p_init.add_argument("--app-name", required=True)
    p_init.add_argument("--bundle-id", required=True)
    p_init.add_argument("--platform", default="ios", choices=["ios", "android"])
    p_init.add_argument("--artifact-url", default="")
    p_init.add_argument("--personas", default=",".join(DEFAULT_PERSONAS))
    p_init.set_defaults(func=cmd_init)

    p_rec = sub.add_parser("record-step")
    p_rec.add_argument("--out", required=True)
    p_rec.add_argument("--step", required=True)
    p_rec.add_argument("--screen", required=True)
    p_rec.add_argument("--action", required=True)
    p_rec.add_argument("--status", default="ok")
    p_rec.add_argument("--screenshot", default="")
    p_rec.add_argument("--snapshot", default="")
    p_rec.add_argument("--notes", default="")
    p_rec.set_defaults(func=cmd_record_step)

    p_td = sub.add_parser("teardown")
    p_td.add_argument("--out", required=True)
    p_td.add_argument("--project-dir", default="")
    p_td.add_argument("--keep-reports", action="store_true")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--report", default="")
    p_sum.set_defaults(func=cmd_summarize)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
