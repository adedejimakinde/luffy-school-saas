"""Two schools with classes, teachers, pupils and parents at each: what every test here starts from.

On the file share's schools (`fileshare.tests.base`, `test_sections`, imported by module). At
St Mary's: JSS 2A (Ada, Bola), JSS 2B (Chidi), Primary 3A (Emeka, Ada's brother), Primary 3B
(Fola) and Nursery 2 (Gozie). Tunde teaches Mathematics to 2A only and Uche teaches it to 2B
only; each primary and nursery arm has its class teacher. Grace has a JSS 2A with Ngozi and a
Primary 3A with Hauwa, a teacher called Tunde too, and parents of its own, so every "cannot"
has somebody real at another school on the other side of it.
"""

import json
from contextlib import contextmanager
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from academics.models import Term
from cbt import pins
from fileshare.tests import base as shares
from fileshare.tests import test_sections as sections
from files.kinds import Kind
from files.models import StoredFile
from gradebook.models import Assessment, Subject
from homework import work
from homework.models import Post, Submission
from schools.sections import PRIMARY
from schools.tests.tenants import connected_to

HOME = "/api/assignments/home/"
STAFF = "/api/assignments/"

a_pdf, a_picture, HTML, body = shares.a_pdf, shares.a_picture, shares.HTML, shares.body


class HomeworkSetUp(sections.SectionsSetUp):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.teaches(cls.other_teacher, cls.jss2b)
        cls.maths, cls.primary_maths, cls.ca = {}, {}, {}
        for school in (cls.stmarys, cls.grace):
            with connected_to(school):
                term = Term.objects.get(is_current=True)
                maths = Subject.objects.get(code="MTH")
                cls.maths[school.pk] = maths.pk
                cls.primary_maths[school.pk] = Subject.objects.create(
                    name="Mathematics", code="PMTH", section=PRIMARY
                ).pk
                cls.ca[school.pk] = Assessment.objects.create(
                    term=term, subject=maths, name="First CA", max_score=20, position=10
                ).pk

    # -- asking ----------------------------------------------------------------------------

    def staff_ask(self, method, path, user, payload=None, *, school=None):
        return self._ask(method, STAFF + path, user, payload, school)

    def home_ask(self, method, path, user=None, payload=None, *, school=None):
        """As a parent (`user`), or as whoever's pupil cookie this client holds."""
        return self._ask(method, HOME + path, user, payload, school, keep=user is None)

    def _ask(self, method, path, user, payload, school, keep=False):
        if not keep:
            self.as_(user)
        options = {"HTTP_HOST": self.host(school or self.stmarys)}
        if payload is not None:
            options.update(data=json.dumps(payload), content_type="application/json")
        return getattr(self.client, method)(path, **options)

    def ok(self, answer, status=200):
        self.assertEqual(answer.status_code, status, answer.content)
        return answer.json() if answer.content else None

    @contextmanager
    def at(self, moment):
        with mock.patch.object(timezone, "now", return_value=moment):
            yield

    # -- posting ---------------------------------------------------------------------------

    def due_in(self, **delta):
        """A due date this far off, to the minute, as the field sends it."""
        return timezone.localtime(timezone.now() + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M")

    def assignment(self, **what):
        return {
            "kind": "assignment", "class_id": self.jss2a, "subject_id": self.maths[self.stmarys.pk],
            "title": "Fractions", "text": "Do exercise 4, questions 1 to 10.", "due": self.due_in(days=2),
            "max_mark": 10, "answer_by": "typed", **what,
        }

    def theirs(self, **what):
        """The same at Grace."""
        return self.assignment(**{"class_id": self.their_class, "subject_id": self.maths[self.grace.pk], **what})

    def post(self, user=None, payload=None, *, school=None, **what):
        payload = payload or (self.theirs(**what) if school == self.grace else self.assignment(**what))
        user = user or (self.their_teacher if school == self.grace else self.teacher)
        return self.staff_ask("post", "posts/", user, payload, school=school)

    def posted(self, user=None, payload=None, *, school=None, **what) -> int:
        return self.ok(self.post(user, payload, school=school, **what), 201)["id"]

    def lesson_file(self, user, raw=None, *, school=None):
        self.as_(user)
        return self.client.generic(
            "PUT", STAFF + "uploads/", a_pdf() if raw is None else raw, content_type="application/octet-stream",
            HTTP_HOST=self.host(school or self.stmarys),
        )

    # -- sending in ------------------------------------------------------------------------

    def photo(self, user=None, raw=None, *, school=None):
        if user is not None:
            self.as_(user)
        return self.client.generic(
            "PUT", HOME + "uploads/", a_picture() if raw is None else raw, content_type="application/octet-stream",
            HTTP_HOST=self.host(school or self.stmarys),
        )

    def photos(self, user=None, n=1, *, school=None) -> list:
        return [
            {"key": self.ok(self.photo(user, school=school), 201)["key"], "name": f"IMG_{i}.jpg"} for i in range(n)
        ]

    def send_in(self, user, child, post_id, *, school=None, **work_):
        if not work_:
            work_ = {"text": "1/2 + 1/4 = 3/4"}
        return self.home_ask("post", f"children/{child.pk}/posts/{post_id}/", user, work_, school=school)

    def seen(self, user, child, post_id, *, school=None):
        return self.home_ask("get", f"children/{child.pk}/posts/{post_id}/", user, school=school)

    def titles(self, user, child, *, school=None) -> set:
        answer = self.home_ask("get", f"children/{child.pk}/", user, school=school)
        return {item["title"] for item in self.ok(answer)["items"]}

    # -- marking ---------------------------------------------------------------------------

    def pupil(self, user, post_id, child, *, school=None):
        return self.staff_ask("get", f"posts/{post_id}/pupils/{child.pk}/", user, school=school)

    def mark(self, user, post_id, child, mark, comment="", *, school=None, **seen):
        """Mark what is on the screen now, unless `seen` says it was opened earlier."""
        if not seen:
            screen = self.ok(self.pupil(user, post_id, child, school=school))
            seen = {
                "submission_id": screen["versions"][0]["id"] if screen["versions"] else None,
                "seen_mark_id": screen["pupil"]["mark_id"],
            }
        return self.staff_ask(
            "post", f"posts/{post_id}/pupils/{child.pk}/", user, {"mark": mark, "comment": comment, **seen},
            school=school,
        )

    def give_back(self, user, post_id, children=None, *, school=None):
        pupils = None if children is None else [c.pk for c in children]
        return self.staff_ask("post", f"posts/{post_id}/return/", user, {"pupils": pupils}, school=school)

    # -- pupils ----------------------------------------------------------------------------

    def slip(self, child, group_id, *, school=None) -> str:
        """Print this child a new slip. Returns the PIN, and cancels their old one."""
        school = school or self.stmarys
        head = self.their_principal if school == self.grace else self.principal
        with connected_to(school):
            return pins.print_student_as(head, school, group_id, child.pk).slips[0].pin

    def knock(self, number, pin, *, school=None, address="10.0.0.1"):
        return self.client.post(
            HOME + "sign-in/", data=json.dumps({"admission_number": number, "pin": pin}),
            content_type="application/json", HTTP_HOST=self.host(school or self.stmarys), REMOTE_ADDR=address,
        )

    def signed_in(self, child, group_id, *, school=None) -> str:
        """This client as that pupil, and nobody else. Returns the PIN."""
        pin = self.slip(child, group_id, school=school)
        self.client.logout()
        self.ok(self.knock(child.reference, pin, school=school))
        return pin

    # -- the rows --------------------------------------------------------------------------

    def rows(self, model, school=None, **filters):
        with connected_to(school or self.stmarys):
            return list(model.objects.filter(**filters).order_by("pk"))

    def versions(self, post_id, child, school=None):
        return self.rows(Submission, school, post_id=post_id, student_membership_id=child.pk)

    def standing(self, post_id, child, school=None):
        with connected_to(school or self.stmarys):
            return work.standing(Post.objects.as_it_is().get(pk=post_id), child.pk)

    def stored(self, kind=Kind.SUBMISSION_FILE, school=None) -> int:
        with connected_to(school or self.stmarys):
            return StoredFile.objects.filter(kind=kind).count()


__all__ = ["HOME", "HTML", "HomeworkSetUp", "PRIMARY", "STAFF", "a_pdf", "a_picture", "body", "override_settings", "shares"]
