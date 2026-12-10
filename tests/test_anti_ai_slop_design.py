import importlib.util
import os
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_PATH = os.path.join(
    REPO_ROOT,
    "skills",
    "engineering",
    "anti-ai-slop-design",
    "scripts",
    "slop_check.py",
)

spec = importlib.util.spec_from_file_location("slop_check", SCRIPT_PATH)
slop_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slop_check)


class TestAntiAiSlopDesign(unittest.TestCase):
    def _scan_snippet(self, filename: str, content: str, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            fp = os.path.join(tmp, filename)
            with open(fp, "w", encoding="utf-8") as f:
                f.write(content)
            return slop_check.run_scan([fp], **kwargs)

    def test_flags_single_side_colored_border_on_rounded_card_jsx(self):
        jsx = """
        export function Card() {
          return <div className="rounded-xl border border-white/10 border-l-4 border-l-emerald-400 p-4">Hi</div>;
        }
        """
        report = self._scan_snippet("Card.tsx", jsx)
        rules = [f["rule"] for f in report["findings"]]
        self.assertIn("single-side-rounded-border", rules)
        self.assertGreaterEqual(report["errorCount"], 1)

    def test_allows_clean_uniform_border_and_inset_pill_jsx(self):
        jsx = """
        export function CleanCard() {
          return (
            <div className="flex gap-3 rounded-xl border border-emerald-400/35 bg-emerald-400/10 p-4 text-base">
              <span className="w-1 rounded-full bg-emerald-400" />
              <p className="text-sm">Clean</p>
            </div>
          );
        }
        """
        report = self._scan_snippet("CleanCard.tsx", jsx)
        self.assertEqual(report["errorCount"], 0)
        self.assertEqual(report["warningCount"], 0)

    def test_flags_single_side_border_with_radius_in_css(self):
        css = """
        .active-card {
          border-left: 4px solid #34d399;
          border-radius: 12px;
        }
        """
        report = self._scan_snippet("styles.css", css)
        rules = [f["rule"] for f in report["findings"]]
        self.assertIn("single-side-rounded-border", rules)

    def test_allows_editorial_square_left_blockquote_in_css(self):
        css = """
        blockquote {
          border-left: 3px solid #34d399;
          border-radius: 0 0.6rem 0.6rem 0;
          font-size: 1rem;
        }
        """
        report = self._scan_snippet("prose.css", css)
        self.assertEqual(report["errorCount"], 0)

    def test_flags_micro_font_sizes_and_fractional_sprawl(self):
        jsx = """
        export function MessyType() {
          return (
            <div>
              <span className="text-[10px]">tiny</span>
              <span className="text-[11.5px]">also tiny</span>
              <p className="text-[13.5px]">weird fractional</p>
              <p className="text-[14.5px]">another fractional</p>
              <p className="text-[15.5px]">more sprawl</p>
              <h2 className="text-2xl">Title</h2>
            </div>
          );
        }
        """
        report = self._scan_snippet("MessyType.tsx", jsx, max_sizes=4)
        rules = [f["rule"] for f in report["findings"]]
        self.assertIn("micro-font-size", rules)
        self.assertIn("fractional-font-size", rules)
        self.assertIn("font-size-proliferation", rules)
        self.assertEqual(report["errorCount"], 2)

    def test_flags_extended_slop_rules_3_4_6_7_10(self):
        jsx = """
        export function SlopShowcase() {
          return (
            <section className="bg-gradient-to-r from-purple-500 to-pink-500 transition-all">
              <div className="flex gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-rose-400/70" />
                <span className="h-2.5 w-2.5 rounded-full bg-amber-400/70" />
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-400/70" />
              </div>
              <span className="h-2 w-2 rounded-full animate-ping bg-emerald-400" />
              <h1 className="bg-clip-text text-transparent">AI Slop</h1>
              <button className="shadow-lg shadow-emerald-500/25"><span>⚡</span>Go</button>
            </section>
          );
        }
        """
        report = self._scan_snippet("SlopShowcase.tsx", jsx)
        rules = {f["rule"] for f in report["findings"]}
        self.assertIn("gradient-text", rules)
        self.assertIn("purple-slop-gradient", rules)
        self.assertIn("colored-glow-shadow", rules)
        self.assertIn("fake-live-pulse", rules)
        self.assertIn("fake-traffic-lights", rules)
        self.assertIn("decorative-ui-emoji", rules)
        self.assertIn("transition-all", rules)

    def test_flags_css_gradient_text_and_transition_all(self):
        css = """
        .hero-title {
          background-clip: text;
          transition: all 180ms ease;
        }
        """
        report = self._scan_snippet("hero.css", css)
        rules = {f["rule"] for f in report["findings"]}
        self.assertIn("gradient-text", rules)
        self.assertIn("transition-all", rules)


if __name__ == "__main__":
    unittest.main()
