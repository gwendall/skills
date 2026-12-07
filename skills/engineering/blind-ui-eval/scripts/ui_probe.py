#!/usr/bin/env python3
"""Deterministic multi-surface UI probe, sandbox manager, teardown, and scorecard builder.

Zero external dependencies (Python 3 stdlib only). Covers all 6 UI surfaces:
  web-desktop, web-mobile, native-mobile, watch, tv, spatial.
"""

from __future__ import annotations

import argparse
import html.parser
import json
import os
import re
import shutil
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


SURFACE_PROFILES: dict[str, dict[str, Any]] = {
    "web-desktop": {
        "name": "web-desktop",
        "label": "Desktop Web / PWA / Electron",
        "viewports": [
            {"name": "desktop-1440", "width": 1440, "height": 900, "deviceScaleFactor": 1, "isMobile": False, "hasTouch": False},
            {"name": "laptop-1280", "width": 1280, "height": 720, "deviceScaleFactor": 1, "isMobile": False, "hasTouch": False},
            {"name": "narrow-1024", "width": 1024, "height": 768, "deviceScaleFactor": 1, "isMobile": False, "hasTouch": False},
        ],
        "input_modality": ["mouse", "keyboard"],
        "min_target_px": 24,
        "min_spacing_px": 0,
        "min_body_font_px": 14,
        "min_input_font_px": 14,
        "safe_area": {"kind": "none"},
    },
    "web-mobile": {
        "name": "web-mobile",
        "label": "Mobile Web / Responsive PWA / Tablet",
        "viewports": [
            {"name": "mobile-390", "width": 390, "height": 844, "deviceScaleFactor": 3, "isMobile": True, "hasTouch": True},
            {"name": "mobile-360", "width": 360, "height": 800, "deviceScaleFactor": 2, "isMobile": True, "hasTouch": True},
            {"name": "mobile-landscape", "width": 844, "height": 390, "deviceScaleFactor": 3, "isMobile": True, "hasTouch": True},
            {"name": "tablet-768", "width": 768, "height": 1024, "deviceScaleFactor": 2, "isMobile": True, "hasTouch": True},
        ],
        "input_modality": ["touch", "virtual-keyboard"],
        "min_target_px": 44,
        "min_spacing_px": 8,
        "min_body_font_px": 14,
        "min_input_font_px": 16,
        "safe_area": {"kind": "notch", "require_viewport_fit_cover": True},
    },
    "native-mobile": {
        "name": "native-mobile",
        "label": "Native iOS / Android / Expo / Flutter",
        "viewports": [
            {"name": "ios-390", "width": 390, "height": 844, "deviceScaleFactor": 3, "isMobile": True, "hasTouch": True},
            {"name": "android-412", "width": 412, "height": 915, "deviceScaleFactor": 2.625, "isMobile": True, "hasTouch": True},
        ],
        "input_modality": ["touch", "voiceover-talkback", "system-back", "deep-link"],
        "min_target_px": 44,
        "min_spacing_px": 8,
        "min_body_font_px": 15,
        "min_input_font_px": 16,
        "dynamic_type_scale_max": 2.0,
        "safe_area": {"kind": "dynamic-island-and-home-indicator"},
    },
    "watch": {
        "name": "watch",
        "label": "Smartwatch (watchOS / Wear OS)",
        "viewports": [
            {"name": "watchos-rect", "width": 205, "height": 251, "deviceScaleFactor": 2, "isMobile": True, "hasTouch": True, "mask": "rect"},
            {"name": "wearos-circle", "width": 227, "height": 227, "deviceScaleFactor": 2, "isMobile": True, "hasTouch": True, "mask": "circle"},
        ],
        "input_modality": ["digital-crown-rotary", "coarse-touch", "voice"],
        "min_target_px": 44,
        "min_spacing_px": 4,
        "min_body_font_px": 13,
        "min_input_font_px": 14,
        "glance_budget_seconds": 5,
        "safe_area": {"kind": "circular-bezel"},
    },
    "tv": {
        "name": "tv",
        "label": "Smart TV / 10-Foot Living-Room UI",
        "viewports": [
            {"name": "tv-1080p", "width": 1920, "height": 1080, "deviceScaleFactor": 1, "isMobile": False, "hasTouch": False},
        ],
        "input_modality": ["dpad-5way", "back-button", "media-keys"],
        "min_target_px": 64,
        "min_spacing_px": 16,
        "min_body_font_px": 24,
        "min_heading_font_px": 32,
        "min_input_font_px": 24,
        "safe_area": {"kind": "overscan-5pct", "margin_x_px": 96, "margin_y_px": 54},
    },
    "spatial": {
        "name": "spatial",
        "label": "VR / AR / MR Spatial Headset (visionOS / Quest / WebXR)",
        "viewports": [
            {"name": "spatial-window", "width": 1280, "height": 720, "deviceScaleFactor": 2, "isMobile": False, "hasTouch": False},
        ],
        "input_modality": ["eye-gaze-pinch", "direct-hand-poke", "6dof-raycast", "voice"],
        "min_target_px": 60,
        "min_spacing_px": 16,
        "min_body_font_px": 18,
        "min_input_font_px": 18,
        "safe_area": {"kind": "passthrough-legibility", "test_backdrops": ["#ffffff", "#000000"]},
    },
}

DEFAULT_PERSONAS = [
    "first-impression-impatient-visitor",
    "viewport-ergonomics-auditor",
    "input-modality-a11y-navigator",
    "e2e-lifecycle-and-state-completer",
    "locale-trust-and-surface-architect",
]

SECRET_PATTERNS = [
    ("stripe_live_key", re.compile(r"\bsk_live_[A-Za-z0-9]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("domani_live_key", re.compile(r"\bdm_live_[A-Za-z0-9_-]{16,}\b")),
]

USER_AGENT = "blind-ui-eval/1.0 (+https://github.com/gwendall/skills)"


class _HtmlInspector(html.parser.HTMLParser):
    """Lightweight HTML5 structural and accessibility signal extractor."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_lang: str | None = None
        self.title_parts: list[str] = []
        self._in_title = False
        self.meta: dict[str, str] = {}
        self.links_head: list[dict[str, str]] = []
        self.landmarks: set[str] = set()
        self.h1_count = 0
        self.imgs_total = 0
        self.imgs_missing_alt = 0
        self.links_total = 0
        self.links_blank_no_noopener = 0
        self.links_empty_text = 0
        self.buttons_total = 0
        self.buttons_unlabeled = 0
        self.inputs_total = 0
        self.inputs_unlabeled = 0
        self.labels_for: set[str] = set()
        self.input_ids: list[dict[str, Any]] = []
        self.hrefs: list[str] = []
        self.mixed_content_urls: list[str] = []
        self.inline_text_chunks: list[str] = []
        self._element_stack: list[dict[str, Any]] = []
        self._in_label = False
        self._in_script_or_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag == "html":
            lang = attr_map.get("lang", "").strip()
            if lang:
                self.html_lang = lang
        elif tag == "title":
            self._in_title = True
        elif tag in ("script", "style"):
            self._in_script_or_style = True
            src = attr_map.get("src", "").strip()
            if src.startswith("http://"):
                self.mixed_content_urls.append(src)
        elif tag == "meta":
            name = (attr_map.get("name") or attr_map.get("property") or "").lower().strip()
            if name and "content" in attr_map:
                self.meta[name] = attr_map["content"]
        elif tag == "link":
            rel = attr_map.get("rel", "").lower().strip()
            href = attr_map.get("href", "").strip()
            if rel or href:
                self.links_head.append({"rel": rel, "href": href})
            if href.startswith("http://") and "stylesheet" in rel:
                self.mixed_content_urls.append(href)
        elif tag in ("main", "nav", "header", "footer"):
            self.landmarks.add(tag)
        elif tag == "h1":
            self.h1_count += 1
        elif tag == "img":
            self.imgs_total += 1
            src = attr_map.get("src", "").strip()
            if src.startswith("http://"):
                self.mixed_content_urls.append(src)
            has_alt = any(k.lower() == "alt" for k, _ in attrs)
            role = attr_map.get("role", "").lower()
            aria_hidden = attr_map.get("aria-hidden", "").lower() == "true"
            if not has_alt and role != "presentation" and not aria_hidden:
                self.imgs_missing_alt += 1
        elif tag == "label":
            self._in_label = True
            for_id = attr_map.get("for", "").strip()
            if for_id:
                self.labels_for.add(for_id)
        elif tag in ("input", "textarea", "select"):
            itype = attr_map.get("type", "text").lower()
            if tag == "input" and itype in ("hidden", "submit", "button", "reset", "image"):
                return
            self.inputs_total += 1
            has_aria = bool(
                attr_map.get("aria-label", "").strip()
                or attr_map.get("aria-labelledby", "").strip()
                or attr_map.get("title", "").strip()
            )
            self.input_ids.append(
                {
                    "id": attr_map.get("id", "").strip(),
                    "has_aria": has_aria,
                    "wrapped_in_label": self._in_label,
                    "placeholder": attr_map.get("placeholder", "").strip(),
                }
            )
        elif tag == "a":
            self.links_total += 1
            href = attr_map.get("href", "").strip()
            if href:
                self.hrefs.append(href)
            target = attr_map.get("target", "").lower().strip()
            rel_tokens = set(attr_map.get("rel", "").lower().split())
            if target == "_blank" and "noopener" not in rel_tokens and "noreferrer" not in rel_tokens:
                self.links_blank_no_noopener += 1
            self._element_stack.append(
                {
                    "tag": "a",
                    "has_label": bool(
                        attr_map.get("aria-label", "").strip()
                        or attr_map.get("aria-labelledby", "").strip()
                        or attr_map.get("title", "").strip()
                    ),
                    "text": [],
                }
            )
        elif tag == "button":
            self.buttons_total += 1
            self._element_stack.append(
                {
                    "tag": "button",
                    "has_label": bool(
                        attr_map.get("aria-label", "").strip()
                        or attr_map.get("aria-labelledby", "").strip()
                        or attr_map.get("title", "").strip()
                    ),
                    "text": [],
                }
            )
        else:
            role = attr_map.get("role", "").lower().strip()
            if role in ("main", "navigation", "banner", "contentinfo"):
                self.landmarks.add(role)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
        elif tag in ("script", "style"):
            self._in_script_or_style = False
        elif tag == "label":
            self._in_label = False
        elif tag in ("a", "button") and self._element_stack:
            for idx in range(len(self._element_stack) - 1, -1, -1):
                if self._element_stack[idx]["tag"] == tag:
                    elem = self._element_stack.pop(idx)
                    visible = " ".join(elem["text"]).strip()
                    if not elem["has_label"] and not visible:
                        if tag == "button":
                            self.buttons_unlabeled += 1
                        else:
                            self.links_empty_text += 1
                    break

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if not self._in_script_or_style:
            stripped = data.strip()
            if stripped:
                self.inline_text_chunks.append(stripped)
                for elem in self._element_stack:
                    elem["text"].append(stripped)

    def finalize(self) -> dict[str, Any]:
        unlabeled_inputs = 0
        for item in self.input_ids:
            if item["has_aria"] or item["wrapped_in_label"]:
                continue
            if item["id"] and item["id"] in self.labels_for:
                continue
            unlabeled_inputs += 1
        self.inputs_unlabeled = unlabeled_inputs
        title = re.sub(r"\s+", " ", "".join(self.title_parts)).strip()
        return {
            "html_lang": self.html_lang,
            "title": title,
            "meta": self.meta,
            "links_head": self.links_head,
            "landmarks": sorted(self.landmarks),
            "h1_count": self.h1_count,
            "imgs_total": self.imgs_total,
            "imgs_missing_alt": self.imgs_missing_alt,
            "links_total": self.links_total,
            "links_blank_no_noopener": self.links_blank_no_noopener,
            "links_empty_text": self.links_empty_text,
            "buttons_total": self.buttons_total,
            "buttons_unlabeled": self.buttons_unlabeled,
            "inputs_total": self.inputs_total,
            "inputs_unlabeled": self.inputs_unlabeled,
            "hrefs": self.hrefs,
            "mixed_content_urls": sorted(set(self.mixed_content_urls)),
        }


def parse_surfaces(raw: str) -> list[str]:
    surfaces = [s.strip().lower() for s in raw.split(",") if s.strip()]
    if not surfaces:
        return ["web-desktop", "web-mobile"]
    unknown = [s for s in surfaces if s not in SURFACE_PROFILES]
    if unknown:
        valid = ", ".join(sorted(SURFACE_PROFILES))
        raise ValueError(f"Unknown surface(s): {', '.join(unknown)}. Valid surfaces: {valid}")
    # Preserve order, deduplicate.
    deduped: list[str] = []
    for s in surfaces:
        if s not in deduped:
            deduped.append(s)
    return deduped


def fetch_url(url: str, timeout: int = 15, method: str = "GET", headers: dict[str, str] | None = None) -> dict[str, Any]:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, method=method, headers=req_headers)
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(1_000_000) if method != "HEAD" else b""
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return {
                "url": url,
                "final_url": resp.geturl(),
                "status": resp.status,
                "elapsed_ms": elapsed_ms,
                "headers": hdrs,
                "body": raw.decode("utf-8", errors="replace"),
                "error": None,
            }
    except urllib.error.HTTPError as err:
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        raw = b""
        try:
            raw = err.read(200_000)
        except Exception:
            pass
        hdrs = {k.lower(): v for k, v in err.headers.items()} if err.headers else {}
        return {
            "url": url,
            "final_url": err.geturl(),
            "status": err.code,
            "elapsed_ms": elapsed_ms,
            "headers": hdrs,
            "body": raw.decode("utf-8", errors="replace"),
            "error": f"HTTP {err.code}",
        }
    except Exception as exc:
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return {
            "url": url,
            "final_url": url,
            "status": 0,
            "elapsed_ms": elapsed_ms,
            "headers": {},
            "body": "",
            "error": str(exc),
        }


def analyze_html_document(html_text: str, headers: dict[str, str], url: str, surfaces: list[str]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    parser = _HtmlInspector()
    parser.feed(html_text)
    parser.close()
    summary = parser.finalize()
    issues: list[dict[str, Any]] = []

    def add_issue(code: str, severity: str, surface: str, message: str, recommendation: str) -> None:
        issues.append(
            {
                "code": code,
                "severity": severity,
                "surface": surface,
                "route": urllib.parse.urlparse(url).path or "/",
                "message": message,
                "recommendation": recommendation,
            }
        )

    # Security headers (applies across web/PWA surfaces)
    hdrs = {k.lower(): v for k, v in headers.items()}
    is_https = url.startswith("https://")
    if is_https and "strict-transport-security" not in hdrs:
        add_issue("MISSING_HSTS", "P2", "web-desktop", "Missing Strict-Transport-Security header.", "Emit HSTS on HTTPS responses.")
    if "x-content-type-options" not in hdrs:
        add_issue("MISSING_XCTO", "P2", "web-desktop", "Missing X-Content-Type-Options: nosniff header.", "Emit X-Content-Type-Options: nosniff.")
    if "content-security-policy" not in hdrs:
        add_issue("MISSING_CSP", "P1", "web-desktop", "Missing Content-Security-Policy header.", "Publish a restrictive Content-Security-Policy header.")
    if "x-frame-options" not in hdrs and "frame-ancestors" not in hdrs.get("content-security-policy", "").lower():
        add_issue("MISSING_CLICKJACKING_GUARD", "P2", "web-desktop", "Missing X-Frame-Options or CSP frame-ancestors.", "Set frame-ancestors in CSP or X-Frame-Options: DENY/SAMEORIGIN.")

    # Secret leak scan in public HTML
    for label, pattern in SECRET_PATTERNS:
        if pattern.search(html_text):
            add_issue(
                "SECRET_LEAK_HTML",
                "P0",
                "web-desktop",
                f"Potential credential pattern ({label}) exposed in HTML response.",
                "Immediately rotate the credential and remove it from client-rendered HTML/bundles.",
            )

    # Mixed content
    if is_https and summary["mixed_content_urls"]:
        add_issue(
            "MIXED_CONTENT",
            "P1",
            "web-desktop",
            f"HTTPS page references {len(summary['mixed_content_urls'])} insecure http:// asset(s).",
            "Serve all scripts, styles, and images over HTTPS.",
        )

    # Accessibility & semantic HTML checks
    if not summary["html_lang"]:
        add_issue("MISSING_HTML_LANG", "P1", "web-desktop", "<html> element is missing a lang attribute.", "Set <html lang=\"en\"> (or active locale) for screen readers and translation.")
    if not summary["title"]:
        add_issue("MISSING_TITLE", "P1", "web-desktop", "Document is missing a non-empty <title>.", "Provide a descriptive page <title>.")
    if summary["h1_count"] == 0:
        add_issue("MISSING_H1", "P2", "web-desktop", "Page has no <h1> heading.", "Add a single descriptive <h1> heading for hierarchy and screen-reader navigation.")
    if "main" not in summary["landmarks"]:
        add_issue("MISSING_MAIN_LANDMARK", "P2", "web-desktop", "Page has no <main> landmark.", "Wrap primary content in a <main> element.")
    if summary["imgs_missing_alt"] > 0:
        add_issue("IMGS_MISSING_ALT", "P1", "web-desktop", f"{summary['imgs_missing_alt']} image(s) missing alt attribute.", "Add descriptive alt text or alt=\"\" for purely decorative images.")
    if summary["buttons_unlabeled"] > 0:
        add_issue("UNLABELED_BUTTONS", "P1", "web-desktop", f"{summary['buttons_unlabeled']} button(s) have neither visible text nor aria-label/title.", "Provide visible text or aria-label on every button.")
    if summary["inputs_unlabeled"] > 0:
        add_issue("UNLABELED_INPUTS", "P1", "web-desktop", f"{summary['inputs_unlabeled']} form input(s) lack an associated <label> or aria-label.", "Associate every form control with a <label> or aria-label.")
    if summary["links_blank_no_noopener"] > 0:
        add_issue("BLANK_NO_NOOPENER", "P2", "web-desktop", f"{summary['links_blank_no_noopener']} target=\"_blank\" link(s) omit rel=\"noopener\".", "Add rel=\"noopener noreferrer\" to external _blank links.")

    # Mobile & viewport ergonomics checks
    viewport = summary["meta"].get("viewport", "")
    if "web-mobile" in surfaces or "watch" in surfaces:
        if not viewport:
            add_issue("MISSING_VIEWPORT_META", "P1", "web-mobile", "Missing <meta name=\"viewport\"> tag.", "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">.")
        else:
            vp_lower = viewport.lower()
            if "user-scalable=no" in vp_lower or "user-scalable=0" in vp_lower or re.search(r"maximum-scale\s*=\s*1(\.0+)?(\s*,|$)", vp_lower):
                add_issue("ZOOM_DISABLED", "P1", "web-mobile", f"Viewport disables pinch-zoom: {viewport}", "Remove user-scalable=no and maximum-scale=1 so low-vision users can zoom.")
            if "viewport-fit=cover" not in vp_lower:
                add_issue("MISSING_VIEWPORT_FIT_COVER", "P2", "web-mobile", "Viewport omits viewport-fit=cover (safe-area insets on notched phones).", "Add viewport-fit=cover when supporting notched iOS/Android devices.")
        has_manifest = any("manifest" in item["rel"] for item in summary["links_head"])
        if not has_manifest:
            add_issue("MISSING_WEB_MANIFEST", "P2", "web-mobile", "No <link rel=\"manifest\"> found for PWA/installable mobile surface.", "Publish a web app manifest with icons and display mode.")

    # Watch surface checks
    if "watch" in surfaces and len(summary["title"]) > 40:
        add_issue("WATCH_TITLE_TOO_LONG", "P2", "watch", f"Document title ({len(summary['title'])} chars) exceeds compact watch glance budget.", "Keep watch/companion titles concise (<= 40 chars) for 45mm/circular bezels.")

    # Spatial surface checks
    if "spatial" in surfaces:
        perm_policy = hdrs.get("permissions-policy", "").lower()
        if "xr-spatial-tracking=()" in perm_policy:
            add_issue("SPATIAL_XR_BLOCKED_BY_POLICY", "P1", "spatial", "Permissions-Policy explicitly blocks xr-spatial-tracking=().", "Allow xr-spatial-tracking=(self) on pages intending WebXR support.")

    return summary, issues


def cmd_probe(args: argparse.Namespace) -> int:
    surfaces = parse_surfaces(args.surfaces)
    base_url = args.url.rstrip("/")
    routes = [r.strip() for r in args.routes.split(",") if r.strip()] if args.routes else ["/"]
    locales = [loc.strip() for loc in args.locales.split(",") if loc.strip()] if args.locales else []

    route_results: list[dict[str, Any]] = []
    all_issues: list[dict[str, Any]] = []

    for route in routes:
        target = route if route.startswith(("http://", "https://")) else f"{base_url}/{route.lstrip('/')}"
        if route == "/":
            target = f"{base_url}/"
        resp = fetch_url(target, timeout=args.timeout)
        entry: dict[str, Any] = {
            "route": route,
            "url": target,
            "final_url": resp["final_url"],
            "status": resp["status"],
            "elapsed_ms": resp["elapsed_ms"],
            "error": resp["error"],
            "html_summary": None,
        }
        if resp["status"] >= 400 or resp["status"] == 0:
            all_issues.append(
                {
                    "code": "ROUTE_UNHEALTHY",
                    "severity": "P0" if route == "/" else "P1",
                    "surface": surfaces[0],
                    "route": route,
                    "message": f"Route {route} returned HTTP {resp['status']} ({resp['error'] or 'error'}).",
                    "recommendation": "Ensure all advertised routes return HTTP 200 without errors.",
                }
            )
        elif "text/html" in resp["headers"].get("content-type", "text/html").lower():
            summary, issues = analyze_html_document(resp["body"], resp["headers"], resp["final_url"], surfaces)
            entry["html_summary"] = {k: v for k, v in summary.items() if k != "hrefs"}
            entry["internal_link_count"] = len(summary["hrefs"])
            all_issues.extend(issues)
        route_results.append(entry)

    # Locale checks (via Accept-Language and optional /{locale} prefix)
    locale_results: list[dict[str, Any]] = []
    for loc in locales:
        loc_url = f"{base_url}/{loc}"
        resp = fetch_url(loc_url, timeout=args.timeout, headers={"Accept-Language": loc})
        locale_results.append(
            {
                "locale": loc,
                "url": loc_url,
                "final_url": resp["final_url"],
                "status": resp["status"],
                "elapsed_ms": resp["elapsed_ms"],
            }
        )
        if resp["status"] >= 500 or resp["status"] == 0:
            all_issues.append(
                {
                    "code": "LOCALE_ROUTE_5XX",
                    "severity": "P1",
                    "surface": surfaces[0],
                    "route": f"/{loc}",
                    "message": f"Locale route /{loc} failed with HTTP {resp['status']}.",
                    "recommendation": "Serve localized routes or redirect cleanly to a supported locale.",
                }
            )

    # Native mobile deep-link well-known checks
    deep_links: dict[str, Any] = {}
    if "native-mobile" in surfaces:
        for name, path in [
            ("apple_app_site_association", "/.well-known/apple-app-site-association"),
            ("android_assetlinks", "/.well-known/assetlinks.json"),
        ]:
            resp = fetch_url(f"{base_url}{path}", timeout=args.timeout)
            deep_links[name] = {"url": f"{base_url}{path}", "status": resp["status"]}
            if resp["status"] != 200:
                all_issues.append(
                    {
                        "code": f"MISSING_{name.upper()}",
                        "severity": "P2",
                        "surface": "native-mobile",
                        "route": path,
                        "message": f"Deep-link verification file {path} returned HTTP {resp['status']}.",
                        "recommendation": "Publish Universal Links / Android App Links verification files for seamless web-to-native handoff.",
                    }
                )

    result = {
        "tool": "blind-ui-eval/ui_probe",
        "url": base_url,
        "surfaces": surfaces,
        "surface_profiles": {s: SURFACE_PROFILES[s] for s in surfaces},
        "routes": route_results,
        "locales": locale_results,
        "deep_links": deep_links,
        "issues": all_issues,
        "counts": {
            "routes_checked": len(route_results),
            "locales_checked": len(locale_results),
            "issues_total": len(all_issues),
            "p0": sum(1 for i in all_issues if i["severity"] == "P0"),
            "p1": sum(1 for i in all_issues if i["severity"] == "P1"),
            "p2": sum(1 for i in all_issues if i["severity"] == "P2"),
        },
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out_path), "counts": result["counts"]}))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    surfaces = parse_surfaces(args.surfaces)
    personas = [p.strip() for p in args.personas.split(",") if p.strip()] if args.personas else list(DEFAULT_PERSONAS)
    no_auth = {p.strip() for p in (args.no_auth_personas or "").split(",") if p.strip()}

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)

    secret_value = os.environ.get(args.secret_env, "") if args.secret_env else ""
    created: list[dict[str, Any]] = []

    for persona in personas:
        pdir = out_dir / persona
        pdir.mkdir(parents=True, exist_ok=True)
        os.chmod(pdir, 0o700)

        profile_payload = {
            "tag": args.tag,
            "target_url": args.url,
            "persona": persona,
            "surfaces": surfaces,
            "surface_profiles": {s: SURFACE_PROFILES[s] for s in surfaces},
            "hard_rules": [
                "Do NOT read the target application's source code repository or internal tests.",
                "Do NOT use data-testid, testID, or internal source selectors.",
                "Navigate strictly by visible text, accessible roles/labels, screenshots, and surface input modalities.",
                "Do NOT execute destructive actions, real purchases, or spam third parties.",
                "Write your structured findings to REPORT.json inside this sandbox directory.",
            ],
        }
        (pdir / "surface_profiles.json").write_text(json.dumps(profile_payload, indent=2) + "\n", encoding="utf-8")

        has_env = False
        if args.env_var and secret_value and persona not in no_auth:
            env_file = pdir / ".env"
            env_file.write_text(f"{args.env_var}={secret_value}\n", encoding="utf-8")
            os.chmod(env_file, 0o600)
            has_env = True

        created.append({"persona": persona, "dir": str(pdir), "has_env": has_env})

    manifest = {
        "tag": args.tag,
        "url": args.url,
        "surfaces": surfaces,
        "personas": created,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out_dir), "surfaces": surfaces, "personas": created}))
    return 0


def cmd_teardown(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    if not out_dir.exists():
        print(json.dumps({"ok": True, "removedFiles": 0, "residualSecretFiles": []}))
        return 0

    removed = 0
    for root, dirs, files in os.walk(out_dir, topdown=False):
        root_path = Path(root)
        for fname in files:
            fpath = root_path / fname
            if args.keep_reports and fname in ("REPORT.json", "probe.json", "browser_audit.json", "SUMMARY.md"):
                continue
            try:
                fpath.unlink()
                removed += 1
            except FileNotFoundError:
                pass
        if not args.keep_reports and root_path != out_dir:
            try:
                root_path.rmdir()
            except OSError:
                pass

    # Verify zero residual secret files (.env, *.key, *secret*, *cookie*)
    residual: list[str] = []
    for root, _, files in os.walk(out_dir):
        for fname in files:
            lower = fname.lower()
            if lower == ".env" or lower.endswith((".env", ".key", ".pem")) or "secret" in lower or "cookie" in lower:
                residual.append(str(Path(root) / fname))

    if not args.keep_reports:
        shutil.rmtree(out_dir, ignore_errors=True)

    payload = {"ok": len(residual) == 0, "removedFiles": removed, "residualSecretFiles": residual}
    print(json.dumps(payload))
    return 0 if payload["ok"] else 1


SEVERITY_ALIASES = {
    "p0": "P0", "critical": "P0", "blocker": "P0",
    "p1": "P1", "high": "P1", "major": "P1",
    "p2": "P2", "medium": "P2", "moderate": "P2",
    "p3": "P3", "low": "P3", "minor": "P3", "info": "P3",
}


def _normalize_severity(raw: Any) -> str:
    return SEVERITY_ALIASES.get(str(raw or "P2").strip().lower(), "P2")


def _normalize_ux_score(raw: Any) -> float | None:
    if not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    if val > 10.0 and val <= 100.0:
        return round(val / 10.0, 2)
    return round(val, 2)


def _load_json_if_exists(path_str: str | None) -> dict[str, Any] | None:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def cmd_summarize(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    probe_data = _load_json_if_exists(args.probe)
    browser_data = _load_json_if_exists(args.browser_audit)

    reports: list[dict[str, Any]] = []
    if out_dir.exists():
        for report_path in sorted(out_dir.rglob("REPORT.json")):
            try:
                reports.append(json.loads(report_path.read_text(encoding="utf-8")))
            except Exception:
                continue

    all_findings: list[dict[str, Any]] = []
    if probe_data:
        for idx, issue in enumerate(probe_data.get("issues", []), start=1):
            all_findings.append(
                {
                    "id": f"PROBE-{idx:02d}",
                    "source": "ui_probe",
                    "severity": issue.get("severity", "P2"),
                    "surface": issue.get("surface", "web-desktop"),
                    "route": issue.get("route", "/"),
                    "title": issue.get("message", issue.get("code", "Probe issue")),
                    "recommendation": issue.get("recommendation", ""),
                }
            )

    if browser_data:
        for idx, issue in enumerate(browser_data.get("issues", []), start=1):
            all_findings.append(
                {
                    "id": f"DOM-{idx:02d}",
                    "source": "browser_audit",
                    "severity": issue.get("severity", "P2"),
                    "surface": issue.get("surface", "web-desktop"),
                    "route": issue.get("route", "/"),
                    "title": issue.get("message", issue.get("code", "DOM issue")),
                    "recommendation": issue.get("recommendation", ""),
                }
            )

    ux_scores: list[float] = []
    total_probes = 0
    surfaces_seen: set[str] = set()
    if probe_data:
        surfaces_seen.update(probe_data.get("surfaces", []))
    if browser_data:
        surfaces_seen.update(browser_data.get("surfaces", []))

    for rep in reports:
        score = _normalize_ux_score(rep.get("ux_score") if rep.get("ux_score") is not None else rep.get("score"))
        if score is not None:
            ux_scores.append(score)
        if isinstance(rep.get("probes_executed"), int):
            total_probes += rep["probes_executed"]
        surfaces_seen.update(rep.get("surfaces_tested", []))
        persona_name = rep.get("persona", "unknown")
        for f in rep.get("findings", []):
            all_findings.append(
                {
                    "id": f.get("id", "UI-00"),
                    "source": persona_name,
                    "severity": _normalize_severity(f.get("severity")),
                    "surface": f.get("surface", "web-desktop"),
                    "route": f.get("route", "/"),
                    "title": f.get("title", "Untitled finding"),
                    "evidence": f.get("evidence", ""),
                    "recommendation": f.get("recommendation", ""),
                }
            )

    sev_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    all_findings.sort(key=lambda item: (sev_order.get(item["severity"], 9), item["surface"], item["id"]))

    sev_counts = {s: sum(1 for f in all_findings if f["severity"] == s) for s in ("P0", "P1", "P2", "P3")}
    avg_ux = round(sum(ux_scores) / len(ux_scores), 2) if ux_scores else None

    surface_rows: list[str] = []
    for surf in sorted(surfaces_seen or {"web-desktop"}):
        sf = [f for f in all_findings if f["surface"] == surf]
        p0 = sum(1 for f in sf if f["severity"] == "P0")
        p1 = sum(1 for f in sf if f["severity"] == "P1")
        p2 = sum(1 for f in sf if f["severity"] == "P2")
        p3 = sum(1 for f in sf if f["severity"] == "P3")
        surface_rows.append(f"| `{surf}` | {p0} | {p1} | {p2} | {p3} | {len(sf)} |")

    lines = [
        "# Blind UI Eval - Multi-Surface Summary",
        "",
        f"- **Target**: `{(probe_data or browser_data or {}).get('url', 'N/A')}`",
        f"- **Surfaces Evaluated**: {', '.join(f'`{s}`' for s in sorted(surfaces_seen)) or '`web-desktop`'}",
        f"- **Personas Reporting**: {len(reports)}",
        f"- **Persona Probes Executed**: {total_probes}",
        f"- **Average UX Score**: {f'{avg_ux}/10' if avg_ux is not None else 'N/A'}",
        f"- **Findings**: P0={sev_counts['P0']}, P1={sev_counts['P1']}, P2={sev_counts['P2']}, P3={sev_counts['P3']} (Total: {len(all_findings)})",
        "",
        "## Breakdown by Surface",
        "",
        "| Surface | P0 | P1 | P2 | P3 | Total |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
        *surface_rows,
        "",
        "## Findings",
        "",
    ]

    if not all_findings:
        lines.append("No issues found.")
    else:
        lines.append("| ID | Severity | Surface | Route | Source | Title |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for f in all_findings:
            title_clean = str(f["title"]).replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{f['id']}` | **{f['severity']}** | `{f['surface']}` | `{f['route']}` | `{f['source']}` | {title_clean} |")

    report_md = "\n".join(lines) + "\n"
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_md, encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "report": str(report_path),
                "personas": len(reports),
                "avg_ux_score": avg_ux,
                "counts": sev_counts,
                "total": len(all_findings),
            }
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Multi-surface Blind UI Eval probe, sandbox, teardown, and scorecard CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe", help="Run deterministic HTTP/HTML/surface-metadata pre-flight probe.")
    p_probe.add_argument("--url", required=True, help="Target base URL (e.g. https://app.example.com)")
    p_probe.add_argument("--surfaces", default="web-desktop,web-mobile", help="Comma-separated UI surfaces (web-desktop,web-mobile,native-mobile,watch,tv,spatial)")
    p_probe.add_argument("--routes", default="/", help="Comma-separated routes to probe")
    p_probe.add_argument("--locales", default="", help="Optional comma-separated locale codes to probe")
    p_probe.add_argument("--timeout", type=int, default=15, help="Per-request timeout in seconds")
    p_probe.add_argument("--out", required=True, help="Output JSON path")
    p_probe.set_defaults(func=cmd_probe)

    p_init = sub.add_parser("init", help="Provision isolated blind per-persona sandboxes.")
    p_init.add_argument("--out", required=True, help="Root directory for sandboxes")
    p_init.add_argument("--tag", default="blind_ui_r1", help="Run tag")
    p_init.add_argument("--url", required=True, help="Target base URL or app identifier")
    p_init.add_argument("--surfaces", default="web-desktop,web-mobile", help="Comma-separated surfaces")
    p_init.add_argument("--personas", default=",".join(DEFAULT_PERSONAS), help="Comma-separated persona names")
    p_init.add_argument("--env-var", default="", help="Optional env var name written to sandbox .env")
    p_init.add_argument("--secret-env", default="", help="Host env var holding optional test credential")
    p_init.add_argument("--no-auth-personas", default="first-impression-impatient-visitor", help="Personas that must NOT receive auth credentials")
    p_init.set_defaults(func=cmd_init)

    p_td = sub.add_parser("teardown", help="Clean up sandboxes and verify zero residual secret files.")
    p_td.add_argument("--out", required=True, help="Root sandbox directory")
    p_td.add_argument("--keep-reports", action="store_true", help="Keep REPORT.json, probe.json, browser_audit.json, SUMMARY.md")
    p_td.set_defaults(func=cmd_teardown)

    p_sum = sub.add_parser("summarize", help="Generate multi-surface Markdown scorecard.")
    p_sum.add_argument("--out", required=True, help="Root sandbox directory containing persona REPORT.json files")
    p_sum.add_argument("--probe", default="", help="Optional probe.json path")
    p_sum.add_argument("--browser-audit", default="", help="Optional browser_audit.json path")
    p_sum.add_argument("--report", required=True, help="Output SUMMARY.md path")
    p_sum.set_defaults(func=cmd_summarize)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
