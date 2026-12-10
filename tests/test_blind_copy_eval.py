import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "engineering" / "blind-copy-eval" / "scripts" / "copy_probe.py"
SKILL_DIR = REPO_ROOT / "skills" / "engineering" / "blind-copy-eval"


def run_probe(*args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


class BlindCopyEvalTest(unittest.TestCase):
    def test_skill_files_exist_and_contain_zero_em_dashes(self) -> None:
        for rel in ("SKILL.md", "references/personas.md", "references/checklist.md", "scripts/copy_probe.py"):
            p = SKILL_DIR / rel
            self.assertTrue(p.exists(), f"Missing {rel}")
            if rel.endswith(".md"):
                content = p.read_text(encoding="utf-8")
                self.assertNotIn("\u2014", content, f"{rel} should use standard hyphens, not em-dashes")

    def test_scan_catches_mechanical_copy_traps_and_skips_comments_and_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()

            # Real UI copy file with multiple mechanical defects + a comment that must be ignored
            (src / "copy.ts").write_text(
                "\n".join(
                    [
                        "// Lego PS5 4.9 ★ — comment should be ignored",
                        'export const hero = "4.9 ★ · #1 Live App";',
                        'export const quote = "Sarah M. · Verified Parent";',
                        'export const hint = "e.g. Lego castle and PS5";',
                        'export const restore = "No purchase on this Apple ID.";',
                        'export const cta = "Use 500 pts -> +1 free min";',
                        'export const legal = "Call DELETE /v1/world to erase data.";',
                        'export const dash = "Hello — world";',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            # Test file must be excluded by default
            (src / "copy.test.ts").write_text(
                'expect("Lego PS5 4.9 ★").toBeDefined();\n',
                encoding="utf-8",
            )

            scan_json = Path(tmp) / "scan.json"
            scan_md = Path(tmp) / "SCAN.md"
            res = run_probe(
                "scan",
                "--targets",
                str(src),
                "--out",
                str(scan_json),
                "--out-md",
                str(scan_md),
                "--forbid-trademarks",
                "Lego,PS5",
                "--forbid-regex",
                r"\b16\+",
            )

            self.assertFalse(res["ok"])
            self.assertEqual(res["filesScanned"], 1)
            data = json.loads(scan_json.read_text(encoding="utf-8"))
            rule_ids = {f["ruleId"] for f in data["findings"]}
            self.assertIn("unsubstantiated_star_rank", rule_ids)
            self.assertIn("unsubstantiated_verified_parent", rule_ids)
            self.assertIn("forbidden_trademark", rule_ids)
            self.assertIn("apple_lockin_in_copy", rule_ids)
            self.assertIn("ascii_arrow_in_string", rule_ids)
            self.assertIn("raw_api_endpoint_in_copy", rule_ids)
            self.assertIn("em_dash", rule_ids)
            # Comment line 1 must not appear in findings
            self.assertTrue(all(":1" not in f["location"] for f in data["findings"]))
            self.assertTrue(scan_md.exists())

    def test_init_and_summarize_with_round2_compare_delta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            r1 = Path(tmp) / "r1"
            r2 = Path(tmp) / "r2"

            init_out = run_probe(
                "init",
                "--out",
                str(r1),
                "--tag",
                "blind_copy_r1",
                "--product",
                "DemoApp",
                "--surfaces",
                "web,mobile,legal",
                "--locales",
                "en,fr,es",
                "--personas",
                "marketing-brand-voice-critic,multilingual-native-i18n-editor",
            )
            self.assertTrue(init_out["ok"])
            self.assertEqual(stat.S_IMODE(os.stat(r1).st_mode), 0o700)
            self.assertTrue((r1 / "copy_pack").is_dir())

            # Write two overlapping Round 1 judge reports to test deduplication
            (r1 / "marketing-brand-voice-critic" / "report.json").write_text(
                json.dumps(
                    {
                        "persona": "marketing-brand-voice-critic",
                        "verdict": "FAIL",
                        "overallScore": 6.5,
                        "dimensions": {
                            "correctness_and_proper_nouns": 7.0,
                            "clarity_and_conciseness": 7.0,
                            "voice_and_register": 6.5,
                            "factual_and_pricing_truth": 5.0,
                            "i18n_and_cross_platform": 7.0,
                            "legal_ip_and_trust": 6.5,
                        },
                        "findings": [
                            {
                                "severity": "P0",
                                "dimension": "factual_and_pricing_truth",
                                "surface": "mobile-i18n",
                                "locale": "es",
                                "title": "Stale +2 min referral copy",
                                "quote": "+2 min gratis",
                            }
                        ],
                        "topRisk": "Stale referral copy",
                    }
                ),
                encoding="utf-8",
            )
            (r1 / "multilingual-native-i18n-editor" / "report.json").write_text(
                json.dumps(
                    {
                        "persona": "multilingual-native-i18n-editor",
                        "verdict": "FAIL",
                        "overallScore": 6.0,
                        "dimensions": {
                            "correctness_and_proper_nouns": 6.0,
                            "clarity_and_conciseness": 7.0,
                            "voice_and_register": 6.0,
                            "factual_and_pricing_truth": 5.0,
                            "i18n_and_cross_platform": 6.0,
                            "legal_ip_and_trust": 6.0,
                        },
                        "findings": [
                            {
                                "severity": "P1",
                                "dimension": "factual_and_pricing_truth",
                                "surface": "mobile-i18n",
                                "locale": "es",
                                "title": "Stale +2 min referral copy",
                                "quote": "+2 min gratis",
                            },
                            {
                                "severity": "P1",
                                "dimension": "correctness_and_proper_nouns",
                                "surface": "web-marketing",
                                "locale": "fr",
                                "title": "Melchor spelled without i in French",
                                "quote": "Roi Mage Melchor",
                            },
                        ],
                        "topRisk": "Melchor spelling",
                    }
                ),
                encoding="utf-8",
            )

            s1 = run_probe("summarize", "--out", str(r1), "--out-md", str(r1 / "SUMMARY.md"))
            self.assertFalse(s1["ok"])  # P0 present
            self.assertEqual(s1["severityCounts"]["P0"], 1)  # Escalated & deduped
            self.assertEqual(s1["severityCounts"]["P1"], 1)
            self.assertEqual(s1["averageScore"], 6.25)

            summary1 = json.loads((r1 / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(len(summary1["findings"]), 2)
            self.assertEqual(len(summary1["findings"][0]["reportedBy"]), 2)

            # Round 2 clean pass with --compare delta
            run_probe(
                "init",
                "--out",
                str(r2),
                "--tag",
                "blind_copy_r2",
                "--product",
                "DemoApp",
                "--surfaces",
                "web,mobile,legal",
                "--locales",
                "en,fr,es",
                "--personas",
                "marketing-brand-voice-critic,multilingual-native-i18n-editor",
            )
            for persona in ("marketing-brand-voice-critic", "multilingual-native-i18n-editor"):
                (r2 / persona / "report.json").write_text(
                    json.dumps(
                        {
                            "persona": persona,
                            "verdict": "PASS",
                            "overallScore": 9.2,
                            "dimensions": {
                                "correctness_and_proper_nouns": 9.5,
                                "clarity_and_conciseness": 9.0,
                                "voice_and_register": 9.2,
                                "factual_and_pricing_truth": 9.5,
                                "i18n_and_cross_platform": 9.0,
                                "legal_ip_and_trust": 9.0,
                            },
                            "findings": [],
                            "topRisk": "None",
                        }
                    ),
                    encoding="utf-8",
                )

            s2 = run_probe(
                "summarize",
                "--out",
                str(r2),
                "--compare",
                str(r1 / "summary.json"),
                "--out-md",
                str(r2 / "SUMMARY.md"),
            )
            self.assertTrue(s2["ok"])
            self.assertEqual(s2["severityCounts"]["P0"], 0)
            self.assertAlmostEqual(s2["delta"]["averageScoreDelta"], 2.95)
            self.assertEqual(s2["delta"]["p0Delta"], -1)
            self.assertIn("Delta vs Baseline", (r2 / "SUMMARY.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
