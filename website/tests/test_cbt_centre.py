"""`/cbt-centre-setup/` (`website.cbt_centre`): the page, its search markup, its writing rules and its quote form.

The page answers 200 on the public site and 404 on a school's host and on the portal; has one
h1, a title under 60 characters that starts with the main keyword, a description under 155,
a canonical address on `https://www.`, a share card of its own, a place in the sitemap and links
from the footer and from `/cbt-software-for-schools/`. Its twelve sections are in order, it names
no price, no school, no number of installs and no phone number, every drawing is finished without
its script, and its JSON-LD carries WebPage, BreadcrumbList, FAQPage, Service and LocalBusiness. The quote form validates on the server,
stores each request, emails the inbox, answers a filled honeypot like a success and holds one
address to an hourly limit.
"""

import html
import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse

from website import cbt_centre
from website.models import QuoteRequest
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import BANNED, PORTAL, SITE, SiteSetUp, visible_text, words

PATH = "/cbt-centre-setup/"
SENT = "/cbt-centre-setup/?sent=1#quote"
DASHES = re.compile("[\u2013\u2014]")
CANONICAL = re.compile(r'<link rel="canonical" href="([^"]*)">')
ROOT = Path(__file__).resolve().parents[2]

QUOTE = {
    "school": "Grace Heights College",
    "town": "Ibadan",
    "state": "Oyo",
    "seats": "40",
    "power": "generator",
    "name": "Mrs Adaeze Obi",
    "phone": "0803 555 0100",
    "note": "We have one empty classroom.",
}

#: The twelve sections, as the ids the template gives them, in the order the page draws them.
SECTIONS = ["cc-title", "why-title", "package-title", "requirements-title", "tiers-title", "cost-title",
            "how-title", "maintenance-title", "areas-title", "questions-title", "quote-title", "close-title"]
#: The states the page names, in its order, and the six questions the SEO change added.
STATES = ["Lagos", "Ogun", "Oyo", "Osun", "Ekiti", "Ondo"]
NEW_QUESTIONS = [
    "How much does it cost to set up a CBT centre in Nigeria?",
    "What equipment is needed for a CBT centre?",
    "How do you set up a CBT centre?",
    "Is a CBT center the same as an ICT centre?",
    "Can our school become a JAMB CBT centre?",
    "Do you set up CBT centres outside the South West?",
]


def section(page, name):
    """The HTML of one section, by the id of its <section>."""
    return page.split(f'<section id="{name}"', 1)[1].split("</section>", 1)[0]


def main(page):
    return page.split('<main id="main">', 1)[1].split("</main>", 1)[0]


def graph(page):
    (raw,) = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, flags=re.S)
    return json.loads(raw)["@graph"]


def meta(page, attr, name):
    return re.findall(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)"', page)


@override_settings(QUOTE_REQUESTS_PER_HOUR=3, WHATSAPP_NUMBER="", SITE_PHONE="+2348001234567")
class CentreSetUp(SiteSetUp):
    def page(self, path=PATH, **kwargs):
        response = self.get(path, **kwargs)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()

    def quote(self, data=None, address="10.0.0.1", client=None):
        return (client or self.client).post(
            PATH, data=QUOTE if data is None else data, HTTP_HOST=SITE, REMOTE_ADDR=address
        )


class ThePageTests(CentreSetUp):
    def test_it_is_at_its_address_on_the_public_site(self):
        self.assertEqual(reverse("site-cbt-centre", urlconf=settings.SITE_URLCONF), PATH)
        self.assertEqual(self.get(PATH).status_code, 200)

    def test_it_has_one_h1_with_the_main_keyword_and_the_twelve_sections_in_order(self):
        text = self.page()
        self.assertEqual(re.findall(r"<h1\b[^>]*>(.*?)</h1>", text, flags=re.S), ["CBT and ICT centre setup in Nigeria"])
        self.assertEqual(cbt_centre.H1, "CBT and ICT centre setup in Nigeria")
        ids = re.findall(r'<h[12] id="([a-z-]+)"', main(text))
        self.assertEqual(ids, SECTIONS)

    def test_the_hero_has_both_calls_and_the_page_ends_on_the_two_links(self):
        text = main(self.page())
        self.assertRegex(text, r'<a class="btn btn-lg btn-primary" href="#quote">Request a quote</a>')
        self.assertRegex(text, r'<a class="btn btn-lg btn-outline" href="/cbt-software-for-schools/">See Classnode CBT</a>')
        self.assertIn(cbt_centre.LEAD, words(text))
        self.assertEqual(cbt_centre.LEAD, "Complete CBT labs for secondary schools: computers, solar power, network, exam server, "
                                          "Classnode CBT software and staff training.")
        close = text.split('aria-labelledby="close-title"')[1]
        self.assertIn('href="/tools/cbt-practice/"', close)
        self.assertIn('href="/cbt-software-for-schools/"', close)

    def test_the_phone_has_a_sticky_bar_that_says_request_a_quote(self):
        text = main(self.page())
        self.assertRegex(text, r'<div class="cc-sticky">\s*<a class="btn btn-lg btn-primary" href="#quote">Request a quote</a>\s*</div>')

    def test_the_room_is_drawn_inline_and_described(self):
        text = main(self.page())
        (svg,) = re.findall(r'<svg class="cc-hero-svg"[^>]*>', text)
        self.assertIn('role="img"', svg)
        self.assertEqual(re.search(r'aria-label="([^"]*)"', svg).group(1),
                         "CBT centre setup in Nigeria: school computer lab with solar power, network and exam server")
        # Nine desks, each with a screen and a student, from one drawing; the server carries the mark.
        self.assertEqual(text.count('<use href="#cc-desk"'), 9)
        self.assertEqual(text.count('<symbol id="cc-desk"'), 1)
        self.assertIn('class="cc-mk"', section(self.page().replace('<div class="top-band cc-top">', '<section id="hero"'), "hero"))
        self.assertNotIn("<image", text)
        self.assertNotIn("<img", text)

    def test_the_requirements_are_a_numbered_list_with_a_pin_for_each_on_the_drawing(self):
        part = section(self.page(), "requirements")
        names = re.findall(r"<li data-in><h3>(.*?)</h3>", part)
        self.assertEqual(names, [name for name, _ in cbt_centre.REQUIREMENTS])
        self.assertEqual(len(names), 7)
        self.assertEqual(re.findall(r'<span class="cc-pin" data-n="(\d)"', part), [str(n) for n in range(1, 8)])
        copy = words(part)
        for needle in ("No wireless", "Gigabit switches", "spare switch", "Exam server", "Power backup", "Seating and spacing", "Security"):
            self.assertIn(needle, copy)

    def test_the_six_parts_and_three_tiers_are_drawn(self):
        text = main(self.page())
        self.assertEqual(text.count('<li class="cc-card" data-in'), 6)
        self.assertEqual(len(re.findall(r'<div class="cc-card-art"><svg class="cc-art cc-p-', text)), 6)
        tiers = re.findall(r'<article class="cc-tier[^"]*"[^>]*><h3 id="tier-\d">(.*?)</h3><p class="cc-seats">(.*?)</p>', text)
        self.assertEqual(tiers, [("Basic", "Up to 20 seats"), ("Standard", "21 to 50 seats"), ("Premium", "51 seats and above")])
        self.assertEqual(text.count("Priced for your school"), 3)
        self.assertEqual(text.count('<svg class="cc-seatmap"'), 3)
        # Standard is the one marked, by its border, and with no badge.
        self.assertEqual(re.findall(r'<article class="cc-tier cc-tier-featured"[^>]*><h3 id="tier-\d">(.*?)</h3>', text), ["Standard"])
        self.assertNotRegex(section(text, "tiers").lower(), r"most popular|recommended|best value")

    def test_the_tiers_come_from_the_one_dict(self):
        self.assertEqual(list(cbt_centre.TIERS), ["Basic", "Standard", "Premium"])
        self.assertEqual([t["name"] for t in cbt_centre.tiers()], list(cbt_centre.TIERS))

    def test_five_steps_and_an_open_list_of_questions(self):
        text = main(self.page())
        self.assertEqual(re.findall(r'<li class="cc-step"[^>]*><span class="cc-step-mark">.*?</span><h3>(.*?)</h3>', text, flags=re.S),
                         ["Tell us about your school", "Quote", "Deposit", "Installation", "Training and handover"])
        self.assertNotIn("<details", text)
        self.assertNotIn("<summary", text)
        questions = re.findall(r'<div class="cc-qa"><h3>(.*?)</h3>', text)
        self.assertEqual(len(questions), 13)
        self.assertTrue(all(q.endswith("?") for q in questions))

    def test_the_questions_cover_what_was_asked_for(self):
        questions = " ".join(q for q, _ in cbt_centre.FAQ).lower()
        for needle in ("how long", "nepa", "internal exams", "internet", "computer fails", "towns"):
            self.assertIn(needle, questions)
        asked = [q for q, _ in cbt_centre.FAQ]
        for question in NEW_QUESTIONS:
            self.assertIn(question, asked)

    def test_the_new_answers_say_what_was_asked_and_promise_nothing(self):
        answers = {q: words(str(a)) for q, a in cbt_centre.FAQ}
        ict = answers["Is a CBT center the same as an ICT centre?"]
        self.assertEqual(ict.count("ICT center"), 1)
        jamb = answers["Can our school become a JAMB CBT centre?"]
        self.assertIn("JAMB alone decides", jamb)
        self.assertIn("cannot promise", jamb)
        self.assertIn('href="https://www.jamb.gov.ng/"', str(dict(cbt_centre.FAQ)["Can our school become a JAMB CBT centre?"]))
        outside = answers["Do you set up CBT centres outside the South West?"]
        self.assertEqual(outside, "Yes, on request. Tell us your town in the quote form.")
        self.assertNotRegex(answers["How much does it cost to set up a CBT centre in Nigeria?"], r"\d")

    def test_it_is_dated_and_cites_only_the_exam_bodies_own_sites(self):
        text = main(self.page())
        requirements = section(text, "requirements")
        self.assertIn("Last updated: <time", requirements)
        self.assertIn("Last updated: December 2026", words(requirements))
        official = r"^https://(www\.waecnigeria\.org|neco\.gov\.ng|www\.jamb\.gov\.ng)/$"
        for _, href in cbt_centre.OFFICIAL_SOURCES:
            self.assertRegex(href, official)
        dated = requirements.split('class="cc-src cc-dated')[1].split("</p>")[0]
        self.assertEqual(re.findall(r'href="([^"]+)"', dated), [href for _, href in cbt_centre.OFFICIAL_SOURCES])
        # Every link out of the page goes to one of those three sites, or to WhatsApp.
        for href in re.findall(r'href="(https?://[^"]+)"', text):
            self.assertRegex(href, official)
        # The why section points to WAEC for its updates and states no policy date of its own.
        why = section(text, "why")
        self.assertIn("For the latest WAEC CBT updates, see WAEC Nigeria's official site.", words(why))
        self.assertNotIn("states no WAEC dates", text)
        self.assertEqual(re.findall(r"\b(?:19|20)\d\d\b", words(why)), [])
        self.assertEqual(re.findall(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b",
                                    words(why)), [])

    def test_the_places_come_from_the_one_list_and_only_real_pages_are_linked(self):
        text = self.page()
        part = section(text, "areas")
        self.assertIn(cbt_centre.AREAS_LINE, words(part))
        self.assertEqual(cbt_centre.AREAS_LINE, "We set up CBT and ICT centres for schools across Nigeria, led from Lagos.")
        self.assertEqual(re.findall(r"<dt>(.*?)</dt>", part), [state for state, _ in cbt_centre.AREAS])
        self.assertEqual([state for state, _ in cbt_centre.AREAS], STATES)
        for _, towns in cbt_centre.AREAS:
            for town in towns:
                self.assertIn(town, words(part))
        links = re.findall(r'<a href="(/[^"]*)">([^<]*)</a>', part)
        self.assertEqual(sorted(links), sorted((href, town) for town, href in cbt_centre.TOWN_PAGES.items()))
        for href, _ in links:
            self.assertEqual(self.get(href).status_code, 200, href)
        # The map marks the same six states.
        self.assertEqual(re.findall(r'class="cc-map-state" data-state="([a-z]+)"', part), [s.lower() for s in STATES])


class TheWordsTests(CentreSetUp):
    def text(self):
        return visible_text(self.page())

    def test_the_page_never_says_survey(self):
        """The page promises no site visit: a school sends the form and gets a written quote."""
        pages = {"page": self.page(), "sent": self.page(SENT.split("#")[0])}
        pages["refused"] = self.quote({**QUOTE, "phone": "call me"}).content.decode()
        for name, page in pages.items():
            with self.subTest(page=name):
                self.assertNotRegex(page, re.compile("survey", re.I))
        for text in (cbt_centre.DESCRIPTION, cbt_centre.FORM_INTRO, cbt_centre.SENT_BODY, cbt_centre.PRICE_LINE,
                     *[str(a) for _, a in cbt_centre.FAQ], *[line for _, _, line in cbt_centre.STEPS]):
            self.assertNotIn("survey", text.lower())
        self.assertEqual(cbt_centre.FORM_INTRO, "Tell us about your school. We reply with next steps and your quote.")
        self.assertIn("Request a quote and we price it for your school.", words(section(pages["page"], "cost")))

    def test_no_en_or_em_dash_exclamation_banned_word_or_emoji(self):
        page = self.page()
        text = visible_text(page)
        self.assertNotRegex(page, DASHES)
        self.assertNotIn("!", text)
        for word in BANNED:
            self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)
        self.assertNotRegex(page, "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\uFE0F]")

    def test_a_question_mark_is_only_in_a_question(self):
        without_questions = re.sub(r"<h3>[^<]*[?]</h3>", "", main(self.page()))
        self.assertNotIn("?", visible_text(f"<body>{without_questions}"))

    def test_no_price_no_testimonial_no_count_and_no_school_is_named(self):
        text = main(self.page())
        copy = visible_text(f"<body>{text}")
        self.assertNotIn("\u20a6", copy)
        self.assertNotRegex(copy, r"\bNGN\b|\bN\s?\d{2,3},\d{3}\b")
        for word in ("testimonial", "trusted by", "schools use", "installed in", "installs", "customers", "photo of"):
            self.assertNotIn(word, copy.lower())
        self.assertNotIn("<blockquote", text)
        self.assertNotIn("<img", text)
        self.assertNotRegex(copy, r"\b\d[\d,]*\+? schools\b")

    def test_no_phone_number_is_printed_in_the_page(self):
        text = visible_text(f"<body>{main(self.page())}")
        self.assertNotRegex(text, r"\+?\d[\d ()-]{7,}\d")
        self.assertNotIn("234", text)

    def test_the_site_is_always_written_www_classnode_co(self):
        text = visible_text(f"<body>{main(self.page())}")
        for found in re.findall(r"[\w.-]*classnode\.co\b", text):
            self.assertEqual(found, "www.classnode.co")

    def test_the_copy_sits_on_the_states_asked_for(self):
        text = self.text()
        for place in STATES + ["Ibadan", "Ikeja", "Abeokuta"]:
            self.assertIn(place, text)
        for part in ("Computers", "Solar power and backup", "Local network and exam server",
                     "Classnode CBT software", "Staff training", "Yearly maintenance plan"):
            self.assertIn(part, text)
        for use in ("WAEC", "NECO", "mock", "BECE", "internal exam"):
            self.assertIn(use, text)

    def test_each_keyword_is_used_and_none_is_stuffed(self):
        text = visible_text(f"<body>{main(self.page())}")
        self.assertEqual(text.count("computer lab setup for schools"), 1)
        self.assertIn("computer lab setup for schools", cbt_centre.PACKAGE_INTRO)
        self.assertEqual(text.count("ICT center"), 1)
        self.assertLessEqual(text.lower().count("cbt centre setup"), 8)
        for heading in ("Why schools in Nigeria are setting up CBT centres", "What a complete CBT centre setup includes",
                        "CBT centre requirements and equipment", "CBT centre setup packages by number of seats",
                        "Cost of setting up a CBT centre in Nigeria", "How CBT centre installation works",
                        "CBT centre maintenance plan", "Where we set up CBT centres", "CBT centre setup questions",
                        "Request a CBT centre setup quote", "Try it before you build it."):
            self.assertIn(heading, text)


class TheSearchMarkupTests(CentreSetUp):
    def test_the_title_description_and_canonical(self):
        text = self.page()
        (title,) = re.findall(r"<title>(.*?)</title>", text)
        self.assertEqual(title, "CBT Centre Setup in Nigeria for Schools | Classnode")
        self.assertLess(len(title), 60)
        self.assertTrue(title.lower().startswith("cbt centre setup"))
        (description,) = meta(text, "name", "description")
        self.assertEqual(html.unescape(description),
                         "CBT and ICT centre setup in Nigeria: computers, solar, network, exam server, CBT software and "
                         "training for schools. Request a quote today.")
        self.assertLess(len(html.unescape(description)), 155)
        (canonical,) = CANONICAL.findall(text)
        self.assertEqual(canonical, f"https://{SITE}{PATH}")
        self.assertEqual(meta(text, "name", "robots"), ["index, follow"])

    def test_the_share_card_is_its_own_and_exists(self):
        text = self.page()
        (image,) = meta(text, "property", "og:image")
        # Hashed in production (`site-cbt-centre.<hash>.png`), plain in development.
        self.assertRegex(image, rf"^https://{re.escape(SITE)}/static/website/share/site-cbt-centre(\.[0-9a-f]+)?\.png$")
        self.assertEqual(meta(text, "property", "og:title"), [re.findall(r"<title>(.*?)</title>", text)[0]])
        self.assertEqual(meta(text, "name", "twitter:card"), ["summary_large_image"])
        self.assertTrue((ROOT / "static/website/share/site-cbt-centre.png").exists())

    def test_the_json_ld_has_the_five_nodes_and_no_price(self):
        nodes = {}
        for node in graph(self.page()):
            nodes.setdefault(node["@type"], []).append(node)
        for kind in ("WebPage", "BreadcrumbList", "FAQPage", "Service", "LocalBusiness"):
            self.assertIn(kind, nodes, kind)
        service = nodes["Service"][0]
        self.assertNotIn('"price"', json.dumps(nodes["Service"] + nodes["LocalBusiness"]))
        self.assertEqual(service["url"], f"https://{SITE}{PATH}")
        self.assertEqual(service["serviceType"], "CBT centre setup")
        self.assertEqual(service["alternateName"],
                         ["ICT centre setup", "CBT center setup", "CBT lab installation", "Computer lab setup for schools"])
        served = ["Nigeria"] + [f"{state} State" for state in STATES]
        self.assertEqual([a["name"] for a in service["areaServed"]], served)
        self.assertEqual(service["areaServed"][0]["@type"], "Country")
        areas = [a["name"] for a in nodes["LocalBusiness"][0]["areaServed"]]
        self.assertEqual(areas, served)
        self.assertNotIn("telephone", nodes["LocalBusiness"][0])
        self.assertNotIn("streetAddress", json.dumps(nodes["LocalBusiness"]))
        trail = [item["name"] for item in nodes["BreadcrumbList"][0]["itemListElement"]]
        self.assertEqual(trail, ["Home", "CBT centre setup in Nigeria"])

    def test_the_faq_schema_is_the_visible_questions_word_for_word(self):
        text = self.page()
        (faq,) = [n for n in graph(text) if n["@type"] == "FAQPage"]
        schema = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
        shown = [
            (re.sub(r"\s+", " ", q).strip(), words(a))
            for q, a in re.findall(r'<div class="cc-qa"><h3>(.*?)</h3><p>(.*?)</p>', text, flags=re.S)
        ]
        self.assertEqual(schema, [(q, words(a)) for q, a in shown])
        self.assertEqual([q for q, _ in schema], [q for q, _ in cbt_centre.FAQ])
        self.assertEqual(len(schema), 13)

    def test_the_sitemap_lists_it_once_with_its_date(self):
        sitemap = sitemap_xml(self.get)
        entry = f"<loc>https://{SITE}{PATH}</loc>"
        self.assertEqual(sitemap.count(entry), 1)
        self.assertIn(f"{entry}<lastmod>{cbt_centre.MODIFIED}</lastmod>", re.sub(r"\s+", "", sitemap))

    def test_its_last_updated_is_its_webpages_date_modified(self):
        text = self.page()
        (webpage,) = [n for n in graph(text) if n["@type"] == "WebPage"]
        self.assertEqual(webpage["dateModified"], cbt_centre.MODIFIED)
        self.assertIn(f'<time datetime="{cbt_centre.MODIFIED}">', text)

    def test_the_footer_links_it_on_every_page_and_the_cbt_page_links_it_in_its_words(self):
        for path in ("/", "/pricing/", "/faq/", PATH):
            with self.subTest(path=path):
                foot = self.page(path).split('<footer class="site-foot">')[1]
                self.assertRegex(foot, rf'<a href="{PATH}"( aria-current="page")?>CBT centre setup in Nigeria</a>')
        cbt = self.page("/cbt-software-for-schools/")
        self.assertIn(f'<a href="{PATH}">CBT centre setup</a>', main(cbt))

    def test_it_is_not_served_on_a_school_host_or_the_portal(self):
        for host in (PORTAL, f"sunrise.{SITE.removeprefix('www.')}"):
            with self.subTest(host=host):
                self.assertEqual(self.get(PATH, host=host).status_code, 404)


class TheWhatsAppButtonTests(CentreSetUp):
    def test_it_is_hidden_when_no_number_is_set(self):
        self.assertNotIn("wa.me", self.page())
        self.assertNotIn("Chat on WhatsApp", self.page())

    @override_settings(WHATSAPP_NUMBER="+234 800 000 0000")
    def test_it_links_the_number_but_never_prints_it(self):
        text = self.page()
        self.assertIn('href="https://wa.me/2348000000000"', text)
        self.assertIn("Chat on WhatsApp", text)
        copy = visible_text(f"<body>{main(text)}")
        self.assertNotIn("8000000000", copy)
        self.assertNotIn("800 000", copy)


class TheQuoteFormTests(CentreSetUp):
    def test_the_form_has_the_fields_asked_for_and_a_hidden_honeypot(self):
        text = main(self.page())
        for name in ("school", "town", "state", "seats", "power", "name", "phone", "note"):
            self.assertRegex(text, rf'name="{name}"')
        self.assertEqual(re.findall(r'<option value="([a-z_]+)"', text), ["mostly_nepa", "generator", "some_solar", "none_reliable"])
        for label in ("Mostly NEPA", "Generator", "Some solar", "None reliable"):
            self.assertIn(f">{label}</option>", text)
        self.assertIn('<div class="bait" aria-hidden="true"><input name="website" type="text" tabindex="-1" autocomplete="off"></div>', text)
        self.assertIn('method="post" action="/cbt-centre-setup/#quote"', text)
        self.assertIn("Note (optional)", text)
        # The six states the page names come first, Lagos and Ogun at the top.
        (served,) = re.findall(r'<optgroup label="Where we set up centres">(.*?)</optgroup>', text, flags=re.S)
        self.assertEqual(re.findall(r'<option value="([^"]+)"', served), STATES)
        self.assertEqual(len(re.findall(r'<option value="[A-Z][^"]*"', text)), 37)
        self.assertEqual(text.count("csrfmiddlewaretoken"), 1)

    def test_a_valid_request_is_stored_emailed_and_shown_as_a_success_on_the_page(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.quote()
        self.assertRedirects(response, SENT, fetch_redirect_response=False)
        (saved,) = QuoteRequest.objects.all()
        self.assertEqual((saved.school, saved.town, saved.state, saved.seats, saved.power, saved.name, saved.phone, saved.note),
                         ("Grace Heights College", "Ibadan", "Oyo", 40, "generator", "Mrs Adaeze Obi", "0803 555 0100",
                          "We have one empty classroom."))
        self.assertEqual(saved.address, "10.0.0.1")
        (email,) = mail.outbox
        self.assertIn("hello@classnode.co", email.to)
        self.assertIn("ops@classnode.example", email.to)
        self.assertNotIn("t@school.example", email.to)
        self.assertIn("Grace Heights College", email.subject)
        for line in ("School: Grace Heights College", "Town: Ibadan", "State: Oyo", "Seats wanted: 40",
                     "Power now: Generator", "Contact: Mrs Adaeze Obi", "Phone or WhatsApp: 0803 555 0100",
                     "Note: We have one empty classroom."):
            self.assertIn(line, email.body)
        # The thank you is the same page, with its header and footer, and not a blank one.
        done = self.get(SENT.split("#")[0])
        self.assertEqual(done.status_code, 200)
        text = done.content.decode()
        self.assertIn(cbt_centre.SENT_HEADING, text)
        self.assertIn(cbt_centre.SENT_BODY, text)
        self.assertIn('<footer class="site-foot">', text)
        self.assertNotIn('<form class="cc-form"', text)
        # Without ?sent=1 the form is back.
        self.assertIn('<form class="cc-form"', self.page())

    def test_the_note_is_optional(self):
        response = self.quote({**QUOTE, "note": ""})
        self.assertRedirects(response, SENT, fetch_redirect_response=False)
        self.assertEqual(QuoteRequest.objects.get().note, "")

    def test_every_field_is_checked_on_the_server_and_each_error_is_shown_beside_its_field(self):
        cases = (
            ("school", "", "Enter your school's name."),
            ("school", "   ", "Enter your school's name."),
            ("town", "", "Enter the town your school is in."),
            ("state", "", "Choose your state."),
            ("state", "Atlantis", "Choose your state from the list."),
            ("seats", "", "Enter how many seats you want."),
            ("seats", "0", "Enter a number of seats from 1 to 1,000."),
            ("seats", "1001", "Enter a number of seats from 1 to 1,000."),
            ("seats", "-5", "Enter a number of seats from 1 to 1,000."),
            ("seats", "lots", "Enter a whole number of seats."),
            ("power", "", "Choose your current power situation."),
            ("power", "wind", "Choose one of the options listed."),
            ("name", "", "Enter your name."),
            ("phone", "", "Enter a phone or WhatsApp number we can reach."),
            ("phone", "call me", "Enter a phone or WhatsApp number with digits only"),
            ("note", "x" * 1001, "at most 1000"),
        )
        for field, value, message in cases:
            with self.subTest(field=field, value=value[:12]):
                response = self.quote({**QUOTE, field: value})
                self.assertEqual(response.status_code, 400)
                page = html.unescape(response.content.decode())
                self.assertIn("Something is missing or not right.", page)
                self.assertIn(message, page)
                self.assertRegex(page, rf'name="{field}"[^>]*aria-invalid="true"')
        self.assertEqual(QuoteRequest.objects.count(), 0)
        self.assertEqual(mail.outbox, [])

    def test_a_refused_form_keeps_what_was_typed_and_stays_on_the_page(self):
        response = self.quote({**QUOTE, "phone": "call me"})
        page = response.content.decode()
        self.assertIn('value="Grace Heights College"', page)
        self.assertIn('<option value="Oyo" selected>', page)
        self.assertIn('<option value="generator" selected>', page)
        self.assertIn("We have one empty classroom.", page)
        self.assertIn('<footer class="site-foot">', page)

    def test_the_honeypot_saves_and_sends_nothing_and_looks_like_a_success(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.quote({**QUOTE, "website": "http://spam.example"})
        self.assertRedirects(response, SENT, fetch_redirect_response=False)
        self.assertEqual(QuoteRequest.objects.count(), 0)
        self.assertEqual(mail.outbox, [])

    def test_one_address_is_held_to_its_hourly_limit_and_another_is_not(self):
        for _ in range(3):
            self.assertEqual(self.quote().status_code, 302)
        response = self.quote()
        self.assertContains(response, "Too many requests from this connection. Try again in an hour.", status_code=429)
        self.assertEqual(QuoteRequest.objects.count(), 3)
        self.assertEqual(self.quote(address="10.0.0.2").status_code, 302)
        self.assertEqual(QuoteRequest.objects.count(), 4)

    def test_the_limit_forgets_a_request_after_an_hour(self):
        from datetime import timedelta
        from django.utils import timezone
        for _ in range(3):
            self.quote()
        QuoteRequest.objects.update(created_at=timezone.now() - timedelta(hours=2))
        self.assertEqual(self.quote().status_code, 302)

    def test_a_demo_request_does_not_count_against_the_quote_limit(self):
        from website.models import DemoRequest
        for _ in range(3):
            DemoRequest.objects.create(name="a", school="b", phone="08030000000", students=10, address="10.0.0.1")
        self.assertEqual(self.quote().status_code, 302)

    def test_the_form_needs_its_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        response = self.quote(client=strict)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(QuoteRequest.objects.count(), 0)

    def test_a_failed_send_keeps_the_request(self):
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", EMAIL_HOST="127.0.0.1", EMAIL_PORT=1):
            with self.assertLogs("website.notify", level="ERROR"):
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.quote()
        self.assertRedirects(response, SENT, fetch_redirect_response=False)
        self.assertEqual(QuoteRequest.objects.count(), 1)

    def test_the_admin_lists_requests_read_only(self):
        self.assertTrue(admin.site.is_registered(QuoteRequest))
        model_admin = admin.site._registry[QuoteRequest]
        self.assertFalse(model_admin.has_add_permission(None))
        self.assertFalse(model_admin.has_change_permission(None))
        self.assertIn("school", model_admin.list_display)
        self.assertIn("seats", model_admin.list_display)


class TheStylesTests(CentreSetUp):
    """Motion is all behind `prefers-reduced-motion: no-preference`, and the sheet writes no colour of its own."""

    def sheet(self):
        return (ROOT / "static/website/centre.css").read_text()

    def test_every_animation_and_transition_is_inside_no_preference(self):
        css = re.sub(r"/\*.*?\*/", "", self.sheet(), flags=re.S)
        before, marker, after = css.partition("@media (prefers-reduced-motion: no-preference)")
        self.assertTrue(marker)
        self.assertNotRegex(before, r"animation|transition|scroll-behavior")
        # What follows the block's own close may only be keyframes.
        block_end = after.index("\n}\n") + 3
        self.assertEqual(re.sub(r"@keyframes [a-z-]+ \{.*?\}\n(?=@|$)", "", after[block_end:], flags=re.S).strip(), "")

    def test_nothing_is_hidden_unless_the_script_has_turned_motion_on(self):
        css = re.sub(r"/\*.*?\*/", "", self.sheet(), flags=re.S)
        css = re.sub(r"^@keyframes .*$", "", css, flags=re.M)
        for rule in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            selector, body = rule
            if re.search(r"opacity:\s*0(?:\.0+)?\s*;|visibility:\s*hidden|clip-path: inset\(0 0 100%", body):
                for one in selector.split(","):
                    if ".cc-sticky.is-away" in one:
                        continue
                    self.assertTrue(one.strip().startswith(".cc-motion "), one.strip())
        page = self.page()
        self.assertIn('matchMedia("(prefers-reduced-motion: no-preference)").matches', page)
        self.assertIn('root.classList.add("cc-motion")', page)
        self.assertNotIn("cc-motion", page.split("<script")[0])

    def test_the_sheet_uses_tokens_only_and_no_gold_navy_or_faded_text(self):
        css = re.sub(r"/\*.*?\*/", "", self.sheet(), flags=re.S)
        self.assertNotRegex(css, r"#[0-9a-fA-F]{3,8}\b")
        self.assertNotRegex(css, r"rgba?\(|hsla?\(")
        for token in ("--gold", "--amber", "--brand-deep", "--brand-deeper", "--muted"):
            self.assertNotIn(token, css)
        self.assertNotRegex(css, r"font-family")
        self.assertNotIn("box-shadow: 0 0", css)
