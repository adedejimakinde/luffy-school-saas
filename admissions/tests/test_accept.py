"""Accepting: one student, one guardian, one place, or nothing at all. `docs/admissions.md`."""

from unittest import mock

from academics import details
from academics.models import ClassPlacement, StudentDetails
from accounts.models import (
    LIVE_STATUSES,
    ContactChannel,
    GuardianAccount,
    GuardianContact,
    Guardianship,
    Membership,
    MembershipStatus,
    Role,
    User,
)
from accounts.services import grant_membership, link_guardian, release_student
from admissions import convert
from admissions.models import ApplicationEvent
from schools.tests.tenants import connected_to
from tests.guardians import give_verified_channel
from tests.refusals import RefusalAssertions

from . import base


class AcceptSetUp(base.AdmissionsSetUp):
    def students(self, at):
        return Membership.objects.filter(school=at.school, role=Role.STUDENT)

    def guardians(self):
        return Membership.objects.filter(role=Role.PARENT)

    def placements(self, at):
        with connected_to(at.school):
            return list(ClassPlacement.objects.values_list("student_membership_id", "class_group__name"))

    def counts(self):
        return (
            User.objects.count(), Membership.objects.count(), Guardianship.objects.count(),
            GuardianAccount.objects.count(), GuardianContact.objects.count(),
            *(len(self.placements(at)) for at in self.both),
        )


class AcceptingTests(RefusalAssertions, AcceptSetUp):
    def test_the_student_the_guardian_and_the_place_are_made_together(self):
        for at, other in (self.both, self.both[::-1]):
            with self.subTest(school=at.school.name):
                theirs = self.students(other).count()
                a = self.offered(at)
                response = self.accept(at, a, admission_number="ADM/77")
                self.assertEqual(response.status_code, 200, response.content)
                said, student = response.json(), self.students(at).get()
                self.assertEqual((said["student_membership_id"], said["created"]), (student.pk, True))
                self.assertEqual((student.user.full_name, student.reference), ("Amina Grace Bello", "ADM/77"))
                self.assertEqual(self.students(other).count(), theirs)
                self.assertEqual(self.placements(at), [(student.pk, "JSS 1A")])
                link = Guardianship.objects.get(student=student)
                self.assertEqual((link.relationship, link.entered_name), ("mother", "Hauwa Bello"))
                # Waiting until the parent answers this school's own code, as every link does.
                parent = Membership.objects.get(user=link.guardian, school=at.school, role=Role.PARENT)
                self.assertEqual(parent.status, MembershipStatus.INVITED)
                with connected_to(at.school):
                    row = StudentDetails.objects.get(student_membership_id=student.pk)
                    event = ApplicationEvent.objects.filter(application=a).last()
                self.assertEqual(
                    (row.date_of_birth, row.sex, row.state_of_origin, row.lga_of_origin, row.name_as_on_birth_certificate),
                    (base.BORN, "female", "Oyo", "Ibadan North", "Amina Grace Bello"),
                )
                self.assertEqual((event.to_status, event.by_id), ("accepted", at.admin.pk))
                a = self.again(at, a)
                self.assertEqual((a.status, a.student_membership_id), ("accepted", student.pk))

    def test_pressing_twice_makes_one_student_and_hands_back_the_same_one(self):
        for at in self.both:
            a = self.offered(at)
            first = self.accept(at, a).json()
            after = self.counts()
            second = self.accept(at, a, class_group_id=at.groups["JSS 2A"].pk)
            self.assertEqual(second.status_code, 200)
            self.assertEqual(second.json()["student_membership_id"], first["student_membership_id"])
            self.assertEqual((second.json()["already"], second.json()["created"]), (True, False))
            self.assertEqual(self.counts(), after)

    def test_a_failure_part_way_leaves_nothing_behind(self):
        """The place in class is the last thing made; when it fails, so does everything before it."""
        for at in self.both:
            a = self.offered(at)
            before = self.counts()
            with mock.patch.object(
                convert.academics, "place_student_as", side_effect=convert.academics.AcademicsError("No room.")
            ):
                self.assertEqual(self.accept(at, a).status_code, 422)
            self.assertEqual(self.counts(), before)
            self.assertEqual(self.again(at, a).status, "offered")
            taken = self.a_student(at, "Somebody Else", reference="ADM/1")
            before = self.counts()
            self.assertEqual(self.accept(at, a, admission_number=taken.reference).status_code, 422)
            self.assertEqual(self.counts(), before)

    def test_the_database_refuses_accepted_without_a_student_and_the_reverse(self):
        at = self.here
        a = self.offered(at)
        from django.db import transaction

        with connected_to(at.school):
            for change in ({"status": "accepted"}, {"student_membership_id": 5}):
                with self.assertRefusedBy("an_accepted_application_has_its_student"), transaction.atomic():
                    type(a).objects.filter(pk=a.pk).update(**change)

    def test_the_photo_becomes_the_students(self):
        at = self.here
        a = self.offered(at, photo=base.a_picture((700, 900)))
        said = self.accept(at, a).json()
        with connected_to(at.school):
            self.assertIsNotNone(details.photo_of(said["student_membership_id"]))
        self.assertEqual(said["notes"], [])


class DuplicateChildTests(AcceptSetUp):
    def refused_naming(self, at, a, child, why):
        before = self.counts()
        response = self.accept(at, a)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(self.counts(), before)
        found = {d["student_membership_id"]: d["why"] for d in response.json()["duplicates"]}
        self.assertEqual(list(found), [child.pk])
        self.assertIn(why, found[child.pk])
        shown = self.call(at.admin, at, f"{a.pk}/accept/").json()["duplicates"]
        self.assertEqual([d["student_membership_id"] for d in shown], [child.pk])

    def test_the_same_name_and_birthday_stops_it_until_somebody_says(self):
        for at, other in (self.both, self.both[::-1]):
            with self.subTest(school=at.school.name):
                # The other school's child of the same name is never mentioned.
                self.a_student(other, "Amina Bello", born=base.BORN)
                a = self.offered(at)
                child = self.students(at).filter(user__full_name="Amina Bello").first() or self.a_student(
                    at, "Amina Bello", born=base.BORN
                )
                self.refused_naming(at, a, child, "Same name and date of birth")
                # An answer about somebody else is not an answer about this child.
                self.assertEqual(self.accept(at, a, different_from=[child.pk + 1000]).status_code, 409)
                before = self.students(at).count()
                self.assertEqual(self.accept(at, a, different_from=[child.pk]).status_code, 200)
                self.assertEqual(self.students(at).count(), before + 1)

    def test_a_different_birthday_is_a_different_child(self):
        at = self.here
        self.a_student(at, "Amina Bello", born=base.BORN.replace(year=2010))
        self.assertEqual(self.accept(at, self.offered(at)).status_code, 200)

    def test_choosing_the_existing_student_adds_nobody_and_changes_nothing_recorded(self):
        for at in self.both:
            a = self.offered(at)
            child = self.a_student(at, "Bello Amina", reference=f"OLD/{at.school.pk}")
            with connected_to(at.school):
                details.record(child.pk, state_of_origin="Kano", by=at.admin)
            self.refused_naming(at, a, child, "no date of birth on record")
            students = self.students(at).count()
            said = self.accept(at, a, existing_student_id=child.pk).json()
            self.assertEqual((said["student_membership_id"], said["created"]), (child.pk, False))
            self.assertEqual(self.students(at).count(), students)
            child.refresh_from_db()
            self.assertEqual(child.reference, f"OLD/{at.school.pk}")
            with connected_to(at.school):
                row = StudentDetails.objects.get(student_membership_id=child.pk)
            self.assertEqual((row.state_of_origin, row.date_of_birth), ("Kano", base.BORN))
            # Already placed this term, so they stay in the class they are in.
            self.assertEqual(self.placements(at), [(child.pk, "JSS 1B")])
            self.assertTrue(any("JSS 1B" in n for n in said["notes"]))
            self.assertEqual(Guardianship.objects.filter(student=child).count(), 1)

    def test_another_schools_student_cannot_be_chosen(self):
        for at, other in (self.both, self.both[::-1]):
            # Even by somebody who is the administrator at both schools.
            both = User.objects.create_user(f"both-{at.school.slug}", base.PASSWORD, full_name="Both Schools")
            for one in self.both:
                grant_membership(both, one.school, Role.ADMIN)
            a, theirs = self.offered(at), self.a_student(other, "Uche Obi")
            before = self.counts()
            refused = self.accept(at, a, both, existing_student_id=theirs.pk)
            self.assertEqual((refused.status_code, refused.json()["detail"]), (422, "That student is not at this school."))
            self.assertEqual(self.counts(), before)


class ExistingGuardianTests(AcceptSetUp):
    def a_parent(self, at, name="Hauwa Bello", value="0803 111 2222", *, verified=True):
        child = self.a_student(at, "Musa Bello")
        parent = User.objects.create_user(f"mum{User.objects.count()}", base.PASSWORD, full_name=name)
        link_guardian(parent, child, entered_name=name, entered_contact="+2348031112222")
        if verified:
            give_verified_channel(parent, value)
        return parent, child

    def test_a_parent_already_here_is_warned_about_and_then_linked_not_made_again(self):
        at = self.here
        parent, brother = self.a_parent(at)
        a = self.offered(at)
        refused = self.accept(at, a)
        self.assertEqual(refused.status_code, 409)
        found, = refused.json()["duplicates"]
        self.assertEqual(found["student_membership_id"], brother.pk)
        self.assertIn("same phone number or email", found["why"])
        guardians = self.guardians().count()
        said = self.accept(at, a, different_from=[brother.pk])
        self.assertEqual(said.status_code, 200, said.content)
        link = Guardianship.objects.get(student_id=said.json()["student_membership_id"])
        self.assertEqual(link.guardian, parent)
        self.assertEqual((self.guardians().count(), GuardianAccount.objects.count()), (guardians, 1))
        self.assertEqual(GuardianContact.objects.filter(value="+2348031112222").count(), 1)

    def test_the_same_child_with_the_same_parent_is_linked_once(self):
        """The usual reason to pick the existing student: both are here already."""
        for at in self.both:
            parent, child = self.a_parent(at, value=f"0803 111 222{2 if at is self.here else 3}")
            a = self.offered(at, first_name="Musa", other_names="",
                             guardian_phone=f"0803 111 222{2 if at is self.here else 3}")
            before = self.counts()
            said = self.accept(at, a, existing_student_id=child.pk)
            self.assertEqual(said.status_code, 200, said.content)
            after = self.counts()
            # users, students, links, guardian accounts; then who is placed at each school.
            self.assertEqual(after[:4], before[:4], "nobody new, and no second link")
            self.assertEqual(self.placements(at), [(child.pk, "JSS 1B")], "not moved from the class they are in")
            self.assertEqual(Guardianship.objects.get(student=child).guardian, parent)
            # They had only a phone here, so the email typed is added, unproven (#111).
            added, = GuardianContact.objects.filter(guardian__user=parent, channel_type=ContactChannel.EMAIL)
            self.assertIsNone(added.verified_at)

    def test_a_child_who_left_is_found_and_comes_back_as_the_same_student(self):
        for at in self.both:
            child = self.a_student(at, "Amina Bello", born=base.BORN, reference=f"LEFT/{at.school.pk}", group=None)
            release_student(child)
            a = self.offered(at)
            refused = self.accept(at, a)
            self.assertEqual((refused.status_code, refused.json()["duplicates"][0]["on_the_roll"]), (409, False))
            said = self.accept(at, a, existing_student_id=child.pk)
            self.assertEqual(said.status_code, 200, said.content)
            back = self.students(at).get()
            self.assertEqual((back.pk, back.reference), (child.pk, f"LEFT/{at.school.pk}"))
            self.assertIn(back.status, LIVE_STATUSES)
            self.assertEqual(self.placements(at), [(child.pk, "JSS 1A")])

    def test_a_parent_known_by_a_verified_email_is_linked(self):
        at = self.there
        child = self.a_student(at, "Musa Bello")
        parent = User.objects.create_user("by-email", base.PASSWORD, full_name="Hauwa Bello")
        link_guardian(parent, child)
        give_verified_channel(parent, "hauwa@example.com", channel_type="email")
        a = self.offered(at, guardian_phone="0803 777 8888")
        said = self.accept(at, a, different_from=[child.pk])
        self.assertEqual(said.status_code, 200, said.content)
        link = Guardianship.objects.get(student_id=said.json()["student_membership_id"])
        self.assertEqual(link.guardian, parent)

    def test_a_parent_known_only_at_another_school_is_linked_and_not_mentioned(self):
        """One guardian record, and this school is not told that the number is known elsewhere (#135)."""
        here, there = self.both
        parent, _ = self.a_parent(there)
        a = self.offered(here)
        self.assertEqual(self.call(here.admin, here, f"{a.pk}/accept/").json()["duplicates"], [])
        said = self.accept(here, a)
        self.assertEqual(said.status_code, 200, said.content)
        self.assertEqual(said.json()["notes"], [])
        link = Guardianship.objects.get(student_id=said.json()["student_membership_id"])
        self.assertEqual(link.guardian, parent)
        self.assertNotContains(self.call(here.admin, here, f"{a.pk}/"), "Grace Academy")
        # Their own school's answer does not answer for this one.
        at_here = Membership.objects.get(user=parent, school=here.school, role=Role.PARENT)
        self.assertEqual(at_here.status, MembershipStatus.INVITED)
