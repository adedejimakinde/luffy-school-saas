"""Only the people on a share's list open its files, each time recorded, and never once it is withdrawn."""

from django.db import connection, transaction
from django.db.utils import DatabaseError
from django.test import override_settings

from accounts.models import Membership, MembershipStatus, Role
from accounts.services import grant_membership
from fileshare.models import (
    APPEND_ONLY,
    FileOpening,
    NeverRewritten,
    Share,
    ShareFile,
    ShareRecipient,
    ShareWithdrawal,
)
from files.models import StoredFile
from schools.tests.tenants import connected_to

from . import base


class OnlyRecipientsTests(base.FileShareSetUp):
    def test_a_recipient_opens_it_as_an_attachment_that_is_never_a_page(self):
        picture = base.a_picture()
        keys = [self.uploaded(self.teacher), self.uploaded(self.teacher, picture),
                self.uploaded(self.teacher, base.an_office_file("docx"))]
        _, urls = self.shared(
            self.teacher, keys=keys, classes=[self.jss2a], names=["Scheme of work.pdf", "page.png", "Fées \u202efdp.docx"]
        )
        expected = (
            ("application/pdf", 'attachment; filename="Scheme of work.pdf"'),
            ("image/jpeg", 'attachment; filename="page.jpg"'),
            ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             "attachment; filename*=utf-8''F%C3%A9es%20fdp.docx"),
        )
        for url, (content_type, disposition) in zip(urls, expected):
            with self.subTest(content_type=content_type):
                got = self.open(self.ada_mother, url)
                self.assertEqual(got.status_code, 200)
                self.assertEqual(got["Content-Type"], content_type)
                self.assertEqual(got["Content-Disposition"], disposition)
                self.assertEqual(got["X-Content-Type-Options"], "nosniff")
                self.assertEqual(got["Cache-Control"], "private, no-store")
                self.assertIn("sandbox", got["Content-Security-Policy"])
                self.assertTrue(base.body(got))

    def test_nobody_else_opens_it_even_with_the_exact_link(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        _, (staff_url,) = self.shared(self.principal, staff=[self.other_teacher.pk])

        outsiders = {
            "a parent of another class": (self.chidi_mother, url, base.HOST, 404),
            "staff, for a file sent to parents": (self.other_teacher, url, base.HOST, 404),
            "the principal, who may watch it": (self.principal, url, base.HOST, 404),
            "a child in the class": (self.ada.user, url, base.HOST, 404),
            "staff not on the list": (self.bursar, staff_url, base.HOST, 404),
            "a parent, for a file sent to staff": (self.ada_mother, staff_url, base.HOST, 404),
            "somebody signed out": (None, url, base.HOST, 401),
            "Grace's principal, on Grace": (self.their_principal, url, base.THEIR_HOST, 404),
            "Grace's parent, on Grace": (self.their_parent, url, base.THEIR_HOST, 404),
            "a recipient, on Grace": (self.ada_mother, url, base.THEIR_HOST, (403, 404)),
            "a recipient, on the portal": (self.ada_mother, url, base.PORTAL, 404),
            "Grace's parent, on St Mary's": (self.their_parent, url, base.HOST, (403, 404)),
        }
        for who, (user, link, host, code) in outsiders.items():
            with self.subTest(who=who):
                got = self.open(user, link, host=host)
                self.assertIn(got.status_code, code if isinstance(code, tuple) else (code,))
                self.assertNotIn("Content-Disposition", got)
        with connected_to(self.stmarys):
            self.assertEqual(FileOpening.objects.count(), 0, "a refusal is not an opening")
        # The one it was sent to can, so the link itself was good.
        self.assertEqual(self.open(self.ada_mother, url).status_code, 200)
        self.assertEqual(self.open(self.other_teacher, staff_url).status_code, 200)

    def test_a_person_at_both_schools_opens_each_schools_file_only_there(self):
        grant_membership(self.other_teacher, self.grace, Role.TEACHER)
        _, (ours,) = self.shared(self.principal)
        _, (theirs,) = self.shared(self.their_principal, school=self.grace)

        self.assertEqual(self.open(self.other_teacher, ours).status_code, 200)
        self.assertEqual(self.open(self.other_teacher, theirs, school=self.grace).status_code, 200)
        self.assertEqual(self.open(self.other_teacher, theirs).status_code, 404)
        self.assertEqual(self.open(self.other_teacher, ours, school=self.grace).status_code, 404)

    def test_no_other_route_sends_a_shared_file(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        key = url.split("/")[-2]
        for user in (self.principal, self.ada_mother, None):
            self.as_(user)
            for path in (f"/files/{key}/document.pdf", f"/media/{key}/document.pdf"):
                for host in (base.HOST, base.THEIR_HOST):
                    with self.subTest(user=user, path=path, host=host):
                        self.assertIn(self.client.get(path, HTTP_HOST=host).status_code, (403, 404))

    @override_settings(FILES_X_ACCEL=True)
    def test_in_production_the_answer_names_a_path_under_this_schools_own_directory(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        _, (their_url,) = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.assertTrue(self.open(self.ada_mother, url)["X-Accel-Redirect"].startswith("/st_marys/"))
        theirs = self.open(self.their_parent, their_url, school=self.grace)
        self.assertTrue(theirs["X-Accel-Redirect"].startswith("/grace/"))

    def test_a_parent_whose_access_is_suspended_loses_it(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        Membership.objects.filter(user=self.ada_mother, role=Role.PARENT).update(status=MembershipStatus.SUSPENDED)
        self.assertIn(self.open(self.ada_mother, url).status_code, (403, 404))
        self.assertEqual(self.open(self.bola_father, url).status_code, 200)
        self.assertEqual(self.open(self.their_parent, url, school=self.grace).status_code, 404)

    def test_a_colleague_sent_a_file_as_staff_who_is_now_only_a_parent_cannot_open_it(self):
        base.link_guardian(self.other_teacher, self.chidi)
        base.give_verified_channel(self.other_teacher, "08030000888")
        _, (url,) = self.shared(self.principal, staff=[self.other_teacher.pk])
        self.assertEqual(self.open(self.other_teacher, url).status_code, 200)
        Membership.objects.filter(user=self.other_teacher, role=Role.TEACHER).update(status=MembershipStatus.ENDED)
        self.assertEqual(self.open(self.other_teacher, url).status_code, 404)
        self.assertEqual(self.received(self.other_teacher), [])


class RecordedTests(base.FileShareSetUp):
    def test_opening_records_who_and_when_each_time_and_marks_it_read(self):
        share, (url, second) = self.shared(
            self.teacher, keys=[self.uploaded(self.teacher), self.uploaded(self.teacher)], classes=[self.jss2a]
        )
        self.assertTrue(self.received(self.ada_mother)[0]["unread"])
        before = base.timezone.now()
        self.open(self.ada_mother, url)
        self.open(self.ada_mother, url)

        with connected_to(self.stmarys):
            rows = list(FileOpening.objects.select_related("recipient", "file"))
        self.assertEqual([r.recipient.user_id for r in rows], [self.ada_mother.pk] * 2)
        self.assertTrue(all(before <= r.opened_at <= base.timezone.now() for r in rows))
        self.assertEqual({r.file.position for r in rows}, {1})

        mine = self.received(self.ada_mother)[0]
        self.assertFalse(mine["unread"])
        self.assertEqual([f["opened"] for f in mine["files"]], [True, False])
        self.assertTrue(self.received(self.bola_father)[0]["unread"], "one parent's opening is not another's")

        seen = self.ask("get", f"sent/{share}/", self.teacher).json()
        self.assertEqual((seen["opened"], seen["recipients"]), (1, 2))
        self.assertEqual([p["name"] for p in seen["opened_by"]], ["Mrs Obi"])
        self.assertEqual(len(seen["opened_by"][0]["openings"]), 2)
        self.assertEqual([p["name"] for p in seen["not_opened_by"]], ["Mr Eze"])
        with connected_to(self.grace):
            self.assertEqual(FileOpening.objects.count(), 0)

    def test_a_file_missing_from_the_disk_is_a_404_and_not_an_opening(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        with connected_to(self.stmarys):
            stored = StoredFile.objects.get(key=url.split("/")[-2])
        base.storage.path_of("st_marys", stored.key, "document.pdf").unlink()
        self.assertEqual(self.open(self.ada_mother, url).status_code, 404)
        with connected_to(self.stmarys):
            self.assertEqual(FileOpening.objects.count(), 0)
        _, (theirs,) = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.assertEqual(self.open(self.their_parent, theirs, school=self.grace).status_code, 200)

    def test_received_is_newest_first_and_comes_in_pages(self):
        with base.mock.patch("fileshare.shares.PAGE", 2):
            for n in range(3):
                self.shared(self.teacher, title=f"Share {n}", classes=[self.jss2a])
            self.shared(self.their_teacher, title="Theirs", school=self.grace, classes=[self.their_class])
            first = self.ask("get", "received/", self.ada_mother).json()
            rest = self.ask("get", "received/?offset=2", self.ada_mother).json()
            sent = self.ask("get", "sent/", self.teacher).json()
        self.assertEqual(([s["title"] for s in first["shares"]], first["more"]), (["Share 2", "Share 1"], True))
        self.assertEqual(([s["title"] for s in rest["shares"]], rest["more"]), (["Share 0"], False))
        self.assertEqual(([s["title"] for s in sent["shares"]], sent["more"]), (["Share 2", "Share 1"], True))


class WithdrawnTests(base.FileShareSetUp):
    def test_nobody_opens_a_withdrawn_share_and_its_history_stays(self):
        share, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        _, (theirs,) = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.assertEqual(self.open(self.ada_mother, url).status_code, 200)

        answer = self.ask("post", f"sent/{share}/withdraw/", self.teacher, {})
        self.assertEqual(answer.status_code, 200, answer.content)

        for parent in (self.ada_mother, self.bola_father):
            self.assertEqual(self.open(parent, url).status_code, 404)
            self.assertEqual(self.received(parent), [])
        seen = self.ask("get", f"sent/{share}/", self.teacher).json()
        self.assertTrue(seen["withdrawn"])
        self.assertEqual(seen["withdrawal"]["by"], self.teacher.full_name)
        self.assertEqual((seen["opened"], seen["recipients"]), (1, 2))
        self.assertEqual([p["name"] for p in seen["opened_by"]], ["Mrs Obi"])
        # Grace's share is Grace's.
        self.assertEqual(self.open(self.their_parent, theirs, school=self.grace).status_code, 200)

        # Pressed again by somebody else, the first one stands.
        self.ask("post", f"sent/{share}/withdraw/", self.principal, {})
        with connected_to(self.stmarys):
            self.assertEqual(ShareWithdrawal.objects.get().withdrawn_by_id, self.teacher.pk)

    def test_only_the_sender_and_the_principal_see_and_withdraw_a_share(self):
        share, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        for user in (self.other_teacher, self.vice, self.admin, self.bursar, self.ada_mother, self.ada.user):
            with self.subTest(user=user.username):
                for method, path in (("get", ""), ("post", "withdraw/"), ("post", "remind/")):
                    payload = {} if method == "post" else None
                    self.assertEqual(self.ask(method, f"sent/{share}/{path}", user, payload).status_code, 404)
                self.assertNotIn(share, [s["id"] for s in self._sent(user)])
        # Grace's principal, whose own share has the same number, sees and withdraws only that.
        theirs, _ = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class], title="Grace's")
        self.assertEqual(theirs, share)
        got = self.ask("post", f"sent/{share}/withdraw/", self.their_principal, {}, school=self.grace).json()
        self.assertEqual(got["title"], "Grace's")
        self.assertEqual(self.open(self.ada_mother, url).status_code, 200)

        self.assertEqual([s["id"] for s in self._sent(self.principal)], [share])
        self.assertEqual(self.ask("post", f"sent/{share}/withdraw/", self.principal, {}).status_code, 200)
        self.assertEqual(self.open(self.ada_mother, url).status_code, 404)

    def _sent(self, user):
        answer = self.ask("get", "sent/", user)
        return answer.json()["shares"] if answer.status_code == 200 else []


class NeverRewrittenTests(base.FileShareSetUp):
    def test_postgres_refuses_to_change_or_delete_any_of_the_history(self):
        for school, sender, group in (
            (self.stmarys, self.teacher, self.jss2a), (self.grace, self.their_teacher, self.their_class),
        ):
            reader = self.ada_mother if school == self.stmarys else self.their_parent
            # Shared inside it too: an email asked for at night waits for 07:00, and no reminder goes before it.
            with base.mock.patch("notices.hours.send_after", side_effect=lambda now: now):
                share, (url,) = self.shared(sender, school=school, classes=[group], by_email=True)
                self.deliver()
                self.ask("post", f"sent/{share}/remind/", sender, {}, school=school)
            self.open(reader, url, school=school)
            self.ask("post", f"sent/{share}/withdraw/", sender, {}, school=school)
            with connected_to(school):
                for model in APPEND_ONLY:
                    table = model._meta.db_table
                    self.assertTrue(model.objects.exists(), table)
                    for statement in (f"UPDATE {table} SET id = id", f"DELETE FROM {table}"):
                        with self.subTest(school=school.slug, statement=statement):
                            with self.assertRaisesMessage(DatabaseError, "append-only"), transaction.atomic():
                                with connection.cursor() as cursor:
                                    cursor.execute(statement)

    def test_the_models_refuse_it_first(self):
        share, _ = self.shared(self.teacher, classes=[self.jss2a])
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        with connected_to(self.stmarys):
            row = Share.objects.get(pk=share)
            for act in (
                row.save, row.delete, Share.objects.all().delete,
                lambda: ShareRecipient.objects.update(name="x"), lambda: ShareFile.objects.update(name="x"),
            ):
                with self.assertRaises(NeverRewritten):
                    act()
