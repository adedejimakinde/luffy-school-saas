"""Who may send, to whom, and that the list is fixed the moment it goes."""

from accounts.models import Membership, MembershipStatus, Role
from accounts.middleware import OPENED_BY_CODE
from accounts.services import grant_membership, link_guardian, transfer_student
from academics.leaving import take_off_the_roll_as
from academics.models import ClassGroup, Term
from academics.services import assign_class_teacher
from fileshare.models import Share
from gradebook import assignments
from schools.tests.tenants import connected_to

from . import base


class WhoMaySendTests(base.FileShareSetUp):
    def shares(self, school=None):
        with connected_to(school or self.stmarys):
            return Share.objects.count()

    def test_a_teacher_sends_to_all_staff_to_roles_and_to_chosen_staff(self):
        everybody, _ = self.shared(self.teacher)
        roles, _ = self.shared(self.teacher, roles=["bursar", "admin"])
        chosen, _ = self.shared(self.teacher, staff=[self.other_teacher.pk])

        staff = {self.principal.pk, self.vice.pk, self.admin.pk, self.other_teacher.pk, self.bursar.pk}
        self.assertEqual(self.listed(everybody), staff, "everybody but the sender, and no parent")
        self.assertEqual(self.listed(roles), {self.bursar.pk, self.admin.pk})
        self.assertEqual(self.listed(chosen), {self.other_teacher.pk})
        # Grace's staff are nobody here, and have been sent nothing.
        self.assertEqual(self.received(self.their_teacher, self.grace), [])

    def test_a_teacher_sends_to_the_parents_of_a_class_they_teach_and_no_other(self):
        share, _ = self.shared(self.teacher, classes=[self.jss2a])
        self.assertEqual(self.listed(share), {self.ada_mother.pk, self.bola_father.pk})

        for classes in ([self.jss2b], [self.jss2a, self.jss2b], [99999]):
            with self.subTest(classes=classes):
                refused = self.send(self.teacher, classes=classes)
                self.assertEqual(refused.status_code, 403, refused.content)
                self.assertIn("classes you teach this term", refused.json()["detail"])
        self.assertEqual(self.shares(), 1)

        # A teacher of nothing has no class, and it is the same rule at the other school.
        self.assertEqual(self.send(self.other_teacher, classes=[self.jss2a]).status_code, 403)
        theirs, _ = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.assertEqual(self.listed(theirs, self.grace), {self.their_parent.pk})

    def test_the_form_offers_a_teacher_only_their_own_classes(self):
        def offered(user, school=None):
            return [c["name"] for c in self.ask("get", "", user, school=school).json()["classes"]]

        self.assertEqual(offered(self.teacher), ["JSS 2A"])
        self.assertEqual(offered(self.other_teacher), [])
        self.assertEqual(offered(self.admin), ["JSS 2A", "JSS 2B"])
        self.assertEqual(offered(self.their_teacher, self.grace), ["JSS 2A"])

    def test_neither_being_form_teacher_nor_open_marking_widens_it(self):
        with connected_to(self.stmarys):
            term = Term.objects.get(is_current=True)
            assign_class_teacher(
                ClassGroup.objects.get(pk=self.jss2b), term,
                Membership.objects.get(user=self.teacher, school=self.stmarys),
            )
            assignments.set_open_as(self.principal, self.stmarys, term, True)
        self.assertEqual(self.send(self.teacher, classes=[self.jss2b]).status_code, 403)
        self.shared(self.teacher, classes=[self.jss2a])
        self.assertEqual(self.send(self.their_teacher, school=self.grace, classes=[99999]).status_code, 403)

    def test_the_principal_the_vice_principal_and_the_administrator_send_to_any_class(self):
        for user in (self.principal, self.vice, self.admin):
            with self.subTest(user=user.username):
                share, _ = self.shared(user, classes=[self.jss2b])
                self.assertEqual(self.listed(share), {self.chidi_mother.pk})
        share, _ = self.shared(self.their_principal, school=self.grace, classes=[self.their_class])
        self.assertEqual(self.listed(share, self.grace), {self.their_parent.pk})

    def test_a_parent_a_student_and_a_bursar_cannot_send_or_upload(self):
        # A real, ready upload of the principal's, so that only the rule can refuse them.
        key = self.uploaded(self.principal)
        for user, code in ((self.ada_mother, 403), (self.bursar, 403), (self.ada.user, 404)):
            with self.subTest(user=user.username):
                self.assertEqual(self.upload(user).status_code, code)
                for what in ({}, {"classes": [self.jss2a]}, {"staff": [self.teacher.pk]}):
                    self.assertEqual(self.send(user, keys=[key], **what).status_code, code)
        self.assertEqual(self.upload(self.their_parent, school=self.grace).status_code, 403)
        self.assertEqual(self.upload(None).status_code, 401)
        self.assertEqual((self.shares(), self.shares(self.grace)), (0, 0))

    def test_a_teacher_who_is_also_a_parent_signed_in_with_a_guardians_code_cannot_send(self):
        """The code is a parent's credential, so it does not reach what the teacher may do."""
        link_guardian(self.teacher, self.chidi)
        base.give_verified_channel(self.teacher, "08030000777")
        key = self.uploaded(self.teacher)
        self.client.logout()
        self.client.force_login(self.teacher)
        session = self.client.session
        session[OPENED_BY_CODE] = True
        session.save()
        answer = self.client.post(
            "/api/shared/",
            {"title": "T", "audience": "parents", "classes": [self.jss2a], "files": [{"key": key, "name": "a"}]},
            content_type="application/json", HTTP_HOST=base.HOST,
        )
        self.assertEqual(answer.status_code, 403, answer.content)
        # And with her password, she may: at her school and not the other.
        self.shared(self.teacher, keys=[key], classes=[self.jss2a])
        self.assertIn(self.upload(self.teacher, school=self.grace).status_code, (403, 404))

    def test_another_schools_people_classes_and_files_cannot_be_named(self):
        self.assertEqual(self.send(self.principal, staff=[self.their_teacher.pk]).status_code, 422)
        theirs = self.uploaded(self.their_principal, school=self.grace)
        self.assertEqual(self.send(self.principal, keys=[theirs]).status_code, 422)
        self.assertEqual(self.send(self.principal, keys=[self.uploaded(self.admin)]).status_code, 422,
                         "a colleague's upload is theirs to send")
        self.assertEqual(self.shares(), 0)

    def test_what_a_share_must_have(self):
        key = self.uploaded(self.principal)
        many = [self.uploaded(self.principal) for _ in range(6)]
        for what in (
            {"title": "  "}, {"title": "x" * 121}, {"message": "x" * 2001}, {"keys": []}, {"keys": many},
            {"keys": [key, key]}, {"keys": ["0" * 32]}, {"classes": []}, {"roles": []}, {"roles": ["parent"]},
            {"staff": []}, {"staff": [self.principal.pk]}, {"audience": "everyone"},
        ):
            with self.subTest(what=what):
                answer = self.send(self.principal, **{"keys": [key], **what})
                self.assertEqual(answer.status_code, 422, answer.content)
                self.assertTrue(answer.json()["detail"].endswith("."), answer.content)
        self.assertEqual(self.shares(), 0)
        self.shared(self.principal, keys=many[:5])
        self.assertEqual(self.send(self.principal, keys=many[:1]).status_code, 422, "a file is in one share only")
        self.assertEqual(self.shares(self.grace), 0)

    def test_the_sender_is_told_how_many_children_have_nobody_to_send_to(self):
        self.child("dayo", "Dayo Alli", self.jss2a)
        waiting = base.User.objects.create_user("waiting", base.PASSWORD, full_name="Mr Alli")
        link_guardian(waiting, self.child("ebun", "Ebun Alli", self.jss2a))

        answer = self.send(self.teacher, classes=[self.jss2a])

        self.assertIn("Shared with 2 parents. 2 students have no parent who can sign in yet", answer.json()["detail"])
        self.assertNotIn(waiting.pk, self.listed(answer.json()["id"]))
        theirs = self.send(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.assertEqual(theirs.json()["detail"], "Shared with 1 parent.")

    def test_a_parent_of_two_children_is_listed_once_with_both(self):
        link_guardian(self.ada_mother, self.bola)
        share, _ = self.shared(self.teacher, classes=[self.jss2a])
        self.assertEqual(self.listed(share), {self.ada_mother.pk, self.bola_father.pk})
        self.assertEqual(self.received(self.ada_mother)[0]["about"], "Ada Obi, Bola Eze")


class TheListIsFixedTests(base.FileShareSetUp):
    def test_a_child_who_joins_later_does_not_bring_the_earlier_share(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        joined = self.child("late", "Late Joiner", self.jss2a)
        their_mother = self.parent("late_mother", "Mrs Joiner", joined)
        # And one who was at the school already and moves into the class.
        self.move(self.chidi, self.jss2a)

        for parent in (their_mother, self.chidi_mother):
            self.assertEqual(self.received(parent), [])
            self.assertEqual(self.open(parent, url).status_code, 404)

        # The next one reaches them both.
        later, (newer,) = self.shared(self.teacher, classes=[self.jss2a])
        self.assertLessEqual({their_mother.pk, self.chidi_mother.pk}, self.listed(later))
        self.assertEqual(self.open(their_mother, newer).status_code, 200)

    def test_a_parent_whose_child_changes_class_or_leaves_keeps_what_was_sent(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        self.move(self.ada, self.jss2b)
        with connected_to(self.stmarys):
            take_off_the_roll_as(self.principal, self.bola, reason="Moved to Kano")

        for parent in (self.ada_mother, self.bola_father):
            with self.subTest(parent=parent.username):
                self.assertEqual(len(self.received(parent)), 1)
                self.assertEqual(self.open(parent, url).status_code, 200)

        # Nobody is left in the class, so there is nobody to send the next one to.
        refused = self.send(self.teacher, classes=[self.jss2a])
        self.assertEqual(refused.status_code, 422, refused.content)
        self.assertEqual(self.open(self.their_parent, url, school=self.grace).status_code, 404)

    def test_a_child_transferred_to_another_school_ends_the_parents_access_here(self):
        """What `docs/file-share.md` says: the whole school goes, so this does with it."""
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        transfer_student(self.bola, self.grace)
        self.assertIn(self.open(self.bola_father, url).status_code, (403, 404))
        self.assertEqual(self.open(self.bola_father, url, school=self.grace).status_code, 404)
        self.assertEqual(self.open(self.ada_mother, url).status_code, 200)

    def test_a_member_of_staff_hired_later_does_not_get_it_and_one_who_left_cannot_open_it(self):
        _, (url,) = self.shared(self.principal)
        hired = self.staff("new", Role.TEACHER)
        self.assertEqual(self.open(hired, url).status_code, 404)
        self.assertEqual(self.open(self.other_teacher, url).status_code, 200)

        left = Membership.objects.get(user=self.other_teacher, school=self.stmarys)
        left.status = MembershipStatus.ENDED
        left.save()
        self.assertIn(self.open(self.other_teacher, url).status_code, (403, 404))
        # Working at Grace gives them nothing at St Mary's, and St Mary's file is not there.
        grant_membership(self.other_teacher, self.grace, Role.TEACHER)
        self.assertEqual(self.open(self.other_teacher, url, school=self.grace).status_code, 404)
