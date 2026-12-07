import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills" / "engineering" / "blind-lib-eval" / "scripts" / "lib_probe.py"


class BlindLibEvalProbeTest(unittest.TestCase):
    def test_probe_audits_package_ci_docs_and_security_footguns(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample-lib"
            (repo / "src").mkdir(parents=True)
            (repo / ".github" / "workflows").mkdir(parents=True)
            (repo / "package.json").write_text(
                json.dumps({
                    "name": "sample-lib",
                    "version": "1.0.0",
                    "types": "./src/index.d.ts",
                    "exports": {".": "./src/index.mjs"},
                    "files": ["src/"],
                    "engines": {"node": ">=20"},
                }),
                encoding="utf-8",
            )
            (repo / "src" / "index.d.ts").write_text("export declare function run(): void;\n", encoding="utf-8")
            (repo / "src" / "index.mjs").write_text(
                'import { spawnSync } from "node:child_process";\nexport function run(c) { return spawnSync(c, { shell: true }); }\n',
                encoding="utf-8",
            )
            (repo / "README.md").write_text("# sample-lib\n\n```bash\nsample-lib run\n```\n", encoding="utf-8")
            (repo / "LICENSE").write_text("MIT\n", encoding="utf-8")
            (repo / ".github" / "workflows" / "ci.yml").write_text("runs-on: ubuntu-latest\n", encoding="utf-8")

            out_json = Path(tmp) / "probe.json"
            subprocess.run(
                [sys.executable, str(PROBE), "probe", "--repo", str(repo), "--out", str(out_json)],
                check=True,
                capture_output=True,
                text=True,
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["package"]["ecosystem"], "node")
            self.assertTrue(data["package"]["has_types"])
            self.assertTrue(any(f["rule"] == "shell-true" for f in data["footguns"]))
            self.assertTrue(any(i["check"] == "faq" for i in data["issues"]))
            self.assertTrue(any(i["check"] == "ci-cross-os" for i in data["issues"]))

    def test_init_summarize_and_teardown_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run1"
            subprocess.run(
                [sys.executable, str(PROBE), "init", "--out", str(run_dir), "--tag", "r1"],
                check=True,
                capture_output=True,
                text=True,
            )
            sab_dir = run_dir / "adversarial-saboteur"
            (sab_dir / "work" / "scratch.txt").write_text("temp", encoding="utf-8")
            (sab_dir / "REPORT.json").write_text(
                json.dumps({
                    "persona": "adversarial-saboteur",
                    "model": "inherit",
                    "verdict": "PARTIAL",
                    "resilience_score": 7,
                    "attacks_or_scenarios_tested": 6,
                    "justification": "Caught one fork-push issue.",
                    "findings": [
                        {
                            "severity": "P1",
                            "category": "fork-ux",
                            "title": "Reconcile pushes intentional local fork upstream",
                            "repro": "graft reconcile --remote",
                            "observed": "Pushed local-only customization upstream",
                            "expected": "Respects pull-only or forked-file policy",
                        }
                    ],
                }),
                encoding="utf-8",
            )
            summary_md = run_dir / "SUMMARY.md"
            subprocess.run(
                [sys.executable, str(PROBE), "summarize", "--out", str(run_dir), "--report", str(summary_md)],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("[P1] Reconcile pushes intentional local fork upstream", summary_md.read_text(encoding="utf-8"))

            subprocess.run(
                [sys.executable, str(PROBE), "teardown", "--out", str(run_dir), "--keep-reports"],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertTrue((sab_dir / "REPORT.json").exists())
            self.assertFalse((sab_dir / "work").exists())


if __name__ == "__main__":
    unittest.main()
