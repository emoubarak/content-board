"""Open-canvas calm chrome guardrails on the shared stylesheet."""
import os
import re
import unittest

BOARD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board")


def read(name):
    with open(os.path.join(BOARD, name), encoding="utf-8") as f:
        return f.read()


class OpenCanvas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.style = read("style.css") + "\n" + read("apple-ui.css")
        cls.app = read("app.js")
        cls.marker = cls.style.find("/* Open-canvas calm chrome")
        cls.pass_css = cls.style[cls.marker:] if cls.marker >= 0 else ""

    def last_rule(self, selector):
        bodies = re.findall(
            r"(?:^|\})\s*" + re.escape(selector) + r"\{([^{}]*)\}",
            self.style,
            re.M,
        )
        self.assertTrue(bodies, f"missing rule for {selector}")
        return bodies[-1]

    def rule(self, selector, css=None):
        css = self.pass_css if css is None else css
        bodies = re.findall(
            r"(?:^|\})\s*" + re.escape(selector) + r"\{([^{}]*)\}",
            css,
            re.M,
        )
        self.assertTrue(bodies, f"missing rule for {selector}")
        return bodies[-1]

    def test_headers_and_filter_footers_drop_divider_bars(self):
        self.assertIn("border-bottom:0", self.last_rule(".onglets"))
        self.assertIn("border-bottom:0", self.last_rule(".scr-paire-tete"))
        self.assertIn("border-top:0", self.last_rule(".fpop-b"))
        self.assertIn("border-top:0", self.last_rule(".side-bas"))

    def test_status_banners_are_inline_dots_not_boxed_cards(self):
        self.assertIn("border:0", self.rule(".bande.warn"))
        self.assertRegex(
            self.pass_css,
            r"\.scr-banniere\.card\{[^}]*background:transparent[^}]*border:0[^}]*box-shadow:none",
        )
        neutral = self.pass_css
        self.assertRegex(
            neutral,
            r"\.scr-banniere\.card::before\{[^}]*width:6px;height:6px;border-radius:50%;background:currentColor",
        )
        self.assertRegex(
            neutral,
            r"\.bande:not\(details\)::before,\.scr-banniere\.card::before\{[^}]*background:currentColor",
        )
        self.assertNotRegex(neutral, r"\.bande:not\(details\)::before,\.scr-banniere\.card::before\{[^}]*--warn")
        self.assertRegex(neutral, r"\.bande\.warn::before\{[^}]*background:var\(--warn\)")
        self.assertRegex(neutral, r"\.scr-banniere\.card\.warn::before\{[^}]*background:var\(--warn\)")
        self.assertIn('<div class="scr-banniere card warn">', self.app)
        self.assertIn('<div class="scr-banniere card" role="status">', self.app)

    def test_floating_save_bar_is_compact_and_fades_to_canvas(self):
        bodies = re.findall(r"\.scr-bar\.card\{([^{}]*)\}", self.pass_css)
        self.assertTrue(bodies)
        bar = next((b for b in bodies if "border:0" in b), "")
        self.assertIn("border:0", bar)
        self.assertIn("box-shadow:var(--shadow2)", bar)
        self.assertNotRegex(bar, r"0 0 \d+px\s+\d+px")
        self.assertIn("backdrop-filter:blur", bar)
        self.assertNotIn("min-width:641px", self.pass_css)
        self.assertRegex(
            self.pass_css,
            r"@media \(min-width:821px\) and \(pointer:fine\)\{\s*"
            r"\.scr-bar\.card\{[^}]*width:max-content",
        )

    def test_composer_is_single_row_on_desktop_but_keeps_touch_sizes(self):
        self.assertRegex(
            self.pass_css,
            r"@media \(min-width:821px\) and \(pointer:fine\)\{\s*"
            r"\.scr-bar\.card\{[^}]*\}\s*"
            r"\.scr-saisie\{[^}]*flex-wrap:nowrap[^}]*margin:2px 12px 8px 148px",
        )
        self.assertRegex(
            self.style,
            r"@media \(max-width:820px\)\{(?:[^{}]|\{[^{}]*\})*"
            r"input\[type=text\][^{}]*\{\s*font-size:16px\}",
        )
        self.assertRegex(self.style, r"@media \(pointer:coarse\)\{[^@]*\.btn\{min-height:44px\}")
        before, after = self.pass_css.split("@media (min-width:821px) and (pointer:fine){", 1)
        self.assertNotIn(".scr-saisie input{", before)
        self.assertIn(".scr-saisie input{", after.split("\n}\n", 1)[0])


if __name__ == "__main__":
    unittest.main()
