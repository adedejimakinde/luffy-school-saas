"""The printed sheets: one page each, the school's head, and who may print which."""

import io
import re
from unittest import mock

import pikepdf

from academics.models import ClassGroup
from accounts.models import Role
from gradebook.models import Subject
from schools.tests.tenants import connected_to
from timetable import bell, printing, publish, services

from . import test_timetable as t


class PrintingTests(t.TimetableSetUp):
    def full_week(self):
        """Forty lessons for SS 2A, a different one of ten teachers and long subjects each."""
        names = ("Agricultural Science and Animal Husbandry", "Christian Religious Studies", "Mathematics")
        teachers = [self.person(f"w{n}", f"Oluwaseun Babatunde Adesanya {n}", Role.TEACHER) for n in range(4)]
        with connected_to(self.stmarys):
            subjects = [Subject.objects.create(name=f"{name} {n}", code=f"X{n}") for n, name in enumerate(names)]
        for day in range(1, 6):
            for period in range(1, 9):
                self.place(
                    self.a, day=day, period=period, subject=subjects[(day + period) % 3], teacher=teachers[period % 4],
                    room=self.lab,
                )

    def pdf(self, member, **asked):
        query = "&".join(f"{k}={v}" for k, v in {"term_id": self.first.pk, **asked}.items())
        return self.call("get", member, f"print/?{query}")

    def pages(self, answer):
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        self.assertEqual(answer["Content-Type"], "application/pdf")
        self.opened = pikepdf.open(io.BytesIO(answer.content))  # its pages read from it
        return self.opened.pages

    def html(self, by="class", **more):
        with connected_to(self.stmarys):
            views = services.draft_lessons(self.first, self.stmarys)
            title = "SS 2A" if by == "class" else "Kemi Maths"
            return printing.html_for(
                [printing.Sheet(title, views, by)], school=self.stmarys, term=self.first, bell=bell.week_of(self.first), **more
            )

    def test_eight_periods_and_five_days_fit_one_landscape_page(self):
        self.full_week()
        page, = self.pages(self.pdf(self.admin, by="class", key=self.a.pk, draft="true"))

        width, height = (float(page.mediabox[n]) for n in (2, 3))
        self.assertEqual((round(width), round(height)), (842, 595))

    def test_a_three_way_split_all_week_still_fits_one_page(self):
        self.full_week()
        more = [self.person(f"s{n}", f"Chukwuemeka Okonkwo {n}", Role.TEACHER) for n in range(2)]
        for day in range(1, 6):
            for period in range(1, 9):
                for teacher in more:
                    self.place(self.a, day=day, period=period, teacher=teacher, is_split=True)

        self.assertEqual(len(self.pages(self.pdf(self.admin, by="class", key=self.a.pk, draft="true"))), 1)

    def test_print_all_is_one_page_for_each_class_or_teacher(self):
        self.full_week()
        self.place(self.b)
        with connected_to(self.stmarys):
            ClassGroup.objects.create(name="SS 2C", level=5)

        self.assertEqual(len(self.pages(self.pdf(self.admin, by="class", draft="true"))), 3)
        self.assertEqual(len(self.pages(self.pdf(self.admin, by="teacher", draft="true"))), 5)

    def test_the_head_and_the_cells(self):
        self.place(self.a, room=self.lab)
        with mock.patch("results.oyo_card._motto", return_value="Knowledge and service"):
            html = self.html()
        for words in ("St Mary&#x27;s", "Knowledge and service", "SS 2A", "First term", "Mathematics", "Kemi Maths",
                      "Laboratory", "Short break", "Long break", "Period 8", "www.classnode.co"):
            with self.subTest(words=words):
                self.assertIn(words, html)
        self.assertIn("SS 2A", self.html("teacher").split("<tbody>")[1])

    def test_a_long_subject_prints_as_the_schools_short_name_with_a_key(self):
        with connected_to(self.stmarys):
            long = Subject.objects.create(name="Christian Religious Studies", code="CRS")
        self.place(self.a, subject=long)
        html = self.html()

        self.assertIn("<b>CRS</b>", html)
        self.assertIn("CRS: Christian Religious Studies", html)

    def test_black_on_white_and_no_fills(self):
        style = self.html().split("<style>")[1].split("</style>")[0]

        self.assertEqual(set(re.findall(r"#[0-9a-fA-F]{3,6}\b", style)), {"#000", "#fff"})
        self.assertEqual(style.count("background"), 1)

    def test_staff_print_what_is_published_and_a_draft_says_so(self):
        self.place(self.a)
        self.assertEqual(self.pdf(self.kemi, by="class").status_code, 404)
        self.assertEqual(self.pdf(self.kemi, by="class", draft="true").status_code, 403)
        with connected_to(self.stmarys):
            publish.publish(self.first, self.stmarys, services.revision_of(self.first))
        self.assertEqual(len(self.pages(self.pdf(self.kemi, by="class"))), 2)
        self.assertEqual(self.pdf(self.parent, by="class").status_code, 404)
        self.assertNotAMember(self.pdf(self.their_admin, by="class"))
        self.assertIn("Draft, not published", self.html(status="Draft, not published"))
