"""Two schools, a class of children at each, and the people around them: what every file share test starts from.

Two schools in every test, St Mary's and Grace, both built and both used, because "another
school's file can never be opened" is a claim about the host, the schema and the lookup
together, and only a second school with a share of its own can test it.

At St Mary's: JSS 2A (Ada and Bola) and JSS 2B (Chidi). Teacher Tunde teaches Mathematics
to 2A only. Ada's mother can sign in and has a verified email; Bola's father can sign in
and has none; Chidi's mother can sign in. Grace has a class of its own, a teacher and a
parent, so that every "cannot" has somebody real on the other side of it.
"""

import io
import os
import tempfile
import zipfile
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from unittest import mock

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from academics.models import ClassGroup, Term, TermName
from academics.services import move_student, place_student
from accounts.models import ContactChannel, Role, User
from accounts.services import enroll_student, grant_membership, link_guardian
from fileshare import emails
from fileshare.models import ShareEmail, ShareRecipient
from fileshare.tasks import send_share_email
from files import storage
from gradebook.models import Subject, SubjectTeacher
from messaging.models import FakeMessage
from messaging.tests.fake import BOTH_FAKE
from schools.models import Domain, School
from schools.tests.tenants import connected_to, make_school
from tests.guardians import give_verified_channel

PASSWORD = "correct-horse-battery"
HOST = "st-marys.testserver"
THEIR_HOST = "grace.testserver"
PORTAL = "testserver"

#: Noon in Lagos, for the tests about emails and days: well inside the hours they go out in.
NOON = datetime(2027, 1, 12, 11, 0, tzinfo=dt_timezone.utc)


# -- files, made here from nothing -------------------------------------------------------


def a_pdf(pages=1) -> bytes:
    import pikepdf

    out = io.BytesIO()
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(595, 842))
    pdf.save(out)
    return out.getvalue()


def a_picture(fmt="JPEG", size=(300, 400), **options) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, (200, 210, 220)).save(out, format=fmt, **options)
    return out.getvalue()


_MAIN = {
    "docx": ("word/document.xml", "wordprocessingml.document.main"),
    "xlsx": ("xl/workbook.xml", "spreadsheetml.sheet.main"),
    "pptx": ("ppt/presentation.xml", "presentationml.presentation.main"),
}


def an_office_file(kind="docx", *, extra=(), content_type=None) -> bytes:
    """A new-format Office file: the list of contents, the main part, and `extra` members."""
    part, main = _MAIN[kind]
    main = content_type or f"application/vnd.openxmlformats-officedocument.{main}+xml"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            f'<Override PartName="/{part}" ContentType="{main}"/></Types>',
        )
        archive.writestr("_rels/.rels", "<Relationships/>")
        archive.writestr(part, "<doc/>")
        for name, data in extra:
            archive.writestr(name, data)
    return out.getvalue()


def an_old_office_file(*streams, inside=()) -> bytes:
    """A compound file with these streams at its root, and `inside` ones in a storage below it."""
    import struct

    free, end = 0xFFFFFFFF, 0xFFFFFFFE
    names = ["Root Entry", *streams, *(["ObjectPool", *inside] if inside else [])]

    def entry(name, kind, right=free, child=free):
        raw = name.encode("utf-16-le") + b"\x00\x00"
        return raw.ljust(64, b"\x00") + struct.pack("<HBB3I", len(raw), kind, 1, free, right, child) + b"\x00" * 48

    pool = 1 + len(streams)
    top = [*range(1, pool), *([pool] if inside else [])]
    entries = [entry("Root Entry", 5, child=top[0] if top else free)]
    for at, name in enumerate(streams, start=1):
        entries.append(entry(name, 2, right=at + 1 if at + 1 in top else free))
    if inside:
        entries.append(entry("ObjectPool", 1, child=pool + 1))
        for n, name in enumerate(inside):
            entries.append(entry(name, 2, right=pool + 2 + n if n + 1 < len(inside) else free))
    assert len(entries) == len(names)
    while len(entries) % 4:
        entries.append(b"\x00" * 128)
    directory = b"".join(entries)
    sectors = len(directory) // 512
    table = [0xFFFFFFFD, *[n + 2 if n + 1 < sectors else end for n in range(sectors)]]
    table += [free] * (128 - len(table))
    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 16
    header += struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\x00" * 10
    header += struct.pack("<8I", 1, 1, 0, 4096, end, 0, end, 0)
    header += struct.pack("<109I", 0, *[free] * 108)
    assert len(header) == 512, len(header)
    return header + struct.pack("<128I", *table) + directory


HTML = b"<!DOCTYPE html><html><body><script>alert(1)</script></body></html>"


def body(response) -> bytes:
    return b"".join(response.streaming_content) if getattr(response, "streaming", False) else response.content


# -- the schools ---------------------------------------------------------------------------


class FileShareSetUp(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.stmarys = cls._school("St Mary's", "st-marys", "st_marys", HOST)
        cls.grace = cls._school("Grace Academy", "grace", "grace", THEIR_HOST)
        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain=PORTAL, is_primary=True)

        cls.principal = cls.staff("principal", Role.PRINCIPAL)
        cls.vice = cls.staff("vice", Role.VICE_PRINCIPAL_ACADEMIC)
        cls.admin = cls.staff("admin", Role.ADMIN)
        cls.teacher = cls.staff("tunde", Role.TEACHER)
        cls.other_teacher = cls.staff("uche", Role.TEACHER)
        cls.bursar = cls.staff("bursar", Role.BURSAR)

        cls._term(cls.stmarys)
        cls.jss2a = cls.group("JSS 2A")
        cls.jss2b = cls.group("JSS 2B")
        cls.teaches(cls.teacher, cls.jss2a)

        cls.ada = cls.child("ada", "Ada Obi", cls.jss2a)
        cls.bola = cls.child("bola", "Bola Eze", cls.jss2a)
        cls.chidi = cls.child("chidi", "Chidi Okoro", cls.jss2b)
        cls.ada_mother = cls.parent("ada_mother", "Mrs Obi", cls.ada, email="obi@example.com")
        cls.bola_father = cls.parent("bola_father", "Mr Eze", cls.bola)
        cls.chidi_mother = cls.parent("chidi_mother", "Mrs Okoro", cls.chidi, email="okoro@example.com")

        cls._term(cls.grace)
        cls.their_class = cls.group("JSS 2A", cls.grace)
        cls.their_principal = cls.staff("principal", Role.PRINCIPAL, cls.grace)
        cls.their_teacher = cls.staff("tunde", Role.TEACHER, cls.grace)
        cls.teaches(cls.their_teacher, cls.their_class, cls.grace)
        cls.ngozi = cls.child("ngozi", "Ngozi Ade", cls.their_class, cls.grace)
        cls.their_parent = cls.parent("ngozi_mother", "Mrs Ade", cls.ngozi, cls.grace, email="ade@example.com")

    def setUp(self):
        super().setUp()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(override_settings(FILES_ROOT=root.name, FILES_X_ACCEL=False, MESSAGING_PROVIDERS=BOTH_FAKE))
        self.enterContext(mock.patch.object(emails, "queue", side_effect=self._queue))
        self.queued = []

    def tearDown(self):
        # `TenantMainMiddleware` leaves the connection on the school's schema.
        connection.set_schema_to_public()
        super().tearDown()

    def _queue(self, schema_name, ids):
        self.queued += [(schema_name, pk) for pk in ids]

    # -- making things ----------------------------------------------------------------------

    @classmethod
    def _school(cls, name, slug, schema, host):
        school = make_school(name, slug, schema)
        Domain.objects.create(tenant=school, domain=host, is_primary=True)
        return school

    @classmethod
    def _term(cls, school):
        today = timezone.localdate()
        with connected_to(school):
            return Term.objects.create(
                session=f"{today.year}/{today.year + 1}", name=TermName.FIRST.value,
                starts_on=today - timedelta(days=30), ends_on=today + timedelta(days=60), is_current=True,
            ).pk

    @classmethod
    def staff(cls, username, role, school=None):
        school = school or cls.stmarys
        user = User.objects.create_user(
            f"{school.schema_name}-{username}", PASSWORD, full_name=f"{username.title()} of {school.name}",
            email=f"{username}@{school.slug}.example.com",
        )
        grant_membership(user, school, role)
        return user

    @classmethod
    def group(cls, name, school=None, **section):
        with connected_to(school or cls.stmarys):
            return ClassGroup.objects.create(**{"name": name, "level": 2, **section}).pk

    @classmethod
    def teaches(cls, user, group_id, school=None):
        school = school or cls.stmarys
        with connected_to(school):
            subject, _ = Subject.objects.get_or_create(code="MTH", defaults={"name": "Mathematics"})
            return SubjectTeacher.objects.create(
                term=Term.objects.get(is_current=True), subject=subject, class_group_id=group_id,
                teacher_membership_id=user.membership_id_at(school, Role.TEACHER),
            )

    @classmethod
    def child(cls, username, full_name, group_id=None, school=None):
        school = school or cls.stmarys
        membership = enroll_student(
            User.objects.create_user(username, PASSWORD, full_name=full_name), school, reference=f"{username}-1"
        )
        if group_id:
            cls.place(membership, group_id, school)
        return membership

    @classmethod
    def place(cls, membership, group_id, school=None):
        with connected_to(school or cls.stmarys):
            place_student(ClassGroup.objects.get(pk=group_id), Term.objects.get(is_current=True), membership)

    def move(self, membership, group_id):
        with connected_to(self.stmarys):
            move_student(ClassGroup.objects.get(pk=group_id), Term.objects.get(is_current=True), membership)

    @classmethod
    def parent(cls, username, full_name, child, school=None, email=""):
        user = User.objects.create_user(username, PASSWORD, full_name=full_name)
        link_guardian(user, child)
        # A guardian signs in once a channel is verified and they have answered the school.
        give_verified_channel(user, email or "+2348030000" + f"{user.pk % 1000:03d}",
                              channel_type=ContactChannel.EMAIL if email else ContactChannel.PHONE)
        return user

    # -- asking -------------------------------------------------------------------------------

    def host(self, school):
        return THEIR_HOST if school == self.grace else HOST

    def as_(self, user):
        self.client.logout()
        if user is not None:
            self.client.force_login(user)

    def ask(self, method, path, user, payload=None, *, school=None, host=None):
        self.as_(user)
        options = {"HTTP_HOST": host or self.host(school or self.stmarys)}
        if payload is not None:
            options.update(data=payload, content_type="application/json")
        return getattr(self.client, method)(f"/api/shared/{path}", **options)

    def upload(self, user, raw=None, *, school=None, host=None, **headers):
        self.as_(user)
        return self.client.generic(
            "PUT", "/api/shared/uploads/", a_pdf() if raw is None else raw, content_type="application/octet-stream",
            HTTP_HOST=host or self.host(school or self.stmarys), **headers,
        )

    def uploaded(self, user, raw=None, *, school=None) -> str:
        answer = self.upload(user, raw, school=school)
        self.assertEqual(answer.status_code, 201, answer.content)
        self.assertEqual(answer.json()["state"], "ready", answer.content)
        return answer.json()["key"]

    def send(self, user, *, school=None, keys=None, title="Exam timetable", names=None, **what):
        """POST a share. `what` is the audience: classes, roles, staff, or nothing for all staff."""
        keys = [self.uploaded(user, school=school)] if keys is None else keys
        names = names or [f"file {n}.pdf" for n in range(1, len(keys) + 1)]
        audience = what.pop("audience", None) or next(
            (a for a, given in (("parents", "classes"), ("roles", "roles"), ("staff", "staff")) if given in what),
            "all_staff",
        )
        payload = {
            "title": title, "audience": audience,
            "files": [{"key": k, "name": n} for k, n in zip(keys, names)], **what,
        }
        # The emails are queued as the send commits, as they are outside a test.
        with self.captureOnCommitCallbacks(execute=True):
            return self.ask("post", "", user, payload, school=school)

    def shared(self, user, *, school=None, **what):
        """Send, and expect it to work. Returns `(share id, [file urls])`."""
        answer = self.send(user, school=school, **what)
        self.assertEqual(answer.status_code, 201, answer.content)
        share_id = answer.json()["id"]
        with connected_to(school or self.stmarys):
            from fileshare.models import ShareFile

            urls = [f"/api/shared/files/{f.file_key}/" for f in ShareFile.objects.filter(share_id=share_id)]
        return share_id, urls

    def open(self, user, url, *, school=None, host=None):
        self.as_(user)
        return self.client.get(url, HTTP_HOST=host or self.host(school or self.stmarys))

    def received(self, user, school=None) -> list:
        answer = self.ask("get", "received/", user, school=school)
        self.assertEqual(answer.status_code, 200, answer.content)
        return answer.json()["shares"]

    def listed(self, share_id, school=None) -> set:
        with connected_to(school or self.stmarys):
            return set(ShareRecipient.objects.filter(share_id=share_id).values_list("user_id", flat=True))

    def deliver(self):
        """Run every email job queued so far, as a worker would. Returns the addresses emailed."""
        jobs, self.queued[:] = list(self.queued), []
        before = set(FakeMessage.objects.values_list("pk", flat=True))
        for schema, pk in jobs:
            connection.set_schema_to_public()
            send_share_email.apply(args=[schema, pk]).get()
        connection.set_schema_to_public()
        return sorted(FakeMessage.objects.exclude(pk__in=before).values_list("address", flat=True))

    def email_rows(self, school=None):
        with connected_to(school or self.stmarys):
            return list(ShareEmail.objects.values_list("state", flat=True))
