"""`manage.py seed_ui` — a class of its own for each file in `tests/ui/`. After `seed_demo`.

The browser tests run side by side, one process a file, against one demo
(`tests/ui/screens.test.js` says how). Two files that write to the same class
race each other: the register taken on a phone in `offline.test.js` was held
for review whenever `roll_import_gap.test.js` admitted three children into the
same class between the phone's copy and the send. So each file that writes
gets a class nobody else touches, with children nobody else marks, takes a
register for or imports beside:

- `offline.test.js`: **UI Offline**, six children (its marks and two registers);
- `marking_clear.test.js`: **UI Marking Clear**, six children (its Mathematics exam);
- `marking_focus.test.js`: **UI Marking Focus**, six children (its English exam);
- `roll_import_gap.test.js`: **UI Import**, empty (it admits its own three);
- `teaching.test.js`: **UI Teaching**, empty (it gives it a class teacher and takes it back).
- `sit.test.js`: **UI Sit**, six children who sit a test (CBT step 4): a Mathematics bank
  at the class's level, one approved test for the class, its sitting opened by hand
  now, a known test code (`SIT_CODE`) and known exam PINs (`sit_pin(n)`), so the browser
  can sign in at `/sit/` as each child in turn. A PIN is otherwise random and shown only
  on a slip; here, with DEBUG on and for fake children, it is fixed so a test can type it.
- `pwa.test.js`: **UI PWA**, two children who sit a test of their own (`PWA_CODE`, the same
  paper and the same fixed PINs): the installed app's worker beside the exam's, in a browser
  that has signed in, with a child no other file sits as (`docs/pwa.md`).
- `screens.test.js`'s results (CBT step 5): **UI Results**, six children who have all sat
  a test of their own (`RESULTS_CODE`, from the same bank), closed and released, so the
  results, the item analysis, Send to CA and both score pages have real numbers. The first
  child has a fixed exam PIN (`RESULTS_PIN`) for the student's score page and a parent of
  her own (`RESULTS_PARENT`, the demo's password) for the parent's; two children have a
  Mathematics mark typed by hand, so Send to CA has marks to keep or replace. Nobody else
  sits as, marks or signs in for these children, so nothing here moves under sit or pwa.
- `shared_files.test.js`: **UI Shared**, one child with a parent of their own
  (`SHARED_PARENT`, the demo's password), whom the administrator shares a photo with.
  The principal has shared one file with all staff and one with that parent, so
  `screens.test.js`'s Shared files pages have something on them.
- `assignments.test.js`: **Primary 4** at Harbour (`homework()`), three children, a class
  teacher (`HOMEWORK_TEACHER`), a parent of the first (`HOMEWORK_PARENT`) and `sit_pin(1)`
  to `sit_pin(3)` for the pupils' own sign-in. A note and two assignments are up, with work
  to mark, for `screens.test.js` to photograph; the test posts one of its own. Primary, and
  not a class at Sunrise, because there a teacher needs a row on Who teaches what, and the
  first row narrows every other teacher the browser tests mark as.

`screens.test.js` also keeps `seed_demo`'s JSS 1A and JSS 1B, the classes it
photographs. Each file names its class, never "the first", and
`schools/tests/test_seed_demo.py` checks that no two files name the same one.

Applicants (docs/admissions.md): online applications open for one year, at Sunrise and
a level in each section at Harbour, and Crestfield's made-up families for them (`schools.crestfield.applicants`), for the screens to read.

The classes sit at level 9, after JSS 1A and JSS 1B, so every list the screens
photograph starts as it always has. Sunrise's, in this term; the children have
no password, as nobody signs in as one. One Mathematics bank at level 9 serves all
three tests.

Harbour gets every section (`every_section()`): one nursery and one primary class, and a
teacher who teaches only the primary one, for the screens of the section switcher.

**Refuses unless `DEBUG` is on**, as `seed_demo` does, **unless Sunrise is
there**, and **twice**: a second run has nothing to add.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from academics import services as academics
from academics.models import ClassGroup, Term
from accounts.models import Role, User
from accounts.services import activate_guardian_links, enroll_student, grant_membership, link_guardian
from schools.crestfield import applicants
from schools.management.commands.seed_demo import DEFAULT_PASSWORD
from schools.models import School

SLUG = "sunrise-demo"
LEVEL = 9

#: Each file's class: (name, the short tag its children's logins and
#: references carry, how many children).
CLASSES = (
    ("UI Offline", "off", 6),
    ("UI Marking Clear", "clr", 6),
    ("UI Marking Focus", "foc", 6),
    ("UI Import", "imp", 0),
    ("UI Teaching", "tch", 0),
    ("UI Sit", "sit", 6),
    ("UI PWA", "pwa", 2),
    ("UI Results", "res", 6),
    ("UI Shared", "sha", 1),
)

#: The test code and the PINs `sit.test.js` types. Fake children, DEBUG only.
SIT_CODE = "UISITQ"
SIT_TITLE = "UI Sit: Mathematics practice"
#: The same paper for `pwa.test.js`'s class, under a code and a title of its own.
PWA_CODE = "UIPWAQ"
PWA_TITLE = "UI PWA: Mathematics practice"

#: `screens.test.js`'s results (CBT step 5): UI Results' test, sat by all six and released.
#: Its code, the first child's exam PIN and her parent are fixed, so the screens can open
#: her score page as her and as her parent. Not `sit_pin()`'s, which sit and pwa type.
RESULTS_CLASS = "UI Results"
RESULTS_CODE = "RSWKTB"
RESULTS_TITLE = "UI Results: Mathematics check"
RESULTS_PIN = "20269001"
RESULTS_PARENT = "sunrise.uiresparent"
RESULTS_SITTERS = 6

#: `screens.test.js`'s ID card pages (`docs/id-cards.md`): two cards of UI Results' first two
#: children, one valid and one expired, under fixed tokens so the browser can open the page
#: a card's QR code opens. A card is otherwise made by a print, in a worker the screens job
#: does not run.
ID_CARD_VALID = "UIidcardvalid001"
ID_CARD_EXPIRED = "UIidcardexpire01"


SHARED_CLASS = "UI Shared"
SHARED_PARENT = "sunrise.uishaparent"
#: Harbour's class for the assignments pages: its class teacher, and the first child's parent.
HOMEWORK_CLASS = "Primary 4"
HOMEWORK_TEACHER = "harbour.uihwkteacher"
HOMEWORK_PARENT = "harbour.uihwkparent"
#: The school bus (`docs/transport.md`), for transport.test.js and the screens.
BUS_CLASS = "JSS 3B"
BUS_ATTENDANT = "harbour.uibusattendant"
BUS_PARENT = "harbour.uibusparent"
#: The combined school, and its teacher of one primary class.
COMBINED = "harbour-demo"
PRIMARY_TEACHER = "harbour.uiprimary"
TEACHERS = {"nursery": "Folake Adewale", "primary": "Kelechi Okoro"}


def sit_pin(n: int) -> str:
    return f"2026{n:04d}"

FIRST_NAMES = ("Ada", "Bayo", "Chidi", "Dayo", "Efe", "Funmi")


class Command(BaseCommand):
    help = "Give each browser test file its own class and children in Sunrise. After seed_demo."

    def add_arguments(self, parser):
        # The password `seed_demo` gave every login, for UI Results' parent, who signs in.
        parser.add_argument("--password", default=DEFAULT_PASSWORD)

    def handle(self, *args, password, **options):
        if not settings.DEBUG:
            raise CommandError("seed_ui only runs with DEBUG on: it adds fake children.")
        school = School.objects.filter(slug=SLUG).first()
        if school is None:
            raise CommandError("Sunrise is not here. Run seed_demo first.")
        with schema_context(school.schema_name):
            if ClassGroup.objects.filter(name__in=[name for name, _, _ in CLASSES]).exists():
                raise CommandError("The browser tests' classes are already here. Reset the database to seed again.")

        with transaction.atomic():
            children = {}
            for name, tag, count in CLASSES:
                children[name] = [
                    enroll_student(
                        User.objects.create_user(f"sunrise.ui{tag}{n:02d}", None, full_name=f"{FIRST_NAMES[n - 1]} {name.split()[-1]}"),
                        school,
                        reference=f"SUN/UI-{tag.upper()}-{n:02d}",
                    )
                    for n in range(1, count + 1)
                ]
            with schema_context(school.schema_name):
                term = Term.objects.get(is_current=True)
                for name, _, _ in CLASSES:
                    group = ClassGroup.objects.create(name=name, level=LEVEL)
                    for child in children[name]:
                        academics.place_student(group, term, child)
                    self.stdout.write(f"  {name:<18} {len(children[name])} children")
                maths_bank(school)
                # Before UI Sit's and UI PWA's, so the Tests list still opens with theirs.
                results_test(school, ClassGroup.objects.get(name=RESULTS_CLASS), children[RESULTS_CLASS], password)
                self.stdout.write(
                    f"  UI Results' test code {RESULTS_CODE}, the first child's PIN {RESULTS_PIN}, "
                    f"her parent {RESULTS_PARENT}"
                )
                sit_test(school, ClassGroup.objects.get(name="UI Sit"), children["UI Sit"])
                self.stdout.write(f"  UI Sit's test     code {SIT_CODE}, PINs {sit_pin(1)} to {sit_pin(6)}")
                sit_test(
                    school, ClassGroup.objects.get(name="UI PWA"), children["UI PWA"],
                    title=PWA_TITLE, code=PWA_CODE,
                )
                self.stdout.write(f"  UI PWA's test     code {PWA_CODE}, PINs {sit_pin(1)} and {sit_pin(2)}")
                shared_files(school, ClassGroup.objects.get(name=SHARED_CLASS), children[SHARED_CLASS][0], password)
                self.stdout.write(f"  Shared files      {SHARED_PARENT} is the parent in {SHARED_CLASS}")
                id_cards(children[RESULTS_CLASS][:2], term)
                self.stdout.write(f"  ID cards          /verify/{ID_CARD_VALID}/ and /verify/{ID_CARD_EXPIRED}/")
                applicants.add(
                    school, letters="SUN", years=("JSS 1",), resumes_on=term.ends_on + timedelta(days=21),
                    **{key: User.objects.get(username=f"sunrise.{key}") for key in ("principal", "vp", "admin")},
                )
                payroll(school)
                self.stdout.write("  Payroll           on, last month approved and this month's draft; sunrise.teacher has a payslip")
                self.stdout.write("  Applicants        five for one year, and the form open at /apply/")
        combined = School.objects.filter(slug=COMBINED).first()
        if combined is not None:
            with transaction.atomic(), schema_context(combined.schema_name):
                every_section(combined, password)
                homework(combined, password)
                school_bus(combined, password)
                # The same families, one or more in each section, for the switcher on their page.
                applicants.add(
                    combined, letters="HAR", resumes_on=timezone.localdate() + timedelta(days=60),
                    **{key: User.objects.get(username=f"harbour.{key}") for key in ("principal", "vp", "admin")},
                )
            self.stdout.write(f"  Assignments       {HOMEWORK_TEACHER} and {HOMEWORK_PARENT}, in Harbour's {HOMEWORK_CLASS}")
            self.stdout.write(f"  School bus        {BUS_ATTENDANT} and {BUS_PARENT}, in Harbour's {BUS_CLASS}")
            self.stdout.write(f"  Harbour's nursery and primary, and {PRIMARY_TEACHER}, who teaches only Primary 3")


def payroll(school):
    """Sunrise's payroll (`docs/payroll.md`): last month approved, this month's draft with a
    part month, a changed bank account and an adjustment to look at. Everybody is made up."""
    from payroll import choices, records, runs

    admin, teacher = (User.objects.get(username=f"sunrise.{key}") for key in ("admin", "teacher"))
    this = timezone.localdate().replace(day=1)
    last = (this - timedelta(days=1)).replace(day=1)
    if last.year < 2026:
        return
    choices.switch_as(admin, school, "payroll_on", True)

    def form(n, name, job, basic, **more):
        return {
            "full_name": name, "staff_number": f"SUN/S{n}", "job": job, "employment": "full_time",
            "starts_on": "2024-09-02", "bank_name": "Demo Bank", "account_name": name,
            "account_number": f"900000000{n}", "tax_id": f"1000000000{n}", "pfa": "Demo Pensions",
            "rsa_pin": f"PEN10000000000{n}", "basic": str(basic), "housing": "45,000", "transport": "25,000",
            "items": [], **more,
        }

    first = form(1, teacher.full_name, "Teacher", 110_000, user_id=str(teacher.pk), items=[
        {"kind": "allowance", "name": "Class teacher", "amount": "10,000"},
        {"kind": "deduction", "name": "Cooperative", "amount": "5,000", "months": "12"},
    ])
    kept = records.save_as(admin, school, first)
    records.save_as(admin, school, form(2, "Ngozi Eze", "Bursar", 130_000))
    run = runs.prepare_as(admin, school, last)
    runs.approve_as(admin, school, run.pk, runs.build(run).mark)
    records.save_as(admin, school, form(3, "Sani Musa", "Guard", 40_000, starts_on=this.replace(day=11).isoformat()))
    items = [{**said, "id": item.pk} for said, item in zip(first["items"], kept.items.order_by("pk"))]
    records.save_as(admin, school, {**first, "items": items, "account_number": "9000454545"}, kept.pk)
    runs.adjust_as(admin, school, kept.pk, name="Holiday lessons", amount="25,000", takes_away=False,
                   reason="Three Saturdays of revision")
    runs.prepare_as(admin, school, this)


def every_section(school, password):
    """Harbour runs every section (`docs/sections.md`), for the screens of the switcher.

    Sunrise stays junior and senior secondary, which is the school that must look as it
    always did. Nursery 2 and Primary 3, six pupils each, a class teacher each and a week
    of registers; Primary 3's teacher teaches nothing else and is the one who signs in.
    """
    from academics import sections
    from attendance import services as attendance
    from gradebook import services as gradebook
    from gradebook.models import Assessment
    from onboarding.build import add_usual_subjects_as
    from schools.sections import NURSERY, PRIMARY

    admin = User.objects.get(username="harbour.admin")
    term = Term.objects.get(is_current=True)
    for section, number, key in ((NURSERY, -96, "uinursery"), (PRIMARY, -47, "uiprimary")):
        sections.switch_as(admin, school, section, True)
        add_usual_subjects_as(admin, school, section)
        group = sections.add_class_as(admin, school, section, number)
        teacher = grant_membership(
            User.objects.create_user(f"harbour.{key}", password, full_name=TEACHERS[section]), school, Role.TEACHER
        )
        academics.assign_class_teacher(group, term, teacher)
        pupils = [
            enroll_student(
                User.objects.create_user(f"harbour.{key}{n:02d}", None, full_name=f"{first} {group.name.split()[0]}"),
                school, reference=f"HAR/UI-{section[:3].upper()}-{n:02d}",
            )
            for n, first in enumerate(FIRST_NAMES, 1)
        ]
        for pupil in pupils:
            academics.place_student(group, term, pupil)
        # The last school days up to today, one pupil away on each.
        day, taken = min(timezone.localdate(), term.ends_on), 0
        while taken < 5 and day >= term.starts_on:
            if day.weekday() < 5:
                attendance.take_register(group, term, on=day, absent_ids=[pupils[taken].pk], by=teacher.user)
                taken += 1
            day -= timedelta(days=1)
        if section == PRIMARY:
            # Half the first test entered, so there are scores left to enter.
            papers = Assessment.objects.filter(term=term, subject__section=PRIMARY, name="1st Test")
            for paper in papers.order_by("subject__name")[:6]:
                for n, pupil in enumerate(pupils):
                    gradebook.set_score(paper, pupil, 11 + n, by=teacher.user)


def id_cards(children, term):
    """Two ID cards for the screens: the first child's valid for a year, the second's lapsed yesterday."""
    from datetime import timedelta

    from django.utils import timezone

    from idcards.models import IdCard

    today = timezone.localdate()
    for child, token, expires_on in zip(
        children, (ID_CARD_VALID, ID_CARD_EXPIRED), (today + timedelta(days=365), today - timedelta(days=1))
    ):
        IdCard.objects.create(token=token, student_membership_id=child.pk, session=term.session, expires_on=expires_on)


def maths_bank(school):
    """Crestfield's Mathematics questions at level 9, written once: every class here sits from it."""
    from cbt import banks
    from gradebook.models import Subject
    from schools.crestfield.questions import BANK

    principal = User.objects.get(username="sunrise.principal")
    maths = Subject.objects.get(code="MTH")
    for stem, options, answer in BANK["Mathematics"]:
        banks.add_as(principal, school, maths.pk, LEVEL, banks.Draft(stem=stem, options=list(options), correct_index=answer, marks=1))



def shared_files(school, group, child, password):
    """A parent for UI Shared's one child, and two shares from the principal (`docs/file-share.md`)."""
    from io import BytesIO

    from django.core.files.base import ContentFile
    from django.test.utils import override_settings
    from PIL import Image

    from fileshare import sending
    from files import service
    from files.kinds import Kind

    parent = User.objects.create_user(SHARED_PARENT, password, full_name="Parent Shared")
    link_guardian(parent, child)
    activate_guardian_links(parent, school)
    principal = User.objects.get(username="sunrise.principal")
    for title, to in (
        ("Staff meeting notes for the second half of term", {"audience": "all_staff"}),
        ("Examination timetable, second half of term", {"audience": "parents", "classes": [group.pk]}),
    ):
        page = BytesIO()
        Image.new("RGB", (620, 877), "white").save(page, "PDF")
        with override_settings(FILES_PROCESS_INLINE=True):
            stored = service.accept(Kind.SHARED_FILE, ContentFile(page.getvalue()), by=principal)
        sending.send_as(principal, school, title=title, message="Please read it before Friday.",
                        files=[(stored.key, f"{title}.pdf")], **to)


def school_bus(school, password):
    """JSS 3B, its teacher (the bus's attendant), parent, one bus of two seats and two
    routes. Three pupils ride, so it is over its seats; two are present today and one absent."""
    from datetime import time
    from uuid import uuid4

    from academics import sections
    from attendance import services as attendance
    from schools.sections import JUNIOR
    from transport import fleet, places

    admin, bursar = (User.objects.get(username=f"harbour.{key}") for key in ("admin", "bursar"))
    term = Term.objects.get(is_current=True)
    group = sections.add_class_as(admin, school, JUNIOR, 3, "B")
    children = [
        enroll_student(
            User.objects.create_user(f"harbour.uibus{n:02d}", None, full_name=f"{first} Rider"),
            school, reference=f"HAR/UI-BUS-{n:02d}",
        )
        for n, first in enumerate(FIRST_NAMES[:3], 1)
    ]
    for child in children:
        academics.place_student(group, term, child)
    attendant = grant_membership(
        User.objects.create_user(BUS_ATTENDANT, password, full_name="Teacher Busstop"), school, Role.TEACHER
    )
    academics.assign_class_teacher(group, term, attendant)
    parent = User.objects.create_user(BUS_PARENT, password, full_name="Parent Rider")
    link_guardian(parent, children[0])
    activate_guardian_links(parent, school)
    attendance.take_register(
        group, term, on=min(timezone.localdate(), term.ends_on), absent_ids=[children[2].pk], by=attendant.user
    )

    fleet.switch_as(admin, school, True)
    school.refresh_from_db(fields=["transport_on"])
    fleet.save_settings_as(bursar, school, boarding_check=True, contact_number="08030000001", show_driver_to_parents=False)
    bus = fleet.save_bus_as(bursar, school, name="Bus 1", plate_number="LAG 100 AA", seats=2, driver_name="Baba Sule",
                            driver_phone="08030000002", attendant_id=attendant.pk)

    def route(name, one_way, both_ways, *stops):
        made = fleet.save_route_as(
            bursar, school, name=name, bus_id=bus.pk, one_way_kobo=one_way * 100, both_ways_kobo=both_ways * 100,
            stops=[fleet.StopIn(name=stop, landmark=landmark, morning_at=time.fromisoformat(am), afternoon_at=time.fromisoformat(pm))
                   for stop, landmark, am, pm in stops],
        )
        return list(made.stops.order_by("position"))

    first = route("Marina route", 20_000, 30_000, ("Marina Gate", "Beside the filling station", "06:30", "15:30"),
                  ("Broad Street", "", "06:45", "15:15"))
    route("Lekki route", 25_000, 40_000, ("Lekki Junction", "Opposite the market", "06:20", "15:45"))
    for n, child in enumerate(children):
        places.assign_as(bursar, school, child.pk, stop_id=first[n % 2].pk, morning=True, afternoon=True,
                         day=places.start_day(term), form_key=uuid4())


def homework(school, password):
    """Primary 4, its teacher, parent, PINs and posts (`docs/assignments.md`): one piece of
    work marked and returned, one waiting to be marked, and one assignment still due."""
    from unittest import mock

    from academics import sections
    from cbt import pins
    from gradebook.models import Subject
    from homework import marking, posting, work
    from homework.models import Post, SentBy
    from schools.sections import PRIMARY

    principal = User.objects.get(username="harbour.principal")
    term = Term.objects.get(is_current=True)
    group = sections.add_class_as(User.objects.get(username="harbour.admin"), school, PRIMARY, -46)
    maths = Subject.objects.get(name="Mathematics", section=PRIMARY)
    children = [
        enroll_student(
            User.objects.create_user(f"harbour.uihwk{n:02d}", None, full_name=f"{first} Homework"),
            school, reference=f"HAR/UI-HWK-{n:02d}",
        )
        for n, first in enumerate(FIRST_NAMES[:3], 1)
    ]
    for child in children:
        academics.place_student(group, term, child)
    teacher = User.objects.create_user(HOMEWORK_TEACHER, password, full_name="Teacher Homework")
    academics.assign_class_teacher(group, term, grant_membership(teacher, school, Role.TEACHER))
    parent = User.objects.create_user(HOMEWORK_PARENT, password, full_name="Parent Homework")
    link_guardian(parent, children[0])
    activate_guardian_links(parent, school)
    minted = iter(sit_pin(n) for n in range(1, len(children) + 1))
    with mock.patch("cbt.pins.new_pin", side_effect=lambda *args, **kwargs: next(minted)):
        for child in children:
            pins.print_student_as(principal, school, group.pk, child.pk)

    def post(title, text, **what):
        made = posting.post_as(
            teacher, school, class_group_id=group.pk, subject_id=maths.pk, title=title, text=text, **what
        )
        return Post.objects.as_it_is().get(pk=made.pk)

    def due(days):
        return (timezone.localtime() + timedelta(days=days)).strftime("%Y-%m-%dT18:00")

    post("Notes: solving simple equations", "Do the same to both sides, one step at a time.", kind="note")
    typed = post(
        "Word problems, page 41", "Answer questions 1 to 4. Show how you got each answer.", kind="assignment",
        due=due(9), max_mark=10, answer_by="typed", late_allowed=True,
    )
    post(
        "Exercise 7: simple equations", "Do questions 1 to 6 in your exercise book, then send a photo of each page.",
        kind="assignment", due=due(12), max_mark=20, answer_by="upload",
    )
    for child in children[:2]:
        work.submit(typed, child, submitted_by=SentBy.PUPIL, by=child.user, by_name=child.user.full_name,
                    text="1. x = 7\n2. y = 8\n3. p = 7\n4. 12 oranges")
    marking.mark_as(teacher, school, typed.pk, children[0].pk, mark=8, comment="Good. Check question 4 again.",
                    submission_id=work.standing(typed, children[0].pk).latest.pk)
    marking.return_as(teacher, school, typed.pk)


def results_test(school, group, children, password):
    """UI Results' test, for `screens.test.js`'s results: sat by all six, and released.

    Written, set, approved, opened by hand, sat (`cbt.demo`), closed by hand and released,
    as a school would. The first child gets a few wrong, so her score page has corrections
    to show; she has a fixed PIN and a parent of her own. Two children have a Mathematics
    mark typed by hand, so Send to CA's preview has marks to keep or replace.
    """
    import random
    from datetime import timedelta
    from unittest import mock

    from django.utils import timezone

    from cbt import demo, pins, release, setting, sittings
    from cbt.models import SittingControl
    from gradebook import services as gradebook
    from gradebook.models import Assessment, Subject

    principal = User.objects.get(username="sunrise.principal")
    maths = Subject.objects.get(code="MTH")
    opens = timezone.now() + timedelta(minutes=1)
    test = setting.create_as(
        principal, school,
        setting.TestDraft(
            title=RESULTS_TITLE, subject_id=maths.pk, level=LEVEL, class_group_ids=[group.pk], question_count=10,
            opens_at=opens, closes_at=opens + timedelta(days=60), duration=20,
        ),
    )
    setting.submit_as(principal, school, test.pk, rng=random.Random(RESULTS_CODE))
    setting.approve_as(principal, school, test.pk)
    sittings.set_code_as(principal, school, test.pk, code=RESULTS_CODE)
    sittings.control_as(principal, school, test.pk, group.pk, SittingControl.Kind.OPENED, "Sat in period 1")
    order = {child.pk: n for n, child in enumerate(children)}
    roster = sorted(pins.roster(school, group, pins.current_term()), key=lambda s: order[s.pk])
    chances = (0.6, 0.9, 0.8, 0.7, 0.5, 0.85)
    demo.sit_finished(school, test, roster[:RESULTS_SITTERS], rng=random.Random(RESULTS_TITLE), ability=lambda n: chances[n])
    sittings.control_as(principal, school, test.pk, group.pk, SittingControl.Kind.CLOSED, "Period 1 is over")
    release.release_as(principal, school, test.pk, group.pk)
    with mock.patch("cbt.pins.new_pin", return_value=RESULTS_PIN):
        pins.print_student_as(principal, school, group.pk, roster[0].pk)
    column = Assessment.objects.filter(term_id=test.term_id, subject=maths).order_by("position", "name", "id").first()
    for child, value in zip(children[1:3], (7, 12)):
        gradebook.set_score_as(principal, column, child, min(value, column.max_score))
    parent = User.objects.create_user(RESULTS_PARENT, password, full_name="Parent Results")
    link_guardian(parent, children[0])
    activate_guardian_links(parent, school)
    return test


def sit_test(school, group, children, *, title=SIT_TITLE, code=SIT_CODE):
    """A test the class can sit now: written, set, approved and opened as a school would.

    From `maths_bank()`, which every class at level 9 sits from.
    """
    from datetime import timedelta
    from unittest import mock

    from django.utils import timezone

    from cbt import pins, setting, sittings
    from cbt.models import SittingControl
    from gradebook.models import Subject

    principal = User.objects.get(username="sunrise.principal")
    maths = Subject.objects.get(code="MTH")
    opens = timezone.now() + timedelta(minutes=1)
    test = setting.create_as(
        principal, school,
        setting.TestDraft(
            title=title, subject_id=maths.pk, level=LEVEL, class_group_ids=[group.pk], question_count=10,
            opens_at=opens, closes_at=opens + timedelta(days=60), duration=40, calculator=True,
        ),
    )
    setting.submit_as(principal, school, test.pk)
    setting.approve_as(principal, school, test.pk)
    sittings.control_as(principal, school, test.pk, group.pk, SittingControl.Kind.OPENED, "Browser tests")
    sittings.set_code_as(principal, school, test.pk, code=code)
    order = {child.pk: n for n, child in enumerate(children, start=1)}
    minted = iter(sit_pin(order[s.pk]) for s in pins.roster(school, group, pins.current_term()))
    with mock.patch("cbt.pins.new_pin", side_effect=lambda: next(minted)):
        pins.print_class_as(principal, school, group.pk)
    refused_at_the_door(school, children, code, order)
    return test


def refused_at_the_door(school, children, code, order):
    """A few sign-ins that did not get through, for the sitting page's attempt log (CBT
    leftovers: `docs/cbt.md`, "The staff attempt log"). Through the real door, from an
    address and a computer of their own, so no browser test's wait is touched."""
    from cbt import sitting

    tries = (
        (children[0], code, "00000000"),
        (children[0], "ZZZZZZ", sit_pin(order[children[0].pk])),
        (children[1], code, "00000000"),
    )
    for child, typed_code, pin in tries:
        try:
            sitting.door(
                school, code=typed_code, admission_number=child.reference, pin=pin,
                address="203.0.113.7", device="0" * 32,
            )
        except sitting.NotOpened:
            pass  # the point: the student is told one sentence, and the log is written
