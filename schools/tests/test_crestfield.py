"""Crestfield College, Classnode's demo school on the production server (`schools.crestfield`).

Built the real way, `School.save()` and a migrated schema, at two children a
class rather than 25 (`per_class`), beside a real school, St Mary's, which has a
term, a class, a child, a register and a principal of its own. What these hold:

- **The demo is what the brochure says** and is put back exactly by a reset.
- **It cannot see or touch another school**, over HTTP in both directions, and
  a reset changes nothing of St Mary's, in its schema or in the shared tables.
- **Nothing is sent for it**, whatever is pressed, and the second lock (the
  real phone provider refusing a fictional number) holds on its own.
- **It is never indexed**, though its website is published.
- **The demo-name guard is not loosened**: `crestfield` is not a demo name, and
  the flag cannot be put on any other school.
"""

import contextlib
import json
import shutil
import tempfile
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from django_tenants.utils import schema_context

from academics import services as academics
from academics.models import ClassGroup, Term, TermName
from accounts.models import (
    ContactChannel,
    GuardianAccount,
    GuardianContact,
    Guardianship,
    Membership,
    MembershipStatus,
    Role,
    User,
)
from accounts.services import enroll_student, grant_membership, link_guardian
from attendance import services as attendance
from attendance.models import Register
from gradebook.models import Score
from messaging.models import CodeDeliveryOutcome, FakeMessage, Outcome
from messaging.providers import Outbound, Refused
from messaging.tests.fake import SendsThroughTheFake
from schools import crestfield, demo_slugs, quiet
from schools.crestfield import people, questions, young
from schools.models import Domain, School
from schools.tests.tenants import connected_to, make_school
from timetable.publish import children_of

PASSWORDS = {"principal": "principal-pass-123", "teacher": "teacher-pass-1234", "parent": "parent-pass-12345"}
SUFFIX = "testserver"
DEMO = f"crestfield.{SUFFIX}"
OTHER = f"stmarys.{SUFFIX}"
PER_CLASS = 2


def build_demo():
    return crestfield.create(PASSWORDS, SUFFIX, write=lambda *_: None, per_class=PER_CLASS)


def build_st_marys():
    """A real school beside the demo, with something in it to see or break."""
    school = make_school("St Mary's", "stmarys", "stmarys")
    Domain.objects.create(tenant=school, domain=OTHER, is_primary=True)
    principal = grant_membership(User.objects.create_user("stm.principal", "stm-pass-12345", full_name="Mrs Bello"),
                                 school, Role.PRINCIPAL)
    child = enroll_student(User.objects.create_user("stm.ada", None, full_name="Ada Obi"), school, reference="STM/001")
    parent = User.objects.create_user("stm.parent", "stm-parent-1234", full_name="Mr Obi")
    link_guardian(parent, child)
    with connected_to(school):
        today = timezone.localdate()
        term = academics.create_term("2026/2027", TermName.FIRST, today - timedelta(days=30), today + timedelta(days=30))
        academics.set_current_term(term)
        group = ClassGroup.objects.create(name="JSS 1A", level=1)
        academics.place_student(group, term, child)
        day = today - timedelta(days=max(0, today.weekday() - 4))
        attendance.take_register(group, term, on=day, absent_ids=[], by=principal.user)
    connection.set_schema_to_public()
    return school, principal, child, parent, group.pk, term.pk, day


def counts(school):
    """Every row in a school's own schema, table by table, read from Postgres."""
    with connection.cursor() as cursor:
        cursor.execute(
            "select tablename from pg_tables where schemaname = %s order by 1", [school.schema_name]
        )
        tables = [row[0] for row in cursor.fetchall()]
        found = {}
        for table in tables:
            cursor.execute(f'select count(*) from "{school.schema_name}"."{table}"')
            found[table] = cursor.fetchone()[0]
    return found


def public_rows(school):
    return {
        "memberships": sorted(Membership.objects.filter(school=school).values_list("pk", "status", "role")),
        "guardianships": sorted(Guardianship.objects.filter(student__school=school).values_list("pk", flat=True)),
        "school": School.objects.filter(pk=school.pk).values().get(),
        "domains": sorted(Domain.objects.filter(tenant=school).values_list("domain", flat=True)),
    }


class OwnFilesRoot:
    """Each class that makes the demo writes its files under a directory of its own.

    The demo loads its website's photos (`schools.crestfield.site`) into
    `<FILES_ROOT>/crestfield/`, and the run's `FILES_ROOT` is one directory shared
    by every parallel worker (`schools.tests.runner`): two classes making the demo
    at once in two workers would write, and a reset would delete, in the same
    place. Set before `setUpTestData` makes the demo, removed after the class.
    """

    @classmethod
    def setUpClass(cls):
        cls._files_root = tempfile.mkdtemp(prefix="crestfield-files-")
        cls._own_root = override_settings(FILES_ROOT=cls._files_root)
        cls._own_root.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._own_root.disable()
        shutil.rmtree(cls._files_root, ignore_errors=True)


class DemoSchoolTests(OwnFilesRoot, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.other, cls.other_principal, cls.other_child, cls.other_parent, cls.other_group, cls.other_term, cls.other_day = (
            build_st_marys()
        )
        # St Mary's as it was before the demo existed: neither making the demo
        # nor resetting it may change a row of it.
        cls.other_before = counts(cls.other), public_rows(cls.other)
        cls.school = build_demo()
        connection.set_schema_to_public()

    def tearDown(self):
        connection.set_schema_to_public()

    def member(self, key):
        return Membership.objects.get(school=self.school, user__username=f"cfc.{key}")

    # -- what it is -----------------------------------------------------------

    def test_it_is_the_school_the_brochure_shows(self):
        school = self.school
        self.assertEqual((school.slug, school.schema_name, school.name), ("crestfield", "crestfield", crestfield.NAME))
        self.assertTrue(school.sales_demo)
        self.assertEqual(list(Domain.objects.filter(tenant=school).values_list("domain", flat=True)), [DEMO])
        roles = list(Membership.objects.filter(school=school, status=MembershipStatus.ACTIVE).values_list("role", flat=True))
        self.assertEqual(roles.count(Role.STUDENT), (12 + len(young.CLASSES)) * PER_CLASS)
        self.assertEqual(roles.count(Role.TEACHER), 15 + len(young.TEACHERS))
        for role in (Role.PRINCIPAL, Role.VICE_PRINCIPAL_ACADEMIC, Role.ADMIN, Role.BURSAR):
            self.assertEqual(roles.count(role), 1, role)
        self.assertIsNotNone(school.setup_completed_at, "every setup step holds, so it is written down")

        from fees.models import FeeLedgerEntry
        from results.models import ReleasedCard, ResultSheet
        from schoolsite.services import live_revision

        with schema_context(school.schema_name):
            secondary = {name for name, _ in crestfield.CLASSES}
            states = dict(
                ResultSheet.objects.filter(class_group__name__in=secondary).values_list("class_group__name", "state")
            )
            self.assertEqual(sorted(n for n, s in states.items() if s == "released"), sorted(crestfield.RELEASED))
            self.assertEqual(sorted(n for n, s in states.items() if s == "draft"), sorted(crestfield.OPEN))
            cards = ReleasedCard.objects.filter(class_group_name__in=secondary)
            self.assertEqual(cards.count(), len(crestfield.RELEASED) * PER_CLASS)
            self.assertEqual({c.template for c in cards}, {"ogun"})
            # Every paper of every subject each child's class takes.
            papers = sum(len(crestfield.subjects_of(name)) * 4 for name, _ in crestfield.CLASSES)
            marks = Score.objects.exclude(assessment__subject__section="primary")
            self.assertEqual(marks.count(), papers * PER_CLASS)
            self.assertEqual(Register.objects.count(), (12 + len(young.CLASSES)) * len(crestfield.term_dates(timezone.localdate())[3]))
            self.assertTrue(FeeLedgerEntry.objects.filter(kind="payment").exists())
            self.assertIsNotNone(live_revision(school), "the website is published")
            from cbt.models import ExamPin

            # JSS 3A's slips, and the demo sitters' (step 4), who are fewer than three here.
            self.assertEqual(
                ExamPin.objects.filter(cancelled_at__isnull=True).count(),
                PER_CLASS + min(PER_CLASS, crestfield.SIT_DEMO_STUDENTS),
            )
            # CBT step 3: the thirty questions in three JSS 2 banks, and one approved test.
            from cbt.models import Question, QuestionBank, Test, TestItem

            banks = {b.subject.name: b for b in QuestionBank.objects.select_related("subject")}
            self.assertEqual(sorted(banks), sorted(questions.BANK))
            self.assertEqual({b.level for b in banks.values()}, {crestfield.BANK_LEVEL})
            for subject, bank in questions.BANK.items():
                kept = sorted(Question.objects.filter(bank=banks[subject]).values_list("stem", flat=True))
                self.assertEqual(kept, sorted(text for text, _, _ in bank), subject)
            [test] = Test.objects.all()
            self.assertEqual((test.title, test.state), (crestfield.TEST_TITLE, "published"))
            self.assertEqual(
                sorted(test.audience.values_list("class_group__name", flat=True)), sorted(crestfield.TEST_CLASSES)
            )
            # CBT step 4: sittable from a minute or two after the build, for twelve hours.
            self.assertLessEqual(test.opens_at - timezone.now(), timedelta(minutes=2))
            self.assertEqual(test.closes_at - test.opens_at, timedelta(hours=crestfield.TEST_OPEN_HOURS))
            self.assertTrue(test.calculator)
            self.assertTrue(test.code_digest)
            items = list(TestItem.objects.filter(test=test))
            self.assertEqual(len(items), 10)
            self.assertEqual({i.origin_question.bank.subject.name for i in items}, {"Mathematics"})
            moves = list(test.state_changes.order_by("id").values_list("to_state", flat=True))
            self.assertEqual(moves, ["submitted", "published"])
            # CBT step 5: some of JSS 2B have sat it, in a sitting opened and closed by
            # hand, so its results and Send to CA have numbers; nothing is released.
            from cbt import marking
            from cbt.models import Attempt, SittingControl, TestRelease

            attempts = list(Attempt.objects.filter(test=test))
            self.assertEqual(len(attempts), min(PER_CLASS, crestfield.SAT_STUDENTS))
            self.assertEqual({a.class_group_name for a in attempts}, {crestfield.SAT_CLASS})
            self.assertTrue(all(not a.is_open and a.started_at < timezone.now() for a in attempts))
            scores = marking.scores_of(test)
            self.assertEqual(len(scores), len(attempts))
            self.assertTrue(any(m.answered for m in scores.values()))
            self.assertEqual(
                list(SittingControl.objects.filter(test=test).values_list("class_group_name", "kind")),
                [
                    (crestfield.SIT_DEMO_CLASS, "opened"),
                    (crestfield.SAT_CLASS, "closed"),
                    (crestfield.SAT_CLASS, "opened"),
                ],
            )
            self.assertFalse(TestRelease.objects.exists())

    def test_its_nursery_and_primary_are_marked_by_their_class_teachers(self):
        """`schools.crestfield.young`: one primary class released on the Standard card, one
        waiting for the principal, one still open, and nursery with registers and no results."""
        from results.models import ReleasedCard, ResultSheet

        self.assertEqual(self.school.sections, ["nursery", "primary", "junior", "senior"])
        with schema_context(self.school.schema_name):
            states = dict(
                ResultSheet.objects.filter(class_group__section__in=["nursery", "primary"]).values_list(
                    "class_group__name", "state"
                )
            )
            self.assertEqual(sorted(states), ["Primary 1", "Primary 3", "Primary 6"])
            self.assertEqual([n for n, s in states.items() if s == "released"], list(young.RELEASED))
            self.assertEqual([n for n, s in states.items() if s == "draft"], list(young.OPEN))
            cards = list(ReleasedCard.objects.filter(class_group_name__in=young.RELEASED))
            self.assertEqual(len(cards), PER_CLASS)
            self.assertEqual({(c.template, c.position_printed) for c in cards}, {("standard", False)})
            keepers = {self.member(key).user_id for key in ("p1", "p3", "p6")}
            marks = Score.objects.filter(assessment__subject__section="primary")
            self.assertEqual(set(marks.values_list("recorded_by_id", flat=True)), keepers)
            self.assertFalse(Score.objects.filter(assessment__subject__section="nursery").exists())
            pupils = Membership.objects.filter(school=self.school, reference__isnull=False, role=Role.STUDENT)
            self.assertTrue(all(name.isascii() for name in pupils.values_list("user__full_name", flat=True)))

    def test_two_files_are_shared_one_with_staff_and_one_with_a_class(self):
        from fileshare import shares
        from fileshare.models import FileOpening, Share, ShareEmail
        from files.models import StoredFile
        from schools.crestfield import shared_files

        teacher, parent = (self.member(key).user for key in ("teacher", "parent"))
        with connected_to(self.school):
            circular, practice = Share.objects.order_by("id")
            self.assertEqual((circular.audience, practice.audience), ("all_staff", "parents"))
            self.assertEqual(circular.recipients.count(), 23, "all twenty four staff but the principal, who sent it")
            self.assertEqual(practice.sender_id, teacher.pk)
            self.assertEqual(practice.audience_label, "Parents of JSS 2A")
            self.assertEqual(FileOpening.objects.filter(file__share=circular).count(), len(shared_files.OPENED_BY))
            for user, share in ((teacher, circular), (parent, practice)):
                file = share.files.get()
                self.assertIsNotNone(shares.open_file_as(user, self.school, file.file_key))
                self.assertFalse(FileOpening.objects.filter(recipient__user_id=user.pk).exists(), "theirs shows New")
            self.assertEqual(
                sorted(StoredFile.objects.filter(kind="shared_file").values_list("state", flat=True)), ["ready", "ready"]
            )
            self.assertFalse(ShareEmail.objects.exists())
        with connected_to(self.other):
            self.assertFalse(Share.objects.exists())

    def test_a_note_and_two_assignments_with_work_sent_in(self):
        from homework import family
        from homework.models import Mark, Post, Submission, SubmissionFile

        teacher, parent = (self.member(key).user for key in ("teacher", "parent"))
        with connected_to(self.school):
            note, typed, photos = Post.objects.order_by("id")
            self.assertEqual((note.kind, typed.answer_by, photos.answer_by), ("note", "typed", "upload"))
            self.assertEqual({p.class_name for p in (note, typed, photos)}, {"JSS 2A"})
            self.assertEqual({p.by_id for p in (note, typed, photos)}, {teacher.pk})
            sent = Submission.objects.filter(post=typed).order_by("at")
            self.assertEqual([s.late for s in sent], [False, True], "one each from the two in the class")
            self.assertEqual(Submission.objects.filter(post=photos, late=False).count(), PER_CLASS - 1)
            self.assertEqual(SubmissionFile.objects.count(), PER_CLASS - 1)
            self.assertEqual(Mark.objects.filter(returned__isnull=False).count(), 1)
            self.assertEqual(Mark.objects.count(), 1, "the late one is still to be marked")
            self.assertTrue(all(name.isascii() for name in Submission.objects.values_list("student_name", flat=True)))

            # What `cfc.parent` opens: one returned, one still due, and the note.
            child, group = next((c, g) for c, g in children_of(parent, self.school) if g and g.name == "JSS 2A")
            states = [i.state for i in family.items_for(family.Child(child, group), timezone.now())]
            self.assertEqual(sorted(states), ["due", "read", "returned"])
        with connected_to(self.other):
            self.assertFalse(Post.objects.exists())

    def test_one_bus_two_routes_and_their_riders_with_the_fee_on_each_bill(self):
        """`schools.crestfield.transport`: every fee a charge, one pupil moved with both
        suggestions taken, and the demo's own teacher and parent have something to open."""
        from schools.crestfield import transport as bus_data
        from transport import access, family
        from transport.models import Bus, Rider, Route

        self.school.refresh_from_db()
        teacher, parent = (User.objects.get(username=f"cfc.{key}") for key in ("teacher", "parent"))
        with schema_context(self.school.schema_name):
            [bus] = Bus.objects.all()
            self.assertEqual([r.name for r in Route.objects.order_by("name")], ["Kuto route", "Obantoko route"])
            self.assertEqual([b.pk for b in access.buses_of(teacher, self.school)], [bus.pk])
            riders = list(Rider.objects.select_related("charge__entry", "stop__route"))
            self.assertTrue(riders)
            self.assertTrue(all(r.charge.entry.student_membership_id == r.student_membership_id for r in riders))
            [ended] = [r for r in riders if r.ended_on]
            self.assertIn(bus_data.REASON, ended.credit.entry.narration)
            self.assertLess(-ended.credit.entry.amount_kobo, ended.charge.entry.amount_kobo)
            rides = family.children_on_buses(parent, self.school)
            self.assertEqual([place.stop.name for _child, _group, place in rides], ["Panseke Junction"] * 2)
        with connected_to(self.other):
            self.assertFalse(Bus.objects.exists() or Rider.objects.exists())
        self.other.refresh_from_db()
        self.assertFalse(self.other.transport_on)

    def test_the_money_pages_have_something_to_show(self):
        """A balance from last session, a student who left owing, two terms of expenses and
        one reversed: and the list still adds up to what the ledger says."""
        from django.db.models import Sum

        from fees.models import FeeLedgerEntry
        from money import debtors, income, periods
        from money.models import Expense

        with schema_context(self.school.schema_name):
            terms = periods.in_order()
            term = Term.objects.get(is_current=True)
            found = debtors.build(self.school, term, terms=terms)
            ledger = FeeLedgerEntry.objects.aggregate(kobo=Sum("amount_kobo"))["kobo"]
            report = income.build(self.school, periods.of_term(terms, term), terms)
            [reversal] = Expense.objects.filter(reverses__isnull=False)
        self.assertEqual(found.totals["owed_kobo"] - found.working.credit_kobo, ledger)
        self.assertTrue(any(row.brought_forward_kobo > 0 for row in found.rows))
        [gone] = [section for section in found.sections if section.key == debtors.LEFT]
        self.assertEqual([(r.student, r.guardian, r.class_name) for r in gone.rows],
                         [("Tunde Oyelaran", "Mr Femi Oyelaran", "SS 3B")])
        self.assertTrue(gone.rows[0].phone.startswith("+1"), "a number reserved for fiction")
        self.assertGreater(report.now.received_kobo, 0)
        self.assertEqual(report.now.payments_reversed_kobo, crestfield.money.KEYED_TWICE[1] * 100)
        self.assertTrue(report.previous.received_kobo and report.previous.spent_kobo)
        self.assertEqual(reversal.reason, crestfield.money.MISTAKE_REASON)

    def test_payroll_has_two_locked_months_and_a_draft_with_something_to_look_at(self):
        """`docs/demo-school.md`: the principal may look, and only the teacher's own payslips are theirs."""
        from payroll import authority, runs
        from payroll.models import PayrollLine, PayrollRun

        with schema_context(self.school.schema_name):
            principal = User.objects.get(username="cfc.principal")
            teacher = User.objects.get(username="cfc.teacher")
            self.assertTrue(authority.may_read(principal, self.school))
            self.assertFalse(authority.may_prepare(principal, self.school))
            self.assertFalse(authority.may_read(teacher, self.school))
            draft, *locked = PayrollRun.objects.order_by("-month")
            self.assertEqual([draft.state, *(r.state for r in locked)], ["draft", "locked", "locked"])
            page = runs.build(draft)
            slips = PayrollLine.objects.filter(staff__user_id=teacher.pk).count()
        everybody = len(people.OFFICE) + len(people.TEACHERS) + len(young.TEACHERS) + len(crestfield.payroll.OTHERS)
        self.assertEqual(len(page.people), everybody)
        self.assertEqual(slips, 2)
        joined = [n for key, n, _ in people.TEACHERS if key == crestfield.payroll.JOINED]
        self.assertIn(joined[0], json.dumps([w["text"] for p in page.people for w in p.warnings if w["key"] == "part-month"]))
        self.assertEqual(sorted(c.staff.full_name for c in page.changes), sorted(
            n for key, n, _ in people.TEACHERS if key in (crestfield.payroll.JOINED, crestfield.payroll.MOVED_BANK)))

    def test_a_reset_prints_a_code_and_pins_that_open_the_test_at_sit(self):
        """`crestfield reset` prints the test code and three JSS 2A students' PINs (two
        here, where a class has two), and they open the door once the test opens."""
        import json
        import re
        from unittest import mock

        said = []
        crestfield.reset({}, write=said.append, per_class=PER_CLASS)
        text = "\n".join(said)
        code = re.search(r"test code ([A-Z]{6})", text).group(1)
        sitters = re.findall(r"admission number (\S+), PIN (\d{4} \d{4})", text)
        self.assertEqual(len(sitters), min(PER_CLASS, crestfield.SIT_DEMO_STUDENTS))
        with schema_context(self.school.schema_name):
            from cbt.models import Test

            opens = Test.objects.get().opens_at
        connection.set_schema_to_public()
        with mock.patch("django.utils.timezone.now", return_value=opens + timedelta(minutes=5)):
            for number, pin in sitters:
                with self.subTest(number=number):
                    response = self.client.post(
                        "/sit/api/door/", data=json.dumps({"code": code, "admission_number": number, "pin": pin}),
                        content_type="application/json", HTTP_HOST=DEMO,
                    )
                    connection.set_schema_to_public()
                    self.assertEqual(response.status_code, 200, response.content)
                    self.assertEqual(response.json()["student"]["class_name"], crestfield.SIT_DEMO_CLASS)
                    self.assertTrue(response.json()["test"]["calculator"])

    def test_its_applicants_are_at_every_stage_but_accepted_and_the_form_is_open(self):
        from admissions import services
        from admissions.models import Application, ApplicationEvent
        from messaging.reserved import is_fictional_phone
        from schools.crestfield import applicants

        year = timezone.localdate().year
        with schema_context(self.school.schema_name):
            kept = list(Application.objects.order_by("pk"))
            self.assertEqual([a.reference for a in kept], [f"CFC-APP-{year}-{n:04d}" for n in range(1, 11)])
            self.assertEqual([a.status for a in kept], [row[-1] for row in applicants.APPLICANTS])
            self.assertTrue(all(is_fictional_phone(a.guardian_phone) for a in kept))
            self.assertTrue(all(a.guardian_email.endswith("@example.com") for a in kept))
            self.assertFalse([a for a in kept if a.student_membership_id], "the roll stays as it is")
            self.assertEqual([level.name for level in services.open_levels(self.school)], list(applicants.OPEN))
            self.assertTrue(all(ApplicationEvent.objects.filter(application=a).exists() for a in kept))
        self.assertContains(self.client.get("/apply/", HTTP_HOST=DEMO), "Apply for a place")
        with schema_context(self.other.schema_name):
            self.assertFalse(Application.objects.exists())

    def test_the_timetable_is_whole_published_and_shows_what_the_brochure_shows(self):
        from django.db.models import F, Sum

        from timetable import publish, services as timetable
        from timetable.models import Lesson, LessonClass, Publication, Room

        with schema_context(self.school.schema_name):
            term = Term.objects.get(is_current=True)
            live = Publication.objects.get(term=term)
            self.assertFalse(live.staff_only)
            self.assertFalse(timetable.has_unpublished_changes(term))
            self.assertEqual(sorted(Room.objects.values_list("name", flat=True)), ["ICT Room", "Laboratory"])
            for name, _ in crestfield.CLASSES:
                booked = LessonClass.objects.filter(class_group__name=name).aggregate(
                    n=Sum(F("last_period") - F("first_period") + 1)
                )["n"]
                self.assertEqual(booked, sum(crestfield.PERIODS[c] for c in crestfield.subjects_of(name)), name)
            self.assertTrue(Lesson.objects.filter(first_period__lt=F("last_period")).exists(), "a double")
            self.assertTrue(Lesson.objects.filter(is_split=True).exists(), "an elective split")
            self.assertEqual(
                {l.bookings.count() for l in Lesson.objects.filter(subject__code="BIO", first_period__lt=F("last_period"))},
                {2}, "both arms at one practical",
            )
            names = " ".join(str(v) for v in Lesson.objects.values_list("subject__name", flat=True))
            self.assertTrue(names.isascii())
            self.assertIsNotNone(publish.live(term, for_family=True))
        connection.set_schema_to_public()
        self.client.force_login(User.objects.get(username="cfc.parent"))
        family = self.client.get("/api/timetable/family/", HTTP_HOST=DEMO).json()
        self.assertEqual(len(family["children"]), 2)
        self.assertTrue(all(child["week"] for child in family["children"]))
        self.client.force_login(User.objects.get(username="cfc.teacher"))
        mine = self.client.get("/api/timetable/mine/", HTTP_HOST=DEMO)
        self.assertEqual((mine.status_code, bool(mine.json()["week"])), (200, True))

    def test_the_parent_sees_two_released_cards(self):
        parent = User.objects.get(username="cfc.parent")
        children = Guardianship.objects.filter(guardian=parent).values_list("student__user__full_name", flat=True)
        self.assertEqual(sorted(children), sorted(full for _, full, _ in people.PARENT_CHILDREN))
        self.client.force_login(parent)
        index = self.client.get("/api/results/cards/", HTTP_HOST=DEMO)
        self.assertEqual(index.status_code, 200, index.content)

    def test_only_three_logins_have_a_password_and_they_take_the_ones_given(self):
        for key, password in PASSWORDS.items():
            user = User.objects.get(username=f"cfc.{key}")
            self.assertTrue(user.check_password(password), key)
        others = User.objects.filter(username__startswith="cfc.").exclude(username__in=[f"cfc.{k}" for k in PASSWORDS])
        self.assertTrue(others.exists())
        self.assertFalse([u.username for u in others if u.has_usable_password()])

    def test_every_contact_is_reserved_for_fiction(self):
        emails = User.objects.filter(username__startswith="cfc.").exclude(email=None).values_list("email", flat=True)
        self.assertTrue(emails)
        self.assertTrue(all(e.endswith("@example.com") for e in emails), emails)
        phones = GuardianContact.objects.filter(guardian__user__username__startswith="cfc.")
        self.assertTrue(phones.exists())
        from messaging.reserved import is_fictional_phone

        self.assertTrue(all(is_fictional_phone(c.value) for c in phones))
        self.assertFalse(User.objects.filter(username__startswith="cfc.").exclude(phone=None).exists())

    # -- making it twice, and the guard ---------------------------------------

    def test_a_second_create_refuses_and_changes_nothing(self):
        before = public_rows(self.school)
        with self.assertRaisesMessage(crestfield.Refused, "already here"):
            build_demo()
        self.assertEqual(public_rows(self.school), before)

    def test_the_command_wants_every_password_before_it_does_anything(self):
        schools = School.objects.count()
        with mock.patch.dict("os.environ", {"CRESTFIELD_PRINCIPAL_PASSWORD": "long-enough-123"}, clear=False):
            with self.assertRaisesMessage(CommandError, "CRESTFIELD_TEACHER_PASSWORD"):
                call_command("crestfield", "create", "--domain-suffix", SUFFIX, stdout=StringIO())
        self.assertEqual(School.objects.count(), schools)

    def test_crestfield_is_not_a_demo_name_and_the_guard_is_as_it_was(self):
        self.assertFalse(demo_slugs.is_demo_name(crestfield.SLUG))
        self.assertEqual(demo_slugs.DEMO_SLUGS, frozenset({"sunrise-demo", "harbour-demo", "showcase-demo"}))
        with override_settings(DEBUG=False), mock.patch.dict("os.environ", {"DEMO_SERVER": ""}):
            demo_slugs.refuse_if_demo_schools_exist()  # production starts with the demo school in it

    def test_no_other_school_can_carry_the_flag(self):
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            School.objects.filter(pk=self.other.pk).update(sales_demo=True)
        self.assertIn("only_crestfield_is_the_sales_demo", str(caught.exception))

    def test_reset_refuses_a_crestfield_that_is_not_the_demo(self):
        School.objects.filter(pk=self.school.pk).update(sales_demo=False)
        before = counts(self.school)
        with self.assertRaisesMessage(crestfield.Refused, "not Classnode's demo school"):
            crestfield.reset({}, write=lambda *_: None, per_class=PER_CLASS)
        self.assertEqual(counts(self.school), before)

    # -- reset ------------------------------------------------------------------

    def test_making_the_demo_touched_no_other_school(self):
        self.assertEqual((counts(self.other), public_rows(self.other)), self.other_before)

    def test_reset_puts_back_what_a_demo_changed_and_touches_no_other_school(self):
        other_schema, other_public = self.other_before
        principal = self.member("principal")
        ids = dict(Membership.objects.filter(school=self.school).values_list("user__username", "pk"))

        # What a visit might leave behind: a mark changed, a teacher suspended,
        # a child added, a stranger linked as a guardian.
        with schema_context(self.school.schema_name):
            from academics.models import ClassPlacement

            still_open = ClassGroup.objects.get(name="JSS 2B")
            ids_there = ClassPlacement.objects.student_ids(still_open, Term.objects.get(is_current=True))
            score = Score.objects.filter(student_membership_id__in=ids_there).order_by("pk").first()
            Score.objects.filter(pk=score.pk).update(value=0)
            which = (score.assessment.subject.code, score.assessment.name, score.student_membership_id)
            # And a question rewritten during the visit.
            from cbt.models import Question

            Question.objects.filter(pk=Question.objects.order_by("pk").first().pk).update(stem="Changed in a visit")
        Membership.objects.filter(pk=self.member("t03").pk).update(status=MembershipStatus.SUSPENDED)
        newcomer = enroll_student(User.objects.create_user("walk.in", None, full_name="Walk In"), self.school)
        stranger = User.objects.create_user("stranger", None, full_name="A Stranger")
        link_guardian(stranger, self.member("s001"))

        crestfield.reset({}, write=lambda *_: None, per_class=PER_CLASS)

        self.assertEqual(counts(self.other), other_schema, "St Mary's own schema is untouched")
        self.assertEqual(public_rows(self.other), other_public, "and so are its shared rows")
        self.assertEqual(Membership.objects.get(pk=self.member("t03").pk).status, MembershipStatus.ACTIVE)
        self.assertEqual(Membership.objects.get(pk=newcomer.pk).status, MembershipStatus.ENDED)
        self.assertFalse(Guardianship.objects.filter(guardian=stranger).exists())
        # The same people keep the same memberships, so nothing in the new schema dangles.
        again = dict(Membership.objects.filter(school=self.school).values_list("user__username", "pk"))
        self.assertEqual({k: v for k, v in again.items() if k in ids}, ids)
        with schema_context(self.school.schema_name):
            back = Score.objects.get(assessment__subject__code=which[0], assessment__name=which[1],
                                     student_membership_id=which[2])
            self.assertNotEqual(back.value, 0)
            from cbt.models import Question, Test

            self.assertEqual(Question.objects.count(), 30)
            self.assertFalse(Question.objects.filter(stem="Changed in a visit").exists())
            self.assertEqual(list(Test.objects.values_list("state", flat=True)), ["published"])
        self.assertTrue(User.objects.get(pk=principal.user_id).check_password(PASSWORDS["principal"]),
                        "a reset without passwords keeps them")

    def test_a_reset_leaves_only_the_new_crest_on_disk_and_no_other_schools_files(self):
        from files import service, storage
        from files.kinds import Kind
        from files.tests import samples

        with schema_context(self.school.schema_name):
            before = service.current("crest")
        with schema_context(self.other.schema_name):
            theirs = service.accept(Kind.CREST, samples.logo(), slot="crest")

        crestfield.reset({}, write=lambda *_: None, per_class=PER_CLASS)

        with schema_context(self.school.schema_name):
            after = service.current("crest")
        self.assertNotEqual(after.key, before.key)
        self.assertFalse(storage.path_of(self.school.schema_name, before.key, "card.png").exists())
        kept = sorted(p.name for p in (storage.root() / self.school.schema_name).rglob("*") if p.is_file())
        # The new crest and the website's photos (loaded again by `schools.crestfield.site`), and nothing else.
        with schema_context(self.school.schema_name):
            from files.models import StoredFile

            now = list(StoredFile.objects.filter(schema_name=self.school.schema_name))
        self.assertIn(after.key, {f.key for f in now})
        self.assertNotIn(before.key, {f.key for f in now})
        self.assertEqual(kept, sorted(f"{f.key}-{v}" for f in now for v in f.variants))
        self.assertTrue(storage.path_of(self.other.schema_name, theirs.key, "card.png").is_file())

    def test_the_schema_reset_drops_is_the_demos_and_no_other(self):
        """`rebuild_schema` asks the database, not the row in hand, before it drops."""
        impostor = School.objects.get(pk=self.other.pk)
        impostor.sales_demo, impostor.slug, impostor.schema_name = True, "crestfield", "stmarys"
        before = counts(self.other)
        with self.assertRaises(AssertionError):
            crestfield.rebuild_schema(impostor)
        self.assertEqual(counts(self.other), before)

    # -- access ----------------------------------------------------------------

    def register_url(self, group, term, day):
        return f"/api/attendance/classes/{group}/terms/{term}/{day}/"

    def test_the_demo_principal_reads_the_demo_and_not_st_marys(self):
        self.client.force_login(self.member("principal").user)
        with schema_context(self.school.schema_name):
            group = ClassGroup.objects.get(name="JSS 1A")
            term = Term.objects.get(is_current=True)
        own = self.client.get(self.register_url(group.pk, term.pk, term.ends_on), HTTP_HOST=DEMO)
        self.assertEqual(own.status_code, 200, "the control: the same session reads its own school")
        theirs = self.client.get(self.register_url(self.other_group, self.other_term, self.other_day), HTTP_HOST=OTHER)
        self.assertEqual(theirs.status_code, 403)

    def test_the_demo_principal_cannot_write_at_st_marys(self):
        self.client.force_login(self.member("principal").user)
        before = counts(self.other)
        answer = self.client.put(
            self.register_url(self.other_group, self.other_term, self.other_day),
            data=json.dumps({"absent_ids": [self.other_child.pk]}), content_type="application/json", HTTP_HOST=OTHER,
        )
        self.assertEqual(answer.status_code, 403)
        self.assertEqual(counts(self.other), before)

    def test_the_demo_parent_cannot_read_a_st_marys_card(self):
        self.client.force_login(User.objects.get(username="cfc.parent"))
        answer = self.client.get(f"/api/results/cards/{self.other_child.pk}/{self.other_term}/", HTTP_HOST=OTHER)
        self.assertEqual(answer.status_code, 403)
        own = self.client.get("/api/results/cards/", HTTP_HOST=DEMO)
        self.assertEqual(own.status_code, 200)
        self.assertNotIn("Ada Obi", own.content.decode())

    def test_st_marys_cannot_read_or_write_the_demo(self):
        self.client.force_login(self.other_principal.user)
        with schema_context(self.school.schema_name):
            group = ClassGroup.objects.get(name="JSS 1A")
            term = Term.objects.get(is_current=True)
        url = self.register_url(group.pk, term.pk, term.ends_on)
        self.assertEqual(self.client.get(url, HTTP_HOST=DEMO).status_code, 403)
        before = counts(self.school)
        answer = self.client.put(url, data=json.dumps({"absent_ids": []}), content_type="application/json", HTTP_HOST=DEMO)
        self.assertEqual(answer.status_code, 403)
        self.assertEqual(counts(self.school), before)

    # -- the website's photos -----------------------------------------------------

    def test_the_website_shows_the_photos_classnodes_own_site_uses(self):
        """Three stock photos of adults, through the upload service: the slideshow, the portrait and the album."""
        from schools.crestfield import site
        from schoolsite import sections
        from schoolsite.models import Album, Page, PageKey, SectionKind, SitePicture
        from files.models import StoredFile, State

        self.assertEqual(site.PHOTO_DIR.parent.name, "website", "the photos Classnode's own site serves")
        self.assertEqual(sorted(p["file"] for p in site.PHOTOS),
                         ["bursar-880.webp", "principal-600.webp", "teacher-880.webp"])
        for photo in site.PHOTOS:
            self.assertTrue((site.PHOTO_DIR / photo["file"]).is_file(), photo["file"])
        with schema_context(self.school.schema_name):
            home = Page.objects.get(key=PageKey.HOME)
            hero = home.sections.get(kind=SectionKind.HERO)
            message = home.sections.get(kind=SectionKind.PRINCIPAL_MESSAGE)
            slides = sections.hero_slides(hero.data)
            self.assertEqual(len(slides), len(site.PHOTOS), "every photo is in the slideshow")
            rows = {p.pk: p for p in SitePicture.objects.filter(pk__in=[*slides, message.data["portrait"]])}
            self.assertEqual([rows[i].alt for i in slides], [p["alt"] for p in site.PHOTOS])
            self.assertEqual(rows[message.data["portrait"]].use, "portrait")
            self.assertEqual(rows[message.data["portrait"]].alt, site.PORTRAIT_ALT)
            album = Album.objects.get()
            self.assertIsNotNone(album.published, "the album is on the site")
            gallery = list(album.photos.order_by("position"))
            self.assertEqual([p.caption for p in gallery], [p["caption"] for p in site.PHOTOS], "the same photos")
            for picture, photo in zip([rows[i] for i in slides] + gallery, site.PHOTOS * 2):
                self.assertEqual((picture.focal_x, picture.focal_y), (photo["focal"]["x"], photo["focal"]["y"]))
            # Each went through the upload service: ready, with the sizes it makes, and nothing else kept.
            stored = list(StoredFile.objects.filter(key__in=[p.file_key for p in SitePicture.objects.all()]))
            self.assertEqual(len(stored), 3 + 1 + 3)
            for item in stored:
                self.assertEqual(item.state, State.READY)
                self.assertTrue(any(name.endswith(".avif") for name in item.variants), item.variants)

    def test_the_page_names_every_photo_and_no_drawn_scene_is_left(self):
        page = self.client.get("/", HTTP_HOST=DEMO).content.decode()
        for words in ("smiling at her desk", "holding a phone", "checking papers at a laptop"):
            self.assertIn(words, page)
        gallery = self.client.get("/gallery/", HTTP_HOST=DEMO)
        self.assertEqual(gallery.status_code, 200)
        self.assertIn("Around the school", gallery.content.decode())
        self.assertNotIn("The main gate", page)

    # -- never indexed ----------------------------------------------------------

    def test_its_published_site_is_never_indexed(self):
        home = self.client.get("/", HTTP_HOST=DEMO)
        self.assertEqual(home.status_code, 200)
        self.assertIn("Crestfield", home.content.decode())
        self.assertEqual(home.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertEqual(self.client.get("/sitemap.xml", HTTP_HOST=DEMO).status_code, 404)
        robots = self.client.get("/robots.txt", HTTP_HOST=DEMO).content.decode()
        self.assertTrue(robots.rstrip().endswith("Disallow: /"), robots)
        self.assertNotIn("Sitemap:", robots)

    # -- nothing is sent --------------------------------------------------------

    def test_an_invitation_is_refused_and_leaves_nothing_behind(self):
        self.client.force_login(self.member("admin").user)
        before = Membership.objects.count(), User.objects.count()
        answer = self.client.post(
            f"/api/schools/{crestfield.SLUG}/invitations/",
            data=json.dumps({"role": "teacher", "email": "someone@realschool.ng", "full_name": "Some One"}),
            content_type="application/json", HTTP_HOST=DEMO,
        )
        self.assertEqual(answer.status_code, 409, answer.content)
        self.assertIn("switched off", answer.content.decode())
        self.assertEqual((Membership.objects.count(), User.objects.count()), before)

    def test_its_notices_cannot_be_switched_on(self):
        from notices.models import NoticeSettings

        self.client.force_login(self.member("principal").user)
        answer = self.client.post(
            "/api/notices/settings/", data=json.dumps({"payment_receipts": True, "absence_alerts": True}),
            content_type="application/json", HTTP_HOST=DEMO,
        )
        self.assertEqual(answer.status_code, 409, answer.content)
        with schema_context(self.school.schema_name):
            row = NoticeSettings.objects.filter(pk=1).first()
            self.assertFalse(row and (row.payment_receipts or row.absence_alerts))


class NothingLeavesTests(OwnFilesRoot, SendsThroughTheFake, TestCase):
    """The switch at each send, with the fake provider on: nothing reaches its outbox."""

    @classmethod
    def setUpTestData(cls):
        cls.school = build_demo()
        cls.other = build_st_marys()[0]
        connection.set_schema_to_public()

    def tearDown(self):
        connection.set_schema_to_public()

    def result_notices_written_anyway(self):
        """Write result notices (switched on by hand) and send each: what each send said."""
        from notices import services as notices
        from notices import tasks
        from notices.models import Notice, NoticeOutcome, NoticeSettings
        from results.models import ResultSheet

        principal = Membership.objects.get(school=self.school, role=Role.PRINCIPAL).user
        with schema_context(self.school.schema_name):
            NoticeSettings.objects.update_or_create(pk=1, defaults={"result_notices": True})
            sheet = ResultSheet.objects.get(class_group__name="JSS 2A")
            # 10:00 UTC (11:00 in Lagos, inside the sending hours) *yesterday*, so the
            # notices are already due whatever time of day this runs. 10:00 today was
            # still to come before 10:00 UTC, and `send_notice` holds a notice that is
            # not yet due without saying anything: the test failed every morning.
            now = (timezone.now() - timedelta(days=1)).replace(hour=10)
            with mock.patch("notices.tasks.send_notice.apply_async"):
                with self.captureOnCommitCallbacks(execute=True):
                    notices.tell_families(sheet, actor=principal, now=now)
            ids = list(Notice.objects.values_list("pk", flat=True))
            self.assertTrue(ids, "the parents have verified phones, so notices were written")
            with mock.patch("notices.hours.send_after", side_effect=lambda when: when):
                for pk in ids:
                    tasks.send_notice(self.school.schema_name, pk)
            return set(NoticeOutcome.objects.values_list("said", flat=True))

    def test_result_notices_written_anyway_are_not_sent(self):
        """The second lock: notices that got written (say, switched on by hand) go nowhere."""
        from notices.models import NoticeOutcome

        self.assertEqual(self.result_notices_written_anyway(), {NoticeOutcome.Said.SWITCHED_OFF})
        self.assertFalse(FakeMessage.objects.exists())

    def test_the_same_at_eight_in_the_morning_utc(self):
        """The time of day the test above used to fail at: before 10:00 UTC, with the clock stopped there."""
        from notices.models import NoticeOutcome

        eight = timezone.now().replace(hour=8, minute=0, second=0, microsecond=0)
        with mock.patch("django.utils.timezone.now", return_value=eight):
            said = self.result_notices_written_anyway()
        self.assertEqual(said, {NoticeOutcome.Said.SWITCHED_OFF})
        self.assertFalse(FakeMessage.objects.exists())

    def test_a_guardian_only_here_gets_no_sign_in_code(self):
        from accounts.guardian_contacts import request_sign_in_code

        contact = GuardianContact.objects.get(guardian__user__username="cfc.parent")
        self.deliver(lambda: request_sign_in_code(contact))
        self.assertEqual(
            list(CodeDeliveryOutcome.objects.values_list("outcome", flat=True)), [Outcome.SWITCHED_OFF]
        )
        self.assertFalse(FakeMessage.objects.exists())

    def test_a_guardian_also_at_a_real_school_still_gets_their_code(self):
        """The control: the switch is the demo's, not every guardian's who was typed into it."""
        from accounts.guardian_contacts import request_sign_in_code

        parent = User.objects.get(username="cfc.g001")
        child = enroll_student(User.objects.create_user("stm.kid", None, full_name="Kid"), self.other)
        link_guardian(parent, child)
        Membership.objects.filter(user=parent, school=self.other).update(status=MembershipStatus.ACTIVE)
        contact = GuardianContact.objects.get(guardian__user=parent)
        self.deliver(lambda: request_sign_in_code(contact))
        self.assertEqual(list(CodeDeliveryOutcome.objects.values_list("outcome", flat=True)), [Outcome.ACCEPTED])

    def test_a_code_the_demo_asks_for_is_not_sent(self):
        from accounts.guardian_contacts import request_verification

        parent = User.objects.create_user("typed.in", None, full_name="Typed In")
        link_guardian(parent, Membership.objects.get(school=self.school, user__username="cfc.s002"))
        account = GuardianAccount.objects.create(user=parent)
        contact = GuardianContact.objects.create(
            guardian=account, channel_type=ContactChannel.PHONE, value="+2348031234567",
            created_by=Membership.objects.get(school=self.school, role=Role.ADMIN).user,
        )
        self.deliver(lambda: request_verification(contact, school_id=self.school.pk))
        self.assertEqual(list(CodeDeliveryOutcome.objects.values_list("outcome", flat=True)), [Outcome.SWITCHED_OFF])
        self.assertFalse(FakeMessage.objects.exists())

    def test_the_daily_money_summary_is_not_processed(self):
        from notices import daily_summary
        from notices.models import MoneySummarySent, NoticeSettings

        with connected_to(self.school):
            NoticeSettings.objects.update_or_create(pk=1, defaults={"daily_money_summary": True})
            self.assertFalse(daily_summary.send_summary(self.school, timezone.localdate()))
            self.assertFalse(MoneySummarySent.objects.exists())


class FictionalNumbersTests(SimpleTestCase):
    def test_the_real_phone_provider_refuses_a_fictional_number_before_it_calls_out(self):
        from messaging.termii import TermiiProvider

        outbound = Outbound(channel_type="phone", address="+12015550123", kind="x", text="t")
        with override_settings(TERMII_API_KEY="k", TERMII_SENDER_ID="Classnode"), \
                mock.patch("urllib.request.urlopen") as urlopen:
            with self.assertRaises(Refused):
                TermiiProvider().send(outbound)
        urlopen.assert_not_called()

    def test_which_numbers_are_fictional(self):
        from messaging.reserved import is_fictional_phone

        for number in ("+12015550100", "+12075550199", people.guardian_phone(0), people.guardian_phone(599)):
            self.assertTrue(is_fictional_phone(number), number)
        for number in ("+2348031234567", "+12015550200", "+12015551234", ""):
            self.assertFalse(is_fictional_phone(number), number)

    def test_is_quiet_reads_the_flag(self):
        self.assertTrue(quiet.is_quiet(School(sales_demo=True)))
        self.assertFalse(quiet.is_quiet(School()))
        self.assertFalse(quiet.is_quiet(None))


class TheDemoDataTests(SimpleTestCase):
    def test_the_question_bank_is_well_formed(self):
        self.assertEqual(sorted(questions.BANK), ["Basic Science", "English Language", "Mathematics"])
        for subject, bank in questions.BANK.items():
            self.assertEqual(len(bank), 10, subject)
            for text, options, answer in bank:
                self.assertEqual(len(options), 4, text)
                self.assertEqual(len(set(options)), 4, text)
                self.assertIn(answer, range(4), text)

    def test_every_photo_keeps_its_head_in_every_crop_the_theme_makes(self):
        """The focal points keep each head inside the 4:3 phone slide, the near-square desk slide,
        the square gallery tile and the 4:5 portrait, which are the shapes `modern.css` crops to."""
        from PIL import Image

        from schools.crestfield import site

        #: Each head, hair to chin, as (left, top, right, bottom) fractions of the photo.
        heads = {
            "principal-600.webp": (0.42, 0.12, 0.71, 0.56),
            "bursar-880.webp": (0.48, 0.06, 0.67, 0.38),
            "teacher-880.webp": (0.40, 0.18, 0.64, 0.49),
        }
        shapes = {"phone slide": 4 / 3, "desk slide": 5 / 5.2, "gallery tile": 1.0, "portrait": 0.8}
        for photo in site.PHOTOS:
            with Image.open(site.PHOTO_DIR / photo["file"]) as image:
                width, height = image.size
            for name, aspect in shapes.items():
                if aspect > width / height:
                    across, down = 1.0, (width / height) / aspect
                else:
                    across, down = aspect / (width / height), 1.0
                left = photo["focal"]["x"] * (1 - across)
                top = photo["focal"]["y"] * (1 - down)
                head = heads[photo["file"]]
                where = f"{photo['file']} as a {name}"
                self.assertGreaterEqual(head[0], left, where)
                self.assertGreaterEqual(head[1], top, where)
                self.assertLessEqual(head[2], left + across, where)
                self.assertLessEqual(head[3], top + down, where)

    def test_every_name_and_sentence_is_plainly_spelt(self):
        """No tone marks, under-dots or hooked letters: names as schools record them.

        Money keeps its naira sign and the questions their maths signs; nothing
        else in the demo's data is outside plain ASCII.
        """
        from schools.crestfield import applicants, lessons, shared_files, site, transport

        names = [n for pool in people.FIRST.values() for n in pool]
        names += [n for pool in people.SURNAMES.values() for n in pool]
        names += [n for _, _, n in people.OFFICE] + [n for _, n, _ in people.TEACHERS]
        names += [people.PARENT] + [n for _, n, _ in people.PARENT_CHILDREN]
        names += [crestfield.NAME, crestfield.ABOUT, crestfield.ADDRESS, crestfield.LGA]
        names += [name for name, _ in crestfield.SUBJECTS]
        names += [json.dumps(applicants.APPLICANTS, ensure_ascii=False)]
        names += [json.dumps(v, ensure_ascii=False) for v in (shared_files.CIRCULAR, shared_files.PRACTICE)]
        names += [json.dumps(v, ensure_ascii=False)
                  for v in (lessons.NOTE, lessons.TYPED, lessons.PHOTOS, lessons.ANSWERS, lessons.PAGE)]
        names += [json.dumps(v, ensure_ascii=False) for v in (site.HERO, site.MOTTO, site.MESSAGE, site.FACTS,
                                                               site.ADMISSIONS, site.ABOUT, site.CONTACT, site.FOOTER)]
        names += [line for lines in (crestfield.TEACHER_SAYS, crestfield.PRINCIPAL_SAYS)
                  for _, said in lines for line in (said if isinstance(said, tuple) else (said,))]
        names += [json.dumps(v, ensure_ascii=False) for v in (transport.BUS, transport.ROUTES, transport.REASON)]
        names += [*people.LEFT, crestfield.money.LEFT_REASON, crestfield.money.KEYED_TWICE[2], crestfield.money.MISTAKE_REASON]
        names += [part for line in (*crestfield.money.SPENT[0], *crestfield.money.SPENT[1], crestfield.money.MISTAKE)
                  for part in line if isinstance(part, str)]
        pay = crestfield.payroll
        names += [json.dumps(v, ensure_ascii=False)
                  for v in (pay.BANKS, pay.FUNDS, pay.OFFICE, pay.OTHERS, pay.TEACHER, pay.ADJUSTMENT)]
        for text in names:
            self.assertTrue(text.isascii(), text)
        allowed = set("₦−°×")
        for bank in questions.BANK.values():
            for text, options, _ in bank:
                for part in (text, *options):
                    self.assertEqual({c for c in part if not c.isascii()} - allowed, set(), part)

    def test_the_roll_is_the_same_every_time_and_names_nobody_twice(self):
        names = [name for name, _ in crestfield.CLASSES]
        first, guardians = people.roll(names, 25, "crestfield")
        again, _ = people.roll(names, 25, "crestfield")
        self.assertEqual([c.name for n in names for c in first[n]], [c.name for n in names for c in again[n]])
        everyone = [c.name for n in names for c in first[n]]
        self.assertEqual(len(everyone), 300)
        self.assertEqual(len(set(everyone)), 300)
        self.assertLess(len(guardians), len(people.AREA_CODES) * 100, "a fictional number for every guardian")
        self.assertTrue(any(len(g.children) > 1 for g in guardians), "some families have two children here")


class TheLiveSittingTests(OwnFilesRoot, TestCase):
    """JSS 2A's sitting is open with five students part way and one named invigilator, so
    `/tests/live/` has something to show; a reset twice leaves one of each.

    Nine to a class: three whose PINs are printed for a visitor, five part way, one over.
    Built through the services a school uses, and read back over the live view's own route.
    """

    PER_CLASS = 3 + len(crestfield.PART_WAY) + 1

    @classmethod
    def setUpTestData(cls):
        cls.said = []
        cls.school = crestfield.create(PASSWORDS, SUFFIX, write=cls.said.append, per_class=cls.PER_CLASS)
        connection.set_schema_to_public()

    def tearDown(self):
        connection.set_schema_to_public()

    def member(self, key):
        return Membership.objects.get(school=self.school, user__username=f"cfc.{key}")

    def live(self, who, test_id, class_id, *, at=None):
        """The live view's JSON, as it reads `at` (a moment after the build, by default)."""
        self.client.force_login(who)
        with mock.patch("django.utils.timezone.now", return_value=at) if at else contextlib.nullcontext():
            response = self.client.get(f"/api/cbt/tests/{test_id}/live/?class_id={class_id}", HTTP_HOST=DEMO)
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_five_students_of_the_second_class_are_part_way_and_nobody_has_submitted_there(self):
        with schema_context(self.school.schema_name):
            from cbt import sitting
            from cbt.models import Attempt, SittingControl, Test, TestItem

            test = Test.objects.get()
            opened = SittingControl.objects.filter(test=test, class_group_name=crestfield.SIT_DEMO_CLASS)
            self.assertEqual(list(opened.values_list("kind", flat=True)), ["opened"])
            attempts = list(Attempt.objects.filter(test=test, class_group_name=crestfield.SIT_DEMO_CLASS).order_by("pk"))
            self.assertEqual(len(attempts), len(crestfield.PART_WAY))
            self.assertTrue(all(a.is_open and a.submitted_at is None for a in attempts))
            self.assertEqual(
                [len(sitting.counted_answers(a)) for a in attempts], list(crestfield.PART_WAY),
                "some questions answered, none of them all",
            )
            self.assertLess(max(crestfield.PART_WAY), TestItem.objects.filter(test=test).count())
            self.assertTrue(all(a.started_at < timezone.now() for a in attempts))
            # None of them is a student whose PIN a visitor is given.
            from cbt.models import ExamPin

            printed = set(
                ExamPin.objects.filter(class_group__name=crestfield.SIT_DEMO_CLASS).values_list("student_membership_id", flat=True)
            )
            self.assertFalse(printed & {a.student_membership_id for a in attempts})
            # JSS 2B stays as it was: sat, and closed.
            sat = Attempt.objects.filter(test=test, class_group_name=crestfield.SAT_CLASS)
            self.assertEqual(sat.count(), min(self.PER_CLASS, crestfield.SAT_STUDENTS))
            self.assertTrue(all(not a.is_open for a in sat))

    def test_the_live_view_shows_who_is_writing_offline_and_not_started_with_no_answers(self):
        with schema_context(self.school.schema_name):
            from academics.models import ClassGroup
            from cbt.models import Test

            from cbt.models import AttemptSession

            test_id = Test.objects.get().pk
            class_id = ClassGroup.objects.get(name=crestfield.SIT_DEMO_CLASS).pk
            # Ten seconds after the last contact: the last two were heard from at the build,
            # the others minutes before, which is more than the heartbeat gap.
            heard = AttemptSession.objects.filter(attempt__class_group_id=class_id).order_by("-last_seen_at").first()
            at = heard.last_seen_at + timedelta(seconds=10)
        view = self.live(self.member("principal").user, test_id, class_id, at=at)
        summary = view["summary"]
        self.assertEqual(summary["started"], len(crestfield.PART_WAY))
        self.assertEqual(summary["writing"], crestfield.PART_WAY_ONLINE)
        self.assertEqual(summary["offline"], len(crestfield.PART_WAY) - crestfield.PART_WAY_ONLINE)
        self.assertEqual(summary["submitted"], 0)
        self.assertEqual(summary["not_started"], self.PER_CLASS - len(crestfield.PART_WAY))
        self.assertTrue(view["live"])
        started = [r for r in view["rows"] if r["status"] in ("writing", "offline")]
        self.assertEqual(sorted(r["answered"] for r in started), sorted(crestfield.PART_WAY))
        self.assertTrue(all(r["deadline"] > view["now"] for r in started), "time is left for each")
        self.assertEqual({r["extra_minutes"] for r in started}, {crestfield.PART_WAY_EXTRA_MINUTES})
        text = json.dumps(view).lower()
        for leak in ("correct", "chosen", "explanation", "score"):
            self.assertNotIn(leak, text)

    def test_the_teacher_is_the_one_named_invigilator_and_it_is_logged(self):
        with schema_context(self.school.schema_name):
            from cbt.models import InvigilatorGrant, Test

            grants = list(InvigilatorGrant.objects.filter(test=Test.objects.get()))
        self.assertEqual(len(grants), 1)
        [grant] = grants
        self.assertEqual((grant.kind, grant.membership_id), ("named", self.member(crestfield.INVIGILATOR).pk))
        self.assertEqual(grant.by_id, self.member("principal").user_id)
        self.assertEqual(grant.by_role, "principal")
        # A login that can sign in, as the demo's page says.
        self.assertIn(crestfield.INVIGILATOR, crestfield.SIGN_INS)
        self.client.force_login(self.member(crestfield.INVIGILATOR).user)
        response = self.client.get("/api/cbt/live/", HTTP_HOST=DEMO)
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([t["title"] for t in response.json()["tests"]], [crestfield.TEST_TITLE])

    def test_the_run_says_who_is_part_way_and_who_watches(self):
        text = "\n".join(self.said)
        self.assertIn(f"{len(crestfield.PART_WAY)} of {crestfield.SIT_DEMO_CLASS} are part way through", text)
        self.assertIn("is named invigilator", text)

    def test_a_reset_twice_leaves_one_of_everything(self):
        crestfield.reset({}, write=lambda *_: None, per_class=self.PER_CLASS)
        first = counts(self.school)
        crestfield.reset({}, write=lambda *_: None, per_class=self.PER_CLASS)
        self.assertEqual(counts(self.school), first)
        self.assertEqual(first["cbt_invigilatorgrant"], 1)
        self.assertEqual(first["cbt_test"], 1)
        self.assertEqual(first["cbt_attempt"], len(crestfield.PART_WAY) + crestfield.SAT_STUDENTS)
        self.assertEqual(first["cbt_timeextension"], len(crestfield.PART_WAY))
        self.assertEqual(first["fileshare_share"], 2)
        with schema_context(self.school.schema_name):
            from cbt.models import SittingControl

            self.assertEqual(
                sorted(SittingControl.objects.values_list("class_group_name", "kind")),
                [("JSS 2A", "opened"), ("JSS 2B", "closed"), ("JSS 2B", "opened")],
            )
        self.assertEqual(
            Membership.objects.filter(school=self.school, user__username=f"cfc.{crestfield.INVIGILATOR}").count(), 1
        )
