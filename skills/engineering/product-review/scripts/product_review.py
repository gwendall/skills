#!/usr/bin/env python3
"""
Cross-Platform Product Review Harness (zero external Python dependencies; uses ffmpeg).

Subcommands:
  init         Initialize an isolated product-review run folder
  record-step  Record one journey step (screenshot + functional assertions + status)
  sheet        Generate labeled token-efficient contact sheets (journey or cross-OS parity)
  summarize    Aggregate recorded steps + multi-persona judge REPORT.json files into SUMMARY.md/.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


STATUS_STYLES = {
    "pass": ("#1B5E20", "#81C784", "PASS"),
    "warn": ("#6D4C00", "#FFD54F", "WARN"),
    "fail": ("#7F1D1D", "#FCA5A5", "FAIL"),
    "missing": ("#374151", "#F87171", "MISSING"),
    "info": ("#1E3A5F", "#93C5FD", "INFO"),
}

CAPTURE_STYLES = {
    "live": ("#0F3D3E", "#5EEAD4", "LIVE"),
    "sandbox": ("#312E81", "#A5B4FC", "SANDBOX"),
    "render": ("#1E3A5F", "#93C5FD", "RENDER"),
    "preview": ("#78350F", "#FCD34D", "PREVIEW"),
}


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def find_chrome() -> str:
    candidates = [
        os.environ.get("CHROME_BIN", ""),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    raise RuntimeError("No Chrome/Chromium binary found (set CHROME_BIN)")


def render_html_sheet(
    out_path: Path,
    *,
    banner: str,
    subtitle: str,
    cards: list[dict[str, Any]],
    cols: int,
    tile_w: int,
    tile_h: int,
) -> None:
    """Renders a crisp, studio-grade contact sheet via HTML + headless Chrome."""
    rows = max(1, math.ceil(len(cards) / cols))
    gap = 14
    pad = 18
    banner_h = 66
    card_header_h = 44
    card_h = tile_h
    total_w = pad * 2 + cols * tile_w + (cols - 1) * gap
    total_h = banner_h + pad * 2 + rows * card_h + (rows - 1) * gap

    card_html = []
    for c in cards:
        bg, fg, label = STATUS_STYLES.get(c["status"], STATUS_STYLES["info"])
        capture = c.get("capture") or ""
        cap_pill = ""
        if capture in CAPTURE_STYLES and c["status"] != "missing":
            cbg, cfg, clabel = CAPTURE_STYLES[capture]
            cap_pill = f'<span class="pill" style="background:{cbg};color:{cfg};border-color:{cfg}44">{clabel}</span>'
        title = html.escape(c["header_left"])
        meta = html.escape(c["header_right"])
        src: Path | None = c.get("src")
        if src and src.exists():
            body = f'<img src="{src.resolve().as_uri()}" alt="{title}" />'
        else:
            ph = html.escape(c.get("placeholder") or "MISSING ON PLATFORM")
            note = html.escape(c.get("note") or "")
            body = (
                f'<div class="missing">'
                f'<div class="missing-badge">{ph}</div>'
                + (f'<div class="missing-note">{note}</div>' if note else "")
                + "</div>"
            )
        card_html.append(
            f"""
            <div class="card">
              <div class="card-head">
                <div class="card-title">{title}</div>
                <div class="card-right">
                  <span class="card-meta">{meta}</span>
                  {cap_pill}
                  <span class="pill" style="background:{bg};color:{fg};border-color:{fg}44">{label}</span>
                </div>
              </div>
              <div class="card-body">{body}</div>
            </div>
            """
        )

    doc = f"""<!doctype html>
<html><head><meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {total_w}px;
    height: {total_h}px;
    overflow: hidden;
    background: #0F0E0D;
    color: #F5F1EB;
    font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', Inter, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .banner {{
    height: {banner_h}px;
    padding: 0 {pad}px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    background: #171513;
    border-bottom: 1px solid #2E2A26;
  }}
  .banner h1 {{ font-size: 21px; font-weight: 800; letter-spacing: -0.02em; }}
  .banner .sub {{ font-size: 13px; color: #B4A99D; font-weight: 600; }}
  .grid {{
    padding: {pad}px;
    display: grid;
    grid-template-columns: repeat({cols}, {tile_w}px);
    grid-auto-rows: {card_h}px;
    gap: {gap}px;
  }}
  .card {{
    background: #1A1816;
    border: 1px solid #302C28;
    border-radius: 12px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }}
  .card-head {{
    height: {card_header_h}px;
    padding: 0 12px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    background: #221F1D;
    border-bottom: 1px solid #302C28;
    flex-shrink: 0;
  }}
  .card-title {{
    font-size: 14px;
    font-weight: 700;
    color: #F7F1E8;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .card-right {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }}
  .card-meta {{
    font-size: 11px;
    color: #A99E92;
    font-weight: 600;
  }}
  .pill {{
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.04em;
    padding: 3px 8px;
    border-radius: 999px;
    border: 1px solid transparent;
  }}
  .card-body {{
    flex: 1;
    min-height: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 8px;
    background: #131211;
    overflow: hidden;
  }}
  .card-body img {{
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
    border-radius: 6px;
    box-shadow: 0 6px 20px rgba(0,0,0,0.45);
  }}
  .missing {{
    width: 92%;
    height: 86%;
    border-radius: 10px;
    background: rgba(185, 28, 28, 0.14);
    border: 1.5px dashed rgba(248, 113, 113, 0.55);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 18px;
    text-align: center;
  }}
  .missing-badge {{
    font-size: 18px;
    font-weight: 800;
    color: #FCA5A5;
    letter-spacing: 0.02em;
  }}
  .missing-note {{
    font-size: 13px;
    color: #E5C5C3;
    max-width: 85%;
    line-height: 1.4;
  }}
</style>
</head>
<body>
  <div class="banner">
    <h1>{html.escape(banner)}</h1>
    <div class="sub">{html.escape(subtitle)}</div>
  </div>
  <div class="grid">
    {''.join(card_html)}
  </div>
</body></html>
"""
    html_path = out_path.with_suffix(".html")
    html_path.write_text(doc, encoding="utf-8")
    chrome = find_chrome()
    proc = subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--window-size={total_w},{total_h}",
            f"--screenshot={out_path}",
            html_path.resolve().as_uri(),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError(f"Chrome screenshot failed ({proc.returncode}): {proc.stderr.strip()}")
    html_path.unlink(missing_ok=True)


def load_timeline(out_dir: Path) -> list[dict[str, Any]]:
    path = out_dir / "timeline.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def cmd_init(args: argparse.Namespace) -> None:
    out = Path(args.out).resolve()
    platforms = [p.strip().lower() for p in args.platforms.split(",") if p.strip()]
    for p in platforms:
        (out / "platforms" / p / "raw").mkdir(parents=True, exist_ok=True)
        (out / "platforms" / p / "logs").mkdir(parents=True, exist_ok=True)
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    (out / "judges").mkdir(parents=True, exist_ok=True)

    manifest = {
        "schema": 1,
        "app": args.app,
        "tag": args.tag or out.name,
        "platforms": platforms,
        "created_at": now_iso(),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out / "timeline.jsonl").touch(exist_ok=True)
    print(f"Initialized product-review sandbox at {out} (platforms: {', '.join(platforms)})")


def cmd_record_step(args: argparse.Namespace) -> None:
    out = Path(args.out).resolve()
    screenshot_rel = None
    if args.screenshot:
        src = Path(args.screenshot).resolve()
        if src.exists():
            raw_dir = out / "platforms" / args.platform.lower() / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            dst_name = f"{args.step}-{args.screen}-{args.theme}{src.suffix or '.png'}"
            dst = raw_dir / dst_name
            if src != dst:
                shutil.copy2(src, dst)
            screenshot_rel = str(dst.relative_to(out))
        else:
            print(f"warning: screenshot not found: {src}", file=sys.stderr)

    assertions = {}
    if args.assertions:
        assertions = json.loads(args.assertions)

    entry = {
        "ts": now_iso(),
        "platform": args.platform.lower(),
        "persona": args.persona,
        "step": args.step,
        "screen": args.screen,
        "title": args.title,
        "theme": args.theme,
        "status": args.status.lower(),
        "capture": args.capture.lower(),
        "screenshot": screenshot_rel,
        "assertions": assertions,
        "notes": args.notes or "",
    }
    with (out / "timeline.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"Recorded [{entry['platform']}] {entry['step']} ({entry['screen']}, {entry['status']}, {entry['capture']})")


def cmd_sheet(args: argparse.Namespace) -> None:
    out = Path(args.out).resolve()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    rows = load_timeline(out)
    sheets_dir = out / "sheets"
    sheets_dir.mkdir(parents=True, exist_ok=True)

    tw = args.tile_width
    th = args.tile_height

    if args.mode == "journey":
        platform = args.platform.lower()
        items = [r for r in rows if r["platform"] == platform and (not args.theme or r["theme"] == args.theme)]
        if not items:
            print(f"No steps found for platform={platform}", file=sys.stderr)
            sys.exit(1)
        per_sheet = args.max_per_sheet
        total_sheets = math.ceil(len(items) / per_sheet)
        for sheet_idx in range(total_sheets):
            chunk = items[sheet_idx * per_sheet : (sheet_idx + 1) * per_sheet]
            cards = []
            for item in chunk:
                src = out / item["screenshot"] if item.get("screenshot") else None
                cards.append(
                    {
                        "src": src,
                        "header_left": f"{item['step']} · {item['title']}",
                        "header_right": f"{item['persona']} · {item['theme']}",
                        "status": item["status"],
                        "capture": item.get("capture", "live"),
                        "placeholder": f"MISSING ({item['screen']})",
                        "note": item.get("notes") or "",
                    }
                )
            cols = min(args.cols, len(cards))
            out_file = sheets_dir / f"journey-{platform}-{sheet_idx + 1}.png"
            render_html_sheet(
                out_file,
                banner=f"{manifest['app']} · {platform.upper()} User Journey ({sheet_idx + 1}/{total_sheets})",
                subtitle=f"{len(chunk)} captured states · {manifest['tag']}",
                cards=cards,
                cols=cols,
                tile_w=tw,
                tile_h=th,
            )
            print(f"Wrote {out_file}")

    elif args.mode == "parity":
        platforms = [p.strip().lower() for p in (args.platforms or ",".join(manifest["platforms"])).split(",") if p.strip()]
        screens = [s.strip() for s in args.screens.split(",") if s.strip()]
        theme = args.theme or "light"

        index: dict[tuple[str, str], dict[str, Any]] = {}
        for r in rows:
            key = (r["platform"], r["screen"])
            if r["theme"] == theme or key not in index:
                index[key] = r

        cards = []
        for screen in screens:
            for p in platforms:
                item = index.get((p, screen))
                src = (out / item["screenshot"]) if (item and item.get("screenshot")) else None
                status = item["status"] if item else "missing"
                title = item["title"] if item else screen
                cards.append(
                    {
                        "src": src,
                        "header_left": f"{p.upper()} · {title}",
                        "header_right": theme,
                        "status": status,
                        "capture": (item.get("capture", "live") if item else ""),
                        "placeholder": f"MISSING ON {p.upper()}",
                        "note": (item.get("notes") if item else "") or "",
                    }
                )

        out_name = args.name or f"parity-{theme}.png"
        if not out_name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            out_name = f"{out_name}.png"
        out_file = sheets_dir / out_name
        render_html_sheet(
            out_file,
            banner=f"{manifest['app']} Cross-Platform Parity · {' vs '.join(p.upper() for p in platforms)}",
            subtitle=f"{len(screens)} screens · {theme.upper()} theme · {manifest['tag']}",
            cards=cards,
            cols=len(platforms),
            tile_w=tw,
            tile_h=th,
        )
        print(f"Wrote {out_file}")


def cmd_summarize(args: argparse.Namespace) -> None:
    out = Path(args.out).resolve()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    rows = load_timeline(out)
    judges_dir = out / "judges"
    reports = []
    if judges_dir.exists():
        for p in sorted(judges_dir.glob("*.json")):
            reports.append(json.loads(p.read_text(encoding="utf-8")))

    by_platform: dict[str, dict[str, int]] = {}
    for r in rows:
        counts = by_platform.setdefault(r["platform"], {"pass": 0, "warn": 0, "fail": 0, "missing": 0})
        counts[r["status"]] = counts.get(r["status"], 0) + 1

    scores = [float(r["score"]) for r in reports if "score" in r]
    avg_score = round(sum(scores) / len(scores), 2) if scores else 0.0

    platform_averages: dict[str, float] = {}
    for p in manifest["platforms"]:
        pscores = [
            float(r["platform_scores"][p])
            for r in reports
            if isinstance(r.get("platform_scores"), dict) and p in r["platform_scores"]
        ]
        if pscores:
            platform_averages[p] = round(sum(pscores) / len(pscores), 2)

    capture_modes: dict[str, list[str]] = {}
    for r in rows:
        mode = r.get("capture", "live")
        modes = capture_modes.setdefault(r["platform"], [])
        if mode not in modes:
            modes.append(mode)

    baseline_summary = None
    if getattr(args, "baseline", ""):
        bpath = Path(args.baseline).resolve()
        if bpath.is_dir():
            bpath = bpath / "SUMMARY.json"
        if bpath.exists():
            baseline_summary = json.loads(bpath.read_text(encoding="utf-8"))

    findings: list[dict[str, Any]] = []
    for r in reports:
        for f in r.get("findings", []):
            findings.append({**f, "judge": r.get("judge", "unknown")})

    severity_order = {"P0": 0, "P1": 1, "P2": 2}
    findings.sort(key=lambda x: severity_order.get(x.get("severity", "P2"), 9))

    summary = {
        "app": manifest["app"],
        "tag": manifest["tag"],
        "platforms": manifest["platforms"],
        "generated_at": now_iso(),
        "step_counts": by_platform,
        "capture_modes": capture_modes,
        "average_judge_score": avg_score,
        "platform_averages": platform_averages,
        "judge_reports": reports,
        "findings": findings,
    }
    (out / "SUMMARY.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        f"# Product Review Summary: {manifest['app']} ({manifest['tag']})",
        "",
        f"- **Platforms reviewed:** {', '.join(manifest['platforms'])}",
        f"- **Average panel score:** **{avg_score} / 10** ({len(reports)} judges)",
    ]
    if baseline_summary is not None:
        b_avg = float(baseline_summary.get("average_judge_score", 0.0))
        delta = round(avg_score - b_avg, 2)
        sign = "+" if delta >= 0 else ""
        lines.append(f"- **Baseline delta ({baseline_summary.get('tag', 'previous')}):** **{b_avg} -> {avg_score} ({sign}{delta})**")
    lines.extend(
        [
            "",
            "## Functional Step Results by Platform",
            "",
            "| Platform | Capture Mode | Panel Avg | Pass | Warn | Fail | Missing |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for p in manifest["platforms"]:
        c = by_platform.get(p, {"pass": 0, "warn": 0, "fail": 0, "missing": 0})
        modes = ", ".join(capture_modes.get(p, ["unknown"]))
        pavg = f"{platform_averages[p]}/10" if p in platform_averages else "-"
        if baseline_summary and p in baseline_summary.get("platform_averages", {}) and p in platform_averages:
            bp = float(baseline_summary["platform_averages"][p])
            dp = round(platform_averages[p] - bp, 2)
            sp = "+" if dp >= 0 else ""
            pavg = f"{platform_averages[p]}/10 ({sp}{dp})"
        lines.append(f"| {p} | {modes} | {pavg} | {c.get('pass', 0)} | {c.get('warn', 0)} | {c.get('fail', 0)} | {c.get('missing', 0)} |")

    if reports:
        base_judges = {
            r.get("judge"): float(r["score"])
            for r in (baseline_summary.get("judge_reports", []) if baseline_summary else [])
            if "score" in r
        }
        lines.extend(["", "## Multi-Persona Judge Panel", "", "| Judge | Score | Verdict | Summary |", "| :--- | :---: | :---: | :--- |"])
        for r in reports:
            sc = f"{r.get('score')}/10"
            jname = r.get("judge")
            if jname in base_judges and "score" in r:
                dj = round(float(r["score"]) - base_judges[jname], 2)
                sj = "+" if dj >= 0 else ""
                sc = f"{r.get('score')}/10 ({sj}{dj})"
            lines.append(f"| {jname} | {sc} | {r.get('verdict')} | {r.get('summary', '')} |")

    if findings:
        lines.extend(["", "## Prioritized Findings (P0 / P1 / P2)", ""])
        for sev in ("P0", "P1", "P2"):
            group = [f for f in findings if f.get("severity") == sev]
            if not group:
                continue
            lines.append(f"### {sev} ({len(group)})")
            for f in group:
                plats = ", ".join(f.get("platforms", [])) if isinstance(f.get("platforms"), list) else str(f.get("platforms", ""))
                lines.append(f"- **[{plats}] {f.get('title')}** ({f.get('judge')}): {f.get('detail', '')}")
            lines.append("")

    report_path = Path(args.report) if args.report else out / "SUMMARY.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {report_path} and {out / 'SUMMARY.json'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Cross-Platform Product Review Harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--app", required=True)
    p_init.add_argument("--tag", default="")
    p_init.add_argument("--platforms", default="macos,windows,linux")
    p_init.set_defaults(fn=cmd_init)

    p_rec = sub.add_parser("record-step")
    p_rec.add_argument("--out", required=True)
    p_rec.add_argument("--platform", required=True)
    p_rec.add_argument("--persona", default="first-time-user")
    p_rec.add_argument("--step", required=True)
    p_rec.add_argument("--screen", required=True)
    p_rec.add_argument("--title", required=True)
    p_rec.add_argument("--theme", default="light")
    p_rec.add_argument("--status", default="pass", choices=["pass", "warn", "fail", "missing", "info"])
    p_rec.add_argument("--capture", default="live", choices=["live", "sandbox", "render", "preview"])
    p_rec.add_argument("--screenshot", default="")
    p_rec.add_argument("--assertions", default="")
    p_rec.add_argument("--notes", default="")
    p_rec.set_defaults(fn=cmd_record_step)

    p_sh = sub.add_parser("sheet")
    p_sh.add_argument("--out", required=True)
    p_sh.add_argument("--mode", required=True, choices=["journey", "parity"])
    p_sh.add_argument("--platform", default="")
    p_sh.add_argument("--platforms", default="")
    p_sh.add_argument("--screens", default="")
    p_sh.add_argument("--theme", default="")
    p_sh.add_argument("--name", default="")
    p_sh.add_argument("--cols", type=int, default=3)
    p_sh.add_argument("--max-per-sheet", type=int, default=6)
    p_sh.add_argument("--tile-width", type=int, default=640)
    p_sh.add_argument("--tile-height", type=int, default=440)
    p_sh.set_defaults(fn=cmd_sheet)

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--out", required=True)
    p_sum.add_argument("--report", default="")
    p_sum.add_argument("--baseline", default="", help="Previous run directory or SUMMARY.json for round-over-round deltas")
    p_sum.set_defaults(fn=cmd_summarize)

    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
