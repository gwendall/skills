#!/usr/bin/env python3
"""Deterministic Anti-AI-Slop Design scanner.

Checks frontend source files (HTML, CSS, SCSS, JSX, TSX, Vue, Svelte) for:
  Rule 1: single-side-rounded-border  (single-side accent border + border-radius)
  Rule 2a: micro-font-size            (font size < 12px / < 0.75rem)
  Rule 2b: fractional-font-size       (arbitrary fractional sizes like text-[12.5px])
  Rule 2c: font-size-proliferation    (too many distinct font sizes across the UI)

Zero external dependencies (Python 3 stdlib only).
"""

import argparse
import json
import os
import re
import sys

SCANNABLE_EXTS = {
    ".css",
    ".scss",
    ".sass",
    ".less",
    ".html",
    ".jsx",
    ".tsx",
    ".js",
    ".ts",
    ".vue",
    ".svelte",
    ".astro",
}

SKIP_DIRS = {
    "node_modules",
    ".next",
    "out",
    "dist",
    "build",
    ".git",
    "coverage",
    ".turbo",
    "__pycache__",
}

# Standard Tailwind font-size utility map (approximate px values for normalization)
TW_SIZE_PX = {
    "text-xs": 12.0,
    "text-sm": 14.0,
    "text-base": 16.0,
    "text-lg": 18.0,
    "text-xl": 20.0,
    "text-2xl": 24.0,
    "text-3xl": 30.0,
    "text-4xl": 36.0,
    "text-5xl": 48.0,
    "text-6xl": 60.0,
    "text-7xl": 72.0,
    "text-8xl": 96.0,
    "text-9xl": 128.0,
}

CLASS_ATTR_RE = re.compile(
    r"""(?:className|class)\s*=\s*(?:"([^"]*)"|'([^']*)'|\{\s*`([^`]*)`\s*\})""",
    re.DOTALL,
)

TW_ARBITRARY_TEXT_RE = re.compile(r"\b(?:[a-z0-9-]+:)*text-\[(\d+(?:\.\d+)?)(px|rem|em)\]")
TW_NAMED_TEXT_RE = re.compile(r"\b(?:[a-z0-9-]+:)*(text-(?:xs|sm|base|lg|xl|[2-9]xl))\b")
CSS_FONT_SIZE_RE = re.compile(r"font-size\s*:\s*(\d+(?:\.\d+)?)(px|rem|em)\b", re.IGNORECASE)

# Rule 1 patterns in class lists
TW_SINGLE_SIDE_BORDER_RE = re.compile(
    r"\b(?:[a-z0-9-]+:)*border-(?:[ltrbs]|e)-(?:[248]|\[\d+px\]|[a-z]+-\d+)\b"
)
TW_ROUNDED_RE = re.compile(
    r"\b(?:[a-z0-9-]+:)*rounded(?:-(?:sm|md|lg|xl|2xl|3xl|full|\[\d+[^\]]*\]))?(?:\s|$)"
)
TW_ROUNDED_NONE_RE = re.compile(r"\b(?:[a-z0-9-]+:)*rounded-none\b")

# Rule 1 in CSS blocks
CSS_BLOCK_RE = re.compile(r"([^{}@]+)\{([^{}]+)\}", re.DOTALL)
CSS_SINGLE_SIDE_BORDER_RE = re.compile(
    r"border-(?:left|right|top|bottom)(?:-width)?\s*:\s*([^;]+);",
    re.IGNORECASE,
)
CSS_BORDER_RADIUS_RE = re.compile(r"border-radius\s*:\s*([^;]+);", re.IGNORECASE)


def to_px(value: float, unit: str) -> float:
    unit = unit.lower()
    if unit == "px":
        return round(value, 2)
    if unit in ("rem", "em"):
        return round(value * 16.0, 2)
    return round(value, 2)


def line_number_at(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def iter_files(targets):
    seen = set()
    for target in targets:
        abs_t = os.path.abspath(target)
        if os.path.isfile(abs_t):
            if abs_t not in seen:
                seen.add(abs_t)
                yield abs_t
        elif os.path.isdir(abs_t):
            for root, dirs, files in os.walk(abs_t):
                dirs[:] = [d for d in sorted(dirs) if d not in SKIP_DIRS]
                for fname in sorted(files):
                    ext = os.path.splitext(fname)[1].lower()
                    if ext in SCANNABLE_EXTS:
                        fp = os.path.join(root, fname)
                        if fp not in seen:
                            seen.add(fp)
                            yield fp


def is_nonzero_radius(val: str) -> bool:
    v = val.strip().lower()
    if v in ("0", "0px", "0rem", "none"):
        return False
    # Allow explicit editorial zero on the bordered side like `0 0.6rem 0.6rem 0`
    parts = v.split()
    if len(parts) == 4 and parts[0] in ("0", "0px") and parts[3] in ("0", "0px"):
        return False
    return True


def is_accent_side_border(val: str) -> bool:
    v = val.strip().lower()
    if v in ("0", "0px", "none"):
        return False
    # Ignore thin structural 1px hairlines (e.g. TOC divider `border-left: 1px solid var(--hairline)`)
    m = re.search(r"(\d+(?:\.\d+)?)px", v)
    if m and float(m.group(1)) <= 1.0:
        return False
    return True


def scan_file(filepath: str, min_px: float):
    findings = []
    sizes_seen = {}

    try:
        with open(filepath, encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except OSError:
        return findings, sizes_seen

    ext = os.path.splitext(filepath)[1].lower()

    # 1. Inspect JSX/HTML class strings
    for m in CLASS_ATTR_RE.finditer(text):
        raw_cls = next((g for g in m.groups() if g is not None), "")
        if not raw_cls:
            continue
        # Strip JS template expressions like ${...} cleanly while keeping static class tokens
        cls_clean = re.sub(r"\$\{[^}]*\}", " ", raw_cls)
        line = line_number_at(text, m.start())

        # Rule 1: single-side accent border + rounded corners
        side_match = TW_SINGLE_SIDE_BORDER_RE.search(cls_clean)
        rounded_match = TW_ROUNDED_RE.search(cls_clean)
        if side_match and rounded_match and not TW_ROUNDED_NONE_RE.search(cls_clean):
            findings.append(
                {
                    "rule": "single-side-rounded-border",
                    "severity": "error",
                    "file": filepath,
                    "line": line,
                    "match": f"{side_match.group(0)} + {rounded_match.group(0).strip()}",
                    "message": "Single-side colored/thick border combined with rounded corners creates ugly corner wedges. Use a uniform perimeter border, background tint, or inset pill instead.",
                }
            )

        # Rule 2: Tailwind arbitrary font sizes
        for tm in TW_ARBITRARY_TEXT_RE.finditer(cls_clean):
            val = float(tm.group(1))
            unit = tm.group(2)
            px = to_px(val, unit)
            token = f"{px:g}px"
            sizes_seen[token] = sizes_seen.get(token, 0) + 1

            if px < min_px:
                findings.append(
                    {
                        "rule": "micro-font-size",
                        "severity": "error",
                        "file": filepath,
                        "line": line,
                        "match": tm.group(0),
                        "px": px,
                        "message": f"Font size {tm.group(0)} ({px:g}px) is below the {min_px:g}px legibility floor.",
                    }
                )
            elif unit == "px" and (val % 1 != 0):
                findings.append(
                    {
                        "rule": "fractional-font-size",
                        "severity": "warning",
                        "file": filepath,
                        "line": line,
                        "match": tm.group(0),
                        "px": px,
                        "message": f"Arbitrary fractional font size {tm.group(0)} breaks typographic scale normalization. Snap to a core token (e.g. text-sm / text-base).",
                    }
                )

        # Track named Tailwind sizes for scale proliferation count
        for nm in TW_NAMED_TEXT_RE.finditer(cls_clean):
            name = nm.group(1)
            px = TW_SIZE_PX.get(name)
            if px is not None:
                token = f"{px:g}px"
                sizes_seen[token] = sizes_seen.get(token, 0) + 1

    # 2. Inspect CSS rules
    if ext in (".css", ".scss", ".sass", ".less", ".html", ".vue", ".svelte", ".astro"):
        for bm in CSS_BLOCK_RE.finditer(text):
            body = bm.group(2)
            block_line = line_number_at(text, bm.start())

            side_borders = [
                sb.group(0).strip()
                for sb in CSS_SINGLE_SIDE_BORDER_RE.finditer(body)
                if is_accent_side_border(sb.group(1))
            ]
            radii = [
                rm.group(0).strip()
                for rm in CSS_BORDER_RADIUS_RE.finditer(body)
                if is_nonzero_radius(rm.group(1))
            ]
            if side_borders and radii:
                findings.append(
                    {
                        "rule": "single-side-rounded-border",
                        "severity": "error",
                        "file": filepath,
                        "line": block_line,
                        "match": f"{side_borders[0]} + {radii[0]}",
                        "message": "CSS rule combines a thick single-side border with border-radius on the same element.",
                    }
                )

            for fm in CSS_FONT_SIZE_RE.finditer(body):
                val = float(fm.group(1))
                unit = fm.group(2)
                px = to_px(val, unit)
                token = f"{px:g}px"
                sizes_seen[token] = sizes_seen.get(token, 0) + 1
                if px < min_px:
                    findings.append(
                        {
                            "rule": "micro-font-size",
                            "severity": "error",
                            "file": filepath,
                            "line": line_number_at(text, bm.start(2) + fm.start()),
                            "match": fm.group(0),
                            "px": px,
                            "message": f"CSS {fm.group(0)} ({px:g}px) is below the {min_px:g}px legibility floor.",
                        }
                    )

    return findings, sizes_seen


def run_scan(targets, min_px=12.0, max_sizes=5):
    all_findings = []
    global_sizes = {}
    scanned_files = 0

    for fp in iter_files(targets):
        scanned_files += 1
        f_list, s_map = scan_file(fp, min_px=min_px)
        all_findings.extend(f_list)
        for k, count in s_map.items():
            global_sizes[k] = global_sizes.get(k, 0) + count

    sorted_sizes = sorted(global_sizes.items(), key=lambda kv: float(kv[0].replace("px", "")))
    if len(sorted_sizes) > max_sizes:
        all_findings.append(
            {
                "rule": "font-size-proliferation",
                "severity": "warning",
                "file": "<project>",
                "line": 0,
                "match": ", ".join(f"{k} ({v}x)" for k, v in sorted_sizes),
                "count": len(sorted_sizes),
                "max": max_sizes,
                "message": f"Found {len(sorted_sizes)} distinct font sizes (budget: <= {max_sizes}). Normalize typography into 2-3 core UI sizes plus headings.",
            }
        )

    errors = [f for f in all_findings if f["severity"] == "error"]
    warnings = [f for f in all_findings if f["severity"] == "warning"]

    return {
        "scannedFiles": scanned_files,
        "distinctFontSizes": dict(sorted_sizes),
        "distinctFontSizeCount": len(sorted_sizes),
        "errorCount": len(errors),
        "warningCount": len(warnings),
        "findings": all_findings,
    }


def main():
    parser = argparse.ArgumentParser(description="Anti-AI-Slop Design mechanical scanner")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan files/directories for AI design slop")
    p_scan.add_argument("--targets", nargs="+", required=True, help="Files or directories to scan")
    p_scan.add_argument("--min-px", type=float, default=12.0, help="Minimum legible font size in px (default: 12)")
    p_scan.add_argument(
        "--max-sizes",
        type=int,
        default=5,
        help="Max distinct font sizes across scanned project before warning (default: 5)",
    )
    p_scan.add_argument("--strict", action="store_true", help="Exit non-zero on warnings as well as errors")
    p_scan.add_argument("--json", action="store_true", help="Print JSON report")

    args = parser.parse_args()
    if args.command == "scan":
        report = run_scan(args.targets, min_px=args.min_px, max_sizes=args.max_sizes)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                f"Anti-AI-Slop Scan: {report['scannedFiles']} file(s), "
                f"{report['distinctFontSizeCount']} distinct font size(s), "
                f"{report['errorCount']} error(s), {report['warningCount']} warning(s)"
            )
            if report["distinctFontSizes"]:
                sizes_str = ", ".join(f"{k}({v})" for k, v in report["distinctFontSizes"].items())
                print(f"  Type scale: {sizes_str}")
            for f in report["findings"]:
                loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
                print(f"  [{f['severity'].upper():7s}] {f['rule']} @ {loc} -> {f['match']}")
                print(f"            {f['message']}")

        if report["errorCount"] > 0 or (args.strict and report["warningCount"] > 0):
            sys.exit(1)


if __name__ == "__main__":
    main()
