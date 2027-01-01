"""Open-canvas calm chrome guardrails for board/index.html, board/style.css and board/apple-ui.css."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(REPO, "board")


def read(name):
    with open(os.path.join(BOARD, name), encoding="utf-8") as f:
        return f.read()


def split_top(text, sep):
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            out.append(text[start:i])
            start = i + 1
    out.append(text[start:])
    return out


def parse_decls(body):
    out = {}
    for part in split_top(body, ";"):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        out[k.strip().lower()] = " ".join(v.strip().split())
    return out


def parse_css(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules = []

    def walk(text, media):
        i = 0
        while i < len(text):
            j = text.find("{", i)
            if j < 0:
                break
            prelude = text[i:j].strip()
            depth, k = 1, j + 1
            while k < len(text) and depth:
                if text[k] == "{":
                    depth += 1
                elif text[k] == "}":
                    depth -= 1
                k += 1
            body = text[j + 1:k - 1]
            if prelude.startswith("@"):
                if prelude.startswith("@media"):
                    walk(body, (media + " and " if media else "") + prelude)
                # keyframes, font-face and other at-rules do not carry page layout rules
            else:
                decls = parse_decls(body)
                for sel in split_top(prelude, ","):
                    sel = " ".join(sel.strip().split())
                    if sel:
                        rules.append((media, sel, decls))
            i = k

    walk(css, "")
    return rules


class OpenCanvas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read("classic.html")
        cls.apple = read("apple-ui.css")
        cls.style = read("style.css")
        cls.css = parse_css(cls.style + "\n" + cls.apple)
        cls.app = read("app.js")

    def props(self, selector, media_has=None):
        merged = {}
        for media, sel, decls in self.css:
            if sel != selector:
                continue
            if media_has is not None:
                if media_has == "":
                    if media != "":
                        continue
                elif media_has not in media:
                    continue
            merged.update(decls)
        return merged

    def rules_for(self, selector, media_has=None):
        result = []
        for media, sel, decls in self.css:
            if sel == selector and (media_has is None or media_has in media):
                result.append((media, decls))
        return result

    def boundary(self, value):
        return value is None or value in {"0", "none"} or value.startswith("0 ") or " solid transparent" in value

    def test_header_and_bottom_bar_dividers_removed(self):
        # tab headers, filter footer, sidebar footer and mobile bottom bar carry no line
        for selector in (".onglets", ".fpop-b", ".side-bas", ".scr-paire-tete"):
            props = self.props(selector)
            self.assertTrue(self.boundary(props.get("border-top")), f"{selector} border-top={props.get('border-top')}")
            self.assertTrue(self.boundary(props.get("border-bottom")), f"{selector} border-bottom={props.get('border-bottom')}")
        mobile_side = self.props(".side", "max-width:820px")
        self.assertTrue(self.boundary(mobile_side.get("border-top")), f"mobile .side border-top={mobile_side.get('border-top')}")
        self.assertTrue(self.boundary(mobile_side.get("border")), f"mobile .side border={mobile_side.get('border')}")
        self.assertTrue(self.boundary(mobile_side.get("box-shadow")), f"mobile .side shadow={mobile_side.get('box-shadow')}")
        self.assertTrue(mobile_side.get("backdrop-filter") or mobile_side.get("background"))
        mobile_rules = self.rules_for(".side", "max-width:820px")
        self.assertTrue(any("color-mix" in str(d.get("background", "")) or d.get("backdrop-filter") for _, d in mobile_rules),
                        "mobile .side should fade softly onto the canvas")

    def test_status_banners_are_inline_not_boxed(self):
        for selector in (".bande", ".scr-banniere"):
            props = self.props(selector)
            self.assertIn(props.get("background"), {"transparent", "none", None}, f"{selector} background={props.get('background')}")
            self.assertTrue(self.boundary(props.get("border")), f"{selector} border={props.get('border')}")
            self.assertTrue(self.boundary(props.get("box-shadow")), f"{selector} shadow={props.get('box-shadow')}")
            dot = self.props(selector + "::before")
            self.assertEqual(dot.get("background"), "currentColor", f"{selector} neutral dot must use currentColor")
            self.assertNotIn("--warn", dot.get("background", ""))
            warn_dot = self.props(selector + ".warn::before")
            self.assertEqual(warn_dot.get("background"), "var(--warn)", f"{selector}.warn dot should use --warn")
            self.assertTrue(self.props(selector + ".warn").get("color"), f"{selector}.warn should set a text colour")

    def test_read_only_banner_is_marked_warn_and_neutral_has_no_card_box(self):
        self.assertFalse("scr-banniere card" in self.app, "neutral/read-only banners should not keep the card box class")
        read_only = [line for line in self.app.splitlines() if "lecture_seule" in line and "scr-banniere" in line]
        self.assertTrue(read_only, "read-only script banner not found")
        self.assertIn("warn", read_only[0])
        self.assertIn('role="status"', read_only[0])
        neutral = [line for line in self.app.splitlines() if "SC.banniere" in line and "scr-banniere" in line]
        self.assertTrue(neutral, "draft restored banner not found")
        self.assertIn('role="status"', neutral[0])

    def test_floating_bar_and_composer_are_compact_on_desktop_only(self):
        compact = [r for r in self.css if "min-width:821px" in r[0] and "pointer:fine" in r[0]]
        self.assertTrue(compact, "desktop compact composer media rule missing")
        bar_rules = [(m, d) for m, s, d in self.css if s == ".scr-bar.card"]
        self.assertTrue(any(d.get("width") == "max-content" and "min-width:821px" in m and "pointer:fine" in m
                            for m, d in bar_rules), "floating .scr-bar.card should be width:max-content on desktop fine pointer")
        self.assertFalse(any(d.get("width") == "max-content" and "pointer:coarse" in m for m, d in bar_rules))
        saisie_rules = [(m, d) for m, s, d in self.css if s == ".scr-saisie"]
        self.assertTrue(any(d.get("flex-wrap") == "nowrap" and "min-width:821px" in m and "pointer:fine" in m
                            for m, d in saisie_rules), "note composer should be single-row on desktop fine pointer")
        self.assertFalse(any(d.get("flex-wrap") == "nowrap" and ("pointer:coarse" in m or "max-width" in m)
                            for m, d in saisie_rules), "compact composer must not apply on narrow or touch layouts")
        base = self.props(".scr-saisie", "")
        self.assertEqual(base.get("flex-wrap"), "wrap", "mobile note composer must still wrap")
        desktop_input = {}
        for media, sel, decls in self.css:
            if sel == ".scr-saisie input" and "min-width:821px" in media:
                desktop_input.update(decls)
        self.assertNotIn("font-size", desktop_input)
        self.assertNotIn("min-height", desktop_input)
        # dark-card shadow stays the token that is none in dark, not a halo
        self.assertIn("var(--shadow2)", self.props(".scr-bar.card").get("box-shadow", ""))

    def test_touch_and_mobile_form_rules_survive_compact_pass(self):
        coarse = self.props(".btn", "pointer:coarse")
        self.assertEqual(coarse.get("min-height"), "44px")
        self.assertEqual(self.props(".scr-outils .btn", "pointer:coarse").get("min-height"), "44px")
        mobile_narrow = [d for media, sel, d in self.css
                         if "max-width:820px" in media and "input" in sel and d.get("font-size") == "16px"]
        self.assertTrue(mobile_narrow, "mobile 16px input font-size rule missing")
        for selector in (".scr-bar.card", ".scr-saisie", ".scr-saisie input"):
            for media, decls in self.rules_for(selector, "min-width:821px"):
                if "pointer:fine" in media:
                    self.assertNotIn("font-size", decls)

    def test_per_view_decision_comment_mentions_side_and_views(self):
        start = self.style.find("Open-canvas calm chrome pass")
        self.assertGreaterEqual(start, 0, "per-view open-canvas decision comment missing")
        block = self.style[start:]
        for token in (".side", "Home", "Scripts", "Styles", "APPLY", "PARTIAL", "NOT APPLICABLE"):
            self.assertIn(token, block)
        self.assertLess(block.find(".side"), block.find("*/"), "comment must mention .side inside the review block")

    def test_index_loads_styles_in_expected_order(self):
        self.assertIn('href="/apple-ui.css"', self.index)
        self.assertIn('href="/style.css"', self.index)
        self.assertLess(self.index.index('href="/apple-ui.css"'), self.index.index('href="/style.css"'))


if __name__ == "__main__":
    unittest.main()
