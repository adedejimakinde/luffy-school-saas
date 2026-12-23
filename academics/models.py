"""School-owned academic records. The first app that lives in TENANT_APPS.

Everything here is created once **per school schema**, not once for the
platform. That is the whole difference from `accounts`: an `accounts.User`
row is one person across every school, while a `Term` row below belongs to
exactly one school and is not merely hidden from the others — it is in a
different Postgres schema and therefore not on their connection's
`search_path` at all. See docs/tenancy.md.

Holds **no foreign key into `accounts`**, and never will. That is not an
oversight: `on_delete` is resolved against whichever schema the connection is
on, so a tenant→shared key gives `PROTECT` that does not protect and `CASCADE`
that cascades one school's rows only. docs/tenancy.md records what was measured.

`Term` originally held no foreign keys *at all*, which was true of it because
it pointed at nothing. `ClassPlacement` below points at two things and settles
the question the way `fees.FeeLedgerEntry` and `gradebook.Score` already had:
**real foreign keys between tables in the same schema, a bare id across the
schema boundary**, with the check that earns the bare id made in
`academics.services` before anything is written.
"""

from datetime import date

from django.db import models
from django.db.models import F, Func, IntegerField, Q
from django.utils import timezone
from django.db.models.functions import Upper

from schools.sections import SECTION_CHOICES, secondary_section


class DaysBetween(Func):
    """`later - earlier` for two dates, as the integer Postgres returns.

    Not `F("later") - F("earlier")`, which is the obvious spelling and does not
    work here. Django reads a subtraction of two `DateField`s as a *duration*
    and renders `interval '1 day' * ("later" - "earlier")` — even wrapped in
    `ExpressionWrapper(output_field=IntegerField())`, which looks like it should
    settle the question and does not. Postgres then refuses the surrounding
    arithmetic outright (`operator does not exist: interval + integer`), so a
    check constraint written that way fails when the *schema* is created, taking
    every term at every school with it.

    A subclass rather than a `Func(...)` instance with `template=` and
    `arg_joiner=` passed in, and that is not style. Those two arrive as
    `**extra`, a dict whose key order lands in the expression's identity — so an
    instance built here and the identical instance reconstructed from a
    migration compare **unequal**, and `makemigrations` proposes dropping and
    recreating the constraint on every single run, forever. As class attributes
    they never enter `extra` at all, and the round-trip is stable. CI runs
    `makemigrations --check`, so the symptom would have been a permanently red
    build rather than anything subtle.
    """

    template = "(%(expressions)s)"
    arg_joiner = " - "
    output_field = IntegerField()


class TermName(models.TextChoices):
    FIRST = "first", "First term"
    SECOND = "second", "Second term"
    THIRD = "third", "Third term"


class Term(models.Model):
    """One school's slice of one academic session.

    The natural first tenant-scoped table: attendance, fees and report cards
    are all reckoned per term, so nearly every school-owned record that comes
    later hangs off this one. It is also genuinely school-owned — two schools
    run the same 2025/2026 session on different dates, and neither has any
    business seeing the other's calendar.
    """

    session = models.CharField(
        max_length=9, help_text="Academic session this term belongs to, e.g. 2025/2026."
    )
    name = models.CharField(max_length=16, choices=TermName)
    starts_on = models.DateField()
    ends_on = models.DateField()

    # A date this term *announces*, not a pointer to the next Term row — which
    # is why it is a column here and not a lookup. A school prints "Next term
    # begins: 8 January" on the report card it hands out in December, and at
    # that moment next term's row usually does not exist yet. Deriving it would
    # leave the field empty at exactly the moment it is wanted.
    #
    # It also cannot be derived reliably even later: the term after 2025/2026
    # Third is 2026/2027 First, so "the next term" crosses sessions, and session
    # is a formatted string rather than anything with an ordering. Nullable
    # because "not announced yet" is the honest answer for most of a term.
    next_term_starts_on = models.DateField(
        null=True,
        blank=True,
        help_text=(
            "When the next term begins, as announced during this one. "
            "Blank until the school says."
        ),
    )

    # The count the *school* declares, not one computed from the dates. Weekends
    # come out, but so do mid-term break, public holidays that move year to year
    # (Eid, Easter), sports day, and any day the school closed for weather or a
    # local event. This number is the denominator of the attendance percentage
    # on a report card, so a computed one that disagreed with the school's own
    # register would make every percentage wrong in a way nobody could explain.
    # Nullable for the same reason as above: it is often not settled on the day
    # the term record is created.
    school_days = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Teaching days in this term, as the school counts them. The "
            "denominator of every attendance figure."
        ),
    )

    # The last day whose registers count on the report card (audit finding
    # G-10, as decided). Blank means the term's last day. A school sets it
    # earlier when the last week is exams or holiday and the card's attendance
    # should stop before it. Registers after it are still taken and still
    # corrected; they are not on the card. See `attendance_through`.
    attendance_cutoff = models.DateField(
        null=True,
        blank=True,
        help_text=(
            "The last day whose registers count on the report card. Blank "
            "means the term's last day."
        ),
    )

    # The day of the term's Open Day, when the school holds one: the day families
    # come in. Printed beside "Open Day attended" on the Oyo State sheet
    # (`docs/oyo-template.md`). Blank until the school says.
    open_day = models.DateField(
        null=True,
        blank=True,
        help_text="The day of this term's Open Day, if the school holds one.",
    )

    # Which term the school is currently teaching. At most one, enforced below.
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-session", "starts_on"]
        constraints = [
            # Per-schema, so "2025/2026 First term" existing at St Mary's does
            # not stop Grace Academy having its own. That is the isolation.
            models.UniqueConstraint(
                fields=["session", "name"], name="uniq_term_session_name"
            ),
            models.UniqueConstraint(
                fields=["is_current"],
                condition=Q(is_current=True),
                name="one_current_term",
            ),
            models.CheckConstraint(
                condition=Q(ends_on__gt=F("starts_on")),
                name="term_ends_after_it_starts",
            ),
            # A next term that begins before this one ends is a typo, not a
            # calendar. `__gt` rather than `__gte`: the new term starting the
            # same day the old one ends would mean a day belonging to both.
            models.CheckConstraint(
                condition=Q(next_term_starts_on__isnull=True)
                | Q(next_term_starts_on__gt=F("ends_on")),
                name="next_term_starts_after_this_one_ends",
            ),
            # A term cannot contain more school days than it contains days.
            # `+ 1` because both endpoints are teaching days — a Monday-to-Friday
            # term is five days, not four. See `DaysBetween` for why the
            # subtraction is spelled out rather than written with `F() - F()`.
            models.CheckConstraint(
                condition=Q(school_days__isnull=True)
                | Q(
                    school_days__lte=DaysBetween(F("ends_on"), F("starts_on")) + 1
                ),
                name="school_days_fit_inside_the_term",
            ),
            # Zero school days is not a term. Guarded separately from the upper
            # bound so a violation says which end was wrong.
            models.CheckConstraint(
                condition=Q(school_days__isnull=True) | Q(school_days__gte=1),
                name="a_term_has_at_least_one_school_day",
            ),
            # The card's attendance stops on a day of the term, not before it
            # starts nor after it ends.
            models.CheckConstraint(
                condition=Q(attendance_cutoff__isnull=True)
                | (
                    Q(attendance_cutoff__gte=F("starts_on"))
                    & Q(attendance_cutoff__lte=F("ends_on"))
                ),
                name="the_attendance_cutoff_is_a_day_of_the_term",
                violation_error_message=(
                    "The day the card's attendance is counted to has to be a day "
                    "of the term, from its first day to its last."
                ),
            ),
            models.CheckConstraint(
                condition=Q(open_day__isnull=True)
                | (Q(open_day__gte=F("starts_on")) & Q(open_day__lte=F("ends_on"))),
                name="the_open_day_is_a_day_of_the_term",
                violation_error_message=(
                    "The Open Day has to be a day of the term, from its first day to its last."
                ),
            ),
        ]

    def __str__(self):
        return f"{self.get_name_display()} {self.session}"

    @property
    def calendar_days(self) -> int:
        """Days from the first to the last, inclusive of both.

        Not the same question as `school_days` and deliberately not a default
        for it — this is the ceiling the constraint above checks against, which
        is a different thing from what the school actually taught.
        """
        return (self.ends_on - self.starts_on).days + 1

    @property
    def attendance_through(self):
        """The last day whose registers count on the report card: the school's
        cut-off, or the term's last day when it has set none."""
        return self.attendance_cutoff or self.ends_on


class SectionField(models.CharField):
    """A class's section. Left blank, it is junior or senior by the class's own name.

    `pre_save` rather than `save()`, so rows made in bulk get theirs too. A nursery or
    primary class always says so: nothing guesses one from a name.
    """

    def pre_save(self, instance, add):
        value = getattr(instance, self.attname)
        if not value:
            value = secondary_section(instance.name, instance.level)
            setattr(instance, self.attname, value)
        return value


class ClassGroup(models.Model):
    """One teaching group a school puts children in: "JSS 1A", "Primary 4".

    `gradebook.Assessment` refused to name one of these, and said why: there was
    no class model, and inventing one there would have been guessing at how a
    school groups its children. It is no longer a guess — a position in class
    and a class average are the two numbers a report card is judged on, and
    neither has a denominator without this table.

    Deliberately *not* tied to a session or a term. "JSS 1A" is the same group
    year after year; who sits in it is what changes, and that is
    `ClassPlacement`. Putting a session on the group instead would mean a new
    row per year, and every historical placement pointing at a different one —
    so "how did JSS 1A do last year" would have to be asked of a different
    class, which is not what anybody means by the question.
    """

    #: What the school prints. Its own name rather than a level plus an arm,
    #: because schools spell it their own way — "JSS 1A", "Primary 4 Gold",
    #: "Year 7 Blue" — and a composed one would fight them, exactly as
    #: `Subject.code` is stored rather than slugged from `Subject.name`.
    name = models.CharField(max_length=64)

    #: Where the group sits in the school's own order, smallest first. Not
    #: derived from `name`: "JSS 1A" sorts before "JSS 10A" as text, and no
    #: string rule survives a school that runs Nursery, Primary and Senior in
    #: one place. Used for ordering a broadsheet and, later, for what promotion
    #: means. Not unique — a year with three arms has three groups at one level.
    #: Primary and nursery sit below nought (`schools.sections`), so no secondary
    #: school had to be renumbered.
    level = models.SmallIntegerField(
        default=0,
        help_text="The school's own ordering, smallest first. Arms of one year share a level.",
    )

    is_active = models.BooleanField(
        default=True,
        help_text="A group no longer taught. Kept, because old placements name it.",
    )

    #: The section it is in (`docs/sections.md`). What National CA, the state report
    #: cards and the CA ledger read to leave out younger children, and what a later
    #: change can price fees by.
    section = SectionField(max_length=8, choices=SECTION_CHOICES, blank=True)
    #: True while the class is closed only because its section is switched off:
    #: switching the section on opens these again and no others.
    hidden_by_section = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["level", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(section__in=("nursery", "primary"), level__lt=0)
                | Q(section__in=("junior", "senior"), level__gte=0),
                name="a_class_sits_in_its_sections_levels",
            ),
            models.CheckConstraint(
                condition=Q(hidden_by_section=False) | Q(is_active=False),
                name="a_class_hidden_by_its_section_is_closed",
            ),
            # Per schema, so St Mary's having a "JSS 1A" does not stop Grace
            # Academy having one. Same isolation as `uniq_term_session_name`.
            models.UniqueConstraint(fields=["name"], name="uniq_class_group_name"),
        ]

    def clean_fields(self, exclude=None):
        # The section a save would give it, so the checks below see the row as stored.
        self.section = self.section or secondary_section(self.name, self.level)
        super().clean_fields(exclude=exclude)

    def __str__(self):
        return self.name


class SectionChoice(models.Model):
    """What one person last chose in the section switcher: a group, or "all".

    Remembered so the page opens where they left it. A choice they may no longer make
    (the section went off, they stopped teaching there) is ignored, not deleted.
    """

    user_id = models.PositiveBigIntegerField(unique=True)
    choice = models.CharField(max_length=10)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user_id}: {self.choice}"


class ClassPlacementQuerySet(models.QuerySet):
    def for_term(self, term):
        return self.filter(term=term)

    def roster(self, class_group, term):
        """Who sat in this group this term."""
        return self.filter(class_group=class_group, term=term)

    def student_ids(self, class_group, term) -> list[int]:
        return list(
            self.roster(class_group, term).values_list(
                "student_membership_id", flat=True
            )
        )


class ClassPlacement(models.Model):
    """Which group one child sat in for one term.

    **Per term, not per session**, and that is the decision this table turns on.
    Everything a report card is reckoned from is already per term — attendance,
    fees, assessments — and a child who moves from JSS 1A to JSS 1B in January
    must be ranked in the group they were actually taught in, not the one they
    started the year in. A session-scoped placement would have to be edited to
    describe that, which would silently rewrite the position printed on a
    report card that had already gone home.

    Named `ClassPlacement` rather than `Enrolment` on purpose.
    `accounts.services.enroll_student()` already means something else — becoming
    a student of the school at all — and two words one letter apart, meaning
    two different things, is how the wrong one gets called.
    """

    # Both tenant-local, so both are real foreign keys with real integrity. The
    # cross-schema problem docs/tenancy.md describes does not arise between two
    # tables in one schema — the same note `gradebook.Assessment` carries.
    class_group = models.ForeignKey(
        ClassGroup, related_name="placements", on_delete=models.PROTECT
    )
    term = models.ForeignKey(
        Term, related_name="placements", on_delete=models.PROTECT
    )

    # A bare id, not a ForeignKey, pointing at the child's STUDENT membership in
    # the shared `accounts` app — the policy settled in docs/tenancy.md and
    # applied by `fees.FeeLedgerEntry` and `gradebook.Score` before this.
    # `academics.services` checks the id names a student *of this school* before
    # anything is written; see `accounts.students.why_not_a_student_here()`,
    # which this table is the third caller of and the reason it exists.
    student_membership_id = models.PositiveBigIntegerField(db_index=True)

    placed_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    #: When the child joined **this** class this term: set when they are placed
    #: and again when they are moved (`services.move_student()`), and by nothing
    #: else. `updated_at` is not that, because any save moves it. A bill reads
    #: it to charge a child who moved in the lines the new class added after
    #: they arrived (audit finding G-13, `fees.schedules`).
    class_since = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ClassPlacementQuerySet.as_manager()

    class Meta:
        ordering = ["class_group", "student_membership_id"]
        indexes = [
            # The roster query, which every position and every class average
            # runs: "who was in this group this term".
            models.Index(fields=["class_group", "term"]),
        ]
        constraints = [
            # **One group per child per term**, and this is the load-bearing
            # line in the file. Without it a child can sit in two groups at
            # once, which does not read as corrupt anywhere — it reads as two
            # perfectly ordinary rows — and produces two positions in class and
            # two class averages for one term, with nothing to say which is the
            # one to print.
            #
            # It is also the backstop for the race: two administrators placing
            # the same child into different arms at the same instant both find
            # no row and both insert. `services.place_student()` turns the
            # resulting IntegrityError into a refusal naming the group that won.
            models.UniqueConstraint(
                fields=["term", "student_membership_id"],
                name="one_class_placement_per_student_per_term",
            ),
        ]

    def __str__(self):
        return f"membership {self.student_membership_id} in {self.class_group} ({self.term})"


class Departure(models.Model):
    """A child taken off the roll mid-session: who decided, when, and why. G-16.

    **The record of an absence**, which is why it exists (`docs/operating-rules.md`
    rule 8). Taking a child off the roll ends their enrolment and takes them out
    of the classes of every term they had not finished; afterwards they are on no
    list at all, and nothing but this row says that they left, on which day, on
    whose decision, for what reason, and which classes they were taken out of.
    The membership's `ended_on` says only that the enrolment ended, and not how
    (G-01's note).

    **Append-only**, in the database (`academics_departures_are_append_only`):
    a decision written down is not edited afterwards. A child who comes back is
    admitted again, and keeps this row as their history.

    Tenant-local, beside the placements it accounts for, with the child as a
    bare id into the shared `Membership` table, as `ClassPlacement` has it.
    """

    student_membership_id = models.PositiveBigIntegerField(db_index=True)
    #: The day they left, as the principal gave it; on or before the day it was recorded.
    left_on = models.DateField()
    #: In the principal's words. Required: a decision with no reason is the
    #: thing a family disputes six months on.
    reason = models.TextField()
    #: The principal who decided. A bare id into the shared `User` table.
    decided_by_id = models.PositiveBigIntegerField()
    #: Copied at the time, never joined to (rule 2): the child's name, and each
    #: class and term they were taken out of, so the record reads the same after
    #: a class is renamed.
    student_name = models.CharField(max_length=255)
    classes_left = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(reason=""),
                name="a_departure_gives_a_reason",
            ),
        ]

    def __str__(self):
        return f"{self.student_name} left on {self.left_on}"


class ClassTeacherQuerySet(models.QuerySet):
    def for_class(self, class_group, term):
        return self.filter(class_group=class_group, term=term)

    # There is deliberately no `membership_id_for()` here. It existed, returning
    # the assigned teacher's id, and nothing called it: `is_class_teacher()`
    # answers the authority question and `class_teacher_of()` hands back the row
    # for everything else, including the id. A third read path over two rows
    # would only be somewhere for the three to drift apart.

    def is_class_teacher(self, membership_id, class_group, term) -> bool:
        """Is this membership the class teacher of this group, this term?

        `False` when nobody is assigned, which is the honest answer and the one
        the caller wants: an unassigned class has no class teacher, so nobody is
        it. Refusing on that is a school configuration problem with a message,
        not an authorisation hole.
        """
        if membership_id is None:
            return False
        return self.for_class(class_group, term).filter(
            teacher_membership_id=membership_id
        ).exists()


class ClassTeacher(models.Model):
    """Who is answerable for one class group in one term.

    **Per term, not per group**, which is the same decision `ClassPlacement`
    turns on and made for the same reason. A class teacher changes between
    terms — people go on leave, arms are reassigned in January — and everything
    a report card is reckoned from is already per term. A group-scoped
    assignment would have to be *edited* to describe that change, which would
    silently rewrite who signed a card that had already gone home.

    Why this table exists at all: `results.services.SUBMITTING_ROLES` admitted
    any TEACHER at the school, with a comment saying "a class teacher submits"
    and nothing enforcing it, because there was no class teacher to enforce
    against. A JSS 1A teacher could submit JSS 3B's results and be recorded as
    the signatory of a class they do not teach — the audit row accurate about
    who acted and silent about their having had no standing to. Issue #25.

    One teacher per (group, term), by constraint. A school with co-form-teachers
    is a real thing and is not modelled here: "the class teacher" is who signs,
    and two people who both signed is a different design with a different audit
    story. Widening this is a change to make deliberately.
    """

    # Both tenant-local, so both are real foreign keys with real integrity — the
    # note `ClassPlacement` and `gradebook.Assessment` carry.
    class_group = models.ForeignKey(
        ClassGroup, related_name="class_teachers", on_delete=models.PROTECT
    )
    term = models.ForeignKey(
        Term, related_name="class_teachers", on_delete=models.PROTECT
    )

    # A bare id, not a ForeignKey, pointing at the teacher's TEACHER membership
    # in the shared `accounts` app — the policy docs/tenancy.md settles and the
    # fourth table to follow it. `academics.services` checks the id names a
    # teacher *of this school* before anything is written; see
    # `accounts.staff.why_not_a_teacher_here()`.
    teacher_membership_id = models.PositiveBigIntegerField(db_index=True)

    assigned_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ClassTeacherQuerySet.as_manager()

    class Meta:
        # Local columns, not the relations. `ordering = ["class_group", "term"]`
        # sorts by `ClassGroup.Meta.ordering` and `Term.Meta.ordering`, so the
        # one-row read every refused submission makes — `class_teacher_of()`,
        # which is `.first()` — compiles to a three-table join sorted by the
        # term's session and the group's level. Worse, `assign_class_teacher()`
        # locks this table through `update_or_create()`, and a joined
        # `SELECT ... FOR UPDATE` takes a lock in *every* joined table: two
        # administrators assigning teachers to two different groups would
        # serialise on `academics_term`, which neither of them writes.
        #
        # It is join-free today only because `QuerySet.get()` clears ordering
        # itself — the margin `results.services._locked()` documents at length
        # and this codebase has decided twice is too thin to rest on. The same
        # fix `ResultSheetTransition.Meta` made, for the same reason.
        ordering = ["class_group_id", "term_id"]
        # No `indexes` entry. The unique constraint below already builds a btree
        # led by exactly `(class_group, term)`, which is the authority question
        # — "is this person the class teacher of this group, now" — so a
        # declared index on the same two columns in the same order answers no
        # query the constraint cannot. It is a second identical index per tenant
        # schema, one per school on the platform, maintained on every assignment
        # for nothing. `results.ResultSheetTransition.Meta` records the same
        # decision; `ClassPlacement` above keeps its index because there the
        # unique is `(term, student_membership_id)` and the index
        # `(class_group, term)` — genuinely different columns.
        constraints = [
            models.UniqueConstraint(
                fields=["class_group", "term"],
                name="one_class_teacher_per_group_per_term",
            ),
        ]

    def __str__(self):
        return (
            f"membership {self.teacher_membership_id} teaches "
            f"{self.class_group} ({self.term})"
        )


class Sex(models.TextChoices):
    """What a report card's "Sex" box says. Blank on the row until the office says."""

    FEMALE = "female", "Female"
    MALE = "male", "Male"


class StudentDetails(models.Model):
    """What a school records about one child beyond a name and an admission number.

    The learner's ID, sex, date of birth and passport photograph: the boxes in
    the header of an Ogun State report sheet (`docs/ogun-template.md`), and
    things any school's office keeps.

    **In this schema, not on `accounts.Membership`.** The membership is shared,
    and a child's date of birth and face are this school's records about her,
    not facts the platform holds about a login. The learner's ID is unique
    *per school*, which a table in the school's own schema says by itself.

    One row per child, made the first time any of it is set; a child with no
    row has none of it, and every reader treats the two the same.

    `student_membership_id` is a bare id across the schema boundary, the policy
    `ClassPlacement` follows; `academics.details` checks it names a student of
    this school before anything is written.
    """

    student_membership_id = models.PositiveBigIntegerField(unique=True)

    #: The state's own number for the child (Ogun's "Learner's ID"). Optional;
    #: unique at this school when present, ignoring case, by the constraint
    #: below. Kept as typed, trimmed.
    learner_id = models.CharField(max_length=32, blank=True, default="")
    sex = models.CharField(max_length=8, choices=Sex, blank=True, default="")
    date_of_birth = models.DateField(null=True, blank=True)

    #: The child's National Identification Number: eleven digits, or blank.
    #: Unique at this school when present, by the constraint below. **Private**:
    #: read through `academics.national` only, which shows it to the principal,
    #: the administrator and the EMIS officer, and puts it in no log, message,
    #: card or export but the national CA file (`docs/national-ca.md`).
    nin = models.CharField(max_length=11, blank=True, default="")
    #: The National Learner Identification Number the exam bodies' portals ask
    #: for (NEDI). Its format is not yet published, so it is kept as typed,
    #: trimmed, and unique at this school ignoring case. Not `learner_id`,
    #: which is the state's own number (Ogun's LIN) and stays its own field.
    nlin = models.CharField(max_length=64, blank=True, default="")

    #: The child's name exactly as the birth certificate has it, which may not
    #: be the name the school calls them by. Optional; asked for at enrolment.
    name_as_on_birth_certificate = models.CharField(max_length=200, blank=True, default="", db_default="")

    #: The child's state of origin and local government area of origin, as the
    #: office types them (the Oyo State sheet prints both). Optional, kept as
    #: typed, trimmed; a blank prints as a blank line.
    state_of_origin = models.CharField(max_length=40, blank=True, default="", db_default="")
    lga_of_origin = models.CharField(max_length=60, blank=True, default="", db_default="")

    #: The passport photograph as the card prints it: a JPEG, cropped to a
    #: passport frame and re-encoded by `academics.details.redraw_photo()` from
    #: whatever was uploaded, as a crest is (`results.look`). Nothing of the
    #: original file is kept. Null until the office sets one.
    #:
    #: Deferred by every reader that lists children (`details_for()`), so a
    #: class's worth of photos is never read to print a list of names.
    photo = models.BinaryField(null=True, blank=True)

    updated_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student_membership_id"]
        constraints = [
            # Case-insensitive, and only over the IDs that exist: most
            # children at most schools have none, and blank is not a value two
            # children can collide on.
            models.UniqueConstraint(
                Upper("learner_id"),
                condition=~Q(learner_id=""),
                name="one_child_per_learner_id_per_school",
            ),
            models.CheckConstraint(
                condition=Q(sex__in=["", "female", "male"]),
                name="a_childs_sex_is_female_male_or_unsaid",
            ),
            # A NIN is eleven digits or nothing. The service says so in words
            # first (`national.read_nin()`); this holds it for every other writer.
            models.CheckConstraint(
                condition=Q(nin="") | Q(nin__regex=r"^[0-9]{11}$"),
                name="a_nin_is_eleven_digits",
            ),
            models.UniqueConstraint(
                fields=["nin"],
                condition=~Q(nin=""),
                name="one_child_per_nin_per_school",
            ),
            models.UniqueConstraint(
                Upper("nlin"),
                condition=~Q(nlin=""),
                name="one_child_per_nlin_per_school",
            ),
            # A floor, not a ceiling: "not in the future" depends on today,
            # which a constraint cannot read. The service refuses that.
            models.CheckConstraint(
                condition=Q(date_of_birth__isnull=True)
                | Q(date_of_birth__gte=date(1950, 1, 1)),
                name="a_date_of_birth_is_this_century_or_last",
            ),
        ]

    def __str__(self):
        return f"details of membership {self.student_membership_id}"


class NationalSettings(models.Model):
    """The school's own numbers for the national CA upload, and its EMIS officer.

    One row per school, in its own schema (`pk=1`), made the first time any of it
    is set; a school with no row has none of it. Kept by the principal and the
    administrator on the setup page (`academics.national.set_school_numbers_as()`),
    and every change is written to the setup log (`audit`), so who named which
    EMIS officer, and when, is never lost when the row changes.

    All optional. `docs/national-ca.md`.
    """

    #: The school's National School Identification Number, as the exam bodies'
    #: portals ask for it. Kept as typed, trimmed: its format is not published.
    nsin = models.CharField(max_length=64, blank=True, default="")
    waec_centre_number = models.CharField(max_length=32, blank=True, default="")
    neco_centre_number = models.CharField(max_length=32, blank=True, default="")
    #: The member of staff named EMIS officer: a bare id into the shared
    #: `Membership` table, as every tenant table holds one (`docs/tenancy.md`).
    #: The EMIS officer sees a child's NIN and uses the national CA page.
    emis_officer_membership_id = models.PositiveBigIntegerField(null=True, blank=True)

    updated_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="one_national_settings_row_per_school"),
        ]

    def __str__(self):
        return f"national settings (NSIN {self.nsin or 'not set'})"
