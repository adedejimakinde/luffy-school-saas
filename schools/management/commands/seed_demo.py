"""`manage.py seed_demo` — two fake schools to click through. Development only.

Each school gets a current term, the one before it and an empty one after it
(for "copy last term"), two classes of ten children, three subjects with
first-CA marks, a week's timetable with a double period, a combined lesson and
a free period, two weeks of registers, and a term's fees: each class's bill
applied, one line added since that nobody has been charged yet, a standing
concession and a revoked one, payments, a discount and one family in credit.
JSS 1B's first-CA results are walked through the chain and released, with a
principal's remark on each card, so a parent has a card to open; JSS 1A's stay
in draft, so a teacher has a sheet left to mark, with the principal's remark
written for four of its ten children, so the principal's home has a class
waiting on her (remarks missing for six). Result notices are turned on
and told for JSS 1B's release, to a verified phone the demo parent already
holds, so the fake outbox (`/dev/outbox/`) has a real message in it too.
One login per role — administrator, principal, vice principal (academic),
teacher, bursar and parent (of two children, one in each class, so the parent
page shows one child with a card and one without) — and two more teachers, so
each subject has its own. Everybody's password is the one printed at the end.

**Refuses unless `DEBUG` is on.** Fake children with a published password have
no business in a real deployment, and `DEBUG` is the one switch this project
already ties "this is not production" to (`settings.py`).

**Refuses unless the phone channel's provider is the fake one.** The parent's
phone number is a real number's shape (`messaging.fake` is the one place that
is safe), and this command calls `tell_families()`: a deploy whose
`MESSAGING_PHONE_PROVIDER` points at Termii, `DEBUG` on or not, must never be
handed a real send to a number nobody here asked for.

**Refuses to run twice** rather than guessing what a second run should do to
the first run's data. Reset a development database to start again.

Each school's host is `<slug>.<--domain-suffix>` — `localhost` unless given.
Pointing a school at a forwarded address is a change to its `Domain` row made
where the demo is served, not something this command knows about.
"""

import random
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from academics import services as academics
from academics.models import ClassGroup, Term, TermName
from accounts.models import ContactChannel, GuardianAccount, GuardianContact, Role, User
from accounts.services import (
    activate_guardian_links,
    enroll_student,
    grant_membership,
    link_guardian,
)
from attendance import services as attendance
from fees import billing
from fees import services as fees
from fees.models import KOBO_PER_NAIRA, PaymentMethod
from gradebook import services as gradebook
from gradebook.models import Assessment, Subject
from messaging.fake import FakeProvider
from messaging.providers import provider_for
from money import expenses
from money.models import ExpenseCategory
from results import ogun
from schools.models import Domain, School
from schoolsite.demo import publish_demo_pictures, publish_demo_site
from timetable import bell, publish
from timetable import services as timetable
from timetable.models import Weekday

SCHOOLS = (
    ("sunrise-demo", "Sunrise Demo Academy"),
    ("harbour-demo", "Harbour Demo College"),
)

#: The staff logins, one per role, per school: `<school prefix>.<key>`.
STAFF = (
    ("admin", Role.ADMIN, "Administrator"),
    ("principal", Role.PRINCIPAL, "Principal"),
    ("vp", Role.VICE_PRINCIPAL_ACADEMIC, "Vice Principal"),
    ("teacher", Role.TEACHER, "Teacher"),
    ("bursar", Role.BURSAR, "Bursar"),
)

#: Two more teachers, so the timetable has a teacher per subject: the one in
#: `STAFF` teaches mathematics, these the other two. `<school prefix>.<key>`.
MORE_TEACHERS = (
    ("english", "English Teacher"),
    ("science", "Science Teacher"),
)

FIRST_NAMES = (
    "Ada", "Bayo", "Chidi", "Dayo", "Efe", "Funmi", "Gbenga", "Halima", "Ife", "Jide",
    "Kemi", "Lola", "Musa", "Ngozi", "Obi", "Pelumi", "Rukky", "Segun", "Tolu", "Uche",
)
SURNAMES = ("Adeyemi", "Bello", "Chukwu", "Danjuma", "Eze", "Falana", "Garba", "Hassan", "Ibe", "Johnson")

#: The papers each demo school sets. Sunrise sits the Ogun sheet's, so a card
#: printed from it carries that sheet's headings; Harbour keeps a plain two, so
#: the two schools differ and a cross-school mistake shows.
PAPERS = {
    "sunrise-demo": ogun.ASSESSMENTS,
    "harbour-demo": (("First CA", 20), ("Exam", 60)),
}

#: The report card template each demo school prints. Sunrise prints the Ogun
#: State sheet, so its cards carry that sheet's traits and rating key (set when
#: the template is chosen, before anything is rated) and its children carry the
#: learner's ID, sex and date of birth the sheet asks for. Harbour stays on the
#: Standard card.
TEMPLATES = {"sunrise-demo": "ogun", "harbour-demo": "standard"}

#: The demo schools whose website is published. Sunrise keeps today's page.
PUBLISHED_SITES = {"harbour-demo"}

#: Made up, like every name here: what the sheet's "Sex" box says for each first name.
SEX = {
    "Ada": "female", "Bayo": "male", "Chidi": "male", "Dayo": "male", "Efe": "female",
    "Funmi": "female", "Gbenga": "male", "Halima": "female", "Ife": "female", "Jide": "male",
    "Kemi": "female", "Lola": "female", "Musa": "male", "Ngozi": "female", "Obi": "male",
    "Pelumi": "female", "Rukky": "female", "Segun": "male", "Tolu": "female", "Uche": "male",
}

SUBJECTS = (("Mathematics", "MTH"), ("English Language", "ENG"), ("Basic Science", "BSC"))
TUITION = 150_000 * KOBO_PER_NAIRA
LEVY = 15_000 * KOBO_PER_NAIRA
DEFAULT_PASSWORD = "demo-pass-2026"

#: The demo parent's phone, already verified: nobody clicks through code
#: delivery to seed a demo. A real number's shape, `identifiers.normalize_phone`
#: stores it as E.164.
PARENT_PHONE = "08031234567"

LAGOS = ZoneInfo("Africa/Lagos")


def _weekdays(start, end):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


class Command(BaseCommand):
    help = "Create two fake schools with a term's worth of data. Development only."

    #: `load_demo` (the same schools on a demo server) turns both off: it has no
    #: fake provider to send through and no business holding a real-shaped phone
    #: number, so no family is told and the parent has no phone on file.
    tell_families = True

    def password_line(self, password):
        return f"\nEvery password: {password}\n"

    def add_arguments(self, parser):
        parser.add_argument("--password", default=DEFAULT_PASSWORD)
        parser.add_argument(
            "--domain-suffix",
            default=settings.PLATFORM_DOMAIN or "localhost",
            help="Each school answers on <slug>.<suffix>.",
        )

    def handle(self, *args, password, domain_suffix, **options):
        self.check_allowed()
        self.seed(password, domain_suffix)

    def check_allowed(self):
        if not settings.DEBUG:
            raise CommandError(
                "seed_demo only runs with DEBUG on: it writes fake children and "
                "a published password."
            )
        if not isinstance(provider_for("phone"), FakeProvider):
            raise CommandError(
                "seed_demo only runs with the fake message provider on the phone "
                "channel: it tells families about a release, to a real-shaped "
                "phone number, and this deploy's MESSAGING_PHONE_PROVIDER is "
                "something else. That number could belong to somebody; the demo "
                "must never hand it to a real provider."
            )

    def seed(self, password, domain_suffix):
        taken = [slug for slug, _ in SCHOOLS if School.objects.filter(slug=slug).exists()]
        if taken:
            raise CommandError(
                f"The demo is already here ({', '.join(taken)}). Reset the "
                f"development database to seed it again."
            )

        logins = []
        for slug, name in SCHOOLS:
            logins += self._school(slug, name, password, domain_suffix)

        self.stdout.write(self.password_line(password))
        for school, username, role in logins:
            self.stdout.write(f"  {school:<22} {role:<28} {username}")

    # -------------------------------------------------------------------------

    def _school(self, slug, name, password, suffix):
        prefix = slug.split("-")[0]
        rng = random.Random(slug)
        school = School(name=name, slug=slug, schema_name=slug.replace("-", "_"))
        school.save()  # CREATE SCHEMA and migrate, the real way
        host = f"{slug}.{suffix}"
        Domain.objects.create(tenant=school, domain=host, is_primary=True)
        self.stdout.write(f"{name}: http://{host}/  (schema {school.schema_name})")

        def login(key, full_name):
            return User.objects.create_user(f"{prefix}.{key}", password, full_name=full_name)

        with transaction.atomic():
            staff = {
                key: grant_membership(login(key, f"{label} {name.split()[0]}"), school, role)
                for key, role, label in STAFF
            }
            teachers = {
                key: grant_membership(login(key, f"{label} {name.split()[0]}"), school, Role.TEACHER)
                for key, label in MORE_TEACHERS
            }
            children = []
            for i in range(20):
                user = login(f"s{i + 1:02d}", f"{FIRST_NAMES[i]} {rng.choice(SURNAMES)}")
                children.append(enroll_student(user, school, reference=f"{prefix[:3].upper()}/{i + 1:03d}"))
            parent = login("parent", f"Parent {name.split()[0]}")
            # One child in each class: JSS 1B's results are released below and
            # JSS 1A's are not, so the parent page shows both a card and a
            # child with none yet.
            for child in (children[0], children[10]):
                link_guardian(parent, child)
            # `link_guardian()` grants INVITED until the guardian answers the
            # school's code, and this is what answering does. A demo parent has
            # no phone to answer with, and an INVITED one can open nothing.
            activate_guardian_links(parent, school)
            # A verified channel too, written directly rather than clicked
            # through code delivery, so "tell families" below has somewhere
            # real to land: `GuardianContact` only refuses a channel changing
            # after it is written, not a verified one arriving with it.
            if self.tell_families:
                account, _ = GuardianAccount.objects.get_or_create(user=parent)
                GuardianContact.objects.create(
                    guardian=account,
                    channel_type=ContactChannel.PHONE,
                    value=PARENT_PHONE,
                    created_by=staff["admin"].user,
                    verified_at=timezone.now(),
                )

        logins = [(name, u.user.username, label) for (key, _, label), u in zip(STAFF, staff.values())]
        logins += [(name, u.user.username, label) for (key, label), u in zip(MORE_TEACHERS, teachers.values())]
        logins.append((name, parent.username, f"Parent (of {children[0].name}, {children[10].name})"))

        with schema_context(school.schema_name), transaction.atomic():
            self._term_data(school, staff, teachers, children, rng, PAPERS[slug], TEMPLATES[slug])
        if slug in PUBLISHED_SITES:
            # Its own website, published, so the demo shows one beside a school
            # that has not published (`schoolsite.demo`).
            with schema_context(school.schema_name), transaction.atomic():
                publish_demo_site(staff["principal"].user, school)
            # And its pictures: a hero photo, a portrait and an album (PR 5).
            with schema_context(school.schema_name), transaction.atomic():
                publish_demo_pictures(staff["principal"].user, school)
        return logins

    def _term_data(self, school, staff, teachers, children, rng, paper_scheme, template):
        today = timezone.localdate()
        # The term is the one running today, so every "current term" screen has
        # something to show; the previous one exists so a copy has a source.
        starts = today - timedelta(days=today.weekday()) - timedelta(weeks=2)
        academics.create_term(
            f"{starts.year - 1}/{starts.year}", TermName.THIRD,
            starts - timedelta(weeks=20), starts - timedelta(weeks=8),
        )
        term = academics.create_term(
            f"{starts.year}/{starts.year + 1}", TermName.FIRST, starts, starts + timedelta(weeks=12),
            # What the card's "Next term begins" line reads: the second term below.
            next_term_starts_on=starts + timedelta(weeks=14),
        )
        academics.set_current_term(term)
        # Next term, empty, so "copy last term" on the timetable has somewhere
        # to copy to.
        academics.create_term(
            f"{starts.year}/{starts.year + 1}", TermName.SECOND,
            starts + timedelta(weeks=14), starts + timedelta(weeks=26),
        )

        groups = [ClassGroup.objects.create(name=n, level=1) for n in ("JSS 1A", "JSS 1B")]
        placed = {groups[0]: children[:10], groups[1]: children[10:]}
        for group, members in placed.items():
            for child in members:
                academics.place_student(group, term, child)
        academics.assign_class_teacher(groups[0], term, staff["teacher"])

        # Marks: the first paper in every subject for everybody, and the rest
        # only for JSS 1B, because JSS 1B is the class released below and a
        # released card with a paper a dash is not what a family sees.
        subjects = []
        for subject_name, code in SUBJECTS:
            subject = Subject.objects.create(name=subject_name, code=code)
            subjects.append(subject)
            papers = [
                Assessment.objects.create(term=term, subject=subject, name=name, max_score=out_of, position=position)
                for position, (name, out_of) in enumerate(paper_scheme)
            ]
            for child in children:
                gradebook.set_score(
                    papers[0], child, rng.randint(round(papers[0].max_score * 0.3), papers[0].max_score),
                    by=staff["teacher"].user,
                )
            for paper in papers[1:]:
                low, high = round(paper.max_score * 0.37), round(paper.max_score * 0.97)
                for child in placed[groups[1]]:
                    gradebook.set_score(paper, child, rng.randint(low, high), by=staff["teacher"].user)

        if template == "ogun":
            # Chosen as a school chooses it, before anything is rated or released,
            # so the cards below freeze the sheet's traits and rating key and are
            # released in the Ogun layout.
            ogun.set_template_as(staff["principal"].user, school, template)
            self._learners(children, rng, staff["admin"].user)

        self._timetable(school, term, groups, subjects, staff, teachers)
        self._release(term, groups[1], placed[groups[1]], staff, rng)
        self._remarks_begun(term, groups[0], placed[groups[0]], staff)

        # Two weeks of registers. Children 3 and 14 are away often enough to be
        # on the principal's absence list.
        days = [d for d in _weekdays(starts, today)][:10]
        for group, members in placed.items():
            for day in days:
                away = [c.pk for c in members if (c in (children[2], children[13]) and rng.random() < 0.5)
                        or rng.random() < 0.05]
                attendance.take_register(group, term, on=day, absent_ids=away, by=staff["teacher"].user)

        # The term's fees. Two concessions first — child 5 a staff child, whose
        # standing concession each bill gives; child 8 a bursary since revoked,
        # which the bill does not give and the account still shows, with who
        # revoked it and why. Then each class's bill, applied as the bursar's
        # "Charge the class" applies it, so every charge names its line; then a
        # line added to JSS 1B's bill since, which nobody has been charged, so
        # pressing "Charge the class" there has something to do. Then a spread
        # of payments, one discount given by hand, and one family that overpaid,
        # so "In credit" shows.
        bursar = staff["bursar"].user
        billing.grant_concession(
            children[4], TUITION, reason="Staff child", form_key=uuid.uuid4(), by=bursar
        )
        bursary, _ = billing.grant_concession(
            children[7], 30_000 * KOBO_PER_NAIRA, reason="Bursary 2025", form_key=uuid.uuid4(), by=bursar
        )
        billing.revoke_concession(bursary, reason="The bursary ended with last session", by=bursar)
        for group in groups:
            bill = billing.open_bill(group, term)
            billing.add_line(bill, "Tuition", TUITION)
            billing.add_line(bill, "PTA levy", LEVY)
            billing.apply(bill, by=bursar)
        billing.add_line(billing.bill_for(groups[1], term), "Excursion", 5_000 * KOBO_PER_NAIRA)

        methods = [PaymentMethod.CASH, PaymentMethod.BANK_TRANSFER, PaymentMethod.POS, PaymentMethod.CHEQUE]
        for i, child in enumerate(children):
            if i % 3 == 2 or i == 4:
                continue  # owes the lot, or (the staff child) only the levy
            method = methods[i % len(methods)]
            amount = TUITION if i % 3 == 0 else TUITION // 2
            if i == 0:
                amount = TUITION + 20_000 * KOBO_PER_NAIRA  # in credit
            fees.record_payment(
                child, term, amount,
                method=method,
                reference=f"TRF-{rng.randint(100000, 999999)}" if method == PaymentMethod.BANK_TRANSFER else "",
                effective_on=days[min(i, len(days) - 1)] if days else None,
                recorded_by=bursar,
            )
        fees.discount(children[1], term, 25_000 * KOBO_PER_NAIRA, narration="Second child in the school", recorded_by=bursar)
        self._spending(school, bursar, staff["admin"].user, starts)

    def _spending(self, school, bursar, admin, starts):
        """A few expenses in the term's first two weeks, one of them reversed; at Sunrise,
        where expenses need approval, the last one waits for it (`docs/money-reports.md`)."""
        categories = {category.name: category for category in ExpenseCategory.objects.all()}

        def spend(day, category, description, naira, paid_to, method, **more):
            expense, _ = expenses.record(
                bursar, spent_on=starts + timedelta(days=day), category=categories[category],
                description=description, amount_kobo=naira * KOBO_PER_NAIRA, paid_to=paid_to, method=method,
                form_key=uuid.uuid4(), **more,
            )
            return expense

        spend(0, "Salaries", "Salaries for the month", 620_000, "All staff", "bank_transfer", salary_month=starts)
        spend(1, "Diesel and power", "Diesel, 100 litres", 124_000, "Total filling station", "bank_transfer")
        spend(3, "Teaching materials", "Chalk and markers", 18_500, "Stationery shop", "cash")
        wrong = spend(4, "Transport", "Bus to the museum", 45_000, "Bus driver", "cash")
        expenses.reverse(bursar, wrong.pk, reason="The trip was called off")
        if school.slug == "sunrise-demo":
            expenses.set_approval(admin, school, True)
        spend(8, "Repairs and maintenance", "Generator serviced", 65_000, "Generator engineer", "bank_transfer")

    def _release(self, term, group, members, staff, rng):
        """JSS 1B's results, walked the whole chain and released, and told.

        The ordinary way, one step per role, so the demo holds what a real
        release leaves behind: the frozen card, the transitions, and a render
        owed for each card. The render is queued after the commit and a
        broker that is not there is logged rather than raised
        (`results.renders._enqueue()`), so the demo seeds without Redis and
        the card page still opens — just without a PDF to download yet.

        JSS 1B has no class teacher (only JSS 1A does — see `_term_data()`),
        so the administrator submits it: the other role `SUBMITTING_ROLES`
        admits, and the one that is not scoped to a class.

        "Tell families" (D9) is its own step after release, off by default per
        school, so the demo turns it on and presses it itself: otherwise the
        fake outbox would never show a release notice at all. `now` is a fixed
        Lagos daytime moment rather than the real clock, so the notice always
        sends at once (`notices.hours.send_after()`) whatever time the seed
        happens to be run at.
        """
        from notices import services as notices_service
        from results import comments, ratings
        from results import services as chain
        from results import unmarked
        from results.models import CommentAuthor, TraitGroup

        principal = staff["principal"].user
        teacher = staff["teacher"].user
        sheet = chain.open_sheet(group, term, principal)
        # Everything a released card can carry, so the family's page and the
        # PDF show every section: both remarks, and both halves of the
        # conduct section, rated while the sheet is still a draft.
        for trait_group in TraitGroup:
            ratings.set_group_enabled(trait_group, True)
        for child in members:
            comments.write(
                term, child, CommentAuthor.CLASS_TEACHER,
                "Works carefully and helps others. More care with spelling.", by=teacher,
            )
            comments.write(
                term, child, CommentAuthor.PRINCIPAL,
                "A steady term. Keep reading every evening.", by=principal,
            )
            for trait_group in TraitGroup:
                for trait in ratings.traits(trait_group):
                    ratings.rate(term, trait, child, rng.randint(3, 5), by=teacher)
        # Nobody to show the unmarked warning to: the seed says the count itself.
        seen = unmarked.count(sheet.class_group, sheet.term)
        chain.submit(sheet, staff["admin"].user, unmarked=seen)
        chain.check(sheet, staff["vp"].user, unmarked=seen)
        chain.approve(sheet, principal, unmarked=seen)
        chain.release(sheet, principal)

        if not self.tell_families:
            return
        notices_service.set_offered_as(principal, result_notices=True)
        now = datetime.combine(term.starts_on, time(9, 0), tzinfo=LAGOS)
        notices_service.tell_families(sheet, actor=principal, now=now)

    def _learners(self, children, rng, by):
        """The learner's ID, sex and date of birth the Ogun sheet prints. Made up."""
        from academics import details

        today = timezone.localdate()
        for number, child in enumerate(children, start=1):
            first = child.user.full_name.split()[0]
            born = today.replace(year=today.year - 12 - rng.randint(0, 2), month=rng.randint(1, 12), day=rng.randint(1, 28))
            details.record(
                child.pk, learner_id=f"SUN-{today.year - 1}-{number:04d}", sex=SEX[first],
                date_of_birth=born, by=by,
            )

    def _remarks_begun(self, term, group, members, staff):
        """JSS 1A's sheet opened and left in draft, four remarks in.

        Draft, because that is the only state a remark can be written in
        (`comments.write()` refuses one on a submitted sheet), and so the only
        state in which the home's "Remarks missing" row has somewhere useful
        to send the principal.
        """
        from results import comments
        from results import services as chain
        from results.models import CommentAuthor

        principal = staff["principal"].user
        chain.open_sheet(group, term, principal)
        for child in members[:4]:
            comments.write(
                term, child, CommentAuthor.PRINCIPAL,
                "Settling in well. Keep asking questions in class.", by=principal,
            )

    def _timetable(self, school, term, groups, subjects, staff, teachers):
        """Five periods and a break, and this term's week for both classes, published.

        One teacher per subject, and the two classes take the subjects out of
        step, so no teacher is in two rooms at once — except Friday's last
        period, one Basic Science lesson for both classes together, which the
        clash rule allows because it is the same subject. JSS 1A has a double
        period of mathematics on Tuesday; JSS 1B is free on Wednesday's last
        period. `place_lesson()` refuses a clash, so a mistake here fails the
        seed rather than the demo.
        """
        clock = [("period", 8, 0, 8, 40), ("period", 8, 40, 9, 20), ("period", 9, 20, 10, 0),
                 ("short_break", 10, 0, 10, 20), ("period", 10, 20, 11, 0), ("period", 11, 0, 11, 40)]
        day_bell = [bell.Slot(kind, time(h, m), time(to_h, to_m)) for kind, h, m, to_h, to_m in clock]
        bell.change(term, {day: day_bell for day in Weekday.values})
        maths, english, science = subjects
        teacher_of = {maths: staff["teacher"], english: teachers["english"], science: teachers["science"]}
        junior, other = groups
        by = staff["admin"].user

        def place(day, period, subject, *classes, double=False):
            timetable.place_lesson(term, timetable.Wanted(
                weekday=day, first_period=period, class_groups=classes, subject=subject,
                teacher=teacher_of[subject], double=double,
            ), by=by)

        last = 5
        for day in Weekday.values:
            for period in range(1, last + 1):
                if day == Weekday.FRIDAY and period == last:
                    place(day, period, science, junior, other)
                    continue
                for offset, group in enumerate(groups):
                    subject = subjects[(day + period - 1 + offset) % len(subjects)]
                    if day == Weekday.TUESDAY and period in (2, 3) and group is junior:
                        if period == 2:
                            place(day, period, maths, group, double=True)
                        continue
                    if day == Weekday.WEDNESDAY and period == last and group is other:
                        continue
                    place(day, period, subject, group)
        publish.publish(term, school, timetable.revision_of(term), by=by)
