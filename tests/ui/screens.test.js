/**
 * Every page, in a real browser, at a phone's width, a tablet's and a desk's.
 *
 * `tests/js/` proves what each page draws; this proves how it lands on a
 * screen, which no amount of asserting on markup can. For each page and each of
 * 360, 768 and 1280 pixels it fails when:
 *
 * - **the page has no doctype or no `lang`** (`design/doc_open.html`);
 * - **the page scrolls sideways.** A wide table scrolls inside its own box;
 *   the page itself never does, at any width;
 * - **something a finger has to hit is under 44px tall**: a button, a field,
 *   a select, a nav or tab link;
 * - **text on a phone is under 15px.** At 360 only, and not for the small
 *   labels the design sets smaller on purpose (`.label`, `.tag`, `.pill`, `.revised`,
 *   `.nav-heading`, `.tab-label`);
 * - **a table is wider than a phone's screen.** Below 640px a list table is a
 *   stack of cards (`design.css`'s `table.stack`). Only the three whose columns
 *   are the point may scroll sideways, `WIDE_TABLES`, and each of those needs
 *   a `.wide` scroller and a visible "swipe for more" cue before it;
 * - **"Waiting for you" says a bare number** where it means days;
 * - **a dashboard tile's figure wraps or spills out of its tile** at 1024px or
 *   wider, where the tiles run four across and are narrowest. A screen can
 *   ask for extra widths (`widths`) to be measured at that edge exactly.
 *
 * And it saves a screenshot of every one, which CI uploads as the `screens`
 * artifact: `<width>/<screen>.png`.
 *
 * Classnode's own public site (`website/`, on the bare platform domain: the
 * homepage, pricing, the solution pages, about, privacy notice and terms) is photographed at nine widths, `SITE_WIDTHS`, under reduced motion so every
 * section is in its finished state, with its lazy images scrolled in. It is
 * also held to its own layout: content stops at 1160px and sits in the middle,
 * the nav is a menu button below 1024px, and on a phone the page has 16px each
 * side; on the homepage the hero's buttons are full width, the hero's screen is in the phone
 * frame, the principal's face is clear of it and of the card, and the one card
 * shows, clear of the phone. Its motion (the tour, the network, the floating
 * cards, the counting figures) is checked in its own `describe` below.
 *
 * ## What it runs against
 *
 * The demo (`manage.py seed_demo`, then `manage.py seed_ui`, which gives each
 * other file here a class and children of its own: the files run side by side,
 * one process each, and no two write to the same class), served by the
 * development server, with `PLATFORM_DOMAIN=classnode.test`. `*.classnode.test` is pointed at this
 * machine by Chromium's own resolver, so nothing needs a hosts file, and the
 * session cookie is scoped to the domain every school's host shares, which is
 * how a sign-in on the portal reaches Sunrise's pages, as it does in
 * production. `.github/workflows/tests.yml` (`screens`) sets all of this up;
 * to run it by hand, do what that job does and then `npm run screens`.
 *
 * `playwright` is the one package this repository's tests use, installed by
 * that job and not a dependency of anything served: `tests/test_budget.py`
 * refuses a page module that imports a package.
 */

import assert from "node:assert/strict";
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { after, before, describe, test } from "./timed.js";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const PASSWORD = process.env.SCREENS_PASSWORD || "demo-pass-2026";
const OUT = process.env.SCREENS_OUT || "screens";
const HERE = dirname(fileURLToPath(import.meta.url));

const SITE = `http://${DOMAIN}:${PORT}`;
const PORTAL = `http://app.${DOMAIN}:${PORT}`;
const SUNRISE = `http://sunrise-demo.${DOMAIN}:${PORT}`;
const HARBOUR = `http://harbour-demo.${DOMAIN}:${PORT}`;

// `SCREENS_WIDTHS=320,390,1280 npm run screens` measures other widths: the
// portal polish was held to a small Android, a common iPhone and a desk.
export const WIDTHS = process.env.SCREENS_WIDTHS
  ? process.env.SCREENS_WIDTHS.split(",").map(Number)
  : [360, 768, 1280];

// The class this file photographs and marks in, and the paper: `seed_demo`'s,
// named rather than "the first", because the other files in `tests/ui/` add
// classes and papers of their own while this one runs (`manage.py seed_ui`).
const OWN_CLASS = "JSS 1A";
const OWN_PAPER = "Basic Science · 1st Test";
const OPEN_CLASS = `[data-action="open"]:has-text("${OWN_CLASS}")`;
const PICK_PAPER = `[data-action="pick-assessment"]:has-text("${OWN_PAPER}")`;
const PICK_CLASS = `[data-action="pick-class"]:has-text("${OWN_CLASS}")`;

// CBT step 5's results, released scores and Send to CA: `seed_ui`'s UI Results, a class,
// children, a parent and a test code of their own, so `sit.test.js` and `pwa.test.js`,
// which sit tests beside this file, never sit as, mark or sign in for one of them.
const RESULTS = { code: "RSWKTB", number: "SUN/UI-RES-01", pin: "20269001", parent: "sunrise.uiresparent" };

// The two ID cards `seed_ui` issues (docs/id-cards.md): the pages their QR codes open.
const ID_CARD_VALID = "UIidcardvalid001";
const ID_CARD_EXPIRED = "UIidcardexpire01";

/** The public site's extra widths: a small Android, a small iPhone, a current iPhone, a large phone, a tablet held sideways, a desk monitor. */
export const SITE_WIDTHS = [320, 375, 390, 414, 1024, 1920];

/**
 * The only tables that may be wider than a phone: the broadsheet, the
 * timetable and the marking sheet (which is a list today, and would join
 * here if it ever became a table).
 */
const WIDE_TABLES = "table.broadsheet, table.week, table.marking-sheet, table.ogun-grid";

/**
 * Labels the design sets below body size on purpose. The dashboard's are its
 * small uppercase labels, its status chips and the captions under its two
 * drawings (`home/dashboard.css`).
 */
const SMALL_ON_PURPOSE =
  ".label, .tag, .pill, .revised, .nav-heading, .tab-label, .marks-summary, " +
  ".eyebrow, .chip, .spark-axis, .week-labels, .fee-split dt, " +
  // The administrator's setup chip in the top bar: a status chip like `.chip`,
  // 13px so the bar still fits a 360px phone beside the logo and the avatar.
  ".setup-chip, " +
  // The homepage's drawings of the product: pictures, each read by its
  // description (`role="img"` and `aria-label`, or `aria-hidden` beside a
  // screen that has one), like the screenshots beside them.
  ".mini, .float-card, .browser-bar, " +
  // The marketing pages' drawings (`website/parts/art/`): the same.
  ".art, " +
  // The Ogun State sheet beside the report card's words: a drawing of the
  // paper sheet at its own sizes, its labels small as the paper's are.
  ".sheet, " +
  // The public footer: small by the owner's spec, 12 to 14px, white on navy
  // at 9.3:1, its labels at 5.6:1 and its legal line at 6.5:1.
  ".site-foot";

/**
 * Every screen: who opens it, where, and the taps that reach its main state.
 * Each step is a selector to click (the first match), and each step's result is
 * a screenshot of its own.
 */
export const SCREENS = [
  // Classnode's own public site, on the bare domain.
  { name: "homepage", as: null, url: `${SITE}/`, widths: SITE_WIDTHS, site: true },
  { name: "pricing", as: null, url: `${SITE}/pricing/`, widths: SITE_WIDTHS, site: true },
  // About and security: 320, 390 and 1280 are among `SITE_WIDTHS` and the default widths.
  { name: "about", as: null, url: `${SITE}/about/`, widths: SITE_WIDTHS, site: true },
  { name: "privacy", as: null, url: `${SITE}/privacy/`, widths: SITE_WIDTHS, site: true },
  { name: "terms", as: null, url: `${SITE}/terms/`, widths: SITE_WIDTHS, site: true },
  // The solution pages (`website.landing`), one template: each at a small
  // Android, a common iPhone and a desk (320, 390 and 1280, with the defaults).
  // The pricing page above is one of them.
  ...[
    "result-computation-software", "cbt-software-for-schools", "school-result-checker",
    "school-fees-management-software", "school-website-design", "school-management-software-lagos",
    "excel-vs-school-software", "school-accounting-software", "school-admission-software", "school-timetable-software",
    "school-attendance-software", "student-id-card-maker", "school-management-app",
    "nursery-primary-school-management-software", "best-school-management-software-nigeria",
  ].map((slug) => ({ name: `solution-${slug}`, as: null, url: `${SITE}/${slug}/`, widths: [320, 390], site: true })),
  // The two free tools a teacher takes away (`website.tool_sheet`, `website.tool_comments`).
  ...["school-result-sheet-template", "report-sheet-comments"].map((slug) => (
    { name: `tool-${slug}`, as: null, url: `${SITE}/tools/${slug}/`, widths: [320, 390], site: true })),
  // CBT centre setup (`website.cbt_centre`): the twelve sections, the room drawings, the map and the quote form,
  // at the site's widths (320, 375, 390, 414, 1024, 1920 and the defaults), under reduced motion.
  { name: "cbt-centre-setup", as: null, url: `${SITE}/cbt-centre-setup/`, widths: SITE_WIDTHS, site: true },
  // The same page after a request is sent: the thank you drawn in place of the form.
  { name: "cbt-centre-setup-sent", as: null, url: `${SITE}/cbt-centre-setup/?sent=1`, widths: [320, 390], site: true },

  // The doors, and what a family with no account uses.
  { name: "sign-in", as: null, url: `${PORTAL}/sign-in/` },
  { name: "staff-sign-in", as: null, url: `${PORTAL}/staff-sign-in/` },
  { name: "invitation", as: null, url: `${PORTAL}/invitations/not-a-token/` },
  // Each school's own doors, in its look: Sunrise has a crest, Harbour its
  // initials. At a small Android and a common iPhone too, as the portal
  // polish was held to (320, 390 and 1280 with the default widths).
  { name: "school-staff-sign-in", as: null, url: `${SUNRISE}/staff-sign-in/`, widths: [320, 390] },
  { name: "school-sign-in", as: null, url: `${SUNRISE}/sign-in/`, widths: [320, 390] },
  { name: "school-staff-sign-in-initials", as: null, url: `${HARBOUR}/staff-sign-in/`, widths: [320, 390] },
  { name: "checker", as: null, url: `${SUNRISE}/check/` },
  // The school's own public page, at its root, open to anyone: Sunrise has not
  // published its website, so this is today's page.
  { name: "school-site", as: null, url: `${SUNRISE}/` },
  // Harbour has (`schoolsite.demo`): its website, in Modern Campus, also at a
  // small and a common phone (docs/school-sites-theme-modern.md).
  { name: "school-website", as: null, url: `${HARBOUR}/`, widths: [320, 390] },
  { name: "school-website-about", as: null, url: `${HARBOUR}/about/` },
  { name: "school-website-admissions", as: null, url: `${HARBOUR}/admissions/` },
  { name: "school-website-contact", as: null, url: `${HARBOUR}/contact/` },
  // The website editor (docs/school-sites.md PR 4), as Harbour's principal:
  // the pages, the home page's sections, and its hero's form. Read only: the
  // editor's writes are held by schoolsite/tests/test_editor.py and
  // tests/js/site_editor.test.js, and Harbour's published site is
  // school_site.test.js's.
  {
    name: "website-editor",
    as: "harbour.principal",
    url: `${HARBOUR}/website/`,
    steps: [
      ["website-editor-page", '[data-action="open-page"][data-ref="home"]'],
      ["website-editor-section", '[data-action="edit-section"]'],
    ],
  },
  // Photos and albums (docs/school-sites.md PR 5), as Harbour's principal: the
  // list, the published album, one photo's screen with its focal point, and the
  // upload screen. Read only, like the editor; and the public album and Gallery.
  {
    name: "website-photos",
    as: "harbour.principal",
    url: `${HARBOUR}/website/photos/`,
    steps: [
      ["website-photos-album", '[data-action="open-album"]'],
      ["website-photos-picture", '[data-action="open-picture"]'],
      ["website-photos-back", '[data-action="close-picture"]'],
      ["website-photos-upload", '[data-action="new-picture"]'],
    ],
  },
  { name: "school-website-gallery", as: null, url: `${HARBOUR}/gallery/` },
  { name: "school-website-album", as: null, url: `${HARBOUR}/gallery/inter-house-sports-2026/` },
  // A page of the school's own (docs/school-sites.md §2.1.1); on a phone the
  // menu's panel, and on a wide screen the bar's "More", which the demo's six
  // pages put there.
  { name: "school-website-boarding", as: null, url: `${HARBOUR}/pages/boarding/` },
  {
    name: "school-website-menu",
    as: null,
    url: `${HARBOUR}/`,
    steps: [["school-website-menu-open", ".menu summary:visible"]],
    phoneOnly: true,
  },
  {
    name: "school-website-more",
    as: null,
    url: `${HARBOUR}/`,
    steps: [["school-website-more-open", ".site-header .more summary:visible"]],
    wideOnly: true,
  },
  // Colours and animations (docs/school-sites-theme-modern.md), as Harbour's principal. Read only.
  { name: "website-look", as: "harbour.principal", url: `${HARBOUR}/website/look/` },
  { name: "outbox", as: null, url: `${PORTAL}/dev/outbox/` },
  // Signed in at one school, asking for another's page.
  { name: "not-allowed", as: "sunrise.teacher", url: `${HARBOUR}/register/`, status: 403 },

  // The teacher.
  {
    name: "register",
    as: "sunrise.teacher",
    url: `${SUNRISE}/register/`,
    steps: [["register-class", OPEN_CLASS]],
  },
  {
    name: "marking",
    as: "sunrise.teacher",
    url: `${SUNRISE}/marking/`,
    steps: [
      ["marking-classes", PICK_PAPER],
      ["marking-sheet", PICK_CLASS],
    ],
  },
  // No drill-down: the frame never says which class, so the page asks for
  // class 0 and draws its wrong-host state for everybody (issue in the PR).
  { name: "comments", as: "sunrise.teacher", url: `${SUNRISE}/comments/` },
  { name: "timetable", as: "sunrise.teacher", url: `${SUNRISE}/timetable/` },
  { name: "timetable-mine", as: "sunrise.teacher", url: `${SUNRISE}/timetable/mine/` },
  { name: "timetable-family", as: "sunrise.parent", url: `${SUNRISE}/timetable/family/` },
  { name: "timetable-setup", as: "sunrise.principal", url: `${SUNRISE}/timetable/setup/` },
  {
    name: "timetable-draft", as: "sunrise.principal", url: `${SUNRISE}/timetable/`,
    steps: [["timetable-lesson", '.lesson[data-action="edit"]:visible']],
  },

  // The dashboard, as each role sees it. 1024 too: the tiles run four
  // across from there and are narrowest at that edge.
  { name: "home", as: "sunrise.principal", url: `${SUNRISE}/home/`, widths: [1024] },
  { name: "home-admin", as: "sunrise.admin", url: `${SUNRISE}/home/` },
  { name: "home-teacher", as: "sunrise.teacher", url: `${SUNRISE}/home/` },
  { name: "home-bursar", as: "sunrise.bursar", url: `${SUNRISE}/home/` },

  // Sections (docs/sections.md): Harbour runs all four (`seed_ui`'s `every_section`).
  // `inSection` taps the switcher first, as the principal would.
  { name: "sections", as: "harbour.admin", url: `${HARBOUR}/setup/sections/`, steps: [["sections-confirm", 'form:has(input[value="primary"]) button']] },
  { name: "section-nursery", as: "harbour.admin", url: `${HARBOUR}/setup/sections/nursery/` },
  { name: "section-primary", as: "harbour.admin", url: `${HARBOUR}/setup/sections/primary/` },
  { name: "home-nursery", as: "harbour.principal", url: `${HARBOUR}/home/`, prepare: inSection("nursery") },
  { name: "results-nursery", as: "harbour.principal", url: `${HARBOUR}/results/`, prepare: inSection("nursery") },
  { name: "home-primary", as: "harbour.principal", url: `${HARBOUR}/home/`, prepare: inSection("primary") },
  { name: "teaching-primary", as: "harbour.principal", url: `${HARBOUR}/teaching/`, prepare: inSection("primary") },
  { name: "home-all-sections", as: "harbour.principal", url: `${HARBOUR}/home/`, prepare: inSection("all") },
  { name: "home-primary-teacher", as: "harbour.uiprimary", url: `${HARBOUR}/home/` },
  {
    name: "marking-primary",
    as: "harbour.uiprimary",
    url: `${HARBOUR}/marking/`,
    steps: [["marking-primary-sheet", '[data-action="pick-assessment"]']],
  },

  // Onboarding: Start here, Step 1 (your school) and Step 3 (teachers, with
  // the join link) and Help, as the demo's administrator (whose school is
  // part set up), and Help as a teacher. The principal's Start here, a step
  // the principal does not do, and Start again, which at the demo school says
  // why it cannot (it has marks and registers).
  // The sign-up and its code screen, signed out, held to the same phone floor
  // as the setup steps below (one scale across the whole flow). The code screen
  // needs a sign-up in progress: `prepare` makes one, once, for the session the
  // widths then share.
  { name: "signup", as: null, url: `${PORTAL}/signup/` },
  { name: "signup-code", as: null, url: `${PORTAL}/signup/code/`, prepare: startASignUp },
  { name: "start-here", as: "sunrise.admin", url: `${SUNRISE}/start/` },
  { name: "start-step", as: "sunrise.admin", url: `${SUNRISE}/start/school/` },
  { name: "start-teachers", as: "sunrise.admin", url: `${SUNRISE}/start/teachers/` },
  { name: "start-here-principal", as: "sunrise.principal", url: `${SUNRISE}/start/` },
  { name: "start-students-principal", as: "sunrise.principal", url: `${SUNRISE}/start/students/` },
  { name: "start-again", as: "sunrise.principal", url: `${SUNRISE}/start/again/` },
  { name: "help", as: "sunrise.admin", url: `${SUNRISE}/help/` },
  { name: "help-teacher", as: "sunrise.teacher", url: `${SUNRISE}/help/` },

  // The principal.
  { name: "results", as: "sunrise.principal", url: `${SUNRISE}/results/` },
  {
    name: "broadsheet",
    as: "sunrise.principal",
    url: `${SUNRISE}/broadsheet/`,
    steps: [["broadsheet-class", '[data-action="open-class"]']],
  },
  {
    name: "results-settings",
    as: "sunrise.principal",
    url: `${SUNRISE}/results/settings/`,
    steps: [["results-settings-preview", 'main button[type="submit"]']],
  },
  { name: "absences", as: "sunrise.principal", url: `${SUNRISE}/absences/` },

  // The bursar.
  {
    name: "fees",
    as: "sunrise.bursar",
    url: `${SUNRISE}/fees/`,
    steps: [
      ["fees-class", '[data-action="open-class"]'],
      ["fees-account", '[data-action="open-account"]'],
    ],
  },
  // The school's fee log and the term's reversals: what the principal and the
  // proprietor read to see every correction, who made it and why.
  {
    name: "fees-log",
    as: "sunrise.principal",
    url: `${SUNRISE}/fees/log/`,
    steps: [["fees-reversals", '[data-action="log-view"][data-only="yes"]']],
  },

  { name: "bank", as: "sunrise.bursar", url: `${SUNRISE}/bank/` },
  // The money pages (docs/money-reports.md): one expense waits for approval at Sunrise.
  { name: "money", as: "sunrise.admin", url: `${SUNRISE}/money/` },
  { name: "money-debtors", as: "sunrise.principal", url: `${SUNRISE}/money/debtors/` },
  {
    name: "money-expenses",
    as: "sunrise.bursar",
    url: `${SUNRISE}/money/expenses/`,
    steps: [
      ["money-expense-reverse", '[data-action="reverse"]'],
      ["money-expense-form", '[data-action="record"]'],
    ],
  },
  { name: "money-income", as: "sunrise.admin", url: `${SUNRISE}/money/income/` },
  // Payroll (docs/payroll.md): this month's draft with something to look at, and a teacher's payslip.
  { name: "payroll", as: "sunrise.admin", url: `${SUNRISE}/payroll/`, steps: [["payroll-draft", '[data-run]']] },
  { name: "payroll-staff", as: "sunrise.admin", url: `${SUNRISE}/payroll/staff/`, steps: [["payroll-record", "[data-staff]"]] },
  { name: "payslips", as: "sunrise.teacher", url: `${SUNRISE}/payslips/`, steps: [["payslip", ".list-row"]] },

  // The office.
  { name: "setup", as: "sunrise.admin", url: `${SUNRISE}/setup/` },
  {
    name: "roll",
    as: "sunrise.admin",
    url: `${SUNRISE}/roll/`,
    steps: [
      ["roll-guardians", '[data-action="guardians"]'],
      ["roll-details", '[data-action="details"]'],
    ],
  },
  { name: "staff", as: "sunrise.admin", url: `${SUNRISE}/staff/` },
  // Subjects, this term's papers and the class teachers: the office's, one tap into a subject.
  {
    name: "teaching",
    as: "sunrise.admin",
    url: `${SUNRISE}/teaching/`,
    steps: [["teaching-subject", '[data-action="open-subject"]']],
  },
  // Who teaches what: the principal's, with the form; the administrator reads it.
  { name: "subject-teachers", as: "sunrise.principal", url: `${SUNRISE}/subject-teachers/` },
  { name: "subject-teachers-read", as: "sunrise.admin", url: `${SUNRISE}/subject-teachers/` },
  // Shared files (docs/file-share.md): what was sent to me, the form, one share with who has
  // opened it, and a parent's list. `seed_ui` sends one to all staff and one to a parent.
  // Opened by its name, not as the first: shared_files.test.js sends and withdraws beside this.
  {
    name: "shared", as: "sunrise.teacher", url: `${SUNRISE}/shared/`, widths: [320, 390],
    steps: [["shared-form", '[data-action="send"]']],
  },
  {
    name: "shared-sent", as: "sunrise.principal", url: `${SUNRISE}/shared/`, widths: [320, 390],
    steps: [["shared-sent-list", '[data-tab="sent"]'], ["shared-share", '[data-action="show"]:has-text("Examination timetable")'], ["shared-withdraw", '[data-action="ask-withdraw"]']],
  },
  // Classes under their sections, and a primary class teacher's own arm chosen already.
  {
    name: "shared-sections", as: "harbour.principal", url: `${HARBOUR}/shared/`, widths: [320, 390], prepare: inSection("all"),
    steps: [["shared-sections-form", '[data-action="send"]'], ["shared-sections-classes", 'input[name="audience"][value="parents"]']],
  },
  {
    name: "shared-primary-teacher", as: "harbour.uiprimary", url: `${HARBOUR}/shared/`, widths: [320, 390],
    steps: [["shared-primary-teacher-form", '[data-action="send"]']],
  },
  { name: "shared-family", as: "sunrise.uishaparent", url: `${SUNRISE}/shared/family/`, widths: [320, 390] },
  // Notes and assignments (docs/assignments.md): a class's list, the form, one with its pupils,
  // one pupil's work and Send to CA; and a parent's list, one still due and one returned.
  // Opened by name, not as the first: assignments.test.js posts one of its own beside this.
  {
    name: "assignments", as: "harbour.uihwkteacher", url: `${HARBOUR}/assignments/`, widths: [320, 390],
    steps: [["assignments-post", 'a:has-text("Word problems")', '[data-state="post"]'], ["assignments-pupil", 'a:has-text("Start marking")', '[data-state="pupil"]']],
  },
  { name: "assignments-form", as: "harbour.uihwkteacher", url: `${HARBOUR}/assignments/#new`, widths: [320, 390] },
  {
    name: "assignments-ca", as: "harbour.uihwkteacher", url: `${HARBOUR}/assignments/`, widths: [320, 390],
    steps: [
      ["assignments-ca-post", 'a:has-text("Word problems")', '[data-state="post"]'],
      ["assignments-ca-open", 'a:has-text("Send to CA")', '[data-form="ca-preview"]'],
      ["assignments-ca-preview", 'main button[type="submit"]', 'h2:has-text("What will happen")'],
    ],
  },
  {
    name: "assignments-home", as: "harbour.uihwkparent", url: `${HARBOUR}/assignments/mine/`, widths: [320, 390],
    steps: [["assignments-home-returned", '[data-tab="returned"]'], ["assignments-home-mark", 'a:has-text("Word problems")', '[data-part="result"]']],
  },
  {
    name: "assignments-home-due", as: "harbour.uihwkparent", url: `${HARBOUR}/assignments/mine/`, widths: [320, 390],
    steps: [["assignments-home-form", 'a:has-text("Exercise 7")', '[data-form="work"]']],
  },
  // School transport (docs/transport.md): the office's page and its forms, a bus's list, the
  // attendant's phone, and a parent's.
  {
    name: "transport", as: "harbour.bursar", url: `${HARBOUR}/transport/`, widths: [320, 390],
    steps: [["transport-route", '[data-action="route"][data-id]', '[data-state="route"]']],
  },
  {
    name: "transport-end", as: "harbour.bursar", url: `${HARBOUR}/transport/`, widths: [320, 390],
    steps: [["transport-riders", '[data-route]:nth-of-type(2) [data-action="riders"]', '[data-state="riders"]'], ["transport-take-off", '[data-action="end"]', "[data-bill]"]],
  },
  {
    name: "transport-principal", as: "harbour.principal", url: `${HARBOUR}/transport/`, widths: [320, 390],
    steps: [["transport-list", '[data-action="list"]', '[data-state="list"]']],
  },
  { name: "transport-bus", as: "harbour.uibusattendant", url: `${HARBOUR}/transport/bus/`, widths: [320, 390] },
  { name: "transport-family", as: "harbour.uibusparent", url: `${HARBOUR}/transport/family/`, widths: [320, 390] },
  // Exam slips: the principal's, with the officer form and a print's second tap; the
  // administrator prints too and names nobody.
  {
    name: "exam-slips",
    as: "sunrise.principal",
    url: `${SUNRISE}/exam-slips/`,
    steps: [["exam-slips-confirm", '[data-action="ask-print-class"]']],
  },
  { name: "exam-slips-office", as: "sunrise.admin", url: `${SUNRISE}/exam-slips/` },
  // Student ID cards (docs/id-cards.md): the principal's page with a class's choosing panel
  // open, and the administrator's; at a small Android and a common iPhone as well as the
  // defaults, so 320, 390 and 1280 are all held. Nothing is printed: the file is made by a
  // worker this job does not run.
  {
    name: "id-cards",
    as: "sunrise.principal",
    url: `${SUNRISE}/id-cards/`,
    widths: [320, 390],
    steps: [["id-cards-choose", '[data-action="ask-print"]']],
  },
  { name: "id-cards-office", as: "sunrise.admin", url: `${SUNRISE}/id-cards/`, widths: [320, 390] },
  // Online admissions (docs/admissions.md): the parent's form and its privacy notice, for
  // anybody; the list, an applicant with an offer waiting and the settings, as the principal;
  // and what the administrator is asked before an applicant becomes a student. Read only.
  { name: "apply", as: null, url: `${SUNRISE}/apply/`, widths: [320, 390] },
  { name: "apply-privacy", as: null, url: `${SUNRISE}/apply/privacy/`, widths: [320] },
  {
    name: "applicants",
    as: "sunrise.principal",
    url: `${SUNRISE}/applicants/`,
    widths: [320, 390],
    steps: [["applicant", '.applicant:has-text("Kabiru")'], ["applicant-offer", '[data-act="offer"]']],
  },
  { name: "applicants-settings", as: "sunrise.principal", url: `${SUNRISE}/applicants/#settings`, widths: [320, 390] },
  {
    name: "applicants-office",
    as: "sunrise.admin",
    url: `${SUNRISE}/applicants/`,
    widths: [320, 390],
    steps: [["applicant-office", '.applicant:has-text("Kabiru")'], ["applicant-accept", '[data-act="accept"]']],
  },
  // The same at a school that runs every section: the form's levels, the switcher above the
  // list, and a primary place, whose child is a pupil and whose classes are primary's.
  { name: "apply-sections", as: null, url: `${HARBOUR}/apply/`, widths: [320] },
  {
    name: "applicants-sections",
    as: "harbour.admin",
    url: `${HARBOUR}/applicants/`,
    widths: [320, 390],
    prepare: inSection("primary"),
    steps: [["applicant-primary", '.applicant:has-text("Tobi")'], ["applicant-accept-primary", '[data-act="accept"]']],
  },
  { name: "applicants-settings-sections", as: "harbour.principal", url: `${HARBOUR}/applicants/#settings`, widths: [320] },
  // The page a card's QR code opens, on a phone, for anybody: valid, expired, and a code
  // nobody issued (a 404, with its own sentence).
  { name: "id-card-valid", as: null, url: `${SUNRISE}/verify/${ID_CARD_VALID}/`, widths: [320, 390] },
  { name: "id-card-expired", as: null, url: `${SUNRISE}/verify/${ID_CARD_EXPIRED}/`, widths: [320, 390] },
  { name: "id-card-unknown", as: null, url: `${SUNRISE}/verify/not-a-card-code/`, widths: [320, 390], status: 404 },
  // Tests (CBT step 3): the principal's list and banks, a teacher's set-a-test form, and
  // the administrator's list, which has no question in it.
  { name: "tests", as: "sunrise.principal", url: `${SUNRISE}/tests/` },
  { name: "tests-banks", as: "sunrise.principal", url: `${SUNRISE}/tests/#banks` },
  { name: "tests-office", as: "sunrise.admin", url: `${SUNRISE}/tests/` },
  // The sitting (CBT step 4): its code, its classes opened or closed by hand, and the log
  // with extra time and retakes, as the principal; and as the administrator, who runs it
  // and reads no answer. Read only: `sit.test.js` sits the test.
  {
    name: "tests-sitting",
    as: "sunrise.principal",
    url: `${SUNRISE}/tests/`,
    steps: [["tests-sitting-log", 'a[href^="sitting/#"]']],
  },
  {
    name: "tests-sitting-office",
    as: "sunrise.admin",
    url: `${SUNRISE}/tests/`,
    steps: [["tests-sitting-office-log", 'a[href^="sitting/#"]']],
  },
  // A test's results (CBT step 5): `seed_ui`'s UI Results class's test, which its six sat
  // and the principal released (their own class, child, parent and code: nothing sit or
  // pwa touches). The principal's screen 7 with the item analysis; the
  // administrator's, which is the released scores alone. Also at a small Android and a
  // common iPhone. Send to CA, whose preview arrives after a tap, is walked below.
  {
    name: "test-results",
    as: "sunrise.principal",
    url: `${SUNRISE}/tests/`,
    widths: [320, 390],
    steps: [["test-results-page", '.test-row:has-text("UI Results") a[href^="results/#"]']],
  },
  {
    name: "test-results-office",
    as: "sunrise.admin",
    url: `${SUNRISE}/tests/`,
    widths: [320, 390],
    steps: [["test-results-office-page", '.test-row:has-text("UI Results") a[href^="results/#"]']],
  },
  // A parent's children's released test scores (09b): UI Results' first child's parent.
  { name: "test-scores-parent", as: RESULTS.parent, url: `${SUNRISE}/test-scores/`, widths: [320, 390] },
  // A student's door to their own (09a), which opens with no account; opened below.
  { name: "test-scores-door", as: null, url: `${SUNRISE}/test-scores/`, widths: [320, 390] },
  // The exam door (CBT step 4), which a student opens with no account: also at a small
  // Android and a common iPhone. The exam screen itself is `sit.test.js`'s.
  { name: "sit-door", as: null, url: `${SUNRISE}/sit/`, widths: [320, 390] },
  { name: "roll-import", as: "sunrise.admin", url: `${SUNRISE}/roll/import/` },
  // The OGSERA filler. The demo school prints the Standard card, so this is
  // the page telling the office where the Ogun template is chosen.
  { name: "ogsera", as: "sunrise.admin", url: `${SUNRISE}/ogsera/` },

  // A parent, of one child with a released card and one without:
  // `seed_demo`'s own reason for releasing one class and not the other. The
  // switcher sorts by name (`_children_of()`'s own order), so "Ada", child 0
  // of JSS 1A, is always first and "Kemi", child 10 of JSS 1B, is always
  // second: a fact about the alphabet, not a guess about a random surname.
  // The second switcher tab is Kemi's, whichever school this is.
  {
    name: "cards",
    as: "sunrise.parent",
    url: `${SUNRISE}/cards/`,
    steps: [
      ["cards-second-child", ".child-switcher button:nth-of-type(2)"],
      ["card", ".cards a"],
    ],
  },

  // The design's own parts, drawn from `specimen.html` against the served
  // stylesheet: the shell, stat cards, a wide table, labels, messages.
  {
    name: "specimen",
    as: null,
    url: `${PORTAL}/__specimen__/`,
    specimen: true,
    steps: [["specimen-menu-open", ".menu-button:visible"]],
  },
];

/** What a screen breaks, measured in the page. Pure, so it can run anywhere. */
function measure({ smallOnPurpose, phone, wide, wideTables }) {
  const problems = [];
  const root = document.documentElement;
  // `design/doc_open.html`: a page without a doctype is laid out in quirks
  // mode, and without a language a screen reader has nothing to go on.
  if (document.compatMode !== "CSS1Compat") problems.push(`quirks mode: no doctype (${document.compatMode})`);
  if (!root.lang) problems.push("no lang on <html>");
  if (root.scrollWidth > root.clientWidth) {
    problems.push(`scrolls sideways: ${root.scrollWidth}px of content in ${root.clientWidth}px`);
  }

  const visible = (el) => {
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return box.width > 0 && box.height > 0 && style.visibility !== "hidden" && style.display !== "none";
  };
  const describe = (el) =>
    `<${el.tagName.toLowerCase()}${el.className ? ` class="${el.className}"` : ""}> "${(el.textContent || el.value || el.getAttribute("aria-label") || "").trim().slice(0, 30)}"`;

  const targets = document.querySelectorAll(
    'button, select, textarea, input:not([type="checkbox"]):not([type="radio"]):not([type="hidden"]), .btn, .nav a, .tabbar a',
  );
  for (const el of targets) {
    if (!visible(el)) continue;
    const height = el.getBoundingClientRect().height;
    if (height < 43.5) problems.push(`target ${Math.round(height)}px tall: ${describe(el)}`);
  }

  if (wide) {
    for (const el of document.querySelectorAll(".kpi-value")) {
      if (!visible(el)) continue;
      const line = parseFloat(getComputedStyle(el).lineHeight);
      if (el.getBoundingClientRect().height > line * 1.5) problems.push(`tile figure wraps: ${describe(el)}`);
      if (el.scrollWidth > el.clientWidth + 1) problems.push(`tile figure spills out of its tile: ${describe(el)}`);
    }
  }

  if (phone) {
    for (const table of document.querySelectorAll("table")) {
      if (!visible(table)) continue;
      const holder = table.parentElement;
      const room = Math.min(root.clientWidth, holder ? holder.clientWidth : root.clientWidth);
      const width = Math.round(table.getBoundingClientRect().width);
      if (!table.matches(wideTables)) {
        if (width > room + 1) problems.push(`table ${width}px wide in ${room}px, and not one of the three that may scroll: ${describe(table)}`);
        continue;
      }
      const scroller = table.closest(".wide");
      if (!scroller) problems.push(`a wide table outside a .wide scroller: ${describe(table)}`);
      const cue = scroller && scroller.previousElementSibling;
      if (width > room + 1 && !(cue && cue.matches(".swipe-cue") && visible(cue))) {
        problems.push(`a wide table with no visible "swipe for more" cue: ${describe(table)}`);
      }
    }
    for (const cell of document.querySelectorAll(".waiting td.days")) {
      if (visible(cell) && /^\d+$/.test(cell.textContent.trim())) {
        problems.push(`"Waiting for you" says a bare "${cell.textContent.trim()}", not days`);
      }
    }

    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const seen = new Set();
    while (walker.nextNode()) {
      const el = walker.currentNode.parentElement;
      if (!el || seen.has(el) || !walker.currentNode.textContent.trim()) continue;
      seen.add(el);
      if (!visible(el) || el.closest(smallOnPurpose) || el.closest("script, style, noscript")) continue;
      const size = parseFloat(getComputedStyle(el).fontSize);
      if (size < 14.95) problems.push(`text ${size}px on a phone: ${describe(el)}`);
    }
  }
  return problems;
}

/**
 * The public site's header, on every width: it stays at the top while the page
 * scrolls, takes its own room so it never covers the page (the first line, or
 * the place a link to a section lands), shows its shadow only once the page has
 * scrolled, is solid (nothing shows through it), and below 1024px shows only
 * the logo and the menu button, which opens the old card at the right, hung
 * from the bar, with the "Book a demo" button in it; from 1024px the nav
 * carries that button.
 */
async function siteHeader({ width }) {
  const problems = [];
  const head = document.querySelector(".site-head");
  const box = (el) => el.getBoundingClientRect();
  const frames = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  scrollTo(0, 0);
  await frames();
  if (getComputedStyle(head).position !== "sticky") problems.push("the header is not sticky");
  if (Math.abs(box(head).height - 72) > 1) problems.push(`the header is ${box(head).height}px tall, not 72`);
  if (head.classList.contains("is-scrolled")) problems.push("the header shows its shadow at the top of the page");
  const opaque = () => !/\/|rgba|transparent/.test(getComputedStyle(head).backgroundColor);
  if (!opaque()) problems.push(`the header's background is not solid: ${getComputedStyle(head).backgroundColor}`);
  if (box(document.querySelector("main")).top < box(head).bottom - 0.5) problems.push("the page starts under the header");
  const demo = [...head.querySelectorAll('a.btn[href="/#demo"]')].filter((a) => box(a).width > 0);
  if (demo.length !== (width >= 1024 ? 1 : 0)) problems.push(`${demo.length} "Book a demo" buttons in the header bar, not ${width >= 1024 ? 1 : 0}`);
  for (const a of demo) if (box(a).height < 44) problems.push(`the header's button is ${Math.round(box(a).height)}px tall, under 44`);
  const bar = head.querySelector(".head-inner");
  if (bar.scrollWidth > bar.clientWidth) problems.push("the header's bar is wider than the screen");

  scrollTo(0, Math.min(700, document.documentElement.scrollHeight - innerHeight));
  await frames();
  if (Math.abs(box(head).top) > 0.5) problems.push("the header leaves the top when the page scrolls");
  if (!head.classList.contains("is-scrolled") || getComputedStyle(head).boxShadow === "none") problems.push("the header has no shadow once the page has scrolled");
  if (!opaque()) problems.push(`the scrolled header's background is not solid: ${getComputedStyle(head).backgroundColor}`);

  const here = location.pathname;
  for (const link of document.querySelectorAll('a[href^="#"], a[href^="/#"]')) {
    const el = link.pathname === here && link.hash.length > 1 && document.getElementById(link.hash.slice(1));
    if (!el) continue;
    el.scrollIntoView({ behavior: "instant" });
    await frames();
    if (box(el).top < box(head).bottom - 0.5) problems.push(`${link.hash} lands under the header`);
  }

  if (width < 1024) {
    scrollTo(0, 0);
    const menu = document.getElementById("site-menu");
    menu.showPopover();
    await frames();
    const m = box(menu);
    const room = document.documentElement.clientWidth;
    if (Math.round(room - m.right) !== 16 || m.width > 320.5 || m.left < 15.5) problems.push(`the menu is ${Math.round(m.width)}px wide, ${Math.round(room - m.right)}px from the right edge: not the old card (16px in, 320px at most)`);
    if (m.top < box(head).bottom - 0.5) problems.push("the menu opens over the header");
    if (m.bottom > innerHeight + 0.5) problems.push("the menu runs off the bottom of the screen");
    const links = [...menu.querySelectorAll("a")].filter((a) => box(a).width > 0);
    if (!links.some((a) => a.classList.contains("btn"))) problems.push("the menu has no Book a demo button");
    for (const a of links) if (box(a).height < 44) problems.push(`a menu link is ${Math.round(box(a).height)}px tall, under 44`);
    menu.hidePopover();
  }
  scrollTo(0, 0);
  await frames();
  return problems;
}

/** The public site's own layout rules, measured in the page. */
function measureSite({ width }) {
  const problems = [];
  const visible = (el) => {
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return box.width > 0 && box.height > 0 && style.visibility !== "hidden" && style.display !== "none";
  };
  const box = (el) => el.getBoundingClientRect();
  const overlaps = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const home = Boolean(document.querySelector(".hero-screen"));
  const room = document.documentElement.clientWidth;
  for (const wrap of document.querySelectorAll(".wrap")) {
    if (!visible(wrap)) continue;
    const r = box(wrap);
    if (r.width > 1160.5) problems.push(`a .wrap is ${Math.round(r.width)}px wide, past 1160`);
    if (width >= 1280 && Math.abs(r.left - (room - r.right)) > 1) problems.push("the content is not centred");
  }
  for (const img of document.images) {
    if (!img.alt || img.alt.length < 12) problems.push(`an image without a description: ${img.currentSrc || img.src}`);
  }
  const nav = document.querySelector(".site-nav");
  const toggle = document.querySelector(".menu-toggle");
  if (width < 1024 && (visible(nav) || !visible(toggle))) problems.push("the nav is not a menu button here");
  if (width >= 1024 && (!visible(nav) || visible(toggle))) problems.push("the nav is folded away on a wide screen");
  if (width < 640) {
    const size = (el) => parseFloat(getComputedStyle(el).fontSize);
    const gutter = box(document.querySelector("main .wrap")).left;
    if (Math.round(gutter) !== 16) problems.push(`the page padding is ${Math.round(gutter)}px, not 16`);
    for (const p of document.querySelectorAll("main p, main li, main summary")) {
      if (!visible(p) || p.closest(".mini, .float-card, .sheet, .todo, .eyebrow")) continue;
      if (size(p) < 14.5) problems.push(`body text is ${size(p)}px, under 15: "${p.textContent.trim().slice(0, 30)}"`);
    }
    // The footer on a phone: all of it on the left, small type, and every link a thumb tall by its
    // height. Every page's lists every solution page in three groups (`website.landing.FOOTER`), the
    // last with the Ibadan and Oyo hub (`website.local`) and the CBT centre page
    // (`website.cbt_centre`), between Product and Sign in. The caps are the smallest that pass, and
    // are the homepage's, whose group names stand 7px taller in all than the other pages': 962px at
    // 320, 918px at 360, 874px at 375 and 390 and 809px at 414, with a pixel spare. Lower them if a
    // row is removed. This browser sets each letter on a whole pixel, which makes the words wider:
    // on a phone itself the footer is one line (44px) shorter at 360 and at 390.
    const foot = document.querySelector(".site-foot");
    const limit = width < 360 ? 963 : width < 375 ? 919 : width < 399 ? 875 : 810;
    if (box(foot).height > limit) problems.push(`the footer is ${Math.round(box(foot).height)}px tall, over ${limit}`);
    for (const el of foot.querySelectorAll("*")) {
      if (["right", "end", "center"].includes(getComputedStyle(el).textAlign)) {
        problems.push(`the footer's ${el.getAttribute("class") || el.tagName} is not left-aligned`);
      }
      if (el.closest(".logo")) continue;
      if (parseFloat(getComputedStyle(el).fontSize) > 14.05) problems.push(`the footer's ${el.getAttribute("class") || el.tagName} is over 14px`);
    }
    if (foot.querySelectorAll(".logo").length !== 1) problems.push("the footer has a second logo");
    const legal = foot.querySelector(".foot-legal");
    if (Math.round(box(legal).left) !== 16) problems.push("the footer's legal line is off the left edge");
    // It may wrap: text kept on one line runs past its box on a small phone.
    if (legal.scrollWidth > legal.clientWidth) problems.push(`the footer's legal line is ${legal.scrollWidth}px in ${legal.clientWidth}px`);
    for (const a of foot.querySelectorAll(".foot-col a, .foot-small a")) {
      if (box(a).height < 44) problems.push(`a footer link is ${Math.round(box(a).height)}px tall, under 44: "${a.textContent.trim()}"`);
    }
    for (const list of foot.querySelectorAll(".foot-col ul")) {
      const tops = new Set([...list.querySelectorAll("a")].map((a) => Math.round(box(a).top)));
      if (tops.size > Math.ceil(list.children.length / 2) + 1) problems.push("a footer group's links are one to a line, not inline");
    }
  }
  if (width < 640 && home) {
    // The form's button is full width; the hero's two share the row from 360px
    // (each half of it), and each has the row to itself below.
    for (const button of document.querySelectorAll(".hero-actions .btn, .demo-form button")) {
      if (!visible(button)) continue;
      const room = box(button.parentElement).width;
      const share = button.closest(".hero-actions") && width >= 360 ? (room - 8) / 2 : room;
      if (Math.abs(box(button).width - share) > 1) {
        problems.push(`a button is ${Math.round(box(button).width)}px wide, not ${Math.round(share)}: "${button.textContent.trim()}"`);
      }
    }
  }
  return problems;
}

/**
 * The hero on a phone, on whichever screen is showing: that screen is in the
 * phone frame (the register's), at the left, the same box as every other
 * screen's; the principal's face, down to her shoulders, is under neither the
 * phone nor a card; and the one card, "Fees collected", shows on every screen,
 * clear of the phone and so of every word on it. Pure, like `measureSite`; []
 * on a page with no hero screen.
 */
function heroOnAPhone() {
  const problems = [];
  const slider = document.querySelector(".hero-screen");
  if (!slider) return problems;
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && style.visibility !== "hidden" && style.display !== "none";
  };
  const box = (el) => el.getBoundingClientRect();
  const overlaps = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const name = "the dashboard";
  const frame = slider.querySelector(".browser");
  const f = box(frame);
  const style = getComputedStyle(frame);
  if (style.backgroundColor !== "rgb(20, 61, 140)" || parseFloat(style.borderRadius) < 24) {
    problems.push(`${name}: not in the phone frame`);
  }
  if ([...frame.querySelectorAll(".browser-bar")].some(visible)) problems.push(`${name}: a browser bar on a phone`);
  const shot = box(frame.querySelector("img"));
  if (Math.abs(shot.width / shot.height - 300 / 649) > 0.01) problems.push(`${name}: the screen is not a phone's shape`);
  if (Math.round(f.left) !== Math.round(box(slider).left)) problems.push(`${name}: the phone is not at the left`);

  const photo = box(document.querySelector(".photo-hero"));
  // Her face and shoulders: the top 56% of the photo, but for its outer edges.
  const face = {
    left: photo.left + photo.width * 0.1,
    right: photo.right - photo.width * 0.05,
    top: photo.top,
    bottom: photo.top + photo.height * 0.56,
  };
  if (overlaps(f, face)) problems.push(`${name}: the phone covers the principal's face`);
  const cards = [...document.querySelectorAll(".hero .float-card")].filter(visible);
  if (cards.length !== 1) problems.push(`${name}: ${cards.length} floating cards in the hero on a phone, not 1`);
  for (const card of cards) {
    if (overlaps(box(card), f)) problems.push(`${name}: a floating card covers the screen`);
    if (overlaps(box(card), face)) problems.push(`${name}: a floating card covers the principal's face`);
  }
  return problems;
}

/**
 * The hero at any width, on whichever screen is showing. The frame of that
 * screen covers no words of the page (the headline, the lead, the buttons, the
 * price line, and the slider's controls and name) and not her face, down to her
 * shoulders. The "Fees collected" card shows, and
 * covers neither her face, the frame, nor any of those words. The network's
 * lines never run under a word. Pure, like `measureSite`.
 */
function heroEverywhere() {
  const problems = [];
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && style.visibility !== "hidden" && style.display !== "none";
  };
  const box = (el) => el.getBoundingClientRect();
  const overlaps = (a, b) => a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5;
  const inside = (x, y, r) => x > r.left && x < r.right && y > r.top && y < r.bottom;
  const name = "the dashboard";
  const frame = box(document.querySelector(".hero-screen .browser"));
  const words = [...document.querySelectorAll(".hero-text > *")].filter(visible).map((el) => [el.className || el.tagName.toLowerCase(), box(el)]);
  const photo = box(document.querySelector(".photo-hero"));
  const face = {
    left: photo.left + photo.width * 0.1,
    right: photo.right - photo.width * 0.05,
    top: photo.top,
    bottom: photo.top + photo.height * 0.56,
  };
  for (const [what, r] of words) if (overlaps(frame, r)) problems.push(`${name}: the frame covers ${what}`);
  if (overlaps(frame, face)) problems.push(`${name}: the frame covers her face`);
  const fees = document.querySelector(".float-a");
  if (!visible(fees)) problems.push(`${name}: no "Fees collected" card`);
  else {
    const card = box(fees);
    if (overlaps(card, face)) problems.push(`${name}: the fees card covers her face`);
    if (overlaps(card, frame)) problems.push(`${name}: the fees card covers the screen`);
    for (const [what, r] of words) if (overlaps(card, r)) problems.push(`${name}: the fees card covers ${what}`);
  }
  for (const path of document.querySelectorAll(".hero .n-lines path")) {
    const m = path.getScreenCTM();
    const length = path.getTotalLength();
    for (let at = 0; at <= length; at += 4) {
      const p = path.getPointAtLength(at);
      const x = m.a * p.x + m.c * p.y + m.e;
      const y = m.b * p.x + m.d * p.y + m.f;
      const hit = words.find(([, r]) => inside(x, y, r));
      if (hit) {
        problems.push(`${name}: a line of the network runs under ${hit[0]}`);
        break;
      }
    }
  }
  return problems;
}

/**
 * No heading and no short line ends on a word of its own. Every visible
 * heading, question and paragraph of the page, but for the drawings of the
 * product (`.mini`, `.sheet`, the cards, the slider): its last line holds at
 * least two words, unless it has only one. Pure.
 */
function loneWords() {
  const problems = [];
  const main = document.querySelector("main");
  const all = main.querySelectorAll("h1, h2, h3, summary, p, li");
  for (const el of all) {
    if (el.closest(".mini, .sheet, .float-card, .hero-screen, .bait, .todo, [hidden]")) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || getComputedStyle(el).visibility === "hidden") continue;
    if (el.querySelector("p, li, ul, ol, div")) continue;
    const tops = [];
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      const node = walk.currentNode;
      for (const m of node.textContent.matchAll(/\S+/g)) {
        const range = document.createRange();
        range.setStart(node, m.index);
        range.setEnd(node, m.index + m[0].length);
        const rect = range.getClientRects()[0];
        if (rect) tops.push(Math.round(rect.top));
      }
    }
    if (tops.length < 2) continue;
    const last = Math.max(...tops);
    if (tops.filter((t) => Math.abs(t - last) < 4).length === 1) problems.push(`one word alone on the last line: "${el.textContent.trim().slice(0, 40)}"`);
  }
  return problems;
}

/** Every lazy image in, by scrolling the page through once, then back to the top. */
async function loadEverything(page) {
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += 400) {
      window.scrollTo(0, y);
      await new Promise((done) => setTimeout(done, 30));
    }
    window.scrollTo(0, 0);
    // The tour's pictures wait out of sight along a row, so they are brought
    // in by that row, and the row is put back on its first screen.
    for (const row of document.querySelectorAll(".tour-slides")) {
      for (let k = 1; k < row.children.length; k++) {
        row.scrollTo({ left: row.clientWidth * k, behavior: "instant" });
        await new Promise((done) => setTimeout(done, 30));
      }
      row.scrollTo({ left: 0, behavior: "instant" });
    }
    await Promise.all(
      [...document.images].map((img) => (img.complete ? null : new Promise((done) => img.addEventListener("load", done, { once: true })))),
    );
  });
}

let browser;
const contexts = new Map();

async function signedIn(as) {
  if (contexts.has(as)) return contexts.get(as);
  const context = await browser.newContext({ viewport: { width: WIDTHS[0], height: 800 } });
  // Production is HTTPS, and the fees page names each payment with
  // `crypto.randomUUID()`, which a browser gives only a secure context. The
  // demo is plain HTTP on made-up names, so the one call is supplied here, as
  // the HTTPS browser it stands in for would supply it.
  await context.addInitScript(() => {
    if (typeof crypto.randomUUID !== "function") {
      crypto.randomUUID = () =>
        "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
          (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16),
        );
    }
  });
  await context.route(`${PORTAL}/__specimen__/`, (route) =>
    route.fulfill({ contentType: "text/html", body: readFileSync(join(HERE, "specimen.html")) }),
  );
  if (as) {
    const page = await context.newPage();
    await page.goto(`${PORTAL}/staff-sign-in/`);
    const status = await page.evaluate(
      async ({ identifier, password }) => {
        const { csrf_token: token } = await (await fetch("/api/csrf/")).json();
        const response = await fetch("/api/login/", {
          method: "POST",
          headers: { "content-type": "application/json", "X-CSRFToken": token },
          body: JSON.stringify({ identifier, password }),
        });
        return response.status;
      },
      { identifier: as, password: PASSWORD },
    );
    assert.equal(status, 200, `signing in as ${as}`);
    await page.close();
  }
  contexts.set(as, context);
  return context;
}

/** A sign-up in progress, for the code screen: the form filled in and sent once. */
async function startASignUp(page) {
  await page.goto(`${PORTAL}/signup/`);
  await page.fill("#full_name", "Adaeze Okafor");
  await page.selectOption("#role", { index: 1 });
  await page.fill("#school_name", "Sunrise Test College");
  await page.check('[name="sections"][value="junior"]');
  await page.fill("#email", `screens-${Date.now()}@example.com`);
  await page.fill("#phone", "0803 412 7781");
  await page.fill("#password", "a-long-password-1");
  await page.check("#agree");
  await Promise.all([page.waitForURL("**/signup/code/"), page.click(".btn-primary")]);
}

async function settle(page) {
  await page.waitForLoadState("networkidle");
  // Every page draws from its module after its first fetch; give the last
  // draw a frame to land.
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => setTimeout(done, 50))));
}

async function check(page, width, name, site = false) {
  mkdirSync(join(OUT, String(width)), { recursive: true });
  const siteProblems = site ? await page.evaluate(measureSite, { width }) : [];
  if (site && width < 640) siteProblems.push(...(await page.evaluate(heroOnAPhone)));
  if (site) siteProblems.push(...(await page.evaluate(siteHeader, { width })));
  await page.screenshot({ path: join(OUT, String(width), `${name}.png`), fullPage: true });
  return (
    await page.evaluate(measure, {
      smallOnPurpose: SMALL_ON_PURPOSE,
      phone: width < 640,
      wide: width >= 1024,
      wideTables: WIDE_TABLES,
    })
  )
    .concat(siteProblems)
    .map((problem) => `${width}px ${name}: ${problem}`);
}

before(async () => {
  browser = await chromium.launch({
    args: [
      // The hinting a CI runner has by default and a developer's machine often
      // does not: whole-pixel advances, which is how a font with no `prep`
      // came out 1.6% wider and tipped a table with no width to spare
      // (`tests/test_design.py`, "keeps its prep").
      "--font-render-hinting=full",
      `--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`,
      // The specimen is handed to the browser by this test rather than fetched,
      // so Chromium counts it as a public page asking a loopback server for its
      // stylesheet, and blocks it. Every real page comes from that server.
      "--disable-features=BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessSendPreflights,PrivateNetworkAccessRespectPreflightResults,LocalNetworkAccessChecks",
    ],
  });
});

after(async () => {
  await browser?.close();
});

describe("every page, at every width", () => {
  for (const screen of SCREENS) {
    test(screen.name, async () => {
      const context = await signedIn(screen.as);
      const page = await context.newPage();
      const problems = [];
      try {
        // The public site is photographed finished and still: its motion is
        // the next `describe`'s.
        if (screen.site) await page.emulateMedia({ reducedMotion: "reduce" });
        if (screen.prepare) await screen.prepare(page);
        for (const width of [...WIDTHS, ...(screen.widths || [])]) {
          await page.setViewportSize({ width, height: 800 });
          // A URL that differs from the page's own only by its `#` is a
          // same-document navigation, and `goto` answers it with `null`:
          // leave the page first, so every width loads the screen afresh.
          if (screen.url.includes("#")) await page.goto("about:blank");
          const response = await page.goto(screen.url);
          assert.equal(response.status(), screen.status || 200, `${screen.url} at ${width}px`);
          await settle(page);
          if (screen.site) await loadEverything(page);
          problems.push(...(await check(page, width, screen.name, screen.site)));

          for (const [name, selector, ready] of screen.steps || []) {
            const target = page.locator(selector).first();
            // The previous tap's page can still be drawing from its fetch when
            // `settle()` returns (the fees class did, once, on CI), so give the
            // step's target a moment to arrive before calling it missing. The
            // specimen's menu button never arrives above 1024px, which is why
            // it is only a wait and not the assertion.
            // A school website's menu button is only on a phone, its bar's "More" only wider.
            const narrowOnly = screen.specimen || screen.phoneOnly || screen.wideOnly;
            await target.waitFor({ state: "attached", timeout: narrowOnly ? 1 : 5000 }).catch(() => {});
            if (!(await target.count())) {
              // A drill-down whose first step is not on screen at this width
              // (the specimen's menu button above 1024px, a school website's
              // "More" above a phone's width) has nothing to show.
              if (narrowOnly) continue;
              assert.fail(`${screen.name}: nothing to tap for ${name} (${selector}) at ${width}px`);
            }
            await target.click();
            // A page that follows its own `#` is idle until its fetch starts: say what to wait for.
            if (ready) await page.locator(ready).first().waitFor();
            await settle(page);
            problems.push(...(await check(page, width, name)));
          }
        }
      } finally {
        await page.close();
      }
      assert.deepEqual(problems, []);
    });
  }
});

describe("a student's released score", () => {
  // `seed_ui`'s fixed test code and UI Results' first child's PIN (09a): her own score and
  // the questions she did not get right, at a small Android, a common iPhone and a desk.
  test("the door opens her own score and corrections", async () => {
    const context = await signedIn(null);
    const page = await context.newPage();
    const problems = [];
    try {
      for (const width of [320, 390, 1280]) {
        await page.setViewportSize({ width, height: 800 });
        await page.goto(`${SUNRISE}/test-scores/`);
        await settle(page);
        await page.fill("#code", RESULTS.code);
        await page.fill("#number", RESULTS.number);
        await page.fill("#pin", RESULTS.pin);
        await page.click('[data-form="door"] button[type="submit"]');
        await page.waitForSelector('[data-state="student"]', { timeout: 10_000 });
        await settle(page);
        assert.match(await page.textContent("main"), /out of 10/);
        problems.push(...(await check(page, width, "test-scores-student")));
      }
    } finally {
      await page.close();
    }
    assert.deepEqual(problems, []);
  });
});

describe("send to CA", () => {
  // 8a and 8b on "UI Results": the column and the choice, the preview of every student
  // (which arrives from a fetch after the tap, so each step waits for what it draws),
  // and the confirm. Nothing is sent.
  test("the preview and the confirm", async () => {
    const context = await signedIn("sunrise.principal");
    const page = await context.newPage();
    const problems = [];
    try {
      for (const width of [320, 390, 1280]) {
        await page.setViewportSize({ width, height: 800 });
        await page.goto("about:blank");
        await page.goto(`${SUNRISE}/tests/`);
        await settle(page);
        await page.click('.test-row:has-text("UI Results") a[href^="results/#"]');
        await page.waitForSelector('[data-state="results"]', { timeout: 10_000 });
        await page.click('a[href^="#ca/"]');
        await page.waitForSelector('[data-form="ca-preview"]', { timeout: 10_000 });
        await settle(page);
        problems.push(...(await check(page, width, "test-send-to-ca")));
        // Replace, so the two marks typed by hand for UI Results (`seed_ui`) are shown
        // being replaced, and the confirm asks again for them.
        await page.check('input[name="existing"][value="replace"]');
        await page.click('[data-form="ca-preview"] button[type="submit"]');
        await page.waitForSelector("table.ca-lines", { timeout: 10_000 });
        await settle(page);
        problems.push(...(await check(page, width, "test-send-to-ca-preview")));
        await page.click('[data-action="ask-send"]');
        await page.waitForSelector('[data-form="ca-send"] input[name="confirm_replace"]', { timeout: 10_000 });
        await settle(page);
        problems.push(...(await check(page, width, "test-send-to-ca-confirm")));
      }
    } finally {
      await page.close();
    }
    assert.deepEqual(problems, []);
  });
});

/** Tap `section` in the switcher at Harbour, whose principal works in every one. */
function inSection(section) {
  return async (page) => {
    await page.goto(`${HARBOUR}/home/`);
    await page.click(`.section-switch button[value="${section}"]`);
    await page.waitForSelector(`.section-switch button[value="${section}"][aria-pressed="true"]`);
  };
}

describe("sections on a phone: Home and the menu", () => {
  // docs/sections.md: a secondary-only school is as it always was; a school with every
  // section shows one at a time; a teacher who teaches in one section has no switcher.
  const SECONDARY_ONLY_LINK = "/results/national-ca/";
  const LOOKS = [
    ["secondary-only", "sunrise.principal", SUNRISE, null, { switcher: false, nationalCa: true }],
    ["combined-nursery", "harbour.principal", HARBOUR, "nursery", { switcher: true, nationalCa: false }],
    ["combined-primary", "harbour.principal", HARBOUR, "primary", { switcher: true, nationalCa: false }],
    ["combined-secondary", "harbour.principal", HARBOUR, "secondary", { switcher: true, nationalCa: true }],
    ["combined-all", "harbour.principal", HARBOUR, "all", { switcher: true, nationalCa: true }],
    ["primary-teacher", "harbour.uiprimary", HARBOUR, null, { switcher: false, nationalCa: false }],
  ];
  for (const [name, who, school, section, expected] of LOOKS) {
    test(name, async () => {
      const context = await signedIn(who);
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width: 360, height: 800 });
        if (section) await inSection(section)(page);
        await page.goto(`${school}/home/`);
        await settle(page);
        mkdirSync(join(OUT, "360"), { recursive: true });
        await page.screenshot({ path: join(OUT, "360", `sections-home-${name}.png`), fullPage: true });
        assert.equal((await page.locator(".section-switch").count()) > 0, expected.switcher, "the switcher");
        const short = await page.locator(".section-switch button").evaluateAll((all) =>
          all.filter((b) => b.getBoundingClientRect().height < 44).map((b) => b.textContent),
        );
        assert.deepEqual(short, [], "every button is at least 44px high");
        await page.click(".menu-button");
        await page.waitForFunction(() => document.querySelector("#sidebar").matches(":popover-open"));
        await page.screenshot({ path: join(OUT, "360", `sections-menu-${name}.png`) });
        const links = await page.locator("#sidebar a").evaluateAll((all) => all.map((a) => new URL(a.href).pathname));
        assert.equal(links.includes(SECONDARY_ONLY_LINK), expected.nationalCa, links.join(" "));
      } finally {
        await page.close();
      }
    });
  }
});

describe("the phone menu", () => {
  // The principal has the longest menu, and a phone held sideways is the
  // shortest screen a staff room has. Sign out sits at the menu's foot on
  // both, with nothing to scroll to reach it: the links above it scroll.
  for (const [width, height] of [[360, 740], [360, 560], [740, 360]]) {
    test(`sign out is on screen when the menu opens at ${width}x${height}`, async () => {
      const context = await signedIn("sunrise.principal");
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height });
        await page.goto(`${SUNRISE}/home/`);
        await settle(page);
        await page.click(".menu-button");
        await page.waitForFunction(() => document.querySelector("#sidebar").matches(":popover-open"));
        mkdirSync(join(OUT, String(width)), { recursive: true });
        await page.screenshot({ path: join(OUT, String(width), `menu-${width}x${height}.png`) });

        const button = page.locator("#sidebar .nav-end button");
        const box = await button.boundingBox();
        assert.ok(box, "no Sign out in the menu");
        assert.ok(box.y >= 0 && box.y + box.height <= height, `Sign out is at ${box.y}px of a ${height}px screen`);
        assert.equal(await button.textContent(), "Sign out");
        // And it is the foot: nothing of the menu below it.
        const foot = await page.evaluate(() => {
          const menu = document.querySelector("#sidebar").getBoundingClientRect();
          const end = document.querySelector("#sidebar .nav-end").getBoundingClientRect();
          return Math.round(menu.bottom - end.bottom);
        });
        assert.ok(foot <= 16, `${foot}px of menu below Sign out`);
      } finally {
        await page.close();
      }
    });
  }
});

describe("a phone's 390px", () => {
  // The four teacher screens that carry the fixed bottom tab bar. Scrolled to
  // the foot, the last control must sit above the bar, and the page's own
  // bottom padding must be the bar's height: a bar over the last button is a
  // button nobody can press.
  const WITH_TAB_BAR = [
    ["register", "/register/", [OPEN_CLASS]],
    ["marking", "/marking/", [PICK_PAPER, PICK_CLASS]],
    ["remarks", "/comments/", []],
    ["timetable", "/timetable/", []],
    ["my timetable", "/timetable/mine/", []],
  ];
  for (const [name, path, steps] of WITH_TAB_BAR) {
    for (const height of [844, 640]) {
      test(`${name}: the last control clears the tab bar on a ${height}px screen`, async () => {
        const context = await signedIn("sunrise.teacher");
        const page = await context.newPage();
        try {
          await page.setViewportSize({ width: 390, height });
          await page.goto(`${SUNRISE}${path}`);
          await settle(page);
          for (const selector of steps) {
            await page.locator(selector).first().click();
            await settle(page);
          }
          const found = await page.evaluate(() => {
            window.scrollTo(0, document.documentElement.scrollHeight);
            const bar = document.querySelector(".tabbar").getBoundingClientRect();
            const content = getComputedStyle(document.querySelector(".content"));
            const controls = [...document.querySelectorAll(".content button, .content a, .content input, .content select")].filter((el) => {
              const box = el.getBoundingClientRect();
              return box.width > 0 && box.height > 0 && getComputedStyle(el).visibility !== "hidden";
            });
            const foot = Math.max(...controls.map((el) => el.getBoundingClientRect().bottom));
            const all = [...document.querySelectorAll(".content *")].filter((el) => el.getBoundingClientRect().height > 0);
            return {
              barTop: bar.top,
              barHeight: bar.height,
              padding: parseFloat(content.paddingBottom),
              foot,
              content: Math.max(...all.map((el) => el.getBoundingClientRect().bottom)),
              controls: controls.length,
            };
          });
          assert.ok(found.controls > 0, `${name}: no control on the page`);
          // The page's foot is the bar's height plus 16px (docs/design.md), so the last item ends 16px above the bar.
          assert.ok(Math.abs(found.padding - (found.barHeight + 16)) <= 1, `${name}: ${found.padding}px of bottom padding under a ${found.barHeight}px bar`);
          assert.ok(found.foot <= found.barTop + 0.5, `${name}: the last control ends at ${found.foot}px, under the bar at ${found.barTop}px`);
          assert.ok(found.content <= found.barTop + 0.5, `${name}: content runs to ${found.content}px, under the bar at ${found.barTop}px`);
        } finally {
          await page.close();
        }
      });
    }
  }

  test("marks entry: every box is one width, right-aligned, with its right edges on one line", async () => {
    const context = await signedIn("sunrise.teacher");
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto(`${SUNRISE}/marking/`);
      await settle(page);
      for (const selector of [PICK_PAPER, PICK_CLASS]) {
        await page.locator(selector).first().click();
        await settle(page);
      }
      await page.waitForSelector(".roster input");
      const boxes = await page.evaluate(() =>
        [...document.querySelectorAll(".roster input")].map((el) => {
          const box = el.getBoundingClientRect();
          return { width: Math.round(box.width * 10) / 10, right: Math.round(box.right * 10) / 10, align: getComputedStyle(el).textAlign };
        }),
      );
      assert.ok(boxes.length > 3, "the sheet has no mark boxes");
      assert.equal(new Set(boxes.map((b) => b.width)).size, 1, `box widths: ${[...new Set(boxes.map((b) => b.width))]}`);
      assert.equal(new Set(boxes.map((b) => b.right)).size, 1, "the right edges do not line up");
      assert.ok(boxes.every((b) => b.align === "right" || b.align === "end"), "a box is not right-aligned");
      // 1, 2 and 3 digits in the same boxes, and the boxes do not move.
      const input = page.locator(".roster input").first();
      const before = await input.boundingBox();
      for (const value of ["7", "70", "100"]) {
        await input.fill(value);
        const box = await input.boundingBox();
        assert.equal(Math.round(box.width * 10), Math.round(before.width * 10), `the box changed width at ${value}`);
        assert.equal(Math.round(box.x * 10), Math.round(before.x * 10), `the box moved at ${value}`);
      }
      await input.fill("");
    } finally {
      await page.close();
    }
  });
});

describe("exam slips: replacing PINs that are already out", () => {
  // A class whose PINs are issued asks before giving everyone new ones, with Cancel first and
  // focused, and says when and by whom they were last issued. At a small Android, a common
  // iPhone and a desk. Runs after the plain screens, because it issues a class's PINs.
  for (const width of [320, 390, 1280]) {
    test(`the confirmation at ${width}px`, async () => {
      const context = await signedIn("sunrise.principal");
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height: 800 });
        await page.goto(`${SUNRISE}/exam-slips/`);
        await settle(page);
        const printed = await page.evaluate(async () => {
          const { csrf_token: token } = await (await fetch("/api/csrf/")).json();
          const overview = await (await fetch("/api/cbt/slips/")).json();
          const group = overview.classes.find((c) => c.students > 0);
          const first = await fetch(`/api/cbt/slips/classes/${group.id}/print/`, {
            method: "POST",
            headers: { "content-type": "application/json", "X-CSRFToken": token },
            body: JSON.stringify({ replace: true }),
          });
          // Without a yes, the server refuses and says why.
          const again = await fetch(`/api/cbt/slips/classes/${group.id}/print/`, {
            method: "POST",
            headers: { "content-type": "application/json", "X-CSRFToken": token },
            body: "{}",
          });
          return { id: group.id, first: first.status, again: again.status };
        });
        assert.ok([200, 409].includes(printed.first), `issuing PINs: ${printed.first}`);
        assert.equal(printed.again, 409, "a second print without a yes is refused");

        await page.goto(`${SUNRISE}/exam-slips/`);
        await settle(page);
        const row = page.locator(`.class-slips[data-class="${printed.id}"]`);
        assert.match(await row.innerText(), /PINs last issued: \d{1,2}\s\w{3}\s\d{4}, \d\d:\d\d by /);
        await row.locator('[data-action="ask-print-class"]').click();
        await settle(page);
        const text = await row.innerText();
        assert.match(text, /This gives all \d+ students new PINs\. Slips already handed out will stop working\./);
        assert.equal(await page.evaluate(() => document.activeElement.textContent), "Cancel", "Cancel has focus");
        assert.deepEqual(await check(page, width, "exam-slips-replace-confirm"), []);
        await page.locator('[data-action="keep"]').first().click();
        assert.equal(await page.locator("[data-confirm]").count(), 0, "Cancel closes it and prints nothing");
      } finally {
        await page.close();
      }
    });
  }
});

describe("keyboard focus and large text on a phone", () => {
  // WCAG 2.4.11: tabbing scrolls a control into view, and the fixed tab bar and
  // the sticky top bar must not be what is in front of it. `html`'s
  // `scroll-padding` is what keeps them clear.
  for (const [who, path] of [
    ["sunrise.admin", "/teaching/"],
    ["sunrise.principal", "/subject-teachers/"],
    ["sunrise.principal", "/exam-slips/"],
    ["sunrise.principal", "/tests/"],
    ["sunrise.admin", "/roll/"],
    ["sunrise.principal", "/home/"],
    ["sunrise.teacher", "/marking/"],
  ]) {
    test(`${path} as ${who}: no focused control is under the tab bar or the top bar`, async () => {
      const context = await signedIn(who);
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width: 375, height: 640 });
        await page.goto(`${SUNRISE}${path}`);
        await settle(page);
        const hidden = [];
        for (let i = 0; i < 40; i++) {
          await page.keyboard.press("Tab");
          const found = await page.evaluate(() => {
            const el = document.activeElement;
            if (!el || el === document.body) return null;
            const box = el.getBoundingClientRect();
            const tabs = document.querySelector(".tabbar");
            const top = document.querySelector(".topbar");
            // The bars' own controls (Menu, the account menu, a tab) are in front by design.
            if ((tabs && tabs.contains(el)) || (top && top.contains(el)) || el.closest("#sidebar")) return null;
            return {
              text: (el.innerText || el.getAttribute("aria-label") || el.tagName).trim().slice(0, 30),
              under: tabs && box.bottom > tabs.getBoundingClientRect().top + 0.5 ? "the tab bar" : top && box.top < top.getBoundingClientRect().bottom - 0.5 && box.bottom > 0 ? "the top bar" : "",
            };
          });
          if (found && found.under) hidden.push(`${found.text} (under ${found.under})`);
        }
        assert.deepEqual(hidden, []);
      } finally {
        await page.close();
      }
    });
  }

  // WCAG 1.4.4 and 1.4.10: a phone set to its largest text (the root font
  // doubled), and a 320px screen, must not make the page scroll sideways, and
  // the account menu has to stay reachable in the top bar.
  for (const [name, as, url, width, large] of [
    ["the principal's home", "sunrise.principal", `${SUNRISE}/home/`, 375, true],
    ["the bursar's home", "sunrise.bursar", `${SUNRISE}/home/`, 375, true],
    ["the teacher's home", "sunrise.teacher", `${SUNRISE}/home/`, 375, true],
    ["results", "sunrise.principal", `${SUNRISE}/results/`, 375, true],
    ["the result checker", null, `${SUNRISE}/check/`, 375, true],
    ["the administrator's setup", "sunrise.admin", `${SUNRISE}/setup/`, 375, true],
    ["the administrator's home", "sunrise.admin", `${SUNRISE}/home/`, 320, false],
    ["the administrator's roll", "sunrise.admin", `${SUNRISE}/roll/`, 320, false],
    ["who teaches what", "sunrise.principal", `${SUNRISE}/subject-teachers/`, 375, true],
    ["who teaches what", "sunrise.principal", `${SUNRISE}/subject-teachers/`, 320, false],
    ["exam slips", "sunrise.principal", `${SUNRISE}/exam-slips/`, 375, true],
    ["exam slips", "sunrise.principal", `${SUNRISE}/exam-slips/`, 320, false],
    ["tests", "sunrise.principal", `${SUNRISE}/tests/`, 375, true],
    ["tests", "sunrise.principal", `${SUNRISE}/tests/`, 320, false],
    ["the exam door", null, `${SUNRISE}/sit/`, 375, true],
    ["the exam door", null, `${SUNRISE}/sit/`, 320, false],
  ]) {
    test(`${name} at ${large ? "200% text" : "a 320px screen"} does not scroll sideways`, async () => {
      const context = await signedIn(as);
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height: 700 });
        await page.goto(url);
        await settle(page);
        if (large) await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
        const found = await page.evaluate(() => {
          const root = document.documentElement;
          const account = document.querySelector(".account > summary");
          return { over: root.scrollWidth - root.clientWidth, account: account ? account.getBoundingClientRect().right - root.clientWidth : 0 };
        });
        assert.ok(found.over <= 0, `${found.over}px past the screen`);
        assert.ok(found.account <= 0.5, `the account menu is ${found.account}px off the screen`);
      } finally {
        await page.close();
      }
    });
  }
});

describe("the dashboard's three stat tiles", () => {
  // Students, Present and To approve each end in a third line (home/dashboard.py,
  // `_third()`). On a small phone three tiles in a row leave about 70px of text
  // each, so the line may wrap onto a second or third line; what it may not do is
  // fall under 15px, spill out of its tile, cut a figure short, or leave the tiles
  // at different heights. Photographed at 320, 360 and 390px (`home-stat-tiles.png`).
  for (const width of [320, 360, 390]) {
    test(`the principal's stat tiles at ${width}px: 15px text, level tiles, nothing cut off`, async () => {
      const context = await signedIn("sunrise.principal");
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height: 800 });
        await page.goto(`${SUNRISE}/home/`);
        await settle(page);
        mkdirSync(join(OUT, String(width)), { recursive: true });
        await page.locator(".kpis").screenshot({ path: join(OUT, String(width), "home-stat-tiles.png") });
        const found = await page.evaluate(() => {
          const tiles = [...document.querySelectorAll(".kpi-stat")];
          const problems = [];
          const tops = new Set(tiles.map((t) => Math.round(t.getBoundingClientRect().top)));
          const heights = new Set(tiles.map((t) => Math.round(t.getBoundingClientRect().height)));
          if (tiles.length !== 3) problems.push(`${tiles.length} stat tiles, not 3`);
          if (tops.size !== 1) problems.push(`the tiles are not in one row (tops ${[...tops]})`);
          if (heights.size !== 1) problems.push(`the tiles are not one height (${[...heights]})`);
          for (const tile of tiles) {
            const name = tile.dataset.tile;
            const third = tile.querySelector(".kpi-third");
            const value = tile.querySelector(".kpi-value");
            if (!third) problems.push(`${name} has no third line`);
            for (const el of [tile.querySelector(".eyebrow"), third, third && third.querySelector("span")]) {
              if (el && parseFloat(getComputedStyle(el).fontSize) < 15) problems.push(`${name}: ${el.className || el.tagName} text under 15px`);
            }
            const box = tile.getBoundingClientRect();
            for (const el of [value, third, tile.querySelector(".eyebrow")]) {
              if (!el) continue;
              if (el.scrollWidth > el.clientWidth + 1) problems.push(`${name}: ${el.className} is cut off`);
              if (el.getBoundingClientRect().right > box.right + 0.5) problems.push(`${name}: ${el.className} spills out of its tile`);
            }
            if (!value.classList.contains("kpi-word") && value.getBoundingClientRect().height > parseFloat(getComputedStyle(value).lineHeight) * 1.5) {
              problems.push(`${name}: the figure wraps`);
            }
            if (/[\u2013\u2014]/.test(tile.innerText) || /^\s*-\s*$/.test(value.textContent)) problems.push(`${name}: a dash in the copy`);
            if (!tile.matches("a[href]")) problems.push(`${name} is not a link`);
            // Two lines from 360px up (three at 320px, where "Last register:" alone is wider
            // than the 75px a tile has: the date is then the third line), and a date is
            // never split ("Fri 6 / Nov").
            const lineHeight = parseFloat(getComputedStyle(third).lineHeight);
            const most = window.innerWidth >= 360 ? 2 : 3;
            if (third.getBoundingClientRect().height > lineHeight * most + 1) problems.push(`${name}: the third line runs to more than ${most} lines`);
            for (const date of third.querySelectorAll(".kpi-date")) {
              if (date.getBoundingClientRect().height > lineHeight * 1.5) problems.push(`${name}: the date is split across lines`);
            }
          }
          const root = document.documentElement;
          if (root.scrollWidth > root.clientWidth) problems.push("the page scrolls sideways");
          return problems;
        });
        assert.deepEqual(found, []);
      } finally {
        await page.close();
      }
    });
  }
});

describe("the fees card's two figures line up", () => {
  // Outstanding and Expected this term sit side by side; "Expected this term" wraps
  // to a second line in a narrow card, and the two figures must still share a row.
  for (const width of [320, 360, 390]) {
    test(`the fee sub-cards' figures are level at ${width}px`, async () => {
      const context = await signedIn("sunrise.principal");
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height: 800 });
        await page.goto(`${SUNRISE}/home/`);
        await settle(page);
        const found = await page.evaluate(() => {
          const tops = (sel) => [...document.querySelectorAll(`.hero-sub ${sel}`)].map((el) => Math.round(el.getBoundingClientRect().top));
          const subs = [...document.querySelectorAll(".hero-sub")].map((el) => Math.round(el.getBoundingClientRect().height));
          return { values: tops(".hero-sub-value"), metas: tops(":is(.hero-sub-metas, .hero-sub > .hero-sub-meta)"), subs };
        });
        assert.equal(new Set(found.values).size, 1, `figures at ${found.values}`);
        assert.equal(new Set(found.metas).size, 1, `notes at ${found.metas}`);
        assert.equal(new Set(found.subs).size, 1, `cards ${found.subs} tall`);
      } finally {
        await page.close();
      }
    });
  }
});

describe("the outstanding card's two lines never overlap", () => {
  for (const width of [320, 360, 390, 1440]) {
    test(`"students owe" and "of which this term" are separate lines at ${width}px`, async () => {
      const context = await signedIn("sunrise.principal");
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height: 900 });
        await page.goto(`${SUNRISE}/home/`);
        await settle(page);
        const found = await page.evaluate(() => {
          const box = (sel) => document.querySelector(`.hero-sub ${sel}`)?.getBoundingClientRect();
          const a = box('[data-line="owing"]');
          const b = box('[data-line="this-term"]');
          return a && b ? { aBottom: a.bottom, bTop: b.top, aTop: a.top, bBottom: b.bottom } : null;
        });
        assert.ok(found, "the outstanding card shows both lines");
        assert.ok(found.bTop >= found.aBottom - 0.5, `the second line starts at ${found.bTop}, the first ends at ${found.aBottom}`);
      } finally {
        await page.close();
      }
    });
  }
});

describe("the school website's Admissions open label shows one dot", () => {
  test("the hero pill draws a single dot", async () => {
    const context = await browser.newContext();
    const page = await context.newPage();
    try {
      await page.goto(`${HARBOUR}/`);
      const dots = await page.evaluate(() => {
        const pill = document.querySelector(".hero .pill");
        if (!pill) return null;
        const before = getComputedStyle(pill, "::before").content;
        return pill.querySelectorAll(".pill-dot").length + (before && before !== "none" && before !== "normal" ? 1 : 0);
      });
      assert.ok(dots === null || dots === 1, `${dots} dots`);
    } finally {
      await context.close();
    }
  });
});

describe("the top bar is one row", () => {
  // The phone's top bar never wraps: the menu button, the logo and the account
  // menu share one row at every width from 320, and at the reader's own text
  // size doubled too, with the account menu at its right-hand end. A setup chip
  // shrinks to "4 of 8" first, then the wordmark (or the school's name) goes and
  // the mark (or the crest) stays. Every
  // role is measured as it is served, and again with the administrator's chip
  // put in (the demo's school may have finished its setup, which takes it away).
  const CHIP =
    '<a class="setup-chip" href="/start/" aria-label="Setup: 4 of 8 steps done. Open Start here"><svg class="icon" aria-hidden="true"><use href="#i-flag"/></svg><span class="chip-full">Setup 4 of 8</span><span class="chip-short" aria-hidden="true">4 of 8</span></a>';
  const ROLES = [
    ["the administrator", "sunrise.admin"],
    ["the principal", "sunrise.principal"],
    ["the bursar", "sunrise.bursar"],
    ["the teacher", "sunrise.teacher"],
  ];
  for (const [role, as] of ROLES) {
    for (const withChip of [false, true]) {
      test(`${role}'s top bar is one row at 320 to 414px and at 200% text${withChip ? ", with the setup chip" : ""}`, async () => {
        const context = await signedIn(as);
        const page = await context.newPage();
        try {
          await page.setViewportSize({ width: 360, height: 700 });
          await page.goto(`${SUNRISE}/home/`);
          await settle(page);
          if (withChip) {
            await page.evaluate((chip) => {
              if (document.querySelector(".topbar .setup-chip")) return;
              document.querySelector(".topbar .account").insertAdjacentHTML("beforebegin", chip);
            }, CHIP);
          }
          for (const large of [false, true]) {
            await page.addStyleTag({ content: `html { font-size: ${large ? "200%" : "100%"} !important; }` });
            for (const width of [320, 360, 375, 390, 414]) {
              await page.setViewportSize({ width, height: 700 });
              const found = await page.evaluate(() => {
                const bar = document.querySelector(".topbar").getBoundingClientRect();
                const shown = [...document.querySelectorAll(".topbar > *")]
                  .filter((el) => el.getClientRects().length && el.getBoundingClientRect().height > 0)
                  .map((el) => ({ cls: String(el.className), ...el.getBoundingClientRect().toJSON() }));
                const account = shown.find((box) => box.cls.includes("account"));
                // The words beside the mark: Classnode's wordmark, or the school's
                // name on its own host. Hidden, they stay the link's name for a
                // screen reader, drawn 1px wide.
                const words = document.querySelector(".topbar-logo :is(.logo-word, .logo-name)");
                return {
                  barHeight: bar.height,
                  boxes: shown.map((box) => [box.cls, Math.round(box.top), Math.round(box.bottom)]),
                  accountRight: account ? account.right : null,
                  viewport: document.documentElement.clientWidth,
                  over: document.querySelector(".topbar").scrollWidth - document.querySelector(".topbar").clientWidth,
                  chip: [...document.querySelectorAll(".setup-chip span")].find((el) => el.getClientRects().length)?.textContent ?? null,
                  wordmark: words ? words.getBoundingClientRect().width > 1 : false,
                  school: !!document.querySelector(".topbar-logo .logo-name"),
                };
              });
              const where = `${role} at ${width}px${large ? " and 200% text" : ""}${withChip ? " with the chip" : ""}`;
              const boxes = JSON.stringify(found.boxes);
              // 72px is one line of the name; at 200% text the school's short name wraps to two lines
              // by design (docs/design.md), which is 93px. Every box must still share one row, below.
              const tall = large && found.school ? 100 : 72;
              assert.ok(found.barHeight <= tall, `${where}: the top bar is ${found.barHeight}px tall ${boxes}`);
              const rowTop = Math.min(...found.boxes.map((box) => box[1]));
              for (const [cls, top] of found.boxes) assert.ok(top < rowTop + 20, `${where}: ${cls} is on a second row ${boxes}`);
              assert.ok(found.accountRight !== null, `${where}: no account menu`);
              assert.ok(found.accountRight <= found.viewport + 0.5, `${where}: the account menu is off the screen`);
              assert.ok(found.accountRight >= found.viewport - 40, `${where}: the account menu is not at the right end`);
              assert.ok(found.over <= 0, `${where}: the bar is ${found.over}px wider than itself`);
              if (withChip && !large) {
                // The administrator's own chip may show another count than the injected one.
                if (width <= 375) assert.match(found.chip, /^\d+ of \d+$/, `${where}: the chip shrinks first`);
                if (width >= 390) assert.match(found.chip, /^Setup \d+ of \d+$/, `${where}: the chip has room`);
                if (width >= 360) assert.ok(found.wordmark, `${where}: the wordmark stays until the chip has shrunk`);
              }
              // Classnode's wordmark goes when the row is short of room; a school's short name never does:
              // it wraps to two lines at 320 and at 200% text (docs/design.md), inside the bar's 72px.
              if ((width === 320 || large) && found.school) assert.ok(found.wordmark, `${where}: the school's name is hidden`);
              else if (width === 320 || large) assert.ok(!found.wordmark, `${where}: only the mark is left`);
            }
          }
        } finally {
          await page.close();
        }
      });
    }
  }
});

describe("the roll import's preview", () => {
  // A file is chosen, not tapped, so the drill-down above cannot reach the
  // preview. One good row and one with three problems, checked and never
  // admitted: the demo's roll is the same after this test as before it.
  const FILE = [
    "Full name,Class group,Reference,Username,Guardian name,Guardian contact",
    "Adaeze Okonkwo-Bamidele,JSS 1A,SD/2026/9001,,Mrs Chinwe Okonkwo-Bamidele,08031234567",
    ",JSS 9Z,SD/2026/9001,,Mr Eze,not a number",
  ].join("\r\n");

  test("roll-import-preview", async () => {
    const context = await signedIn("sunrise.admin");
    const page = await context.newPage();
    const problems = [];
    try {
      for (const width of WIDTHS) {
        await page.setViewportSize({ width, height: 800 });
        await page.goto(`${SUNRISE}/roll/import/`);
        await settle(page);
        await page.setInputFiles("#file", { name: "jss1.csv", mimeType: "text/csv", buffer: Buffer.from(FILE) });
        await page.click('[data-form="check"] button[type="submit"]');
        await page.waitForSelector('[data-state="preview"]');
        await settle(page);
        assert.equal(await page.locator('[data-action="admit"]').count(), 0, "a file with problems offered to admit");
        assert.equal(await page.locator("tr.to-fix").count(), 1);
        problems.push(...(await check(page, width, "roll-import-preview")));
      }
    } finally {
      await page.close();
    }
    assert.deepEqual(problems, []);
  });
});

describe("the homepage's sizes", () => {
  // The owner's sizing rules, measured finished and still on a 360 x 800 and a
  // 375 x 812 phone and a 1280 x 800 desk: the hero at most 30px at 360px, 30 to
  // 36px on a phone and 48 to 56px on a desk, with a line height about 1.1;
  // section headlines at most 24px at 360px, 24 to 28px on a phone and 32 to
  // 40px on a desk; other headings at most 28px and 40px; body copy 15 to 16px
  // and 16 to 17px; small labels 13 to 14px; buttons 44 to 48px tall with 15 to
  // 16px words and 8 to 10px corners, the hero's two 44px and side by side on a
  // phone from 360px; sections 48 to 64px and 80 to 112px top and bottom; cards
  // 16 to 20px in on a phone and 20 to 24px on a desk, 12 to 16px round; content
  // at most 1200px wide; two font weights a section at most; no long centred
  // paragraph; and the phone's first screen holding the headline, its subline,
  // the main button and the top of the screens.
  for (const [width, height, phone] of [[360, 800, true], [375, 812, true], [1280, 800, false]]) {
    test(`at ${width} x ${height}`, async () => {
      const context = await browser.newContext({ viewport: { width, height }, reducedMotion: "reduce" });
      const page = await context.newPage();
      try {
        await page.goto(`${SITE}/`);
        await page.waitForLoadState("networkidle");
        // The deferred screens in, so the first screen is the one a visitor keeps.
        await page.waitForTimeout(2000);
        const problems = await page.evaluate(([phone, width]) => {
          const found = [];
          const visible = (el) => {
            const box = el.getBoundingClientRect();
            const style = getComputedStyle(el);
            return box.width > 0 && box.height > 0 && style.display !== "none" && style.visibility !== "hidden";
          };
          const size = (el) => parseFloat(getComputedStyle(el).fontSize);
          const within = (what, value, low, high) => {
            if (value < low - 0.5 || value > high + 0.5) found.push(`${what} is ${Math.round(value * 10) / 10}px, not ${low} to ${high}`);
          };
          const main = document.querySelector("main");
          const h1 = main.querySelector("h1");
          within("the hero headline", size(h1), ...(width === 360 ? [28, 30] : phone ? [30, 36] : [48, 56]));
          within("the hero's line height x 10", (parseFloat(getComputedStyle(h1).lineHeight) / size(h1)) * 10, 10.5, 11.5);
          for (const h of main.querySelectorAll("h2")) {
            if (visible(h)) within(`the headline "${h.textContent.trim().slice(0, 24)}"`, size(h), ...(width === 360 ? [22, 24] : phone ? [24, 28] : [32, 40]));
          }
          for (const h of main.querySelectorAll("h3")) {
            if (visible(h)) within(`"${h.textContent.trim().slice(0, 24)}"`, size(h), 0, phone ? 28 : 40);
          }
          const copy = [...main.querySelectorAll("p, li, summary, label")].filter(
            (el) => visible(el) && !el.closest(".mini, .float-card, .sheet, .eyebrow, .bait"),
          );
          for (const el of copy) within(`body copy "${el.textContent.trim().slice(0, 24)}"`, size(el), ...(phone ? [15, 16] : [16, 17]));
          const labels = ".eyebrow, .chip, .mark, .fc-label, .fc-of, .sheet-title, .sheet-label, .sheet-who dt, .sheet-grid thead th, .tile";
          for (const el of main.querySelectorAll(labels)) {
            if (visible(el)) within(`the label "${el.textContent.trim().slice(0, 18)}"`, size(el), 13, 14);
          }
          for (const b of document.querySelectorAll(".btn, button")) {
            if (!visible(b)) continue;
            const what = `the button "${b.textContent.trim().slice(0, 18)}"`;
            within(`${what}'s height`, b.getBoundingClientRect().height, 44, 48);
            within(`${what}'s words`, size(b), 15, 16);
            within(`${what}'s corners`, parseFloat(getComputedStyle(b).borderTopLeftRadius), 8, 10);
          }
          for (const c of main.querySelectorAll(".step, .price-band, .included, .demo-card")) {
            const style = getComputedStyle(c);
            for (const side of ["paddingTop", "paddingRight", "paddingBottom", "paddingLeft"]) {
              within(`the card .${c.classList[0]} ${side}`, parseFloat(style[side]), ...(phone ? [16, 20] : [20, 24]));
            }
          }
          for (const c of main.querySelectorAll(".step, .price-card, .demo-card, .faq-list")) {
            within(`the card .${c.classList[0]}'s corners`, parseFloat(getComputedStyle(c).borderTopLeftRadius), 12, 16);
          }
          for (const s of main.querySelectorAll(".hero, .feature-row, .section, .cta")) {
            const weights = new Set();
            const walk = document.createTreeWalker(s, NodeFilter.SHOW_TEXT);
            while (walk.nextNode()) {
              const el = walk.currentNode.parentElement;
              if (walk.currentNode.textContent.trim() && visible(el)) weights.add(getComputedStyle(el).fontWeight);
            }
            if (weights.size > 2) found.push(`.${s.classList[0]} uses ${weights.size} font weights`);
          }
          for (const p of main.querySelectorAll("p, li")) {
            if (visible(p) && getComputedStyle(p).textAlign === "center" && p.textContent.trim().length > 90) {
              found.push(`a long centred paragraph: "${p.textContent.trim().slice(0, 24)}"`);
            }
          }
          for (const s of main.querySelectorAll(".section, .cta, .feature-row")) {
            const style = getComputedStyle(s);
            for (const side of ["paddingTop", "paddingBottom"]) {
              within(`${s.className.split(" ").slice(0, 2).join(".")} ${side}`, parseFloat(style[side]), ...(phone ? [48, 64] : [80, 112]));
            }
          }
          for (const w of document.querySelectorAll(".wrap")) {
            if (visible(w) && w.getBoundingClientRect().width > 1200.5) found.push(`a .wrap is ${Math.round(w.getBoundingClientRect().width)}px wide`);
          }
          if (document.documentElement.scrollWidth > innerWidth) found.push(`scrolls sideways: ${document.documentElement.scrollWidth}px`);
          if (phone) {
            const [book, pricing] = [...document.querySelectorAll(".hero-actions .btn")].map((b) => b.getBoundingClientRect());
            if (Math.abs(book.top - pricing.top) > 1) found.push("the hero's two buttons are not side by side");
            for (const b of [book, pricing]) within("a hero button's height", b.height, 44, 44);
            for (const [what, sel] of [["the headline", ".hero h1"], ["the subline", ".hero-lead"], ["the main button", ".hero-actions .btn"]]) {
              if (document.querySelector(sel).getBoundingClientRect().bottom > innerHeight) found.push(`${what} is below the first screen`);
            }
            const screens = document.querySelector(".hero-screen").getBoundingClientRect().top;
            if (screens > innerHeight - 96) found.push(`the screens start at ${Math.round(screens)}px, under 96px of them on the first screen`);
          }
          return found;
        }, [phone, width]);
        mkdirSync(join(OUT, String(width)), { recursive: true });
        await page.screenshot({ path: join(OUT, String(width), "homepage-first-screen.png") });
        assert.deepEqual(problems, []);
      } finally {
        await context.close();
      }
    });
  }
});

describe("the hero at every width", () => {
  // The hero's screen, held to `heroEverywhere`, and the whole
  // page to `loneWords`, from the smallest phone to a wide desk.
  for (const width of [320, 360, 375, 414, 640, 768, 900, 1024, 1280, 1920]) {
    test(`the hero at ${width}px`, async () => {
      const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: "reduce" });
      const page = await context.newPage();
      try {
        await page.goto(`${SITE}/`);
        await page.waitForLoadState("networkidle");
        await page.waitForTimeout(1500); // the deferred screens in
        const problems = [];
        problems.push(...(await page.evaluate(heroEverywhere)));
        problems.push(...(await page.evaluate(loneWords)));
        if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) problems.push("the page scrolls sideways");
        assert.deepEqual(problems, []);
      } finally {
        await context.close();
      }
    });
  }
});

describe("the hero on a phone", () => {
  // The hero's screen, held to `heroOnAPhone`: in a
  // phone frame, her face clear, the fees card on every screen and
  // clear of the phone. From 640px the desk keeps its frames.
  for (const width of [320, 375, 414]) {
    test(`the hero at ${width}px`, async () => {
      const context = await browser.newContext({ viewport: { width, height: 812 }, reducedMotion: "reduce" });
      const page = await context.newPage();
      try {
        await page.goto(`${SITE}/`);
        await page.waitForLoadState("networkidle");
        const problems = [];
        problems.push(...(await page.evaluate(heroOnAPhone)));
        assert.deepEqual(problems, []);
      } finally {
        await context.close();
      }
    });
  }

  for (const width of [640, 768]) {
    test(`the desk's frames from ${width}px`, async () => {
      const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: "reduce" });
      const page = await context.newPage();
      try {
        await page.goto(`${SITE}/`);
        const bars = await page.evaluate(() =>
          [...document.querySelectorAll(".hero-screen")].map((s) => {
            const bar = s.querySelector(".browser-bar");
            return bar ? getComputedStyle(bar).display !== "none" : "phone";
          }),
        );
        assert.deepEqual(bars, [true]);
      } finally {
        await context.close();
      }
    });
  }
});

describe("the tour at 320, 390 and 1280px", () => {
  // Laid out, not moving (reduced motion): tabs 44px or more, no text under
  // 15px, nothing off the side of the page, the tabs a scrolling row on a
  // phone with the chosen one in view, the words beside the phone on a desk and
  // below it on a phone.
  for (const width of [320, 390, 1280]) {
    test(`at ${width}px`, async () => {
      const phone = width < 640;
      const context = await browser.newContext({ viewport: { width, height: phone ? 844 : 800 }, reducedMotion: "reduce" });
      const page = await context.newPage();
      try {
        await page.goto(`${SITE}/`);
        await page.waitForLoadState("networkidle");
        await page.evaluate(() => document.querySelector("#tour").scrollIntoView());
        await page.click("#tour-tab-website");
        await page.waitForTimeout(400);
        const found = await page.evaluate((phone) => {
          const found = [];
          const box = (el) => el.getBoundingClientRect();
          const tabs = [...document.querySelectorAll(".tour-tab")];
          const row = box(document.querySelector(".tour-tabs"));
          for (const t of tabs) {
            if (box(t).height < 44 || box(t).width < 44) found.push(`the tab "${t.textContent}" is under 44px`);
          }
          const chosen = box(tabs[4]);
          if (chosen.left < row.left - 1 || chosen.right > row.right + 1) found.push("the chosen tab is not scrolled into view");
          if (phone && document.querySelector(".tour-tabs").scrollWidth <= row.width) found.push("the tabs do not scroll on a phone");
          for (const el of document.querySelectorAll("#tour h2, #tour h3, #tour p, #tour button")) {
            if (el.closest("[inert]") || !box(el).width) continue;
            if (parseFloat(getComputedStyle(el).fontSize) < 15) found.push(`"${el.textContent.slice(0, 20)}" is under 15px`);
            if (el.matches("p, h3") && getComputedStyle(el).color !== "rgb(14, 23, 38)") found.push(`"${el.textContent.slice(0, 20)}" is not full ink`);
          }
          const slide = document.querySelector("#tour-website");
          const copy = box(slide.querySelector(".tour-copy"));
          const img = box(slide.querySelector("img"));
          if (phone ? copy.top < img.bottom - 1 : copy.right > img.left + 1) found.push(phone ? "the words are not below the phone" : "the words are not beside the phone");
          if (document.documentElement.scrollWidth > innerWidth) found.push(`scrolls sideways: ${document.documentElement.scrollWidth}px`);
          return found;
        }, phone);
        mkdirSync(join(OUT, String(width)), { recursive: true });
        await page.locator("#tour").screenshot({ path: join(OUT, String(width), "homepage-tour.png") });
        assert.deepEqual(found, []);
      } finally {
        await context.close();
      }
    });
  }
});

describe("the homepage's motion", () => {
  // The tour runs on `requestAnimationFrame` and `setTimeout`, so the page's
  // clock is Playwright's here and three seconds pass when the test says so.
  // The network, the floating cards, the dot grids and the fade and rise are
  // CSS, on the browser's own clock, and are read from `getAnimations()`.
  const current = (page) =>
    page.evaluate(() => [...document.querySelectorAll(".tour-tab")].findIndex((t) => t.getAttribute("aria-selected") === "true"));
  const filled = (page, n) =>
    page.evaluate((k) => {
      const m = getComputedStyle(document.querySelectorAll(".tour-line b")[k]).transform;
      return m === "none" ? 0 : Number(m.slice(7, -1).split(",")[0]);
    }, n);
  const hint = (page) => page.locator("[data-hint]").textContent();
  const tab = (page, n) => page.locator(".tour-tab").nth(n);

  async function open(options = {}) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, ...options });
    const page = await context.newPage();
    return { context, page };
  }

  async function at(page, { toTour = true } = {}) {
    // Paused before the page exists, so no timer of the page's runs until the
    // test moves the clock.
    await page.clock.install({ time: new Date("2026-10-05T08:00:00Z") });
    await page.clock.pauseAt(new Date("2026-10-05T08:00:01Z"));
    await page.goto(`${SITE}/`);
    await page.waitForLoadState("networkidle");
    if (toTour) await toTourOnScreen(page);
  }

  // The tour waits while it is off screen, so it starts once it has been scrolled to.
  async function toTourOnScreen(page) {
    await page.evaluate(() => document.querySelector("#tour").scrollIntoView());
    await page.mouse.move(5, 5);
    await page.waitForTimeout(300);
  }

  test("the tour is five named tabs and five screens, with no dots and no play button", async () => {
    const { context, page } = await open();
    try {
      await at(page);
      assert.deepEqual(await page.locator('[role="tab"]').allTextContents(), ["Results", "Fees", "Registers", "CBT", "School website"]);
      assert.equal(await page.locator('[role="tablist"]').getAttribute("aria-label"), "Classnode features");
      assert.equal(await page.locator('[role="tabpanel"]').count(), 5);
      assert.deepEqual(await page.locator('[role="tab"]').evaluateAll((ts) => ts.map((t) => t.tabIndex)), [0, -1, -1, -1, -1]);
      assert.equal(await page.locator('[role="tabpanel"]:not([inert])').count(), 1);
      assert.equal(await page.locator('[data-go], [data-pause], .slider-dots, .slider-pause').count(), 0);
      assert.equal(await page.locator(".tour-slide img").count(), 5);
      assert.equal(await page.locator('.tour-slide img[loading="lazy"]').count(), 4);
      assert.equal(await hint(page), "Moves on every 3 seconds. Choose a tab to stop.");
      // The sentence is for a screen reader only: it takes no room on screen.
      assert.deepEqual(await page.locator("[data-hint]").evaluate((el) => {
        const r = el.getBoundingClientRect();
        return [r.width, r.height, getComputedStyle(el).position];
      }), [1, 1, "absolute"]);
      // The line is gold and 3px tall; the current tab is bold One Blue, the others full ink.
      const look = await page.evaluate(() => {
        const css = (el, p) => getComputedStyle(el)[p];
        const tabs = [...document.querySelectorAll(".tour-tab")];
        const line = document.querySelector(".tour-line b");
        return {
          height: css(line.parentElement, "height"),
          gold: css(line, "backgroundColor"),
          on: [css(tabs[0], "color"), css(tabs[0], "fontWeight")],
          off: tabs.slice(1).map((t) => [css(t, "color"), css(t, "opacity")]),
        };
      });
      assert.equal(look.height, "3px");
      assert.equal(look.gold, "rgb(201, 162, 74)");
      assert.deepEqual(look.on, ["rgb(20, 61, 140)", "700"]);
      for (const [colour, opacity] of look.off) assert.deepEqual([colour, opacity], ["rgb(14, 23, 38)", "1"]);
    } finally {
      await context.close();
    }
  });

  test("the tour moves every 3 seconds, a gold line filling under its tab, and loops", async () => {
    const { context, page } = await open();
    try {
      await at(page);
      assert.equal(await current(page), 0);
      await page.clock.runFor(1500);
      const half = await filled(page, 0);
      assert.ok(half > 0.4 && half < 0.6, `the line is ${half} of the way after 1.5s`);
      await page.clock.runFor(1400);
      assert.equal(await current(page), 0, "moved before 3 seconds");
      await page.clock.runFor(200);
      assert.equal(await current(page), 1);
      assert.equal(await filled(page, 0), 0, "the old tab's line is not cleared");
      for (const next of [2, 3, 4, 0]) {
        await page.clock.runFor(3050);
        assert.equal(await current(page), next);
      }
      assert.equal(await page.locator('[role="tabpanel"]:not([inert])').count(), 1);
    } finally {
      await context.close();
    }
  });

  test("a tab shows its screen and stops the tour for the visit", async () => {
    const { context, page } = await open();
    try {
      await at(page);
      await tab(page, 3).click();
      assert.equal(await current(page), 3);
      assert.equal(await page.locator("#tour-cbt").evaluate((el) => el.inert), false);
      assert.equal(await page.locator("#tour-cbt h3").textContent(), "Tests that survive bad network");
      assert.equal(await hint(page), "Choose a tab to see each screen.");
      await page.mouse.move(5, 5);
      await page.clock.runFor(20000);
      assert.equal(await current(page), 3, "moved on after a tab was chosen");
      assert.equal(await filled(page, 3), 0, "the line still fills after a tab was chosen");
      await tab(page, 0).click();
      assert.equal(await current(page), 0);
    } finally {
      await context.close();
    }
  });

  test("hover or a touch on the screen holds the tour, and letting go carries on", async () => {
    const { context, page } = await open({ hasTouch: true });
    try {
      await at(page);
      await page.clock.runFor(2000);
      await page.hover(".tour-stage");
      await page.clock.runFor(15000);
      assert.equal(await current(page), 0, "moved under the pointer");
      await page.mouse.move(5, 5);
      await page.clock.runFor(900);
      assert.equal(await current(page), 0, "the 2 seconds already spent were lost");
      await page.clock.runFor(300);
      assert.equal(await current(page), 1);
      // A touch holds it while the finger is down and for 2 seconds after.
      await page.dispatchEvent(".tour-stage", "touchstart");
      await page.clock.runFor(10000);
      assert.equal(await current(page), 1, "moved under a finger");
      await page.dispatchEvent(".tour-stage", "touchend");
      await page.clock.runFor(2100);
      assert.equal(await current(page), 1);
      await page.clock.runFor(3100);
      assert.equal(await current(page), 2);
    } finally {
      await context.close();
    }
  });

  test("the tour waits while it is off screen", async () => {
    const { context, page } = await open();
    try {
      await at(page, { toTour: false });
      await page.clock.runFor(20000);
      assert.equal(await current(page), 0, "moved with the tour out of sight");
      await toTourOnScreen(page);
      await page.clock.runFor(3100);
      assert.equal(await current(page), 1);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(300);
      await page.clock.runFor(20000);
      assert.equal(await current(page), 1, "moved after the tour left the screen");
    } finally {
      await context.close();
    }
  });

  test("the arrow keys move between tabs, one tab in the tab order, and stop the tour", async () => {
    const { context, page } = await open();
    try {
      await at(page);
      await tab(page, 0).focus();
      await page.keyboard.press("ArrowRight");
      assert.equal(await current(page), 1);
      assert.equal(await page.evaluate(() => document.activeElement.id), "tour-tab-fees");
      assert.deepEqual(await page.locator('[role="tab"]').evaluateAll((ts) => ts.map((t) => t.tabIndex)), [-1, 0, -1, -1, -1]);
      await page.keyboard.press("ArrowLeft");
      await page.keyboard.press("ArrowLeft");
      assert.equal(await current(page), 4, "left from the first goes to the last");
      await page.keyboard.press("ArrowRight");
      assert.equal(await current(page), 0);
      await page.clock.runFor(20000);
      assert.equal(await current(page), 0, "moved after the keys");
      assert.equal(await hint(page), "Choose a tab to see each screen.");
    } finally {
      await context.close();
    }
  });

  test("swiping the screen changes the tab and stops the tour", async () => {
    const { context, page } = await open({ viewport: { width: 390, height: 800 }, hasTouch: true });
    try {
      await at(page);
      await page.evaluate(() => {
        const row = document.querySelector(".tour-slides");
        row.scrollTo({ left: row.clientWidth * 2, behavior: "instant" });
      });
      await page.waitForTimeout(200);
      await page.clock.runFor(400);
      assert.equal(await current(page), 2);
      assert.equal(await hint(page), "Choose a tab to see each screen.");
      await page.clock.runFor(20000);
      assert.equal(await current(page), 2);
      const snap = await page.locator(".tour-slides").evaluate((el) => getComputedStyle(el).scrollSnapType);
      assert.match(snap, /x mandatory/);
    } finally {
      await context.close();
    }
  });

  test("under reduced motion nothing moves: the first screen, no animation, final figures, tabs still work", async () => {
    const { context, page } = await open({ reducedMotion: "reduce" });
    try {
      await at(page);
      await page.clock.runFor(30000);
      assert.equal(await current(page), 0, "moved under reduced motion");
      assert.equal(await filled(page, 0), 0, "the line fills under reduced motion");
      assert.equal(await hint(page), "Choose a tab to see each screen.");
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      assert.equal(await page.evaluate(() => document.getAnimations().length), 0);
      const figures = await page.evaluate(() => [...document.querySelectorAll("[data-count]")].map((x) => [x.dataset.count, x.textContent]));
      for (const [want, shown] of figures) assert.equal(shown, want);
      const hidden = await page.evaluate(() =>
        [...document.querySelectorAll(".reveal, .n-dots circle")].filter((el) => getComputedStyle(el).opacity !== "1").length,
      );
      assert.equal(hidden, 0, "something is left undrawn");
      await toTourOnScreen(page);
      await tab(page, 2).click();
      assert.equal(await current(page), 2);
      assert.equal(await page.locator("#tour-registers h3").textContent(), "Morning register in seconds");
    } finally {
      await context.close();
    }
  });

  // The report sheet: empty when it arrives, row by row as the page scrolls,
  // complete with every total counted and every grade stamped by the end, on
  // a desk (pinned) and a phone (rising up the screen).
  for (const [width, height] of [[1280, 800], [390, 800]]) {
    test(`the report sheet fills in as the page scrolls, at ${width}px`, async () => {
      const { context, page } = await open({ viewport: { width, height } });
      try {
        await page.goto(`${SITE}/`);
        await page.waitForLoadState("networkidle");
        // The deferred screens land first, so the page below the hero has stopped moving.
        await page.waitForTimeout(2000);
        const state = () =>
          page.evaluate(() => {
            const cells = [...document.querySelectorAll(".sheet .ink, .sheet .stamp")];
            const counted = [...document.querySelectorAll(".sheet .ink-sum, .sheet .ink-total")].map((x) =>
              getComputedStyle(x).getPropertyValue("--n").trim() === x.textContent.trim(),
            );
            return { shown: cells.filter((x) => getComputedStyle(x).opacity === "1").length, all: cells.length, counted };
          });
        const scrollTo = (y) => page.evaluate((top) => window.scrollTo({ top, behavior: "instant" }), y);
        const { top, size } = await page.evaluate(() => {
          const el = document.querySelector(innerWidth >= 900 ? ".sheet-row" : ".sheet");
          return { top: el.getBoundingClientRect().top + scrollY, size: el.offsetHeight };
        });
        await scrollTo(top - height);
        await page.waitForTimeout(100);
        const before = await state();
        assert.equal(before.shown, 0, "the sheet is filled before it arrives");
        const middle = width >= 900 ? top + (size - height) * 0.45 : top - height + (size + height) * 0.45;
        await scrollTo(middle);
        await page.waitForTimeout(100);
        const during = await state();
        assert.ok(during.shown > 0 && during.shown < during.all, `${during.shown} of ${during.all} filled halfway`);
        await scrollTo(top + size);
        await page.waitForTimeout(100);
        const after = await state();
        assert.equal(after.shown, after.all, "the sheet is not complete at the end");
        assert.deepEqual(after.counted, after.counted.map(() => true), "a total stopped short");
      } finally {
        await context.close();
      }
    });
  }

  test("under reduced motion the report sheet is complete and does not move", async () => {
    const { context, page } = await open({ reducedMotion: "reduce" });
    try {
      await page.goto(`${SITE}/`);
      await page.locator(".sheet").scrollIntoViewIfNeeded();
      const still = await page.evaluate(() =>
        [...document.querySelectorAll(".sheet .ink, .sheet .stamp")].every(
          (x) => getComputedStyle(x).opacity === "1" && getComputedStyle(x).color !== "rgba(0, 0, 0, 0)",
        ),
      );
      assert.ok(still, "something on the sheet is left undrawn");
      assert.equal(await page.evaluate(() => document.querySelector(".sheet-row").offsetHeight < innerHeight * 2), true, "the sheet is pinned");
    } finally {
      await context.close();
    }
  });

  for (const width of [1280, 360]) {
    test(`only the floating cards, the network's dots and the dot grids loop, at ${width}px`, async () => {
      const { context, page } = await open({ viewport: { width, height: 800 } });
      try {
        await page.goto(`${SITE}/`);
        await page.waitForLoadState("networkidle");
        const LOOPS = new Set(["float", "breathe", "drift"]);
        const kinds = new Set();
        for (let y = 0; y < (await page.evaluate(() => document.body.scrollHeight)); y += 300) {
          await page.evaluate((top) => window.scrollTo(0, top), y);
          await page.waitForTimeout(60);
          for (const a of await page.evaluate(() =>
            document.getAnimations().map((a) => {
              const t = a.effect.getComputedTiming();
              return {
                name: a.animationName || a.transitionProperty,
                iterations: t.iterations,
                duration: t.duration,
                target: a.effect.target.closest(".nodes, .float-card, .dot-grid, .reveal, .btn, .step, .sheet")
                  ? "ok" : a.effect.target.outerHTML.slice(0, 60),
              };
            }),
          )) {
            assert.equal(a.target, "ok", `something else moves: ${a.target}`);
            if (LOOPS.has(a.name)) assert.equal(a.iterations, Infinity, `${a.name} stops`);
            else assert.equal(a.iterations, 1, `${a.name} repeats`);
            if (a.name === "float") assert.ok(a.duration >= 4000 && a.duration <= 6000, `a card floats over ${a.duration}ms`);
            kinds.add(a.name);
          }
        }
        for (const name of ["draw", "breathe", "float", "drift", "rise", "write", "add-up", "stamp"]) assert.ok(kinds.has(name), `${name} never ran: ${[...kinds]}`);
        // Every figure counted up to the screens' own figure.
        await page.waitForTimeout(1500);
        const figures = await page.evaluate(() =>
          [...document.querySelectorAll("[data-count]")].filter((x) => x.getClientRects().length).map((x) => [x.dataset.count, x.textContent]),
        );
        assert.ok(figures.length >= 2);
        for (const [want, shown] of figures) assert.equal(Number(shown), Number(want), "a figure stopped short");
      } finally {
        await context.close();
      }
    });
  }
});

describe("signing in at a school's own door", () => {
  // A real browser, because the claim is about what a browser does with the
  // cookie: one with no `Domain` goes back to Sunrise's host and to no other.
  // The test client in `accounts/tests/test_school_door.py` keeps one jar for
  // every host and cannot show this half.
  test("Sunrise's teacher lands on Sunrise's dashboard, and the session stays on Sunrise's host", async () => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await context.newPage();
    try {
      await page.goto(`${SUNRISE}/staff-sign-in/`);
      await settle(page);
      assert.match(await page.locator(".door-name").textContent(), /Sunrise/);
      assert.equal(await page.locator(".door-foot").textContent(), "Powered by Classnode");
      await page.fill("input[name=identifier]", "sunrise.teacher");
      await page.fill("input[name=password]", PASSWORD);
      await Promise.all([page.waitForURL(`${SUNRISE}/home/`), page.locator("button[type=submit]").click()]);
      await settle(page);

      const cookies = await context.cookies();
      const school = cookies.find((c) => c.name.endsWith("school_session"));
      assert.ok(school, `no school session cookie: ${cookies.map((c) => c.name)}`);
      assert.equal(school.domain, new URL(SUNRISE).hostname, "the school's cookie is host-only");
      assert.ok(!cookies.some((c) => c.name === "sessionid"), "no portal session was made");

      // Harbour's host and the portal get no session from it.
      const there = await context.newPage();
      const answer = await there.goto(`${HARBOUR}/api/results/cards/`);
      assert.equal(answer.status(), 401, `Harbour answered ${answer.status()}`);
      const portal = await there.goto(`${PORTAL}/api/results/cards/`);
      assert.equal(portal.status(), 401);
      await there.close();
    } finally {
      await page.close();
      await context.close();
    }
  });

  test("Harbour's teacher is refused at Sunrise's door with the one sentence", async () => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await context.newPage();
    try {
      await page.goto(`${SUNRISE}/staff-sign-in/`);
      await settle(page);
      await page.fill("input[name=identifier]", "harbour.teacher");
      await page.fill("input[name=password]", PASSWORD);
      await page.locator("button[type=submit]").click();
      await page.waitForSelector("[role=alert], .error, .refusal", { timeout: 5000 }).catch(() => {});
      await settle(page);
      assert.equal(new URL(page.url()).pathname, "/staff-sign-in/");
      assert.match(await page.locator("main").textContent(), /do not match an account/);
    } finally {
      await page.close();
      await context.close();
    }
  });
});

describe("the footer's separators", () => {
  // The footer's rows of links wrap on a phone. A "·" belongs between two links
  // on the same line and nowhere else: never first on a line, never last. Each
  // dot is drawn in the gap before its item (`.foot-col li + li::before`, 10px to
  // 6px left of the item) and the row clips everything left of its own edge, so
  // the dot of an item that starts a line is cut off. This measures that: where
  // every dot lands, which items start a line, and that nothing is drawn after
  // an item.
  for (const width of [320, 390, 1280]) {
    for (const path of ["/", "/about/", "/school-management-software-lagos/"]) {
      test(`no line of the footer begins or ends with a separator at ${width}px (${path})`, async () => {
        const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: "reduce" });
        const page = await context.newPage();
        try {
          await page.goto(`${SITE}${path}`);
          await settle(page);
          const { problems, rows } = await page.evaluate(() => {
            const problems = [];
            let rows = 0;
            const lists = document.querySelectorAll(".site-foot .foot-col ul, .site-foot .foot-small");
            for (const ul of lists) {
              const row = ul.getBoundingClientRect();
              const clip = getComputedStyle(ul).clipPath;
              const items = [...ul.children];
              const where = `${ul.closest(".foot-col")?.querySelector("h2")?.textContent || "bottom line"}`;
              items.forEach((li, i) => {
                const box = li.getBoundingClientRect();
                const text = li.textContent.trim();
                if (getComputedStyle(li, "::after").content !== "none" && getComputedStyle(li, "::after").content !== "normal") {
                  problems.push(`${where}: "${text}" has something drawn after it`);
                }
                const before = getComputedStyle(li, "::before");
                const hasDot = before.content !== "none" && before.content !== "normal";
                const startsLine = i === 0 || box.top > items[i - 1].getBoundingClientRect().top + 1;
                if (startsLine) rows += 1;
                if (i === 0 && hasDot) problems.push(`${where}: the first item "${text}" has a separator`);
                if (i === 0 || !hasDot) return;
                const left = box.left + parseFloat(before.left);
                const right = left + parseFloat(before.width);
                if (startsLine) {
                  // Begins a line: its dot must be wholly outside the row, and the row must clip there.
                  if (right > row.left + 0.5) problems.push(`${where}: a line begins with a separator before "${text}"`);
                  if (!/inset\(/.test(clip) || !/\s0(px)?\)$|\s0(px)? *\)/.test(clip)) {
                    problems.push(`${where}: the row does not clip at its left edge (${clip}), so the dot before "${text}" shows`);
                  }
                } else {
                  const previous = items[i - 1].getBoundingClientRect();
                  if (left < previous.right - 0.5 || right > box.left + 0.5) {
                    problems.push(`${where}: the separator before "${text}" is not between it and the item before it`);
                  }
                }
              });
            }
            return { problems, rows };
          });
          assert.deepEqual(problems, []);
          assert.ok(rows >= 3, `only ${rows} rows measured`);
          if (width === 320) {
            const wrapped = await page.evaluate(() => {
              const bottom = [...document.querySelector(".site-foot .foot-small").children].map((li) => Math.round(li.getBoundingClientRect().top));
              return new Set(bottom).size;
            });
            assert.ok(wrapped >= 2, "the bottom line does not wrap at 320px, so this proves nothing there");
          }
          mkdirSync(join(OUT, String(width)), { recursive: true });
          await page.locator(".site-foot").screenshot({
            path: join(OUT, String(width), `footer-separators${path === "/" ? "" : path.replaceAll("/", "-").replace(/-$/, "")}.png`),
          });
        } finally {
          await context.close();
        }
      });
    }
  }
});
