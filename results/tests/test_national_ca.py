"""National CA readiness: the numbers, the check, the file, the lock (`docs/national-ca.md`).

Two schools throughout. St Mary's is the one being made ready; Grace holds a
child with the same NIN and its own CA, so that every read here can fail by
reaching the wrong school.
"""

import csv
import io
import logging

from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from academics import national
from academics.models import StudentDetails
from accounts import bulk
from accounts.models import Membership, Role, User
from accounts.services import grant_membership, link_guardian
from audit.models import Change
from gradebook import services as gradebook
from gradebook.models import Assessment, Score, Subject, SubjectTeacher
from results import national_ca
from results import services as results_services
from results import unmarked
from results.models import NationalCaReopen, NationalCaUpload, PriorSchoolCa
from results.tests.fixtures import HOST, PASSWORD, THEIR_HOST, ChainSetUp
from schools.tests.tenants import connected_to
from tests.refusals import RefusalAssertions

ADA_NIN = "12345678901"
EMEKA_NIN = "23456789012"


class NationalSetUp(RefusalAssertions, ChainSetUp):
    def setUp(self):
        super().setUp()
        self.ada, self.emeka = self.children["ada"], self.children["emeka"]
        self.bisi, self.tunde = self.children["bisi"], self.children["tunde"]
        self.admin = grant_membership(User.objects.create_user("ade", PASSWORD, full_name="Ade Admin"), self.stmarys, Role.ADMIN)
        self.officer = grant_membership(
            User.objects.create_user("emis", PASSWORD, full_name="Musa Bello"), self.stmarys, Role.TEACHER
        )
        self.mama = User.objects.create_user("mama", PASSWORD, full_name="Mama Obi")
        link_guardian(self.mama, self.ada)
        for i, child in enumerate((self.ada, self.emeka, self.bisi, self.tunde, self.bimpe), start=1):
            Membership.objects.filter(pk=child.pk).update(reference=f"SM{i:03d}")
        with connected_to(self.stmarys):
            self.second_ca = Assessment.objects.create(term=self.term, subject=self.maths, name="Second CA", max_score=20)
            self.exam = Assessment.objects.create(term=self.term, subject=self.maths, name="Exam", max_score=60)

    # -- helpers ------------------------------------------------------------------------

    def login(self, member, host=HOST):
        self.client.force_login(member if isinstance(member, User) else member.user)
        return host

    def get(self, member, url, host=HOST):
        self.login(member, host)
        return self.client.get(url, HTTP_HOST=host)

    def send(self, member, method, url, payload, host=HOST):
        self.login(member, host)
        return getattr(self.client, method)(url, payload, content_type="application/json", HTTP_HOST=host)

    def name_officer(self, member=None):
        with connected_to(self.stmarys):
            national.set_school_numbers_as(self.head.user, self.stmarys, nsin="NSIN-SM-1", emis_officer=(member or self.officer).pk)

    def ids(self, child, nin=national.KEEP, nlin=national.KEEP):
        with connected_to(self.stmarys):
            national.record_ids(child.pk, nin=nin, nlin=nlin, by=self.head.user)

    def assign_teacher(self, class_group=None, teacher=None):
        with connected_to(self.stmarys):
            SubjectTeacher.objects.create(
                term=self.term, class_group=class_group or self.jss1a, subject=self.maths,
                teacher_membership_id=(teacher or self.teacher).pk,
            )

    def mark(self, marks, paper=None):
        with connected_to(self.stmarys):
            for child, value in marks.items():
                gradebook.set_score(paper or self.first_ca, child, value, expected_version=gradebook.ANY_VERSION, by=self.teacher.user)

    def approve(self, class_group=None):
        group = class_group or self.jss1a
        with connected_to(self.stmarys):
            sheet = results_services.open_sheet(group, self.term, self.head.user)
            results_services.submit(sheet, self.teacher.user, unmarked=unmarked.count(group, self.term))
            results_services.check(sheet, self.vp.user, unmarked=unmarked.count(group, self.term))
            results_services.approve(sheet, self.head.user, unmarked=unmarked.count(group, self.term))
            return sheet

    def send_back(self, sheet):
        with connected_to(self.stmarys):
            sheet.refresh_from_db()
            results_services.send_back(sheet, self.head.user, "One mark is wrong.")

    def ready_class(self):
        """JSS 1A complete: NSIN, NIN and NLIN, two CA papers and the exam, a teacher, approved."""
        self.name_officer()
        for i, child in enumerate((self.ada, self.emeka, self.bisi, self.tunde)):
            self.ids(child, nin=f"{i + 1}" * 11, nlin=f"NL-{i + 1}")
        self.assign_teacher()
        self.mark({self.ada: 15, self.emeka: 12, self.bisi: 18, self.tunde: 9})
        self.mark({self.ada: 14, self.emeka: 11, self.bisi: 20, self.tunde: 7}, self.second_ca)
        self.mark({self.ada: 50, self.emeka: 41, self.bisi: 58, self.tunde: 30}, self.exam)
        return self.approve()

    def keys(self, classes=None):
        with connected_to(self.stmarys):
            term = self.term.__class__.objects.get(pk=self.term_id)
            return [p.key for p in national_ca.readiness(term, national_ca.classes_for(classes))]

    def export(self, member, fmt="csv", class_group_id=None, host=HOST, term_id=None):
        return self.send(
            member, "post", "/api/results/national-ca/export/",
            {"term_id": term_id or self.term_id, "class_group_id": class_group_id, "format": fmt}, host,
        )

    def rows_of(self, response):
        text = response.content.decode("utf-8")
        self.assertTrue(text.startswith("﻿"), "the CSV has no byte-order mark")
        return list(csv.DictReader(io.StringIO(text[1:])))


# -- the numbers ----------------------------------------------------------------------------


class TheNinIsElevenDigitsAndOneChildsTests(NationalSetUp):
    def test_a_nin_is_read_as_eleven_digits_and_the_refusal_never_repeats_it(self):
        self.assertEqual(national.read_nin(" 123 456 789 01 "), ADA_NIN)
        self.assertEqual(national.read_nin(""), "")
        for wrong in ("1234567890", "123456789012", "1234567890A", "+2348012345"):
            with self.subTest(wrong=wrong), self.assertRaises(national.NationalIdRefused) as caught:
                national.read_nin(wrong)
            self.assertNotIn(wrong.strip(), str(caught.exception))

    def test_a_spreadsheet_number_is_read_as_the_digits_it_holds(self):
        self.assertEqual(national.read_nin(12345678901.0), ADA_NIN)

    def test_the_table_itself_refuses_a_nin_that_is_not_eleven_digits(self):
        with connected_to(self.stmarys), self.assertRefusedBy("a_nin_is_eleven_digits"), transaction.atomic():
            StudentDetails.objects.update_or_create(student_membership_id=self.ada.pk, defaults={"nin": "12345"})

    def test_one_nin_is_one_child_at_a_school_and_the_refusal_names_no_number(self):
        self.ids(self.ada, nin=ADA_NIN)
        with connected_to(self.stmarys), self.assertRaises(national.NationalIdRefused) as caught:
            national.record_ids(self.emeka.pk, nin=ADA_NIN, by=self.head.user)
        self.assertNotIn(ADA_NIN, str(caught.exception))
        with connected_to(self.stmarys), self.assertRefusedBy("one_child_per_nin_per_school"), transaction.atomic():
            StudentDetails.objects.update_or_create(student_membership_id=self.emeka.pk, defaults={"nin": ADA_NIN})

    def test_the_same_nin_at_another_school_is_that_schools_business(self):
        self.ids(self.ada, nin=ADA_NIN)
        with connected_to(self.grace):
            national.record_ids(self.grace_child.pk, nin=ADA_NIN, by=self.their_head.user)
            self.assertEqual(StudentDetails.objects.get(student_membership_id=self.grace_child.pk).nin, ADA_NIN)

    def test_an_nlin_is_trimmed_and_unique_whatever_its_case(self):
        self.ids(self.ada, nlin="  ogn-0042 ")
        with connected_to(self.stmarys):
            self.assertEqual(StudentDetails.objects.get(student_membership_id=self.ada.pk).nlin, "ogn-0042")
            with self.assertRaises(national.NationalIdRefused):
                national.record_ids(self.emeka.pk, nlin="OGN-0042", by=self.head.user)

    def test_the_state_learner_id_is_left_alone(self):
        with connected_to(self.stmarys):
            StudentDetails.objects.update_or_create(student_membership_id=self.ada.pk, defaults={"learner_id": "OG/ABS/1"})
        self.ids(self.ada, nin=ADA_NIN, nlin="NL-1")
        with connected_to(self.stmarys):
            row = StudentDetails.objects.get(student_membership_id=self.ada.pk)
        self.assertEqual((row.learner_id, row.nin, row.nlin), ("OG/ABS/1", ADA_NIN, "NL-1"))


class WhoSeesTheNinTests(NationalSetUp):
    def setUp(self):
        super().setUp()
        self.ids(self.ada, nin=ADA_NIN, nlin="NL-ADA")
        self.url = f"/api/enrolment/roll/{self.ada.pk}/national/"

    def test_the_principal_the_administrator_and_the_emis_officer_read_it_in_full(self):
        self.name_officer()
        for member in (self.head, self.admin, self.officer):
            with self.subTest(member=member.user.username):
                answer = self.get(member, self.url)
                self.assertEqual(answer.status_code, 200)
                self.assertEqual(answer.json()["nin"], ADA_NIN)

    def test_a_teacher_a_vice_principal_and_a_bursar_get_nothing_not_even_a_mask(self):
        for member in (self.teacher, self.vp, self.bursar, self.officer):
            with self.subTest(member=member.user.username):
                answer = self.get(member, self.url)
                self.assertEqual(answer.status_code, 403)
                self.assertNotIn(ADA_NIN, answer.content.decode())
                self.assertNotIn("*", answer.content.decode())

    def test_no_page_or_api_a_teacher_bursar_parent_or_student_opens_carries_it(self):
        self.ready_class()
        pages = (
            "/api/enrolment/roll/", f"/api/enrolment/roll/{self.ada.pk}/details/", self.url,
            "/api/results/chain/", "/api/results/broadsheets/", "/api/gradebook/where/",
            "/api/results/national-ca/", f"/api/results/national-ca/check/?term_id={self.term_id}",
            f"/api/results/national-ca/students/{self.ada.pk}/prior-ca/",
            "/marking/", "/results/", "/roll/", "/results/national-ca/", "/home/",
        )
        for member in (self.teacher.user, self.bursar.user, self.mama, self.ada.user, self.vp.user):
            for url in pages:
                with self.subTest(member=member.username, url=url):
                    self.assertNotIn(ADA_NIN, self.get(member, url).content.decode())
            with self.subTest(member=member.username, url="export"):
                answer = self.export(member)
                self.assertIn(answer.status_code, (401, 403))
                self.assertNotIn(ADA_NIN, answer.content.decode("utf-8", "replace"))

    def test_the_roll_and_the_childs_details_never_carry_it_even_for_the_principal(self):
        for url in ("/api/enrolment/roll/", f"/api/enrolment/roll/{self.ada.pk}/details/"):
            with self.subTest(url=url):
                self.assertNotIn(ADA_NIN, self.get(self.head, url).content.decode())

    def test_the_emis_officer_loses_it_the_moment_somebody_else_is_named(self):
        self.name_officer()
        self.assertEqual(self.get(self.officer, self.url).status_code, 200)
        self.name_officer(self.vp)

        self.assertEqual(self.get(self.officer, self.url).status_code, 403)
        self.assertEqual(self.get(self.vp, self.url).json()["nin"], ADA_NIN)

    def test_grace_cannot_read_a_st_marys_child(self):
        answer = self.get(self.their_head, self.url, host=THEIR_HOST)
        self.assertEqual(answer.status_code, 404)
        self.assertNotIn(ADA_NIN, answer.content.decode())


class TheNinIsInNoLogNorErrorTests(NationalSetUp):
    """Every logger, at every level, through a save that works and two that are refused."""

    def test_a_nin_written_and_refused_appears_in_no_log_line_audit_row_or_error(self):
        self.ids(self.emeka, nin=EMEKA_NIN)
        records = []

        class Keep(logging.Handler):
            def emit(self, record):
                records.append(self.format(record))

        handler, root = Keep(level=logging.DEBUG), logging.getLogger()
        old_level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        url = f"/api/enrolment/roll/{self.ada.pk}/national/"
        try:
            saved = self.send(self.head, "put", url, {"nin": ADA_NIN, "nlin": "NL-A"})
            short = self.send(self.head, "put", url, {"nin": "98765"})
            taken = self.send(self.head, "put", url, {"nin": EMEKA_NIN})
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)

        self.assertEqual(saved.status_code, 200)
        self.assertEqual((short.status_code, taken.status_code), (422, 422))
        self.assertNotIn("98765", short.json()["detail"])
        self.assertNotIn(EMEKA_NIN, taken.json()["detail"])
        for line in records:
            for nin in (ADA_NIN, EMEKA_NIN, "98765"):
                self.assertNotIn(nin, line)
        with connected_to(self.stmarys):
            for change in Change.objects.all():
                text = f"{change.summary} {change.item_name} {change.before} {change.after}"
                self.assertNotIn(ADA_NIN, text)
                self.assertNotIn(EMEKA_NIN, text)


# -- the school's numbers ------------------------------------------------------------------


class TheSchoolsNumbersTests(NationalSetUp):
    def test_the_principal_and_the_administrator_keep_them_and_the_log_says_who(self):
        for member, nsin in ((self.head, "NS-1"), (self.admin, "NS-2")):
            answer = self.send(member, "put", "/api/academics/national/", {
                "nsin": nsin, "waec_centre_number": "W-1", "neco_centre_number": "N-1", "emis_officer": self.officer.pk,
            })
            self.assertEqual(answer.status_code, 200, answer.content)
            self.assertEqual(answer.json()["nsin"], nsin)
        with connected_to(self.stmarys):
            self.assertEqual(Change.objects.filter(kind="national-numbers").count(), 2)
            self.assertTrue(national.is_emis_officer(self.officer.user, self.stmarys))

    def test_a_teacher_cannot_and_the_officer_must_be_staff_here(self):
        self.assertEqual(self.send(self.teacher, "put", "/api/academics/national/", {"nsin": "X"}).status_code, 403)
        refused = self.send(self.head, "put", "/api/academics/national/", {"emis_officer": self.grace_teacher.pk})
        self.assertEqual(refused.status_code, 422)

    def test_the_page_shows_them_to_its_keepers_and_to_the_officer_read_only(self):
        self.name_officer()
        head = self.get(self.head, "/api/results/national-ca/").json()
        self.assertTrue(head["may_keep_numbers"])
        self.assertEqual(head["numbers"]["nsin"], "NSIN-SM-1")
        self.assertEqual(head["numbers"]["emis_officer"], self.officer.pk)
        self.assertIn(self.officer.pk, [m["membership_id"] for m in head["numbers"]["staff"]])

        officer = self.get(self.officer, "/api/results/national-ca/").json()
        self.assertFalse(officer["may_keep_numbers"])
        self.assertEqual(officer["numbers"]["nsin"], "NSIN-SM-1")
        self.assertEqual(officer["numbers"]["staff"], [])
        refused = self.send(self.officer, "put", "/api/academics/national/", {"nsin": "X"})
        self.assertEqual(refused.status_code, 403)


# -- the readiness check ------------------------------------------------------------------


class TheReadinessCheckTests(NationalSetUp):
    def test_an_untouched_school_is_told_every_problem_in_turn(self):
        self.mark({self.ada: 15})
        with connected_to(self.stmarys):
            Assessment.objects.filter(pk=self.first_ca.pk).update(max_score=10)

        self.assertEqual(
            self.keys(),
            ["nsin", "no-nin", "no-nlin", "not-approved", "missing-ca", "out-of-range", "no-teacher"],
        )

    def test_a_ready_class_has_nothing_to_fix(self):
        self.ready_class()
        self.assertEqual(self.keys(self.jss1a_id), [])

    def test_a_subject_where_every_child_has_the_same_ca_is_flagged(self):
        self.ready_class()
        sheet = self.send_back_and_mark_alike()
        self.approve()
        self.assertEqual(self.keys(self.jss1a_id), ["identical"])
        self.assertIsNotNone(sheet)

    def send_back_and_mark_alike(self):
        with connected_to(self.stmarys):
            sheet = results_services.sheet_for(self.jss1a, self.term)
        self.send_back(sheet)
        self.mark({self.ada: 10, self.emeka: 10, self.bisi: 10, self.tunde: 10})
        self.mark({self.ada: 10, self.emeka: 10, self.bisi: 10, self.tunde: 10}, self.second_ca)
        return sheet

    def test_each_problem_names_its_children_and_links_to_the_fix(self):
        self.mark({self.ada: 15})
        answer = self.get(self.head, f"/api/results/national-ca/check/?term_id={self.term_id}&class_group_id={self.jss1a_id}")
        self.assertEqual(answer.status_code, 200)
        problems = {p["key"]: p for p in answer.json()["problems"]}

        self.assertEqual(problems["nsin"]["fix_href"], "#national")
        self.assertIn({"text": "Ada Obi (JSS 1A)", "href": f"/roll/?child={self.ada.pk}"}, problems["no-nin"]["items"])
        self.assertEqual(problems["no-nin"]["fix_href"], "/roll/import/#national-ids")
        self.assertEqual(problems["no-teacher"]["fix_href"], "/subject-teachers/")
        self.assertTrue(any("Emeka Nwosu" in i["text"] for i in problems["missing-ca"]["items"]))
        self.assertIn("not yet submitted", problems["not-approved"]["items"][0]["text"])
        self.assertNotIn("\u2014", answer.content.decode())
        self.assertNotIn("\u2013", answer.content.decode())

    def test_the_check_writes_nothing(self):
        with connected_to(self.stmarys):
            before = Change.objects.count()
        self.get(self.head, f"/api/results/national-ca/check/?term_id={self.term_id}")
        with connected_to(self.stmarys):
            self.assertEqual(Change.objects.count(), before)


# -- the file -----------------------------------------------------------------------------------


class TheFileTests(NationalSetUp):
    def test_one_row_per_child_per_subject_with_every_column_in_order(self):
        self.ready_class()
        answer = self.export(self.head, class_group_id=self.jss1a_id)
        self.assertEqual(answer.status_code, 200, answer.content)
        rows = self.rows_of(answer)

        self.assertEqual(
            list(rows[0].keys()),
            ["NLIN", "NIN", "NSIN", "Session", "Term", "Class", "Admission number", "Student name", "Subject",
             "First CA", "Second CA", "CA total", "CA maximum", "Subject teacher", "Date last entered", "Previous school"],
        )
        self.assertEqual(len(rows), 4)
        ada = next(r for r in rows if r["Student name"] == "Ada Obi")
        self.assertEqual(
            (ada["NLIN"], ada["NIN"], ada["NSIN"], ada["Class"], ada["Admission number"], ada["Subject"]),
            ("NL-1", "1" * 11, "NSIN-SM-1", "JSS 1A", "SM001", "Mathematics"),
        )
        self.assertEqual((ada["First CA"], ada["Second CA"], ada["CA total"], ada["CA maximum"]), ("15", "14", "29", "40"))
        self.assertEqual(ada["Subject teacher"], "Kemi Bello")
        self.assertNotIn("Exam", rows[0])

    def test_every_number_in_the_file_is_the_stored_mark(self):
        self.ready_class()
        rows = self.rows_of(self.export(self.head))
        with connected_to(self.stmarys):
            stored = {
                (s.student_membership_id, s.assessment.name): s.value
                for s in Score.objects.select_related("assessment").exclude(assessment__name="Exam")
            }
            latest = {}
            for s in Score.objects.exclude(assessment__name="Exam"):
                latest[s.student_membership_id] = max(latest.get(s.student_membership_id, s.updated_at), s.updated_at)
        by_reference = {m.reference: m.pk for m in Membership.objects.filter(school=self.stmarys, role=Role.STUDENT)}
        for row in rows:
            pk = by_reference[row["Admission number"]]
            with self.subTest(child=row["Student name"]):
                self.assertEqual(int(row["First CA"]), stored[(pk, "First CA")])
                self.assertEqual(int(row["Second CA"]), stored[(pk, "Second CA")])
                self.assertEqual(int(row["CA total"]), stored[(pk, "First CA")] + stored[(pk, "Second CA")])
                self.assertEqual(row["Date last entered"], timezone.localdate(latest[pk]).isoformat())

    def test_only_approved_classes_are_in_it(self):
        self.ready_class()
        self.mark({self.bimpe: 19})
        rows = self.rows_of(self.export(self.head))

        self.assertNotIn("Bimpe Ojo", {r["Student name"] for r in rows})
        self.assertEqual({r["Class"] for r in rows}, {"JSS 1A"})

    def test_a_class_sent_back_drops_out_of_the_file(self):
        sheet = self.ready_class()
        self.send_back(sheet)
        answer = self.export(self.head, class_group_id=self.jss1a_id)
        self.assertEqual(answer.status_code, 422)
        self.assertIn("approved", answer.json()["detail"])

    def test_the_workbook_holds_the_same_rows_with_ids_as_text(self):
        self.ready_class()
        answer = self.export(self.head, fmt="xlsx")
        self.assertEqual(answer.status_code, 200)
        sheet = load_workbook(io.BytesIO(answer.content)).active
        header = [c.value for c in sheet[1]]
        ada = next(row for row in sheet.iter_rows(min_row=2, values_only=True) if row[7] == "Ada Obi")

        self.assertEqual(sheet.title, "National CA")
        self.assertEqual(header[:3], ["NLIN", "NIN", "NSIN"])
        self.assertEqual(ada[1], "1" * 11)
        self.assertEqual(ada[header.index("CA total")], 29)

    def test_a_name_that_looks_like_a_formula_is_not_one_in_the_csv(self):
        self.ready_class()
        User.objects.filter(pk=self.ada.user_id).update(full_name="=HYPERLINK(1)")
        Membership.objects.filter(pk=self.ada.pk).update(display_name="")
        rows = self.rows_of(self.export(self.head))
        self.assertIn("'=HYPERLINK(1)", {r["Student name"] for r in rows})

    def test_every_download_is_in_the_setup_log_and_a_refusal_is_not(self):
        self.ready_class()
        self.name_officer()
        self.export(self.officer, fmt="xlsx", class_group_id=self.jss1a_id)
        self.export(self.teacher)
        with connected_to(self.stmarys):
            changes = list(Change.objects.filter(kind="national-ca", action="exported"))

        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0].by_id, self.officer.user_id)
        self.assertEqual(changes[0].after["class_group_id"], self.jss1a_id)
        self.assertEqual(changes[0].after["term_id"], self.term_id)
        self.assertEqual(changes[0].after["format"], "xlsx")
        self.assertNotIn("1" * 11, f"{changes[0].summary} {changes[0].after}")

    def test_who_may_download_it(self):
        self.ready_class()
        for member, status in ((self.head, 200), (self.admin, 200), (self.officer, 200), (self.vp, 403), (self.teacher, 403), (self.bursar, 403)):
            with self.subTest(member=member.user.username):
                self.assertEqual(self.export(member).status_code, status)

    def test_grace_exports_its_own_children_only(self):
        self.ready_class()
        with connected_to(self.grace):
            national.record_ids(self.grace_child.pk, nin="1" * 11, by=self.their_head.user)
        answer = self.export(self.their_head, host=THEIR_HOST, term_id=self.grace_term_id)

        self.assertEqual(answer.status_code, 422)
        self.assertNotIn("Ada Obi", answer.content.decode())
        with connected_to(self.grace):
            self.assertFalse(Change.objects.filter(kind="national-ca").exists())


# -- marked as uploaded ------------------------------------------------------------------------


class MarkedAsUploadedTests(NationalSetUp):
    def setUp(self):
        super().setUp()
        self.sheet = self.ready_class()

    def mark_uploaded(self, member=None):
        return self.send(member or self.head, "post", "/api/results/national-ca/uploaded/", {
            "term_id": self.term_id, "class_group_id": self.jss1a_id,
        })

    def test_the_page_says_when_and_by_whom(self):
        answer = self.mark_uploaded()
        self.assertEqual(answer.status_code, 200, answer.content)
        row = answer.json()["classes"][0]
        self.assertEqual(row["uploaded"]["by"], "Ngozi Eze")
        with connected_to(self.stmarys):
            self.assertTrue(Change.objects.filter(kind="national-ca", action="uploaded").exists())

    def test_the_principal_or_the_emis_officer_only(self):
        self.assertEqual(self.mark_uploaded(self.admin).status_code, 403)
        self.assertEqual(self.mark_uploaded(self.teacher).status_code, 403)
        self.assertEqual(self.mark_uploaded(self.officer).status_code, 200)
        self.assertEqual(self.mark_uploaded(self.head).status_code, 422, "marked twice")

    def test_a_ca_mark_it_covers_cannot_be_changed_even_once_the_sheet_is_back_in_draft(self):
        self.mark_uploaded()
        self.send_back(self.sheet)
        with connected_to(self.stmarys), self.assertRaises(gradebook.MarksLocked) as caught:
            gradebook.set_score(self.first_ca, self.ada, 3, expected_version=gradebook.ANY_VERSION, by=self.teacher.user)
        self.assertIn("uploaded to the national CA portal", str(caught.exception))
        self.assertIn("reopen", str(caught.exception))
        with connected_to(self.stmarys), self.assertRaises(gradebook.MarksLocked):
            score = Score.objects.get(assessment=self.second_ca, student_membership_id=self.ada.pk)
            gradebook.clear_score(self.second_ca, self.ada, expected_version=score.version, by=self.teacher.user)

    def test_over_http_it_is_a_sentence_not_a_crash(self):
        self.mark_uploaded()
        self.send_back(self.sheet)
        self.login(self.teacher)
        with connected_to(self.stmarys):
            version = Score.objects.get(assessment=self.first_ca, student_membership_id=self.ada.pk).version
        answer = self.client.put(
            f"/api/gradebook/assessments/{self.first_ca.pk}/scores/{self.ada.pk}/",
            {"value": 3, "expected_version": version}, content_type="application/json", HTTP_HOST=HOST,
        )
        self.assertEqual(answer.status_code, 423)
        self.assertIn("uploaded to the national CA portal", answer.content.decode())

    def test_the_database_refuses_it_too(self):
        self.mark_uploaded()
        with connected_to(self.stmarys), self.assertRefusedBy("uploaded to the national portal"), transaction.atomic():
            Score.objects.filter(assessment=self.first_ca, student_membership_id=self.ada.pk).update(value=1)

    def test_the_exam_and_another_term_are_not_covered(self):
        self.mark_uploaded()
        self.send_back(self.sheet)
        with connected_to(self.stmarys):
            gradebook.set_score(self.exam, self.ada, 60, expected_version=gradebook.ANY_VERSION, by=self.teacher.user)
            self.assertEqual(Score.objects.get(assessment=self.exam, student_membership_id=self.ada.pk).value, 60)

    def test_the_principal_reopens_it_with_a_written_reason_and_the_log_keeps_it(self):
        self.mark_uploaded()
        url = "/api/results/national-ca/reopen/"
        which = {"term_id": self.term_id, "class_group_id": self.jss1a_id}
        self.name_officer()

        self.assertEqual(self.send(self.officer, "post", url, {**which, "reason": "Typo"}).status_code, 403)
        self.assertEqual(self.send(self.head, "post", url, {**which, "reason": "   "}).status_code, 422)
        answer = self.send(self.head, "post", url, {**which, "reason": "Ada's first CA was keyed as 15, not 16."})
        self.assertEqual(answer.status_code, 200, answer.content)
        self.assertEqual(answer.json()["classes"][0]["reopened"]["reason"], "Ada's first CA was keyed as 15, not 16.")

        self.send_back(self.sheet)
        with connected_to(self.stmarys):
            gradebook.set_score(self.first_ca, self.ada, 16, expected_version=gradebook.ANY_VERSION, by=self.teacher.user)
            change = Change.objects.get(kind="national-ca", action="reopened")
        self.assertIn("keyed as 15", f"{change.summary} {change.after}")

    def test_the_upload_and_the_reopen_are_never_rewritten(self):
        self.mark_uploaded()
        with connected_to(self.stmarys):
            upload = NationalCaUpload.objects.get()
            with self.assertRaises(national_ca_kept()):
                upload.delete()
            with self.assertRefusedBy("append-only"), transaction.atomic():
                NationalCaUpload.objects.filter(pk=upload.pk).update(marked_by_name="Somebody else")
            national_ca.reopen_as(self.head.user, self.stmarys, self.jss1a, self.term, "Reason.")
            with self.assertRefusedBy("append-only"), transaction.atomic():
                NationalCaReopen.objects.filter(upload=upload).delete()


def national_ca_kept():
    from results.models import NationalCaRecordIsKept

    return NationalCaRecordIsKept


# -- CA from a previous school ------------------------------------------------------------------


class PriorSchoolCaTests(NationalSetUp):
    def url(self, child=None):
        return f"/api/results/national-ca/students/{(child or self.tunde).pk}/prior-ca/"

    def add(self, member=None, **over):
        payload = {
            "session": self.term.session, "term_name": self.term.name, "subject_id": self.maths_id,
            "ca_total": 31, "ca_maximum": 40, "previous_school_name": "Hope College",
            "previous_school_nsin": "NS-HOPE", "teacher_name": "Mr Ade",
        }
        payload.update(over)
        return self.send(member or self.head, "post", self.url(), payload)

    def test_it_is_added_shown_and_logged(self):
        answer = self.add()
        self.assertEqual(answer.status_code, 200, answer.content)
        row = answer.json()["rows"][0]
        self.assertEqual((row["subject"], row["ca_total"], row["ca_maximum"], row["previous_school_name"]),
                         ("Mathematics", 31, 40, "Hope College"))
        self.assertEqual(self.get(self.head, self.url()).json()["rows"][0]["previous_school_nsin"], "NS-HOPE")
        with connected_to(self.stmarys):
            self.assertTrue(Change.objects.filter(kind="prior-school-ca").exists())

    def test_the_principal_or_the_emis_officer_adds_and_nobody_else(self):
        self.name_officer()
        self.assertEqual(self.add(self.admin).status_code, 403)
        self.assertEqual(self.add(self.teacher).status_code, 403)
        self.assertEqual(self.add(self.officer).status_code, 200)

    def test_it_is_read_only_history(self):
        self.add()
        with connected_to(self.stmarys):
            row = PriorSchoolCa.objects.get()
            row.ca_total = 1
            with self.assertRaises(national_ca_kept()):
                row.save()
            with self.assertRaises(national_ca_kept()):
                row.delete()
            with self.assertRefusedBy("append-only"), transaction.atomic():
                PriorSchoolCa.objects.filter(pk=row.pk).update(ca_total=1)
            with self.assertRefusedBy("append-only"), transaction.atomic():
                PriorSchoolCa.objects.filter(pk=row.pk).delete()
        for method in ("put", "patch", "delete"):
            self.assertIn(self.send(self.head, method, self.url(), {}).status_code, (404, 405))

    def test_a_total_over_its_maximum_or_a_wrong_session_is_refused_in_words(self):
        self.assertEqual(self.add(ca_total=41).status_code, 422)
        self.assertEqual(self.add(session="2026").status_code, 422)
        self.assertEqual(self.add(previous_school_name=" ").status_code, 422)

    def test_it_goes_in_the_file_for_that_term_and_a_later_entry_replaces_it(self):
        self.ready_class()
        self.add(ca_total=20)
        self.add(ca_total=33)
        rows = [r for r in self.rows_of(self.export(self.head)) if r["Previous school"]]

        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["Student name"], rows[0]["CA total"], rows[0]["NSIN"], rows[0]["Class"]),
                         ("Tunde Cole", "33", "NS-HOPE", "JSS 1A"))
        history = {r["ca_total"]: r["replaced"] for r in self.get(self.head, self.url()).json()["rows"]}
        self.assertEqual(history, {20: True, 33: False})


# -- NIN and NLIN from a spreadsheet ---------------------------------------------------------------


def _workbook(rows):
    book = Workbook()
    sheet = book.active
    sheet.append(["Admission number", "Student name", "NIN", "NLIN"])
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    out.name = "ids.xlsx"
    return out


class FillInFromASpreadsheetTests(NationalSetUp):
    def post(self, url, rows, member=None):
        self.login(member or self.admin)
        return self.client.post(url, {"file": _workbook(rows)}, HTTP_HOST=HOST)

    def students(self):
        return Membership.objects.filter(school=self.stmarys, role=Role.STUDENT).count()

    def test_matched_by_admission_number_and_no_child_is_added(self):
        before = self.students()
        rows = [["SM001", "Ada Obi", ADA_NIN, "NL-1"], ["SM002", "Emeka", "", "NL-2"]]
        check = self.post("/api/enrolment/roll/import/ids/check/", rows)
        self.assertEqual(check.status_code, 200, check.content)
        self.assertTrue(check.json()["fillable"])
        self.assertNotIn(ADA_NIN, check.content.decode())
        with connected_to(self.stmarys):
            self.assertFalse(StudentDetails.objects.exclude(nin="").exists(), "a check wrote")

        saved = self.post("/api/enrolment/roll/import/ids/file/", rows)
        self.assertEqual(saved.json()["updated"], 2)
        self.assertNotIn(ADA_NIN, saved.content.decode())
        with connected_to(self.stmarys):
            ada = StudentDetails.objects.get(student_membership_id=self.ada.pk)
            emeka = StudentDetails.objects.get(student_membership_id=self.emeka.pk)
        self.assertEqual((ada.nin, ada.nlin, emeka.nin, emeka.nlin), (ADA_NIN, "NL-1", "", "NL-2"))
        self.assertEqual(self.students(), before)

    def test_one_bad_row_and_nothing_is_written(self):
        rows = [["SM001", "Ada", ADA_NIN, "NL-1"], ["SM999", "Nobody", EMEKA_NIN, ""], ["SM002", "Emeka", "123", ""]]
        saved = self.post("/api/enrolment/roll/import/ids/file/", rows)
        body = saved.json()

        self.assertFalse(body["saved"])
        self.assertEqual(body["problem_rows"], 2)
        self.assertNotIn(EMEKA_NIN, saved.content.decode())
        with connected_to(self.stmarys):
            self.assertFalse(StudentDetails.objects.exclude(nin="").exists())
            self.assertFalse(StudentDetails.objects.exclude(nlin="").exists())

    def test_a_nin_twice_in_the_file_or_already_another_childs_is_a_problem(self):
        self.ids(self.emeka, nin=EMEKA_NIN)
        twice = self.post("/api/enrolment/roll/import/ids/check/", [["SM001", "", ADA_NIN, ""], ["SM003", "", ADA_NIN, ""]])
        taken = self.post("/api/enrolment/roll/import/ids/check/", [["SM001", "", EMEKA_NIN, ""]])
        self.assertFalse(twice.json()["fillable"])
        self.assertFalse(taken.json()["fillable"])
        self.assertNotIn(EMEKA_NIN, taken.content.decode())

    def test_the_ordinary_import_will_not_take_a_nin_column(self):
        book = Workbook()
        book.active.append(["Full name", "Class group", "NIN"])
        book.active.append(["New Child", "JSS 1A", ADA_NIN])
        out = io.BytesIO()
        book.save(out)
        with connected_to(self.stmarys), self.assertRaises(bulk.BulkError) as caught:
            bulk.check(self.stmarys, bulk.read_upload(out.getvalue()))
        self.assertIn("Fill in NIN and NLIN", str(caught.exception))

    def test_the_list_to_fill_in_never_holds_a_nin_and_a_teacher_cannot_have_it(self):
        self.ids(self.ada, nin=ADA_NIN, nlin="NL-1")
        answer = self.get(self.admin, "/api/enrolment/roll/import/ids/template/")
        self.assertEqual(answer.status_code, 200)
        values = [c for row in load_workbook(io.BytesIO(answer.content)).active.iter_rows(values_only=True) for c in row]
        self.assertIn("SM001", values)
        self.assertNotIn(ADA_NIN, values)
        self.assertEqual(self.get(self.teacher, "/api/enrolment/roll/import/ids/template/").status_code, 403)


# -- the page and the menu -----------------------------------------------------------------------------


class ThePageTests(NationalSetUp):
    def test_the_frame_holds_no_child_and_the_door_answers_its_three(self):
        self.ready_class()
        frame = self.get(self.head, "/results/national-ca/")
        self.assertEqual(frame.status_code, 200)
        self.assertNotIn("Ada Obi", frame.content.decode())
        self.name_officer()
        for member, status in ((self.head, 200), (self.admin, 200), (self.officer, 200), (self.teacher, 403), (self.bursar, 403)):
            with self.subTest(member=member.user.username):
                self.assertEqual(self.get(member, "/api/results/national-ca/").status_code, status)

    def test_the_emis_officer_gets_the_link_and_the_roll_by_naming(self):
        self.name_officer()
        page = self.get(self.officer, "/marking/").content.decode()
        self.assertIn('href="/results/national-ca/"', page)
        self.assertIn('href="/roll/"', page)
        self.assertNotIn('href="/results/national-ca/"', self.get(self.teacher, "/marking/").content.decode())

    def test_the_officer_at_st_marys_is_nobody_at_grace(self):
        self.name_officer()
        grace_role = grant_membership(self.officer.user, self.grace, Role.TEACHER)
        self.assertEqual(self.get(grace_role, "/api/results/national-ca/", host=THEIR_HOST).status_code, 403)

    def test_nothing_here_writes_a_dash_a_person_reads_as_punctuation(self):
        import pathlib

        from django.conf import settings

        base = pathlib.Path(settings.BASE_DIR)
        for path in (
            "results/national_ca.py", "results/national_ca_api.py", "academics/national.py",
            "static/national-ca/states.js", "static/national-ca/app.js", "static/national-ca/api.js",
            "results/templates/results/national_ca_page.html", "docs/national-ca.md",
        ):
            text = (base / path).read_text(encoding="utf-8")
            with self.subTest(path=path):
                self.assertNotIn("\u2014", text)
                self.assertNotIn("\u2013", text)
