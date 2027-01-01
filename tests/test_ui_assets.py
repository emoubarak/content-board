"""Static product-design guardrails on the page assets (no browser needed)."""
import os
import re
import unittest

BOARD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board")


def read(name):
    with open(os.path.join(BOARD, name), encoding="utf-8") as f:
        return f.read()


class Assets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read("classic.html")
        cls.style = read("style.css") + "\n" + read("apple-ui.css")
        cls.app = read("app.js")
        cls.manifest = read("manifest.webmanifest")

    def test_single_picker_script_loaded_before_page_script(self):
        self.assertIn('src="/ui-core.js"', self.index)
        self.assertLess(self.index.index('src="/ui-core.js"'), self.index.index('src="/app.js"'))
        self.assertIn("UIPick.pickStep", self.app)
        self.assertIn('setAttribute("role", "menu")', self.app)
        self.assertIn("aria-expanded", self.app)
        self.assertIn('e.key === "Escape"', self.app)

    def test_no_native_select_or_visible_file_input(self):
        for name, text in (("index", self.index), ("app", self.app)):
            self.assertNotRegex(text, r"<select\b", name)
            for tag in re.findall(r"<input\b[^>]*>", text, re.I):
                if re.search(r"type\s*=\s*['\"]?file", tag, re.I):
                    self.assertRegex(tag, r"hidden|sr-only|display\s*:\s*none")

    def test_no_unicode_glyph_icons_or_em_dash_or_dot_chain(self):
        banned = "✕✖✗★↑↓→↗‹›✓—·"
        found = sorted({ch for ch in banned if ch in self.app or ch in self.index})
        self.assertEqual(found, [])
        self.assertNotRegex(self.app, r">…</button>")

    def test_tokens_are_the_only_colors_and_calibrate_contrast(self):
        blocks, depth, current, in_tokens = [], 0, None, False
        for line in self.style.splitlines():
            stripped = line.strip()
            starts_block = bool(re.search(r"(?:^|\{)\s*(?::root|\[data-theme[^\]]*\])(?:[^{]*)\{", stripped))
            starts_block = starts_block and not stripped.startswith(":root{--font") and ("color-scheme" in stripped or re.search(r"^:root\{", stripped))
            if not in_tokens and starts_block:
                in_tokens, depth, current = True, line.count("{") - line.count("}"), [stripped]
                if depth <= 0:
                    blocks.append(current)
                    in_tokens = False
            elif in_tokens:
                current.append(stripped)
                depth += line.count("{") - line.count("}")
                if depth <= 0:
                    blocks.append(current)
                    in_tokens = False
            else:
                code = re.sub(r"/\*.*?\*/", "", line)
                self.assertNotRegex(code, r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(", line)
                self.assertNotRegex(code, r"\b(?:linear|radial|conic)-gradient\s*\(", line)

        def token(block, name):
            m = re.search(rf"{re.escape(name)}\s*:\s*([^;]+);", "\n".join(block))
            return m.group(1).strip() if m else None

        light = next(b for b in blocks if b[0].startswith(":root{"))
        dark = next(b for b in blocks if b[0].startswith(':root[data-theme="dark"]'))
        self.assertEqual(token(light, "--bg"), "#fcfcfc")
        self.assertEqual(token(dark, "--bg"), "#09090b")

        def luminance(hex_colour):
            h = hex_colour.lstrip("#")
            vals = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            conv = lambda c: c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4  # noqa: E731
            return .2126 * conv(vals[0]) + .7152 * conv(vals[1]) + .0722 * conv(vals[2])

        def contrast(a, b):
            hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
            return (hi + .05) / (lo + .05)

        for name, block in (("light", light), ("dark", dark)):
            for ink in ("--fg", "--mut", "--faint"):
                for bg in ("--bg", "--card", "--zone"):
                    self.assertGreaterEqual(contrast(token(block, ink), token(block, bg)), 4.5, f"{name} {ink} on {bg}")

    def test_typography_weights_sizes_and_uppercase_eyebrows(self):
        self.assertNotRegex(self.style, r"font-weight\s*:\s*(?:700|800|900)\b")
        self.assertNotRegex(self.style, r"font:\s*(?:[a-z]+\s+)?(?:700|800|900)\b")
        self.assertNotIn("text-transform:uppercase", self.style)
        for size in re.findall(r"font-size\s*:\s*([0-9.]+)px", self.style):
            self.assertGreaterEqual(float(size), 12, f"font-size {size}px")
        for size in re.findall(r"font\s*:\s*(?:[a-z]+\s+)?(?:[0-9]{3}\s+)?([0-9.]+)px", self.style):
            self.assertGreaterEqual(float(size), 12, f"font shorthand {size}px")
        self.assertNotRegex(self.style, r"border-left\s*:\s*[3-9]px\s+solid\b")

    def test_touch_targets_and_theme_colors(self):
        self.assertRegex(self.style, r"@media\s*\(pointer:coarse\)")
        self.assertIn("min-height:44px", self.style)
        self.assertNotIn("#000000", self.manifest)
        self.assertIn("#09090b", self.manifest)
        self.assertIn('stroke-width="1.6"', self.app)


class Studio(unittest.TestCase):
    """The main page: index.html, studio.css, studio.js."""

    @classmethod
    def setUpClass(cls):
        cls.index, cls.style, cls.page = read("index.html"), read("studio.css"), read("studio.js")

    def test_no_native_select_time_field_or_glyph_icon(self):
        self.assertNotRegex(self.index + self.page, r"<select\b")
        self.assertNotRegex(self.page, r"<input[^>]*type=[\"']?(time|date|file)")   # the device picks the format of these: 19:00 read as 07:00
        self.assertEqual(sorted({c for c in "\u2715\u2713\u2605\u2191\u2193\u2192\u2190\u2039\u203a\u2014\u00b7" if c in self.page + self.index}), [])
        for call in ("alert(", "confirm(", "prompt("):
            self.assertNotRegex(self.page, r"(?<![\w.])" + re.escape(call))

    def test_every_value_written_in_the_page_is_escaped(self):
        for name in ("title", "text", "name", "why", "caption", "about", "tool", "note", "error", "url", "link", "image", "video", "file"):
            for found in re.finditer(r"\$\{(?!esc\()([a-z]{1,2}\." + name + r")\}", self.page):
                line = self.page[self.page.rfind("\n", 0, found.start()):self.page.find("\n", found.end())]
                self.assertRegex(line, r"toast\(|dialogHead\(|document\.title|textDialog\(|ask\(|title = |toLowerCase\(\)|has\(", found[0])

    def test_every_button_of_the_page_exists_on_the_server(self):
        import sys
        sys.path.insert(0, BOARD)
        import plan  # noqa: F401  (adds its actions)
        import today
        used = set(re.findall(r'\bdo: "([a-z_]+)"', self.page)) | {"bring_back", "grow", "drop"}
        self.assertGreater(len(used), 15)
        self.assertEqual(sorted(used - set(today.ACTIONS)), [])

    def test_colors_only_in_tokens_with_readable_contrast(self):
        head, rest = self.style[:self.style.index("*{box-sizing")], self.style[self.style.index("*{box-sizing"):]
        self.assertNotRegex(re.sub(r"/\*.*?\*/", "", rest), r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(")
        blocks = re.findall(r"(:root[^{]*)\{([^}]*)\}", head)
        tokens = [dict(re.findall(r"(--[\w-]+):\s*([^;]+);", body)) for _, body in blocks]
        light, dark, system = tokens
        self.assertEqual(dark, system)

        def light_of(h):
            v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            v = [c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in v]
            return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
        for t in (light, dark):
            for ink in ("--fg", "--mut", "--faint", "--ok", "--warn", "--bad", "--plan"):
                for ground in ("--bg", "--surface", "--rail"):
                    a, b = sorted((light_of(t[ink]), light_of(t[ground])), reverse=True)
                    self.assertGreaterEqual((a + .05) / (b + .05), 4.5, f"{ink} on {ground}")


if __name__ == "__main__":
    unittest.main()
