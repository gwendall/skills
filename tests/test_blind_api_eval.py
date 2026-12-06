import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "skills" / "engineering" / "blind-api-eval" / "scripts" / "harness.py"


class BlindApiEvalHarnessTest(unittest.TestCase):
    def test_init_creates_private_sandboxes_without_echoing_secret(self):
        secret = "example_sk_" + "fixturevalue123456789"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_test1"
            env = {**os.environ, "TEST_API_SECRET": secret}
            res = subprocess.run(
                [
                    sys.executable,
                    str(HARNESS),
                    "init",
                    "--out",
                    str(out_dir),
                    "--tag",
                    "blind_test1",
                    "--personas",
                    "vibe-coder,dx-critic",
                    "--env-var",
                    "MY_API_KEY",
                    "--secret-env",
                    "TEST_API_SECRET",
                    "--no-auth-personas",
                    "dx-critic",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertNotIn(secret, res.stdout)
            self.assertNotIn(secret, res.stderr)

            env_file = out_dir / "vibe-coder" / ".env.local"
            self.assertTrue(env_file.is_file())
            self.assertEqual(env_file.read_text(encoding="utf-8"), f"MY_API_KEY={secret}\n")
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)

            no_auth_env = out_dir / "dx-critic" / ".env.local"
            self.assertFalse(no_auth_env.exists())

            manifest = out_dir / "manifest.json"
            self.assertEqual(stat.S_IMODE(manifest.stat().st_mode), 0o600)
            self.assertNotIn(secret, manifest.read_text(encoding="utf-8"))

    def test_teardown_wipes_secrets_and_preserves_reports_when_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_test2"
            env = {**os.environ, "TEST_API_SECRET": "example_sk_" + "fixture987654321"}
            subprocess.run(
                [
                    sys.executable,
                    str(HARNESS),
                    "init",
                    "--out",
                    str(out_dir),
                    "--tag",
                    "blind_test2",
                    "--personas",
                    "vibe-coder",
                    "--secret-env",
                    "TEST_API_SECRET",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            (out_dir / "vibe-coder" / "scratch.py").write_text("print(1)\n", encoding="utf-8")
            (out_dir / "vibe-coder" / "REPORT.json").write_text(
                json.dumps({"persona": "vibe-coder", "verdict": "PASS", "dx_score": 8}),
                encoding="utf-8",
            )

            td = subprocess.run(
                [
                    sys.executable,
                    str(HARNESS),
                    "teardown",
                    "--out",
                    str(out_dir),
                    "--keep-reports",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(td.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["residualSecretFiles"], [])
            self.assertFalse((out_dir / "vibe-coder" / ".env.local").exists())
            self.assertFalse((out_dir / "manifest.json").exists())
            self.assertFalse((out_dir / "vibe-coder" / "scratch.py").exists())
            self.assertTrue((out_dir / "vibe-coder" / "REPORT.json").is_file())

    def test_summarize_ranks_findings_computes_average_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_test3"
            (out_dir / "vibe-coder").mkdir(parents=True)
            (out_dir / "security-auditor").mkdir(parents=True)

            (out_dir / "vibe-coder" / "REPORT.json").write_text(
                json.dumps(
                    {
                        "persona": "vibe-coder",
                        "model": "flash_lite",
                        "verdict": "PASS",
                        "dx_score": 7,
                        "justification": "Minor doc typo on query param",
                        "findings": [
                            {
                                "severity": "P1",
                                "category": "docs",
                                "title": "Wrong query param in quickstart",
                                "repro": "GET /api/whois?domain=example.com -> 400",
                                "observed": "Missing q parameter",
                                "expected": "Docs should use ?q=example.com",
                            },
                            "Plain-string finding emitted by lighter model",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (out_dir / "security-auditor" / "REPORT.json").write_text(
                json.dumps(
                    {
                        "persona": "security-auditor",
                        "model": "pro",
                        "verdict": "PARTIAL",
                        "dx_score": 5,
                        "justification": "Scope check runs after DB lookup",
                        "findings": [
                            {
                                "severity": "P0",
                                "category": "security",
                                "title": "Mailbox enumeration oracle",
                                "repro": "POST /api/send with Bearer abcdefghijklmnopqrstuvwxyz123456 -> 404",
                                "observed": "Leaked secret " + "whsec_" + "fixture1234567890",
                                "expected": "Return 403 INSUFFICIENT_SCOPE before DB lookup",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            report_path = out_dir / "summary.md"
            subprocess.run(
                [
                    sys.executable,
                    str(HARNESS),
                    "summarize",
                    "--out",
                    str(out_dir),
                    "--report",
                    str(report_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            md = report_path.read_text(encoding="utf-8")
            self.assertIn("`1/2` E2E Pass", md)
            self.assertIn("`6.0/10`", md)
            self.assertIn("## P0 Findings (1)", md)
            self.assertIn("## P1 Findings (1)", md)
            self.assertIn("## P2 Findings (1)", md)
            self.assertIn("Plain-string finding emitted by lighter model", md)
            self.assertIn("Mailbox enumeration oracle", md)
            self.assertNotIn("whsec_" + "fixture1234567890", md)
            self.assertNotIn("abcdefghijklmnopqrstuvwxyz123456", md)
            self.assertIn("[REDACTED]", md)


if __name__ == "__main__":
    unittest.main()
