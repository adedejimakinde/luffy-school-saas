"""Who sees applicants, and what the office does with one. `docs/admissions.md`."""

import csv
import io
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.db import transaction
from django.test import override_settings

from accounts.models import Role, User
from accounts.services import grant_membership, link_guardian
from admissions import letter, services, tasks
from admissions.models import Application, ApplicationEvent, PrivacyNotice, RowIsKept
from audit.models import Change
from schools.tests.tenants import connected_to
from tests.guardians import give_verified_channel
from tests.refusals import RefusalAssertions

from . import base


def routes(at, a):
    """Every route of the page: `(path, payload or None)`."""
    return (
        ("", None), ("csv/", None), ("settings/", None), (f"{a.pk}/", None),
        (f"{a.pk}/papers/photo/", None), (f"{a.pk}/letter/", None), (f"{a.pk}/accept/", None),
        ("settings/", {"is_on": False}), ("notice/", {"text": "Mine now."}),
        (f"{a.pk}/test/", {"on": "2099-01-01", "at": "09:00", "venue": "Hall"}),
        (f"{a.pk}/score/", {"score": "50"}),
        (f"{a.pk}/offer/", {"offered_class": "JSS 1", "resumes_on": "2099-01-01"}),
        (f"{a.pk}/close/", {"to": "withdrawn"}),
        (f"{a.pk}/fee/", {"received": True, "method": "cash"}),
        (f"{a.pk}/accept/", {"class_group_id": at.groups["JSS 1A"].pk, "term_id": at.term.pk}),
    )


class WhoSeesApplicantsTests(base.AdmissionsSetUp):
    def nothing_changed(self, at, a):
        now = self.again(at, a)
        self.assertEqual((now.status, now.student_membership_id, now.fee_received_at), (a.status, None, None))
        with connected_to(at.school):
            self.assertEqual(ApplicationEvent.objects.filter(application=a).count(), self.events)

    def test_a_teacher_a_bursar_a_parent_and_a_student_are_refused_on_every_route(self):
        for at in self.both:
            a = self.offered(at, photo=base.a_picture((700, 900)))
            with connected_to(at.school):
                self.events = a.events.count()
            child = self.a_student(at, "Tolu Ade")
            parent = User.objects.create_user(f"{at.school.slug}-mum", base.PASSWORD, full_name="Mama Tolu")
            link_guardian(parent, child)
            give_verified_channel(parent, "0803000" + ("1111" if at is self.here else "2222"))
            for user in (at.staff[Role.TEACHER], at.staff[Role.BURSAR], parent, child.user):
                for path, payload in routes(at, a):
                    with self.subTest(user=user.username, path=path, post=payload is not None):
                        self.assertEqual(self.call(user, at, path, payload).status_code, 403)
                # Before any lookup: an applicant who does not exist is the same 403.
                self.assertEqual(self.call(user, at, "99999/").status_code, 403)
            for path, payload in routes(at, a):
                self.assertEqual(self.call(None, at, path, payload).status_code, 401)
            self.nothing_changed(at, a)

    def test_the_three_roles_see_everything_and_only_the_administrator_accepts(self):
        for at in self.both:
            a = self.offered(at, photo=base.a_picture((700, 900)))
            for role in base.STAFF_ROLES:
                user = at.staff[role]
                for path in ("", "csv/", "settings/", f"{a.pk}/", f"{a.pk}/papers/photo/", f"{a.pk}/letter/"):
                    with self.subTest(role=role.value, path=path):
                        expected = 200 if role in base.MAY_SEE else 403
                        self.assertEqual(self.call(user, at, path).status_code, expected)
                got = self.call(user, at, f"{a.pk}/accept/").status_code
                self.assertEqual(got, 200 if role == Role.ADMIN else 403, role)
                if role != Role.ADMIN:
                    self.assertEqual(self.accept(at, a, user).status_code, 403)
            self.assertIsNone(self.again(at, a).student_membership_id)

    def test_another_schools_applicant_and_papers_are_never_shown_even_with_the_exact_link(self):
        for at, other in (self.both, self.both[::-1]):
            # An id no applicant of the other school has.
            theirs = {x.pk for x in self.applications(other)}
            while not theirs < {x.pk for x in self.applications(at)}:
                self.an_application(at)
            a = self.offered(at, photo=base.a_picture((700, 900)))
            self.assertNotIn(a.pk, theirs)
            links = (f"{a.pk}/", f"{a.pk}/papers/photo/", f"{a.pk}/letter/")
            for path in links:
                with self.subTest(school=at.school.name, path=path):
                    # On their own host the id is nobody.
                    self.assertEqual(self.call(other.principal, other, path).status_code, 404)
                    # And on this school's host the other principal has no place.
                    self.assertIn(self.call(other.principal, at, path).status_code, (403, 404))
                    self.assertIn(self.call(at.principal, None, path, host="testserver").status_code, (403, 404))
                    # The control: the same link, for whose it is.
                    self.assertEqual(self.call(at.principal, at, path).status_code, 200)
            self.assertNotContains(self.call(other.principal, other), a.reference)

    def test_a_principal_elsewhere_who_is_a_parent_here_sees_nothing_here(self):
        """Past the school's door as a parent, so only "roles at this school" refuses them."""
        here, there = self.both
        a = self.offered(here)
        both = User.objects.create_user("both-ways", base.PASSWORD, full_name="Both Ways")
        grant_membership(both, there.school, Role.ADMIN)
        link_guardian(both, self.a_student(here, "Bisi Ade"))
        give_verified_channel(both, "08030000099")
        for path, payload in routes(here, a):
            with self.subTest(path=path, post=payload is not None):
                self.assertEqual(self.call(both, here, path, payload).status_code, 403)
        self.assertEqual(self.call(both, there).status_code, 200)


class StatusTests(RefusalAssertions, base.AdmissionsSetUp):
    def test_each_change_is_written_with_who_and_when(self):
        for at in self.both:
            with self.subTest(school=at.school.name):
                vp, a = at.staff[Role.VICE_PRINCIPAL_ACADEMIC], self.an_application(at)
                soon = (self.today + timedelta(days=10)).isoformat()
                steps = (
                    (at.principal, "test", {"on": soon, "at": "09:30", "venue": "Main hall"}, "invited"),
                    (vp, "score", {"score": "72.5", "out_of": "100"}, "scored"),
                    (at.admin, "offer", {"offered_class": "JSS 1", "resumes_on": soon}, "offered"),
                    (vp, "close", {"to": "declined", "note": "Chose another school"}, "declined"),
                    (at.principal, "close", {"to": "new"}, "new"),
                    (at.admin, "close", {"to": "not_admitted"}, "not_admitted"),
                    (at.admin, "close", {"to": "new"}, "new"),
                    (vp, "close", {"to": "withdrawn"}, "withdrawn"),
                )
                before, said = "new", None
                for n, (user, act, payload, after) in enumerate(steps, start=2):
                    said = self.call(user, at, f"{a.pk}/{act}/", payload)
                    self.assertEqual(said.status_code, 200, said.content)
                    with connected_to(at.school):
                        events = list(ApplicationEvent.objects.filter(application=a).order_by("pk"))
                    self.assertEqual(len(events), n)
                    last = events[-1]
                    self.assertEqual((last.from_status, last.to_status), (before, after))
                    self.assertEqual((last.by_id, last.by_name), (user.pk, user.full_name))
                    self.assertIsNotNone(last.at)
                    before = after
                self.assertIn("Chose another school", [e["note"] for e in said.json()["events"]])
                self.assertTrue(all(e["at"] and e["by"] for e in said.json()["events"]))

    def test_a_move_the_status_does_not_allow_writes_nothing(self):
        at = self.here
        a = self.an_application(at)
        soon = (self.today + timedelta(days=10)).isoformat()
        for act, payload, status in (
            ("close", {"to": "declined"}, 409), ("close", {"to": "accepted"}, 422),
            ("test", {"on": "2001-01-01", "at": "09:00", "venue": "Hall"}, 422),
            ("offer", {"offered_class": "SS 9", "resumes_on": soon}, 422),
        ):
            with self.subTest(act=act, payload=payload):
                self.assertEqual(self.call(at.principal, at, f"{a.pk}/{act}/", payload).status_code, status)
        self.assertEqual(self.accept(at, a).status_code, 409)
        self.call(at.principal, at, f"{a.pk}/test/", {"on": soon, "at": "09:00", "venue": "Hall"})
        self.assertEqual(self.call(at.principal, at, f"{a.pk}/score/", {"score": "101"}).status_code, 422)
        with connected_to(at.school):
            self.assertEqual(a.events.count(), 2)

    def test_the_history_and_the_notice_cannot_be_changed_or_removed(self):
        for at in self.both:
            self.an_application(at)
            with connected_to(at.school):
                for model, table in (
                    (ApplicationEvent, "admissions_applicationevent"), (PrivacyNotice, "admissions_privacynotice"),
                ):
                    row = model.objects.first()
                    with self.subTest(school=at.school.name, table=table):
                        for write in (row.save, row.delete):
                            with self.assertRaises(RowIsKept):
                                write()
                        name = "by_name" if model is ApplicationEvent else "text"
                        for write in (
                            lambda m=model, n=name: m.objects.all().update(**{n: "x"}),
                            lambda m=model: m.objects.all()._raw_delete("default"),
                        ):
                            with self.assertRefusedBy(f"{table} is append-only"), transaction.atomic():
                                write()

    def test_the_form_fee_is_a_note_and_nothing_reaches_the_fee_books(self):
        from django.apps import apps

        def books():
            return {m.__name__: m.objects.count() for m in apps.get_app_config("fees").get_models()}

        for at in self.both:
            a = self.an_application(at)
            with connected_to(at.school):
                before = books()
            said = self.call(at.admin, at, f"{a.pk}/fee/", {
                "received": True, "method": "transfer", "reference": "TRF 4471", "amount": "5,000",
            }).json()
            self.assertIn("₦5,000", said["fee_note"])
            self.assertIn("TRF 4471", said["fee_note"])
            self.assertEqual(said["status"], "new")
            with connected_to(at.school):
                self.assertEqual(books(), before)
                self.assertEqual(Application.objects.get(pk=a.pk).fee_amount_kobo, 500_000)
            self.assertEqual(self.call(at.admin, at, f"{a.pk}/fee/", {"received": False}).json()["fee_note"], "")


class SettingsTests(base.AdmissionsSetUp):
    PAYLOAD = {"is_on": True, "open_classes": ["JSS 1", "JSS 2"], "form_fee": "5,000", "reference_letters": "smc"}

    def test_it_cannot_be_switched_on_until_the_notice_is_saved_once(self):
        for at in self.both:
            self.change_settings(at, is_on=False)
            with mock.patch("admissions.notice.current", return_value=None):
                shown = self.call(at.admin, at, "settings/").json()
                self.assertFalse(shown["notice_saved"])
                self.assertIn("Starter text: have your school check it", shown["starter_label"])
                self.assertIn(at.school.name, shown["notice_text"])
                refused = self.call(at.admin, at, "settings/", self.PAYLOAD)
                self.assertEqual(refused.status_code, 422)
                self.assertIn("privacy notice first", refused.json()["detail"])
            saved = self.call(at.admin, at, "settings/", self.PAYLOAD)
            self.assertEqual(saved.status_code, 200, saved.content)
            self.assertEqual(saved.json()["open_classes"], ["JSS 1", "JSS 2"])
            self.assertTrue(self.an_application(at, class_applied_for="JSS 2").reference.startswith("SMC-APP-"))

    def test_the_notice_is_saved_by_the_principal_or_the_administrator_only(self):
        for at in self.both:
            vp = at.staff[Role.VICE_PRINCIPAL_ACADEMIC]
            self.assertEqual(self.call(vp, at, "notice/", {"text": "By the VP."}).status_code, 403)
            for user in (at.principal, at.admin):
                self.assertEqual(self.call(user, at, "notice/", {"text": f"By {user.pk}."}).status_code, 200)
            with connected_to(at.school):
                self.assertEqual(PrivacyNotice.objects.count(), 3)


class ListTests(base.AdmissionsSetUp):
    def setUp(self):
        super().setUp()
        self.change_settings(self.here, open_classes=["JSS 1", "JSS 2"])
        self.one = self.an_application(self.here)
        self.two = self.an_application(
            self.here, first_name="=1+1", surname="Okoro", class_applied_for="JSS 2", guardian_phone="0803 111 5555"
        )
        self.call(self.here.principal, self.here, f"{self.two.pk}/close/", {"to": "not_admitted"})
        self.theirs = self.an_application(self.there, surname="Danjuma")

    def rows(self, query="", at=None):
        at = at or self.here
        return self.call(at.principal, at, query).json()

    def test_the_filters_and_the_counts(self):
        found = self.rows()
        self.assertEqual([r["reference"] for r in found["rows"]], [self.two.reference, self.one.reference])
        counts = {s["value"]: s["count"] for s in found["statuses"]}
        self.assertEqual(len(counts), 8)
        self.assertEqual({k: v for k, v in counts.items() if v}, {"new": 1, "not_admitted": 1})
        self.assertEqual([r["id"] for r in self.rows("?status=not_admitted")["rows"]], [self.two.pk])
        by_class = self.rows("?class_name=JSS 1")
        self.assertEqual([r["id"] for r in by_class["rows"]], [self.one.pk])
        self.assertEqual(sum(s["count"] for s in by_class["statuses"]), 1)
        for q in ("okoro", "0803 111 5555", self.two.reference):
            self.assertEqual([r["id"] for r in self.rows(f"?q={q}")["rows"]], [self.two.pk], q)
        self.assertEqual([r["child"] for r in self.rows(at=self.there)["rows"]], ["Amina Grace Danjuma"])

    def test_the_file_is_the_list_with_no_formulas_and_each_download_is_logged(self):
        response = self.call(self.here.principal, self.here, "csv/")
        self.assertIn("no-store", response["Cache-Control"])
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 3)
        self.assertIn("'=1+1", rows[1])
        self.assertIn("0803 111 5555", rows[1])
        self.assertNotIn("Danjuma", response.content.decode())
        self.assertEqual(len(list(csv.reader(io.StringIO(
            self.call(self.here.admin, self.here, "csv/?class_name=JSS 1").content.decode("utf-8-sig")
        )))), 2)
        with connected_to(self.here.school):
            said = list(Change.objects.filter(action="exported").order_by("pk").values_list("by_id", "summary"))
        self.assertEqual(said, [
            (self.here.principal.pk, "Downloaded 2 applicants as a CSV file."),
            (self.here.admin.pk, "Downloaded 1 applicant as a CSV file."),
        ])


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EmailTests(base.AdmissionsSetUp):
    def sent_by(self, at, act):
        mail.outbox = []
        with mock.patch.object(tasks, "publish") as queue, self.captureOnCommitCallbacks(execute=True):
            result = act()
        for (task, args), _ in queue.call_args_list:
            self.assertEqual(args[0], at.school.schema_name)
            with connected_to(at.school):
                task.run(*args)
        return result, list(mail.outbox)

    def invite(self, at, a, days=10):
        soon = (self.today + timedelta(days=days)).isoformat()
        return self.sent_by(at, lambda: self.call(
            at.principal, at, f"{a.pk}/test/", {"on": soon, "at": "09:30", "venue": "Main hall"}
        ))[1]

    def test_the_reference_and_the_test_date_are_emailed_and_the_offer_is_not(self):
        for at in self.both:
            with self.subTest(school=at.school.name):
                a, (message,) = self.sent_by(at, lambda: self.an_application(at))
                self.assertEqual((message.to, message.reply_to), (["hauwa@example.com"], [at.school.contact_email]))
                self.assertIn(a.reference, message.subject + message.body)
                # The form cannot be used to send somebody's words to a stranger.
                for typed in ("Amina", "Bello", "Ring Road", "Sunshine"):
                    self.assertNotIn(typed, message.subject + message.body)
                invitation, = self.invite(at, a)
                for said in ("Amina Grace Bello", "9:30 am", "Main hall", a.reference):
                    self.assertIn(said, invitation.body)
                self.assertEqual(self.invite(at, a), [], "The same date saved again sends nothing.")
                self.assertEqual(len(self.invite(at, a, days=12)), 1)
                offer = {"offered_class": "JSS 1", "resumes_on": (self.today + timedelta(days=60)).isoformat()}
                response, sent = self.sent_by(at, lambda: self.call(at.principal, at, f"{a.pk}/offer/", offer))
                self.assertEqual((response.status_code, sent), (200, []))

    def test_no_address_and_a_demonstration_school_send_nothing(self):
        at = self.here
        self.assertEqual(self.sent_by(at, lambda: self.an_application(at, guardian_email=""))[1], [])
        with mock.patch.object(tasks, "is_quiet", return_value=True):
            a, sent = self.sent_by(at, lambda: self.an_application(at))
            self.assertEqual(sent, [])
            # And one already queued when the school was made quiet stops at the task.
            with connected_to(at.school):
                self.assertEqual(tasks.send_confirmation.run(at.school.schema_name, a.pk), "quiet")
            self.assertEqual(mail.outbox, [])


class LetterTests(base.AdmissionsSetUp):
    def pages(self, data):
        import pikepdf

        with pikepdf.open(io.BytesIO(data)) as document:
            return len(document.pages)

    def test_it_is_one_page_with_what_was_offered_in_black(self):
        for at in self.both:
            with self.subTest(school=at.school.name):
                a = self.an_application(at)
                self.assertEqual(self.call(at.principal, at, f"{a.pk}/letter/").status_code, 409)
                # The most a school may write: 1,500 characters, or 25 lines each on its own.
                line = "Pay the fees before the first day of term, by bank."
                words = "\n\n".join([line] * services.OFFER_LINES) if at is self.here else (line + " ") * 28
                self.assertLessEqual(len(words), 1500)
                with connected_to(at.school):
                    services.save_settings_as(at.admin, at.school, is_on=True, open_classes=["JSS 1"], closes_on=None,
                                              reference_letters="", form_fee="", offer_text=words)
                self.call(at.principal, at, f"{a.pk}/offer/", {
                    "offered_class": "JSS 1", "resumes_on": (self.today + timedelta(days=60)).isoformat(),
                })
                # Words saved after the offer do not change a letter already given out.
                self.change_settings(at, offer_text="Something else.")
                response = self.call(at.principal, at, f"{a.pk}/letter/")
                self.assertEqual(response["Content-Type"], "application/pdf")
                self.assertEqual(self.pages(response.content), 1)
                with connected_to(at.school):
                    drawn = letter.html_for(self.again(at, a), at.school)
                for said in (at.school.name.replace("'", "&#x27;"), "Amina Grace Bello", "JSS 1", "Pay the fees"):
                    self.assertIn(said, drawn)
                self.assertNotIn("Something else.", drawn)
