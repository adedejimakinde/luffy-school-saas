"""The public site on an older phone: what it cannot do for itself, done for it.

An iPhone before iOS 16.2, or a Chrome before 111, cannot mix a colour. A tint the
stylesheets mix (`color-mix`) is nothing to it, and a drawing filled with one is black. So
each mixed token is worked out in `static/website/old-phones.css`, which the script of
`website/base.html` gives to those phones alone, and is held here to the mix it stands for:
change a mix, or a colour in it, and this says what to write there.

An iPhone before iOS 16.4 cannot read a pattern that looks behind, and a script with one
does not run at all, so no script the public pages load has one.

The rest, the widths, the menu and the sizes a thumb needs, is measured in a browser:
`tests/ui/site_phones.test.js`.
"""

import re

from django.test import SimpleTestCase

from tests.test_budget import STATIC
from website.tests.test_homepage import SiteSetUp

SHEETS = ("website.css", "art.css", "marketing.css", "centre.css")
MIX = re.compile(r"color-mix\(in srgb, var\((--[\w-]+)\) (\d+)%, var\((--[\w-]+)\)\)")
TOKEN = re.compile(r"(--[\w-]+):\s*([^;{}]+);")


def without_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def triple(value):
    """`#143D8C` or `rgb(20 61 140)` as three numbers."""
    if value.startswith("#"):
        return tuple(int(value[at:at + 2], 16) for at in (1, 3, 5))
    return tuple(int(part) for part in re.findall(r"\d+", value))


class AnOldPhoneTests(SimpleTestCase):
    def setUp(self):
        self.sheets = {name: without_comments((STATIC / "website" / name).read_text()) for name in SHEETS}
        self.design = without_comments((STATIC / "web/design.css").read_text())
        # Each token as the page first has it: `design.css`, then the site's own.
        self.tokens = {}
        for css in (self.design, *self.sheets.values()):
            for name, value in TOKEN.findall(css):
                self.tokens.setdefault(name, value.strip())

    def colour(self, value):
        found = MIX.fullmatch(value)
        if found:
            one, share, other = self.colour(self.tokens[found[1]]), int(found[2]) / 100, self.colour(self.tokens[found[3]])
            return tuple(a * share + b * (1 - share) for a, b in zip(one, other))
        name = re.fullmatch(r"var\((--[\w-]+)\)", value)
        return self.colour(self.tokens[name[1]]) if name else triple(value)

    def test_every_mixed_token_of_the_site_is_written_out_for_a_phone_that_cannot_mix(self):
        written = dict(TOKEN.findall(without_comments((STATIC / "website/old-phones.css").read_text())))
        mixed = {name for css in self.sheets.values() for name, value in TOKEN.findall(css) if MIX.fullmatch(value.strip())}
        mixed |= {"--brand-strong", "--brand-tint", "--brand-soft", "--field-border"}
        self.assertEqual(mixed, set(written) - {"--cast"}, "a mixed colour an old phone would draw as nothing, or as black")
        for name in sorted(mixed):
            with self.subTest(token=name):
                right = self.colour(self.tokens[name])
                wrong = max(abs(a - b) for a, b in zip(right, triple(written[name])))
                self.assertLessEqual(wrong, 1, f"{name} should be rgb({' '.join(str(round(n)) for n in right)})")

    def test_nothing_drawn_is_filled_with_a_mix_that_is_no_token(self):
        """Such a rule is dropped whole by an old phone, and the shape is black: it has a line of its own there."""
        old = without_comments((STATIC / "website/old-phones.css").read_text())
        for path in sorted((STATIC / "website").glob("*.css")):
            for selector in re.findall(r"([^{};]+)\{[^{}]*\bfill:\s*color-mix\(", without_comments(path.read_text())):
                with self.subTest(sheet=path.name, rule=selector.strip()):
                    self.assertRegex(old, re.escape(selector.strip()) + r" \{ fill: ")

    def test_no_script_of_the_public_pages_looks_behind_in_a_pattern(self):
        scripts = [path for folder in ("website", "practice", "sit") for path in (STATIC / folder).rglob("*.*js")
                   if "pdfjs" not in path.parts]
        self.assertGreater(len(scripts), 10)
        for path in scripts:
            with self.subTest(script=path.name):
                self.assertNotRegex(path.read_text(), r"\(\?<[=!]")


class TheScriptTests(SiteSetUp):
    def test_every_page_gives_an_old_phone_the_worked_out_colours_and_no_other_phone_asks_for_them(self):
        for path in ("/", "/pricing/", "/cbt-centre-setup/", "/faq/", "/blog/", "/tools/cbt-practice/"):
            page = self.get(path).content.decode()
            with self.subTest(path=path):
                (line,) = [line for line in page.splitlines() if "old-phones" in line]
                self.assertTrue(line.startswith('CSS.supports("color", "color-mix(in srgb, red, red)") || document.head.append'))
                self.assertRegex(line, r"website/old-phones(\.[0-9a-f]+)?\.css")
