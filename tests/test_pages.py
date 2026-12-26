"""Every page's import map, checked against the imports its modules actually make.

Project-level because `pages.import_map()` is, and because the claim spans four
pages in two apps: the two sign-in pages (`accounts`), and the card and index
pages (`results`). A per-app copy of this would be four copies of one rule.

## What is being refused

`collectstatic` hashes filenames and rewrites `{% static %}` and stylesheet
`url()`. It does **not** rewrite `import` statements. So a page whose map covers
only its entry point still works — the browser resolves `./api.js` to the
unhashed copy, which is served — and quietly loses cache-busting for every
module behind the entry point. A deploy can then pair a new entry point with an
old module out of the browser's own cache, and the symptom is a page that is
wrong for one person and right for everybody else.

The tests below are what make that impossible to ship: they read the `import`
statements out of the source, follow them, and require every module a page can
reach to be in that page's map.
"""

import json
import posixpath
import re
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static
from django.test import SimpleTestCase

import pages
from accounts.views import MODULES as SIGN_IN_MODULES
from accounts.views import (
    INVITE_MODULES,
    ROLL_IMPORT_MODULES,
    ROLL_MODULES,
    STAFF_MODULES,
    STAFF_PAGE_MODULES,
)
from academics.views import PROMOTION_MODULES, SETUP_MODULES
from schools.views import PLATFORM_MODULES
from blog.write_views import EDITOR_MODULES as BLOG_EDITOR_MODULES
from cbt.views import EXAM_SLIPS_MODULES, TESTS_MODULES
from admissions.views import APPLICANTS_MODULES
from attendance.views import ABSENCE_MODULES, REGISTER_MODULES
from fees.views import BANK_MODULES, FEES_LOG_MODULES, FEES_MODULES
from idcards.views import ID_CARDS_MODULES
from money.views import DEBTORS_MODULES, EXPENSES_MODULES, INCOME_MODULES, MONEY_MODULES
from payroll.views import PAYROLL_MODULES, PAYSLIPS_MODULES
from payroll.views import RUN_MODULES as PAYROLL_RUN_MODULES
from payroll.views import STAFF_MODULES as PAYROLL_STAFF_MODULES
from gradebook.views import MARKING_MODULES, SUBJECT_TEACHERS_MODULES, TEACHING_MODULES
from results.views import (
    BROADSHEET_MODULES,
    CA_LEDGER_MODULES,
    CARD_MODULES,
    CHAIN_MODULES,
    CREST_MODULES,
    CHECKER_MODULES,
    COMMENTS_MODULES,
    INDEX_MODULES,
    MASTER_BROADSHEET_MODULES,
    NATIONAL_CA_MODULES,
    RESULTS_SETTINGS_MODULES,
    OGSERA_MODULES,
)
from notices.views import SETTINGS_MODULES
from fileshare.views import FAMILY_MODULES as SHARED_FAMILY_MODULES
from fileshare.views import SHARED_MODULES
from homework.views import HOME_MODULES as HOMEWORK_HOME_MODULES
from homework.views import STAFF_MODULES as HOMEWORK_MODULES
from schoolsite.editor import EDITOR_MODULES as WEBSITE_EDITOR_MODULES
from schoolsite.editor import PHOTOS_MODULES as WEBSITE_PHOTOS_MODULES
from schoolsite.editor import LOOK_MODULES as WEBSITE_LOOK_MODULES
from timetable.views import FAMILY_MODULES as TIMETABLE_FAMILY_MODULES
from timetable.views import MINE_MODULES as TIMETABLE_MINE_MODULES
from timetable.views import SETUP_MODULES as TIMETABLE_SETUP_MODULES
from timetable.views import TIMETABLE_MODULES
from transport.views import BUS_MODULES, TRANSPORT_MODULES
from transport.views import FAMILY_MODULES as TRANSPORT_FAMILY_MODULES
from website.tool_comments import MODULES as REPORT_COMMENTS_MODULES
from website.tools import CALCULATOR_MODULES, ON_DEMAND, SHUFFLER_MODULES
from website.views import COST_MODULES
from onboarding.flow import SETUP_MODULES as SETUP_FLOW_MODULES
from signup.views import SIGNUP_FLOW_MODULES
from cbt.sit_views import SIT_MODULES
from practice.views import PRACTICE_MODULES
from practice.admin import CHANGE_MODULES as PRACTICE_CHANGE_MODULES
from practice.admin import IMPORT_MODULES as PRACTICE_IMPORT_MODULES
from cbt.score_views import SCORES_MODULES
from cbt.views import CHOOSE_MODULES, LIVE_MODULES, MODE_MODULES, RESULTS_MODULES, SITTING_MODULES

#: The tree that is served, which is also the tree on disk — see
#: `settings.STATICFILES_DIRS` for why those two being the same is the whole
#: reason relative imports can work in a browser *and* under `node --test`.
STATIC = Path(settings.BASE_DIR) / "static"

#: Each page, by the name a failure should say out loud.
PAGES = {
    "pricing": COST_MODULES,
    "setup-flow": SETUP_FLOW_MODULES,
    # The sign-up's code page and "Preparing your school": one module, no imports (`signup.views`).
    "signup-flow": SIGNUP_FLOW_MODULES,
    "sign-in": SIGN_IN_MODULES,
    "staff-sign-in": STAFF_MODULES,
    "card": CARD_MODULES,
    "index": INDEX_MODULES,
    "register": REGISTER_MODULES,
    "marking": MARKING_MODULES,
    "results-chain": CHAIN_MODULES,
    # The crest, asked once before the first print: no imports, no map (`onboarding.crest_ask`).
    "results-crest": CREST_MODULES,
    "comments": COMMENTS_MODULES,
    "setup": SETUP_MODULES,
    "promotion": PROMOTION_MODULES,
    "platform": PLATFORM_MODULES,
    "roll": ROLL_MODULES,
    "roll-import": ROLL_IMPORT_MODULES,
    "staff": STAFF_PAGE_MODULES,
    "broadsheet": BROADSHEET_MODULES,
    "master-broadsheet": MASTER_BROADSHEET_MODULES,
    "invite": INVITE_MODULES,
    "absences": ABSENCE_MODULES,
    "fees": FEES_MODULES,
    "fees-log": FEES_LOG_MODULES,
    "bank": BANK_MODULES,
    "money": MONEY_MODULES,
    "money-debtors": DEBTORS_MODULES,
    "money-expenses": EXPENSES_MODULES,
    "money-income": INCOME_MODULES,
    "payroll": PAYROLL_MODULES,
    "payroll-staff": PAYROLL_STAFF_MODULES,
    "payroll-run": PAYROLL_RUN_MODULES,
    "payslips": PAYSLIPS_MODULES,
    "timetable": TIMETABLE_MODULES,
    "timetable-setup": TIMETABLE_SETUP_MODULES,
    "timetable-mine": TIMETABLE_MINE_MODULES,
    "timetable-family": TIMETABLE_FAMILY_MODULES,
    "transport": TRANSPORT_MODULES,
    "transport-bus": BUS_MODULES,
    "transport-family": TRANSPORT_FAMILY_MODULES,
    "checker": CHECKER_MODULES,
    "notices-settings": SETTINGS_MODULES,
    "ogsera": OGSERA_MODULES,
    "national-ca": NATIONAL_CA_MODULES,
    "ca-ledger": CA_LEDGER_MODULES,
    "results-settings": RESULTS_SETTINGS_MODULES,
    "teaching": TEACHING_MODULES,
    "subject-teachers": SUBJECT_TEACHERS_MODULES,
    "exam-slips": EXAM_SLIPS_MODULES,
    "id-cards": ID_CARDS_MODULES,
    "applicants": APPLICANTS_MODULES,
    # The parent's application form (`admissions.public`): one module, no import map.
    "apply": ("apply/form-app.js",),
    "assignments": HOMEWORK_MODULES,
    "assignments-home": HOMEWORK_HOME_MODULES,
    "shared": SHARED_MODULES,
    "shared-family": SHARED_FAMILY_MODULES,
    "tests": TESTS_MODULES,
    # The exam door and screen (CBT step 4), kept by its own worker at `/sit/sw.js`.
    # The practice questions' staged import, in Django's admin (`practice.admin`, `practice.staging`).
    "practice-import": PRACTICE_IMPORT_MODULES,
    # A practice question's own page in the admin, holding a chosen picture in memory.
    "practice-change": PRACTICE_CHANGE_MODULES,
    "sit": SIT_MODULES,
    # Released test scores (CBT step 5): a parent's children's, and a student's own.
    "test-scores": SCORES_MODULES,
    # A test's results and Send to CA (CBT step 5), beside the Tests page.
    "tests/results": RESULTS_MODULES,
    "tests/sitting": SITTING_MODULES,
    # The live view of a sitting, light, for a screen left open in a lab.
    "tests/live": LIVE_MODULES,
    # How a draft's questions are chosen, beside the Tests page.
    "tests/choose": CHOOSE_MODULES,
    # A draft's mode (CBT step 6), beside the Tests page.
    "tests/mode": MODE_MODULES,
    "blog-editor": BLOG_EDITOR_MODULES,
    "website-editor": WEBSITE_EDITOR_MODULES,
    "website-photos": WEBSITE_PHOTOS_MODULES,
    "website-look": WEBSITE_LOOK_MODULES,
    # A school's public website: one module and no import map, loaded only on a
    # page with a gallery, a hero video or a slideshow (`schoolsite.render`).
    "school-site": ("schoolsite/site-app.js",),
    # The free calculator on classnode.co (`website.tools`), and the modules it fetches only when a
    # file of that kind is chosen or a download is pressed: each is an entry of its own with no import map.
    "class-position-calculator": CALCULATOR_MODULES,
    **{f"calculator-{name}": (path,) for name, path in ON_DEMAND.items() if path.endswith("-app.js")},
    # The free exam paper shuffler: the page's own modules, then the ones it fetches when a step or a download needs them.
    # `options-app.js` imports only `web/html.js`, which the page already has; the rest import nothing.
    "exam-paper-shuffler": SHUFFLER_MODULES,
    "shuffler-options": ("web/html.js", "website/tools/shuffler/options-app.js"),
    "shuffler-sample": ("website/tools/shuffler/sample-app.js",),
    "shuffler-output": ("website/tools/shuffler/output-app.js",),
    "shuffler-docx": ("website/tools/shuffler/docx-app.js",),
    # The report sheet comments' Copy buttons on classnode.co (`website.tool_comments`): one module, no map.
    "report-sheet-comments": REPORT_COMMENTS_MODULES,
    # The free CBT practice on classnode.co (`practice.views`): the exam screen is `/sit/`'s,
    # and `practice/exam.js` is fetched at Start, through this same map.
    "cbt-practice": PRACTICE_MODULES,
    # The installed app's script, loaded by the menu's shell on every staff page with
    # no import map, because it imports nothing (`web/portal-app.js`, `docs/pwa.md`).
    "portal": ("web/portal-app.js",),
}

#: Pages whose modules build no markup of their own, and so import no escaping
#: (`test_a_page_that_draws_no_markup_imports_no_escaping` says what holds them).
DRAWS_NO_MARKUP = {"blog-editor", "school-site", "portal", "apply", "pricing", "report-sheet-comments", "setup-flow", "signup-flow", "results-crest", "shuffler-sample", "shuffler-output", "shuffler-docx"} | {f"calculator-{n}" for n, p in ON_DEMAND.items() if p.endswith("-app.js")}

#: `from "./x.js"` and `from "../web/x.js"`, and `import("../web/x.js")` for
#: the one module a page loads only if it can (`web/picker.js`): a dynamic
#: import resolves through the map like any other.
_IMPORT = re.compile(r'(?:from\s+|\bimport\(\s*)"(\.[^"]+)"')


def imports_of(served_path: str) -> set[str]:
    """The modules `served_path` imports, as served paths.

    Resolved the way a browser resolves them — against the importing module's
    own URL directory — with `posixpath`, because a served path is a URL path
    and stays `/`-separated whatever the operating system is. Because the disk
    tree mirrors the served tree, the same arithmetic answers for both.
    """
    source = (STATIC / served_path).read_text()
    here = posixpath.dirname(served_path)
    return {
        posixpath.normpath(posixpath.join(here, rel)) for rel in _IMPORT.findall(source)
    }


def reachable(entry: str) -> set[str]:
    """Every module reachable from `entry`, including itself. Handles cycles."""
    seen, queue = set(), [entry]
    while queue:
        module = queue.pop()
        if module in seen:
            continue
        seen.add(module)
        queue.extend(imports_of(module))
    return seen


class EveryPagesMapCoversItsWholeGraphTests(SimpleTestCase):
    """The assertion that makes `MODULES` true rather than merely maintained."""

    def test_the_entry_point_is_last_in_every_list(self):
        """A convention, and it is load-bearing for readability rather than for
        the browser: the list reads as "what this page is built from, and then
        the thing that starts it"."""
        for page, modules in PAGES.items():
            with self.subTest(page=page):
                self.assertTrue(modules[-1].endswith("app.js"), modules)

    def test_every_module_a_page_can_reach_is_in_its_map(self):
        for page, modules in PAGES.items():
            with self.subTest(page=page):
                self.assertEqual(
                    reachable(modules[-1]),
                    set(modules),
                    "the page's map does not cover every module it imports",
                )

    def test_every_module_on_disk_belongs_to_some_page(self):
        """An orphan module is either dead code or a page that forgot it.

        Both are worth failing on: the first is a file nobody loads, and the
        second is the cache-busting hole this file exists to refuse.
        """
        on_disk = {str(path.relative_to(STATIC)) for path in STATIC.rglob("*.js")}
        listed = {module for modules in PAGES.values() for module in modules}

        self.assertEqual(on_disk, listed)

    def test_each_key_is_the_url_a_relative_import_resolves_to(self):
        """A key the browser never asks for remaps nothing."""
        for page, modules in PAGES.items():
            imports = json.loads(pages.import_map(*modules))["imports"]
            with self.subTest(page=page):
                self.assertEqual(len(imports), len(modules))
                for path in modules:
                    key = f"{settings.STATIC_URL}{path}"
                    self.assertIn(key, imports)
                    self.assertEqual(imports[key], static(path))

    def test_the_shared_modules_really_are_shared(self):
        """`web/` exists so that one escape rule serves every page.

        If this ever fails because a page stopped importing `web/html.js`, the
        question to ask is whether that page grew its own escaping — which is
        the duplication `settings.STATICFILES_DIRS` was changed to prevent.
        """
        for page, modules in PAGES.items():
            if page in DRAWS_NO_MARKUP:
                continue
            with self.subTest(page=page):
                self.assertIn("web/html.js", modules)

    def test_a_page_that_draws_no_markup_imports_no_escaping(self):
        """The control for the allowance above: it is used, and only where true.

        The blog editor writes text with `textContent` and puts in only the
        preview the server drew and sanitised (`blog.markdown.render`), so it
        builds no markup of its own to escape. A module there that started
        building HTML from strings would need `web/html.js` like every page.
        """
        for page in DRAWS_NO_MARKUP:
            with self.subTest(page=page):
                self.assertNotIn("web/html.js", PAGES[page])
                for module in PAGES[page]:
                    source = (STATIC / module).read_text()
                    self.assertNotRegex(source, r"innerHTML\s*=\s*`|insertAdjacentHTML|outerHTML")


#: Public pages whose selects stay the browser's own: the picker is the portal's
#: (`web/picker.css` is part of `design.css`'s staff look) and classnode.co does not carry it.
NATIVE_SELECTS = {"class-position-calculator", "exam-paper-shuffler"}


class EverySelectOpensThePickerTests(SimpleTestCase):
    """A page that draws a `<select>` opens `web/picker.js`'s sheet, not the
    phone's own menu (`docs/design.md`, "The picker"): its map carries the
    module and its entry point starts it on the page's root. A new page with a
    select that forgot either would draw the grey system menu again."""

    def test_a_page_that_draws_a_select_starts_the_picker(self):
        drawing = []
        for page, modules in PAGES.items():
            if page in NATIVE_SELECTS:
                continue
            if not any("<select" in (STATIC / module).read_text() for module in modules):
                continue
            drawing.append(page)
            with self.subTest(page=page):
                self.assertIn("web/picker.js", modules)
                entry = (STATIC / modules[-1]).read_text()
                # Loaded as an enhancement, so a picker that fails to load
                # leaves the page and its system menus working.
                self.assertRegex(
                    entry,
                    r'import\("\.\./web/picker\.js"\)\.then\(\(picker\) => picker\.enhanceSelects\(root\), \(\) => \{\}\);\s*\n\s*mount\(root',
                )
                self.assertNotRegex(entry, r'from "\.\./web/picker\.js"')
        self.assertGreaterEqual(len(drawing), 13, "the pattern finds the selects at all")

    def test_only_a_page_with_a_select_carries_it(self):
        """The picker is weight on a phone's data bundle: no page pays for it unused."""
        for page, modules in PAGES.items():
            if "web/picker.js" not in modules:
                continue
            with self.subTest(page=page):
                self.assertTrue(any("<select" in (STATIC / module).read_text() for module in modules))
