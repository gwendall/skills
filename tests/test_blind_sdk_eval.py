import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills" / "engineering" / "blind-sdk-eval" / "scripts" / "sdk_probe.py"
TEST_TOKEN = "example_sk_" + "sdkfixture123456789"


class BlindSdkEvalProbeTest(unittest.TestCase):
    def test_probe_inspects_ts_py_and_openapi_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ts_dir = base / "ts"
            (ts_dir / "src").mkdir(parents=True)
            (ts_dir / "dist").mkdir(parents=True)
            (ts_dir / "package.json").write_text(
                json.dumps(
                    {
                        "name": "mock-sdk",
                        "version": "1.0.0",
                        "main": "./dist/index.js",
                        "types": "./dist/index.d.ts",
                        "exports": {".": {"types": "./dist/index.d.ts", "default": "./dist/index.js"}},
                        "files": ["dist"],
                    }
                ),
                encoding="utf-8",
            )
            (ts_dir / "dist" / "index.d.ts").write_text("export class Client {}\n", encoding="utf-8")
            (ts_dir / "src" / "index.ts").write_text(
                'const a = "/api/items"; const b = `/api/items/${id}`; const c = "/api/legacy/removed";\n',
                encoding="utf-8",
            )

            py_dir = base / "py"
            (py_dir / "mock_sdk").mkdir(parents=True)
            (py_dir / "pyproject.toml").write_text(
                '[project]\nname = "mock-sdk"\nversion = "0.5.0"\nrequires-python = ">=3.9"\n',
                encoding="utf-8",
            )
            (py_dir / "mock_sdk" / "client.py").write_text(
                'import urllib.request\nclass Client:\n    def list_items(self):\n        return "/api/items"\n',
                encoding="utf-8",
            )

            openapi_path = base / "openapi.json"
            openapi_path.write_text(
                json.dumps(
                    {
                        "openapi": "3.1.0",
                        "paths": {
                            "/api/items": {"get": {}},
                            "/api/items/{id}": {"get": {}},
                            "/api/webhooks": {"get": {}},
                        },
                    }
                ),
                encoding="utf-8",
            )

            out_json = base / "probe.json"
            subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "probe",
                    "--ts-dir",
                    str(ts_dir),
                    "--py-dir",
                    str(py_dir),
                    "--openapi",
                    str(openapi_path),
                    "--out",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(data["typescript"]["present"])
            self.assertEqual(data["typescript"]["unencoded_path_interpolations_count"], 1)
            self.assertFalse(data["python"]["has_py_typed"])
            self.assertEqual(data["openapi_parity"]["ts_stale_paths"], ["/api/legacy/removed"])
            self.assertEqual(data["openapi_parity"]["ts_matched_count"], 2)
            self.assertEqual(data["openapi_parity"]["py_matched_count"], 1)
            checks = {i["check"] for i in data["issues"]}
            self.assertIn("ts:dual_esm_cjs", checks)
            self.assertIn("ts:path_encoding", checks)
            self.assertIn("py:py_typed", checks)
            self.assertIn("py:user_agent", checks)
            self.assertIn("openapi:ts_stale_paths", checks)

    def test_init_teardown_and_summarize_handles_strings_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_sdk_run1"
            env = {**os.environ, "MOCK_SDK_TOKEN": TEST_TOKEN}
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "init",
                    "--out",
                    str(out_dir),
                    "--tag",
                    "blind_sdk_run1",
                    "--personas",
                    "ts-cold-starter,py-cold-starter",
                    "--env-var",
                    "MY_SDK_KEY",
                    "--secret-env",
                    "MOCK_SDK_TOKEN",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertNotIn(TEST_TOKEN, res.stdout)
            env_file = out_dir / "ts-cold-starter" / ".env.local"
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)

            (out_dir / "ts-cold-starter" / "REPORT.json").write_text(
                json.dumps(
                    {
                        "persona": "ts-cold-starter",
                        "sdk_language": "typescript",
                        "model": "flash_lite",
                        "verdict": "PASS",
                        "dx_score": 9,
                        "justification": "Clean types and errors",
                        "findings": [
                            {
                                "severity": "P1",
                                "category": "security",
                                "title": "Token leaked in repr",
                                "repro": f"Bearer {TEST_TOKEN}",
                                "observed": "Raw key printed",
                                "expected": "Redacted key",
                            },
                            "String-only finding from lighter model",
                        ],
                    }
                ),
                encoding="utf-8",
            )

            td = subprocess.run(
                [sys.executable, str(PROBE), "teardown", "--out", str(out_dir), "--keep-reports"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(td.stdout)["ok"])
            self.assertFalse(env_file.exists())

            summary = out_dir / "SUMMARY.md"
            subprocess.run(
                [sys.executable, str(PROBE), "summarize", "--out", str(out_dir), "--report", str(summary)],
                capture_output=True,
                text=True,
                check=True,
            )
            md = summary.read_text(encoding="utf-8")
            self.assertIn("`9.0/10`", md)
            self.assertIn("String-only finding from lighter model", md)
            self.assertNotIn(TEST_TOKEN, md)
            self.assertIn("[REDACTED]", md)


if __name__ == "__main__":
    unittest.main()
