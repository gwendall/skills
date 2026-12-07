import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills" / "engineering" / "blind-skill-eval" / "scripts" / "skill_probe.py"
TEST_TOKEN = "example_sk_" + "skillfixture123456789"


class BlindSkillEvalProbeTest(unittest.TestCase):
    def test_probe_detects_budget_broken_links_host_paths_zip_and_plugin_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            skill_dir = base / "my-skill"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(
                "---\nname: my-skill\ndescription: Short desc\n---\n\n"
                "See [missing](references/nope.md) and /Users/alice/secret/repo.\n"
                + ("word " * 7000),
                encoding="utf-8",
            )

            zip_path = base / "my-skill.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("my-skill/SKILL.md", "# hi\n")
                zf.writestr("my-skill/.DS_Store", "junk")

            plugin_dir = base / "plugin"
            (plugin_dir / ".claude-plugin").mkdir(parents=True)
            (plugin_dir / ".codex-plugin").mkdir(parents=True)
            (plugin_dir / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "p", "version": "1.0.0"}))
            (plugin_dir / ".codex-plugin" / "plugin.json").write_text(json.dumps({"name": "p", "version": "0.9.0"}))

            out_json = base / "probe.json"
            subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "probe",
                    "--skill-dir",
                    str(skill_dir),
                    "--zip",
                    str(zip_path),
                    "--plugin-dir",
                    str(plugin_dir),
                    "--out",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["skill"]["budget_rating"], "RED")
            checks = {i["check"] for i in data["issues"]}
            self.assertIn("skill:context_budget", checks)
            self.assertIn("skill:broken_links", checks)
            self.assertIn("skill:host_paths", checks)
            self.assertIn("zip:os_junk", checks)
            self.assertIn("plugin:version_drift", checks)

    def test_init_teardown_and_ab_summarize_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_skill_r1"
            env = {**os.environ, "MOCK_SKILL_TOKEN": TEST_TOKEN}
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROBE),
                    "init",
                    "--out",
                    str(out_dir),
                    "--tag",
                    "blind_skill_r1",
                    "--personas",
                    "control-no-skill,treatment-with-skill,trigger-evaluator",
                    "--env-var",
                    "MY_KEY",
                    "--secret-env",
                    "MOCK_SKILL_TOKEN",
                    "--no-auth-personas",
                    "trigger-evaluator",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertNotIn(TEST_TOKEN, res.stdout)
            env_file = out_dir / "treatment-with-skill" / ".env.local"
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
            self.assertFalse((out_dir / "trigger-evaluator" / ".env.local").exists())

            (out_dir / "control-no-skill" / "REPORT.json").write_text(
                json.dumps(
                    {
                        "persona": "control-no-skill",
                        "model": "flash_lite",
                        "ab_group": "control",
                        "verdict": "PARTIAL",
                        "dx_score": 6,
                        "tasks_passed": 3,
                        "tasks_total": 4,
                        "http_calls": 14,
                        "failed_calls": 4,
                        "justification": "Had to guess endpoints",
                        "findings": [],
                    }
                ),
                encoding="utf-8",
            )
            (out_dir / "treatment-with-skill" / "REPORT.json").write_text(
                json.dumps(
                    {
                        "persona": "treatment-with-skill",
                        "model": "flash_lite",
                        "ab_group": "treatment",
                        "verdict": "PASS",
                        "dx_score": 9,
                        "tasks_passed": 4,
                        "tasks_total": 4,
                        "http_calls": 8,
                        "failed_calls": 0,
                        "justification": "Solved all tasks cleanly",
                        "findings": [
                            {
                                "severity": "P1",
                                "category": "drift",
                                "title": "Stale flag in example",
                                "repro": f"Bearer {TEST_TOKEN} domani buy foo.com",
                                "observed": "Missing --yes",
                                "expected": "Include --yes",
                            },
                            "String-only finding",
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
            self.assertIn("## A/B Effectiveness (Control vs Treatment)", md)
            self.assertIn("`3/4`", md)
            self.assertIn("`4/4`", md)
            self.assertIn("String-only finding", md)
            self.assertNotIn(TEST_TOKEN, md)
            self.assertIn("[REDACTED]", md)


if __name__ == "__main__":
    unittest.main()
