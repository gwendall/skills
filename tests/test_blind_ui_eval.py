"""Tests for skills/engineering/blind-ui-eval (multi-surface UI eval skill)."""

from __future__ import annotations

import http.server
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "engineering" / "blind-ui-eval"
PROBE_SCRIPT = SKILL_DIR / "scripts" / "ui_probe.py"
BROWSER_AUDIT_SCRIPT = SKILL_DIR / "scripts" / "browser_audit.mjs"

spec = importlib.util.spec_from_file_location("ui_probe", PROBE_SCRIPT)
ui_probe = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(ui_probe)


class _MockUiHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        if self.path == "/":
            body = (
                "<!doctype html><html lang='en'><head>"
                "<title>Acme App</title>"
                "<meta name='viewport' content='width=device-width, initial-scale=1, viewport-fit=cover'>"
                "<link rel='manifest' href='/manifest.json'>"
                "</head><body><main><h1>Welcome</h1>"
                "<button>Start</button><img src='/hero.png' alt='Hero'>"
                "<a href='/pricing'>Pricing</a>"
                "</main></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/broken":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"Internal error")
        elif self.path == "/fr":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html lang='fr'><head><title>Acme</title></head><body><main><h1>Bonjour</h1></main></body></html>")
        elif self.path == "/.well-known/apple-app-site-association":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"applinks":{"details":[]}}')
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not found")


class TestBlindUiEval(unittest.TestCase):
    def test_skill_files_and_all_six_surfaces_documented(self) -> None:
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        surfaces_md = (SKILL_DIR / "references" / "surfaces.md").read_text(encoding="utf-8")
        personas_md = (SKILL_DIR / "references" / "personas.md").read_text(encoding="utf-8")

        self.assertIn("name: blind-ui-eval", skill_md)
        self.assertNotIn("coming-soon", skill_md.lower())
        self.assertIn("cloud", skill_md.lower())
        self.assertIn("EAS Workflows", surfaces_md)
        self.assertIn("Maestro Cloud", surfaces_md)
        self.assertTrue(PROBE_SCRIPT.exists())
        self.assertTrue(BROWSER_AUDIT_SCRIPT.exists())

        for surface in ("web-desktop", "web-mobile", "native-mobile", "watch", "tv", "spatial"):
            self.assertIn(surface, skill_md)
            self.assertIn(surface, surfaces_md)
            self.assertIn(surface, ui_probe.SURFACE_PROFILES)

        for persona in ui_probe.DEFAULT_PERSONAS:
            self.assertIn(persona, personas_md)

    def test_parse_surfaces_validation(self) -> None:
        self.assertEqual(
            ui_probe.parse_surfaces("web-desktop, web-mobile, watch, tv, spatial, native-mobile, watch"),
            ["web-desktop", "web-mobile", "watch", "tv", "spatial", "native-mobile"],
        )
        with self.assertRaises(ValueError):
            ui_probe.parse_surfaces("web-desktop,hologram-9000")

    def test_analyze_html_catches_security_a11y_mobile_watch_spatial_issues(self) -> None:
        bad_html = (
            "<html><head>"
            "<meta name='viewport' content='width=device-width, initial-scale=1, user-scalable=no'>"
            "<title>This Is A Very Very Long Application Title That Overflows Every Smartwatch Screen</title>"
            "</head><body>"
            "<img src='http://insecure.example/a.png'>"
            "<button></button>"
            "<input type='text' placeholder='Email'>"
            "<a href='https://evil.example' target='_blank'>Ext</a>"
            "<div>sk_live_1234567890abcdef123456</div>"
            "</body></html>"
        )
        summary, issues = ui_probe.analyze_html_document(
            bad_html,
            headers={"permissions-policy": "xr-spatial-tracking=()"},
            url="https://app.example.com/",
            surfaces=["web-desktop", "web-mobile", "watch", "spatial"],
        )
        codes = {i["code"] for i in issues}
        self.assertEqual(summary["imgs_missing_alt"], 1)
        self.assertEqual(summary["buttons_unlabeled"], 1)
        self.assertEqual(summary["inputs_unlabeled"], 1)
        self.assertEqual(summary["links_blank_no_noopener"], 1)
        for expected in (
            "MISSING_HSTS",
            "MISSING_XCTO",
            "MISSING_CSP",
            "MISSING_CLICKJACKING_GUARD",
            "SECRET_LEAK_HTML",
            "MIXED_CONTENT",
            "MISSING_HTML_LANG",
            "MISSING_H1",
            "MISSING_MAIN_LANDMARK",
            "IMGS_MISSING_ALT",
            "UNLABELED_BUTTONS",
            "UNLABELED_INPUTS",
            "BLANK_NO_NOOPENER",
            "ZOOM_DISABLED",
            "MISSING_VIEWPORT_FIT_COVER",
            "MISSING_WEB_MANIFEST",
            "WATCH_TITLE_TOO_LONG",
            "SPATIAL_XR_BLOCKED_BY_POLICY",
        ):
            self.assertIn(expected, codes)

    def test_analyze_html_clean_document_has_zero_issues(self) -> None:
        good_html = (
            "<!doctype html><html lang='en'><head>"
            "<title>Domani</title>"
            "<meta name='viewport' content='width=device-width, initial-scale=1, viewport-fit=cover'>"
            "<link rel='manifest' href='/manifest.json'>"
            "</head><body><main><h1>Mailzero</h1>"
            "<label for='q'>Search</label><input id='q' type='search'>"
            "<button aria-label='Submit'></button>"
            "<img src='https://cdn.example/logo.svg' alt='Domani'>"
            "<a href='https://docs.example' target='_blank' rel='noopener noreferrer'>Docs</a>"
            "</main></body></html>"
        )
        headers = {
            "strict-transport-security": "max-age=63072000",
            "x-content-type-options": "nosniff",
            "content-security-policy": "default-src 'self'; frame-ancestors 'none'",
        }
        _, issues = ui_probe.analyze_html_document(
            good_html,
            headers=headers,
            url="https://app.example.com/",
            surfaces=["web-desktop", "web-mobile", "watch", "tv", "spatial"],
        )
        self.assertEqual(issues, [])

    def test_live_probe_init_summarize_teardown_lifecycle(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockUiHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp) / "run1"
                probe_out = base / "probe.json"
                url = f"http://127.0.0.1:{port}"

                # 1. Probe
                rc = ui_probe.main(
                    [
                        "probe",
                        "--url",
                        url,
                        "--surfaces",
                        "web-desktop,web-mobile,native-mobile,watch,tv,spatial",
                        "--routes",
                        "/,/broken",
                        "--locales",
                        "fr",
                        "--out",
                        str(probe_out),
                    ]
                )
                self.assertEqual(rc, 0)
                probe_data = json.loads(probe_out.read_text(encoding="utf-8"))
                self.assertEqual(probe_data["counts"]["routes_checked"], 2)
                self.assertEqual(probe_data["counts"]["locales_checked"], 1)
                self.assertEqual(probe_data["deep_links"]["apple_app_site_association"]["status"], 200)
                self.assertEqual(probe_data["deep_links"]["android_assetlinks"]["status"], 404)
                codes = {i["code"] for i in probe_data["issues"]}
                self.assertIn("ROUTE_UNHEALTHY", codes)
                self.assertIn("MISSING_ANDROID_ASSETLINKS", codes)

                # 2. Init sandboxes with secret hygiene
                os.environ["TEST_UI_SESSION_SECRET"] = "super_secret_cookie_value"
                try:
                    rc = ui_probe.main(
                        [
                            "init",
                            "--out",
                            str(base),
                            "--tag",
                            "test_r1",
                            "--url",
                            url,
                            "--surfaces",
                            "web-desktop,web-mobile,tv,watch,spatial",
                            "--env-var",
                            "TARGET_COOKIE",
                            "--secret-env",
                            "TEST_UI_SESSION_SECRET",
                            "--no-auth-personas",
                            "first-impression-impatient-visitor",
                        ]
                    )
                finally:
                    os.environ.pop("TEST_UI_SESSION_SECRET", None)
                self.assertEqual(rc, 0)

                visitor_dir = base / "first-impression-impatient-visitor"
                ergo_dir = base / "viewport-ergonomics-auditor"
                self.assertEqual(stat.S_IMODE(visitor_dir.stat().st_mode), 0o700)
                self.assertFalse((visitor_dir / ".env").exists())
                self.assertTrue((ergo_dir / ".env").exists())
                self.assertEqual(stat.S_IMODE((ergo_dir / ".env").stat().st_mode), 0o600)

                profiles = json.loads((ergo_dir / "surface_profiles.json").read_text(encoding="utf-8"))
                self.assertIn("tv", profiles["surfaces"])
                self.assertIn("spatial", profiles["surfaces"])
                self.assertIn("watch", profiles["surfaces"])

                # Write mock persona REPORT.json and browser_audit.json
                (ergo_dir / "REPORT.json").write_text(
                    json.dumps(
                        {
                            "persona": "viewport-ergonomics-auditor",
                            "model": "flash",
                            "surfaces_tested": ["web-mobile", "tv", "watch", "spatial"],
                            "ux_score": 8.0,
                            "probes_executed": 18,
                            "findings": [
                                {
                                    "id": "VE-01",
                                    "severity": "P1",
                                    "surface": "tv",
                                    "route": "/",
                                    "title": "Primary nav clipped by 5% TV overscan",
                                }
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
                browser_audit = base / "browser_audit.json"
                browser_audit.write_text(
                    json.dumps(
                        {
                            "url": url,
                            "surfaces": ["web-desktop", "web-mobile"],
                            "issues": [
                                {
                                    "code": "HORIZONTAL_OVERFLOW",
                                    "severity": "P1",
                                    "surface": "web-mobile",
                                    "route": "/",
                                    "message": "Overflow 40px at 390x844",
                                }
                            ],
                        }
                    ),
                    encoding="utf-8",
                )

                # 3. Teardown keeping reports
                rc = ui_probe.main(["teardown", "--out", str(base), "--keep-reports"])
                self.assertEqual(rc, 0)
                self.assertFalse((ergo_dir / ".env").exists())
                self.assertTrue((ergo_dir / "REPORT.json").exists())

                # 4. Summarize
                summary_path = base / "SUMMARY.md"
                rc = ui_probe.main(
                    [
                        "summarize",
                        "--out",
                        str(base),
                        "--probe",
                        str(probe_out),
                        "--browser-audit",
                        str(browser_audit),
                        "--report",
                        str(summary_path),
                    ]
                )
                self.assertEqual(rc, 0)
                summary_md = summary_path.read_text(encoding="utf-8")
                self.assertIn("Breakdown by Surface", summary_md)
                self.assertIn("`tv`", summary_md)
                self.assertIn("`spatial`", summary_md)
                self.assertIn("`watch`", summary_md)
                self.assertIn("VE-01", summary_md)
                self.assertIn("8.0/10", summary_md)
        finally:
            server.shutdown()
            server.server_close()

    def test_browser_audit_syntax_valid(self) -> None:
        proc = subprocess.run(["node", "--check", str(BROWSER_AUDIT_SCRIPT)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
