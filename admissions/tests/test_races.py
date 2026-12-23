"""Two people at the same moment, on two connections, at two schools.

`TransactionTestCase`, because a race needs two real transactions.
"""

import threading
from datetime import timedelta

from django.db import connection, connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from academics.models import ClassGroup, ClassPlacement, Term, TermName
from accounts.models import Guardianship, Membership, Role, User
from accounts.services import grant_membership
from admissions import convert, notice, services
from admissions.models import Application, ApplicationEvent
from schools.models import School
from schools.tests.tenants import connected_to

SCHOOLS = (("St Mary's", "st-marys", "st_marys"), ("Grace Academy", "grace", "grace"))


class RacesTests(TransactionTestCase):
    def setUp(self):
        self.today, self.at = timezone.localdate(), []
        for name, slug, schema in SCHOOLS:
            school = School(name=name, slug=slug, schema_name=schema)
            school.save()
            staff = []
            for n in range(2):
                user = User.objects.create_user(f"{slug}{n}", None, full_name=f"Office {n}")
                grant_membership(user, school, Role.ADMIN)
                staff.append(user)
            with connected_to(school):
                term = Term.objects.create(
                    session="2026/2027", name=TermName.FIRST, is_current=True,
                    starts_on=self.today, ends_on=self.today + timedelta(days=80),
                )
                group = ClassGroup.objects.create(name="JSS 1A", level=1)
                notice.save_as(staff[0], school, "How we use your details.")
                services.save_settings_as(
                    staff[0], school, is_on=True, open_classes=["JSS 1"], closes_on=None,
                    reference_letters="", form_fee="", offer_text="",
                )
            self.at.append((school, staff, term, group))

    def tearDown(self):
        connection.set_schema_to_public()
        with connection.cursor() as cursor:
            for _, _, schema in SCHOOLS:
                cursor.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')

    def together(self, school, *jobs):
        """Each job on its own connection, released at once. What each returned, or raised."""
        gate, came = threading.Barrier(len(jobs)), [None] * len(jobs)

        def run(n, job):
            try:
                with connected_to(school):
                    gate.wait(timeout=20)
                    came[n] = job()
            except Exception as exc:  # noqa: BLE001 - the test reads what it was
                came[n] = exc
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run, args=(n, job)) for n, job in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        return came

    def sending(self, school, nonce, phone="+2348031112222"):
        def job():
            return services.submit(school, {
                "first_name": "Amina", "other_names": "", "surname": "Bello",
                "date_of_birth": self.today - timedelta(days=4000), "sex": "female", "class_applied_for": "JSS 1",
                "previous_school": "", "state_of_origin": "Oyo", "lga_of_origin": "Egbeda",
                "guardian_name": "Hauwa Bello", "relationship": "mother", "guardian_phone": phone,
                "guardian_email": "", "guardian_address": "4 Ring Road",
            }, nonce=nonce, privacy_notice=notice.current())
        return job

    def test_two_people_accepting_at_once_make_one_student(self):
        for school, staff, term, group in self.at:
            with self.subTest(school=school.name):
                with connected_to(school):
                    a, _ = self.sending(school, "one")()
                    services.offer_as(staff[0], school, a.pk, offered_class="JSS 1", resumes_on=self.today)
                came = self.together(school, *(
                    lambda who=who: convert.accept_as(who, school, a.pk, class_group=group, term=term) for who in staff
                ))
                self.assertEqual([type(c).__name__ for c in came], ["Accepted", "Accepted"], came)
                self.assertEqual(sorted(c.created for c in came), [False, True])
                student = Membership.objects.get(school=school, role=Role.STUDENT)
                self.assertEqual({c.membership.pk for c in came}, {student.pk})
                self.assertEqual(Guardianship.objects.filter(student=student).count(), 1)
                with connected_to(school):
                    self.assertEqual(ClassPlacement.objects.count(), 1)
                    self.assertEqual(ApplicationEvent.objects.filter(to_status="accepted").count(), 1)

    def test_a_form_sent_twice_at_once_is_one_application(self):
        for school, *_ in self.at:
            with self.subTest(school=school.name):
                came = self.together(school, self.sending(school, "same"), self.sending(school, "same"))
                self.assertEqual(sorted(made for _, made in came), [False, True])
                with connected_to(school):
                    self.assertEqual(Application.objects.count(), 1)

    @override_settings(ADMISSIONS_MAX_PER_PHONE=1)
    def test_two_forms_at_once_cannot_both_be_the_last_one_allowed(self):
        for school, *_ in self.at:
            with self.subTest(school=school.name):
                came = self.together(school, self.sending(school, "a"), self.sending(school, "b"))
                self.assertEqual(sorted(type(c).__name__ for c in came), ["TooMany", "tuple"])
                # And two different numbers at once are given two different references.
                came = self.together(
                    school, self.sending(school, "c", "+2348030000001"), self.sending(school, "d", "+2348030000002")
                )
                self.assertEqual(len({a.reference for a, _ in came}), 2)
