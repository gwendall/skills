import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills" / "engineering" / "blind-cli-eval" / "scripts" / "cli_probe.py"
TEST_TOKEN = "example_sk_" + "clifixture123456789"


MOCK_CLI = r"""#!/usr/bin/env python3
import sys

args = sys.argv[1:]
if args == ["--version"]:
    print("mock-cli 1.2.3")
    sys.exit(0)
if args == ["--help"] or args == []:
    print("Usage: mock-cli [options] [command]\n\nCommands:\n  search <q>   Search items\n  list         List items\n  login        Log in\n")
    sys.exit(0)
if args == ["search", "--help"]:
    print("Usage: mock-cli search [options] <q>\n\nOptions:\n  --json  Output JSON\n")
    sys.exit(0)
if args == ["list", "--help"]:
    print("Usage: mock-cli list [options]\n\nOptions:\n  --json  Output JSON\n")
    sys.exit(0)
if args == ["login", "--help"]:
    print("\x1b[32mUsage: mock-cli login\x1b[0m\n")
    sys.exit(0)
print(f"error: unknown command or option: {' '.join(args)}", file=sys.stderr)
sys.exit(1)
"""


class BlindCliEvalProbeTest(unittest.TestCase):
    def test_probe_crawls_help_checks_exit_codes_json_and_ansi(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli_path = Path(tmp) / "mock_cli.py"
            cli_path.write_text(MOCK_CLI, encoding="utf-8")
            out_json = Path(tmp) / "probe.json"

            subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "probe",
                    "--cmd",
                    f"{sys.executable} {cli_path}",
                    "--out",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["version"]["output"], "mock-cli 1.2.3")
            self.assertEqual(data["subcommands"]["count"], 3)
            self.assertEqual(data["subcommands"]["with_json_flag"], 2)
            self.assertEqual(data["subcommands"]["without_json_flag"], ["login"])
            self.assertEqual(data["invalid_inputs"]["unknown_subcommand_exit"], 1)
            self.assertEqual(data["invalid_inputs"]["unknown_flag_exit"], 1)
            self.assertTrue(any(i["check"] == "no_color:login" for i in data["issues"]))

    def test_init_teardown_and_summarize_redacts_secrets_and_normalizes_strings(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_cli_run1"
            env = {**os.environ, "MOCK_CLI_TOKEN": TEST_TOKEN}
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "init",
                    "--out",
                    str(out_dir),
                    "--tag",
                    "blind_cli_run1",
                    "--personas",
                    "literal-flag-runner,nontty-scripter",
                    "--env-var",
                    "MY_CLI_KEY",
                    "--secret-env",
                    "MOCK_CLI_TOKEN",
                    "--no-auth-personas",
                    "nontty-scripter",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertNotIn(TEST_TOKEN, res.stdout)
            env_file = out_dir / "literal-flag-runner" / ".env.local"
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
            self.assertFalse((out_dir / "nontty-scripter" / ".env.local").exists())
            # Simulate CLI writing config.json into isolated home
            (out_dir / "literal-flag-runner" / "home" / "config.json").write_text(
                json.dumps({"apiKey": TEST_TOKEN}), encoding="utf-8"
            )
            (out_dir / "literal-flag-runner" / "REPORT.json").write_text(
                json.dumps(
                    {
                        "persona": "literal-flag-runner",
                        "model": "flash_lite",
                        "verdict": "PASS",
                        "dx_score": 8,
                        "commands_tested": 10,
                        "justification": "Solid --help and --json",
                        "findings": [
                            {
                                "severity": "P1",
                                "category": "json",
                                "title": "Spinner leaked on stdout",
                                "repro": f"MY_CLI_KEY={TEST_TOKEN} mock-cli list --json",
                                "observed": "Spinner text before JSON",
                                "expected": "Pure JSON on stdout",
                            },
                            "Minor flag description typo",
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
            payload = json.loads(td.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["residualSecretFiles"], [])
            self.assertFalse(env_file.exists())
            self.assertFalse((out_dir / "literal-flag-runner" / "home").exists())

            summary = out_dir / "SUMMARY.md"
            subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "summarize",
                    "--out",
                    str(out_dir),
                    "--report",
                    str(summary),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            md = summary.read_text(encoding="utf-8")
            self.assertIn("`8.0/10`", md)
            self.assertIn("## P1 Findings (1)", md)
            self.assertIn("## P2 Findings (1)", md)
            self.assertIn("Minor flag description typo", md)
            self.assertNotIn(TEST_TOKEN, md)
            self.assertIn("[REDACTED]", md)


if __name__ == "__main__":
    unittest.main()
