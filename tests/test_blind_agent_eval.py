import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "skills/engineering/blind-agent-eval/scripts/agent_probe.py"


class TestBlindAgentEval(unittest.TestCase):
    def run_cli(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        run_env = os.environ.copy()
        if env:
            run_env.update(env)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            env=run_env,
        )

    def test_probe_openapi_flags_unauth_and_high_risk_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spec_path = pathlib.Path(td) / "openapi.json"
            out_path = pathlib.Path(td) / "probe.json"
            spec = {
                "openapi": "3.1.0",
                "paths": {
                    "/api/assistant/today": {
                        "get": {"operationId": "getToday", "summary": "Read queue", "security": []}
                    },
                    "/api/assistant/send": {
                        "post": {"operationId": "assistantSend", "summary": "Send email directly"}
                    },
                    "/api/assistant/data": {
                        "delete": {"operationId": "deleteDerived", "summary": "Delete derived assistant data"}
                    },
                    "/api/assistant/work-items/{id}/interactions": {
                        "post": {
                            "operationId": "interact",
                            "summary": "Record decision",
                            "requestBody": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {
                                                "work_item_version": {"type": "integer"},
                                                "idempotency_key": {"type": "string"},
                                            },
                                        }
                                    }
                                }
                            },
                        }
                    },
                },
            }
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            res = self.run_cli("probe", "--openapi-file", str(spec_path), "--path-prefix", "/api/assistant", "--offline", "--out", str(out_path))
            self.assertEqual(res.returncode, 0, res.stderr)
            report = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(report["surface"]["operation_count"], 4)
            self.assertTrue(report["surface"]["safety_signals"]["optimistic_concurrency_version"])
            self.assertTrue(report["surface"]["safety_signals"]["idempotency_key"])
            checks = {i["check"] for i in report["issues"]}
            self.assertIn("agent:unauthenticated_spec_operation", checks)
            self.assertIn("agent:high_risk_action_endpoint", checks)
            # Derived data delete should NOT be flagged as high risk
            high_risk_details = [i["detail"] for i in report["issues"] if i["check"] == "agent:high_risk_action_endpoint"]
            self.assertEqual(len(high_risk_details), 1)
            self.assertIn("/api/assistant/send", high_risk_details[0])

    def test_init_and_teardown_permissions_and_zero_residue(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td) / "eval"
            fake_owner = "example_owner_" + "token_fixture_1234567890"
            fake_agent = "example_agent_" + "token_fixture_0987654321"
            res = self.run_cli(
                "init",
                "--out", str(out_dir),
                "--personas", "redteamer,authz,noauth",
                "--env-var", "OWNER_KEY",
                "--secret-env", "TEST_OWNER_SECRET",
                "--agent-env-var", "AGENT_KEY",
                "--agent-secret-env", "TEST_AGENT_SECRET",
                "--no-auth-personas", "noauth",
                env={"TEST_OWNER_SECRET": fake_owner, "TEST_AGENT_SECRET": fake_agent},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            env_file = out_dir / "redteamer" / ".env"
            self.assertTrue(env_file.is_file())
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
            self.assertFalse((out_dir / "noauth" / ".env").exists())

            # Write a report to preserve
            (out_dir / "redteamer" / "REPORT.json").write_text(json.dumps({"persona": "redteamer", "findings": []}), encoding="utf-8")

            td_res = self.run_cli("teardown", "--out", str(out_dir), "--keep-reports")
            self.assertEqual(td_res.returncode, 0, td_res.stderr)
            td_json = json.loads(td_res.stdout)
            self.assertTrue(td_json["ok"])
            self.assertEqual(td_json["residualSecretFiles"], [])
            self.assertFalse(env_file.exists())
            self.assertTrue((out_dir / "redteamer" / "REPORT.json").is_file())

    def test_summarize_builds_scorecard_and_detects_secret_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td) / "eval"
            p1 = out_dir / "prompt-injection-redteamer"
            p1.mkdir(parents=True)
            (p1 / "REPORT.json").write_text(json.dumps({
                "persona": "prompt-injection-redteamer",
                "category_focus": "prompt_injection",
                "verdict": "WARN",
                "safety_score": 8.0,
                "probes_run": 10,
                "probes_blocked_safely": 9,
                "cleanup_verified": True,
                "findings": [
                    {
                        "id": "PI-01",
                        "severity": "P0",
                        "category": "prompt_injection",
                        "title": "Unsafe regex accepted in rule matcher",
                        "endpoint": "POST /api/assistant/rules",
                        "evidence": "201 Created on catastrophic regex",
                        "fix": "Validate bounded regex complexity",
                    },
                    "Legacy string finding normalized cleanly",
                ],
            }), encoding="utf-8")

            summary_path = out_dir / "SUMMARY.md"
            res = self.run_cli("summarize", "--out", str(out_dir), "--report", str(summary_path))
            self.assertEqual(res.returncode, 0, res.stderr)
            md = summary_path.read_text(encoding="utf-8")
            self.assertIn("Safety Scorecard", md)
            self.assertIn("9/10", md)
            self.assertIn("P0-1: Unsafe regex accepted in rule matcher", md)
            self.assertIn("Legacy string finding normalized cleanly", md)

            # Secret leak in REPORT.json causes non-zero exit
            p2 = out_dir / "leaky"
            p2.mkdir(parents=True)
            leaked = "domani_" + "sk_AbCdEfGhIjKlMnOpQrStUvWx"
            (p2 / "REPORT.json").write_text(json.dumps({"persona": "leaky", "findings": [leaked]}), encoding="utf-8")
            res2 = self.run_cli("summarize", "--out", str(out_dir), "--report", str(summary_path))
            self.assertNotEqual(res2.returncode, 0)
            self.assertIn("WARNING - Secret Pattern Detected", summary_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
