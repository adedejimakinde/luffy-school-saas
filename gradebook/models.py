"""Scores a teacher enters, and the two states people confuse.

Tenant-scoped, like `academics` and `fees`: a school's marks are its own.

The whole model turns on one distinction that a gradebook gets wrong by
default. **"Not marked yet" and "scored zero" are different facts**, and a
schema that cannot tell them apart will average them together and print a
number on a report card that nobody can defend. So a `Score` row exists *if and
only if* a teacher has entered a value:

- `value` is `NOT NULL`. There is no such thing as a blank score row.
- Nothing pre-creates rows. Opening a sheet for a class of thirty writes
  nothing; the thirty students with no mark are absent from the table, not
  present with a null.
- Clearing a score deletes the row, rather than writing a zero or a null.
  What the row leaves behind is a `ClearedMark`: not a mark, only the version
  the cell had reached, so the next mark entered there carries on counting
  instead of starting again at 1 (audit finding H-01).

The naive implementation — materialise a row per student when the assessment is
created, fill them in later — is what makes the two states indistinguishable,
and it also makes "how many are still to be marked?" unanswerable.

Two more properties are enforced here rather than left to a screen:

**No total is ever stored.** A total that lives in a column is a total that can
be stale, and "refresh before display" is a rule somebody eventually forgets.
`ScoreQuerySet.total_for()` aggregates on read, exactly as
`fees.FeeLedgerQuerySet.balance()` does, so there is nothing to refresh and
nothing to forget. A test asserts no model here has a stored total.

**Every score carries a `version`.** Two teachers with the same sheet open is
the ordinary case, not an exotic one, and a last-write-wins update silently
discards one of them. `services.set_score()` writes conditionally on the version
it was shown, so the second writer is refused and can be told what changed.
"""

from django.db import models
from django.db.models import Q, Sum

from schools.sections import GROUP_CHOICES, SECONDARY, group_of


class Department(models.TextChoices):
    """The headings an Ogun State senior card groups its subject columns under.

    Declaration order is print order.
    """

    GENERAL = "general", "General"
    BUSINESS = "business", "Business"
    HUMANITIES = "humanities", "Humanities"
    SCIENCE = "science", "Science & Mathematics"
    TECHNOLOGY = "technology", "Technology"
    TRADE = "trade", "Trade"


class PaperPart(models.TextChoices):
    """What a paper is on the Oyo State sheet (`docs/oyo-template.md`). Blank elsewhere.

    The Oyo Ministry's six CA parts, each out of 10, and the exam out of 70. A
    paper with a part is found by its part and never by its name, so a school
    renaming "School test" to "Mid-term test" changes a heading and nothing else.

    Two parts are special. **Open Day** is entered once per child per term by the
    class teacher and copied to the Open Day paper of every subject
    (`gradebook.open_day`); the subject teacher's grid shows it and cannot change
    it, and a subject never counts on a card because of an Open Day mark alone.
    **Attendance** may be filled from the register (`gradebook.attendance_fill`).
    """

    ATTENDANCE = "attendance", "Attendance"
    NOTEBOOK = "notebook", "Notebook"
    OPEN_DAY = "open_day", "Open Day"
    TEXTBOOK = "textbook", "Textbook"
    SCHOOL_TEST = "school_test", "School test"
    TEACHER_TEST = "teacher_test", "Teacher test"
    EXAM = "exam", "Exam"


#: The six CA parts, in the order the sheet prints them.
CA_PARTS = (
    PaperPart.ATTENDANCE,
    PaperPart.NOTEBOOK,
    PaperPart.OPEN_DAY,
    PaperPart.TEXTBOOK,
    PaperPart.SCHOOL_TEST,
    PaperPart.TEACHER_TEST,
)

#: The parts a CBT test's scores may be sent into (`cbt.ca`).
CBT_PARTS = (PaperPart.SCHOOL_TEST, PaperPart.TEACHER_TEST)


class Subject(models.Model):
    """One thing a school teaches. Per school, because curricula differ."""

    name = models.CharField(max_length=100)
    #: Which heading the subject sits under on an Ogun State senior (SSS)
    #: card. Blank for a subject nobody placed, which prints under "Other".
    #: Set on the setup page; only an Ogun template school is offered it.
    department = models.CharField(max_length=16, choices=Department, blank=True, default="")
    #: What the school calls it on a timetable — "MTH", "ENG". Its own field
    #: rather than a slug of the name, because schools have their own codes and
    #: a generated one would fight them.
    code = models.CharField(max_length=16)
    is_active = models.BooleanField(
        default=True,
        help_text="A subject no longer taught. Kept, because old scores name it.",
    )
    #: The section group it is taught in (`docs/sections.md`). Its papers are that group's
    #: own CA and exam split, so Primary's Mathematics is not Secondary's.
    section = models.CharField(max_length=10, choices=GROUP_CHOICES, default=SECONDARY)
    #: The levels that take it, as `ClassGroup.level` numbers. Empty is every level.
    levels = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["section", "code"], name="uniq_subject_code"),
            models.UniqueConstraint(fields=["section", "name"], name="uniq_subject_name"),
        ]

    def taken_by(self, class_group) -> bool:
        """Is this subject for that class: its section group, and its level?"""
        return self.section == group_of(class_group.section) and (
            not self.levels or class_group.level in self.levels
        )

    def __str__(self):
        return self.name


class Assessment(models.Model):
    """A thing that was scored: a CA, a mid-term test, an exam.

    Belongs to a (term, subject). Deliberately *not* to a class or a stream.
    Who was scored is answered by which students have a `Score`, which is
    enough for a sheet and a total.

    **The original reason for that has expired; the decision has not.** This
    said "there is no class model in this project yet", and `academics.ClassGroup`
    arrived two days later — read alone, it now sounds like an invitation to add
    a class group here. It is not one. One paper is sat by every class taught
    the subject, which is why `results.positions` builds a broadsheet by taking
    every assessment for the term and slicing it by the class's roster; that
    slice is only necessary because assessments span classes. Class-scoping this
    would fragment one paper into a row per arm, make that slice redundant, and
    leave every existing row needing a value nothing could supply.

    The cost is that a `Score` reaches a class only through
    `academics.ClassPlacement`, which is why `services._require_the_sheet_is_open()`
    joins the placement and inherits the hole that join carries. See
    [issue #27](https://github.com/adedejimakinde/luffy-school-saas/issues/27).
    """

    # Both tenant-local, so both are real foreign keys with real integrity.
    # The cross-schema problem docs/tenancy.md describes does not arise between
    # two tables in the same schema — see fees/models.py for the same note.
    term = models.ForeignKey(
        "academics.Term", related_name="assessments", on_delete=models.PROTECT
    )
    subject = models.ForeignKey(
        Subject, related_name="assessments", on_delete=models.PROTECT
    )
    name = models.CharField(max_length=64, help_text='e.g. "First CA", "Exam".')

    #: Where it prints on the card, smallest first. **Explicit, never
    #: alphabetical** — `name` sorts "Exam, First CA, Second CA", which is
    #: neither the order the papers were sat nor the order a Nigerian report
    #: card prints its columns in. Issue #42.
    #:
    #: The same shape as `results.Trait.position`, including the part that looks
    #: like an oversight: deliberately **not** unique per `(term, subject)`. A
    #: unique constraint there reads tidier and makes the ordinary edit — swap
    #: two papers round — impossible without a temporary value or a deferred
    #: constraint. Duplicates are legal and `Meta.ordering` breaks the tie, so
    #: two papers sharing a position still print in the same order every time.
    #:
    #: Existing rows were numbered by creation order in `0003`, in tens. The
    #: gaps are so that a paper can be inserted between two others without
    #: renumbering the rest.
    position = models.PositiveSmallIntegerField(default=0)

    #: What a perfect score is. Stored per assessment rather than assumed to be
    #: 100, because a CA is commonly out of 20 or 30 and a total that treated
    #: it as a percentage would be wrong by a factor of five.
    max_score = models.PositiveSmallIntegerField()

    #: What the paper is on the Oyo State sheet, or blank (`PaperPart`).
    part = models.CharField(max_length=16, choices=PaperPart, blank=True, default="", db_default="")

    #: How many times each mark counts in the subject's total, a whole number.
    #: **1 for every paper but an Oyo exam, which is 2.** The Oyo Ministry halves
    #: the six CA parts (60 marks) to a CA out of 30 and adds the exam out of 70;
    #: counting the CA once and the exam twice gives the same total in half marks,
    #: out of 200, so every sum stays a whole number and the percentage
    #: (`positions._percentage()`) is CA /30 + Exam exactly, x.5 included. The
    #: half marks are arithmetic only: every Oyo output prints CA /30 and the
    #: total out of 100 (`results.oyo`). Set by the Oyo presets and nothing else.
    weight = models.PositiveSmallIntegerField(default=1, db_default=1)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # `position` ahead of `name`, which is the whole of issue #42: the last
        # component used to be alphabetical. `id` last so the order is total —
        # `position` is not unique and two papers sharing one, with the same
        # name across subjects, could otherwise swap places between two reads
        # of the same card. `results.Trait.Meta` ends the same way, for the
        # same reason.
        ordering = ["term", "subject__name", "position", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["term", "subject", "name"],
                name="uniq_assessment_term_subject_name",
            ),
            # Zero is not a mark scheme. Guarded because `max_score` is the
            # denominator of every percentage this data produces, and a zero
            # there is a division error somewhere far away from here.
            models.CheckConstraint(
                condition=Q(max_score__gte=1),
                name="an_assessment_is_worth_at_least_one_mark",
            ),
            models.CheckConstraint(
                condition=Q(part__in=["", *PaperPart.values]),
                name="a_paper_part_is_one_the_sheet_knows",
            ),
            # Only an Oyo exam counts twice, and it is out of 70.
            models.CheckConstraint(
                condition=Q(weight=1) | Q(weight=2, part="exam", max_score=70),
                name="only_an_oyo_exam_counts_twice",
            ),
            # One paper per part per subject per term: Open Day is copied into
            # "the" Open Day paper, and the sheet prints one column per part.
            models.UniqueConstraint(
                fields=["term", "subject", "part"],
                condition=~Q(part=""),
                name="one_paper_per_part_per_subject_term",
            ),
        ]

    def __str__(self):
        return f"{self.subject} — {self.name} ({self.term})"


class ScoreQuerySet(models.QuerySet):
    def for_student(self, membership_id):
        return self.filter(student_membership_id=membership_id)

    def for_term(self, term):
        return self.filter(assessment__term=term)

    def for_subject(self, subject):
        return self.filter(assessment__subject=subject)

    def total_for(self, membership_id) -> dict:
        """What this student scored across these assessments, computed now.

        Returns `{"scored": int, "available": int, "marked": int}` — the marks
        earned, the marks that were on offer *for the assessments they were
        actually marked on*, and how many that was.

        Computed on read and never stored, which is the whole point. A total in
        a column is a total that can be stale, and "refresh it before display"
        is a rule that holds until the day somebody adds a second write path.
        There is nothing here to refresh.

        `available` counts only assessments this student has a score for, on
        purpose. Summing every assessment's `max_score` would silently treat
        "not marked yet" as zero — the exact conflation this module exists to
        prevent — and would drop a child's percentage every time a teacher
        created next week's test.
        """
        totals = self.for_student(membership_id).aggregate(
            scored=Sum("value"),
            available=Sum("assessment__max_score"),
            marked=models.Count("id"),
        )
        return {
            # `Sum` over no rows is NULL, and NULL is not a total: a caller
            # adding it to another number gets a TypeError, and one rendering
            # it prints "None".
            "scored": totals["scored"] or 0,
            "available": totals["available"] or 0,
            "marked": totals["marked"] or 0,
        }


class Score(models.Model):
    """One student's mark on one assessment. Exists only once entered."""

    assessment = models.ForeignKey(
        Assessment, related_name="scores", on_delete=models.PROTECT
    )

    # A bare id, not a ForeignKey, pointing at the student's STUDENT membership
    # in the shared `accounts` app. This follows the policy settled in
    # docs/tenancy.md and first applied by `fees.FeeLedgerEntry`: a tenant table
    # does not reach into `public`, because `on_delete` is resolved against
    # whichever schema the connection is on, so `PROTECT` does not protect and
    # `CASCADE` cascades one school's rows only.
    #
    # `gradebook.services` checks the id names a student *of this school* before
    # anything is written — the check that earns the bare id, and one a foreign
    # key could not have made anyway, since `Membership` is shared and every
    # school's students are in that one table.
    student_membership_id = models.PositiveBigIntegerField(db_index=True)

    #: NOT NULL, and that is the load-bearing line in this file. A nullable
    #: score would let a row mean "no mark yet", which is the conflation the
    #: module docstring is about. Clearing a mark deletes the row, and leaves a
    #: `ClearedMark` behind to carry the version on.
    value = models.PositiveSmallIntegerField()

    #: Bumped on every write that changes the value. A client is handed this
    #: with the sheet and must hand it back to save; a write carrying a stale
    #: one is refused rather than silently overwriting whoever moved first.
    #: See `services.set_score()`.
    #:
    #: **It never repeats for one cell**, and the database holds that, not this
    #: default. Clearing a mark and entering it again used to make a new row at
    #: version 1, so an edit queued offline against the *old* version 1 matched
    #: the new mark and overwrote it, and a resent clear deleted it (audit
    #: finding H-01). The trigger in
    #: `migrations/0007_a_marks_version_never_repeats` writes a `ClearedMark` when
    #: a row is deleted and starts any later row for that cell above it; it also
    #: refuses an UPDATE that takes the version backwards, and moves it on for
    #: an UPDATE that changes the value without saying so. The `1` here is only
    #: what a cell that has never been cleared starts at.
    version = models.PositiveIntegerField(default=1)

    # Bare ids again, same reasoning. Nullable because a score can arrive from
    # an import with no person behind it, and naming a fictional one is worse.
    recorded_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    updated_by_id = models.PositiveBigIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ScoreQuerySet.as_manager()

    class Meta:
        ordering = ["assessment", "student_membership_id"]
        indexes = [
            models.Index(fields=["assessment", "student_membership_id"]),
        ]
        constraints = [
            # One mark per student per assessment. Also the backstop for the
            # create race: two teachers entering the first score for the same
            # child at the same instant both find no row and both insert, and
            # this is what stops the second one succeeding. `set_score()` turns
            # the resulting IntegrityError into the same "somebody changed this"
            # answer an update conflict gets.
            models.UniqueConstraint(
                fields=["assessment", "student_membership_id"],
                name="one_score_per_student_per_assessment",
            ),
            # A mark cannot exceed what the assessment was out of. Not a
            # formatting nicety: `max_score` is the denominator of every
            # percentage downstream, so a value above it produces a mark over
            # 100% that no report card can explain.
            #
            # A cross-row rule — it compares `Score` to its `Assessment` — so no
            # check constraint can express it and it lives in `clean()` and in
            # `services.set_score()`. Recorded here so the absence reads as a
            # decision rather than an oversight.
        ]

    def __str__(self):
        return f"{self.value}/{self.assessment.max_score} on {self.assessment}"

    @property
    def out_of(self) -> int:
        return self.assessment.max_score

    def clean(self):
        """The rule a check constraint cannot express, because it spans rows."""
        from django.core.exceptions import ValidationError

        if self.assessment_id is None or self.value is None:
            return
        if self.value > self.assessment.max_score:
            raise ValidationError(
                {
                    "value": (
                        f"{self.assessment.name} is out of "
                        f"{self.assessment.max_score}; {self.value} is more than "
                        f"that."
                    )
                }
            )


class ClearedMark(models.Model):
    """Where a cleared mark's version had got to, so the next mark starts above it.

    **Not a mark.** `Score` keeps its rule that a row exists if and only if a
    value was entered; this row says only that one *was*, and was taken back. Nothing
    that reads marks reads this table, so "not marked yet" still means no `Score`
    row, and every total, position and frozen card is unchanged by it.

    **Why it exists (audit finding H-01).** A clear deleted the `Score` row, and the
    next mark entered was a new row at version 1. A phone that had been shown the old
    mark at version 1 and queued an edit offline then matched the new mark and
    overwrote it with a 200; a clear whose answer was lost, sent again by the outbox,
    deleted somebody else's new mark the same way. Neither teacher was told. The
    version is how the gradebook tells "the mark you were shown" from "a mark entered
    since", so it must never repeat for one (assessment, child).

    **Written by the database, not by the service.** The trigger in
    `migrations/0007_a_marks_version_never_repeats` writes or moves this row forward
    on every DELETE from `gradebook_score`, and starts every INSERT for the cell above
    it. So the rule holds for a shell, an import or a test staging rows, not only for
    `services.clear_score()`, which adds only who cleared it.

    One row per cell, moved forward by each clear: `version` is the version the clear
    itself took (the cleared row's plus one), and `value` what was taken back. That is
    all the history the versions need. It goes with its paper if the paper is
    deleted, which only a paper with no marks can be (`curriculum.delete_paper_as()`).
    """

    assessment = models.ForeignKey(
        Assessment, related_name="cleared_marks", on_delete=models.CASCADE
    )
    student_membership_id = models.PositiveBigIntegerField()
    #: The version the clear took. The next mark entered in this cell is above it.
    version = models.PositiveIntegerField()
    #: The mark that was taken back.
    value = models.PositiveSmallIntegerField()
    #: Stamped by `services.clear_score()`; empty for a delete that went round it.
    cleared_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    cleared_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["assessment", "student_membership_id"],
                name="one_cleared_mark_per_student_per_assessment",
            ),
        ]

    def __str__(self):
        return f"cleared {self.value} on {self.assessment_id} (version {self.version})"


class ScoreConflict(models.Model):
    """A write to a mark that was refused because the mark had moved. Append-only.

    **A refusal leaves nothing else behind** (`docs/operating-rules.md` rule 8). The
    409 is drawn on the phone that sent the write, and only while that page is open;
    the server keeps its own value and writes no receipt for a refusal
    (`sync.receipts.once()`). So without this row, a teacher's queued 17 that was
    refused because somebody had cleared the 10 and entered 12 leaves no trace that
    it was ever sent, and a school asking later why a mark is not the one a teacher
    remembers typing has nothing to look at. Audit finding H-01.

    Both values are kept: what the phone sent (`sent_value`, empty for a clear) and
    what the server kept (`kept_value`, empty when the mark had been cleared). The
    names are copied at write time (rule 2) and the ids are bare, as in
    `SubjectTeacherChange`, so the row still reads correctly, and still exists, after
    a paper is renamed or removed.

    Written by `services.record_conflict()`, which `gradebook.api` calls once the
    refused write's own transaction is over. A trigger refuses UPDATE and DELETE
    (`migrations/0007_a_marks_version_never_repeats`).
    """

    class Kind(models.TextChoices):
        EDIT = "edit", "Edit"
        CLEAR = "clear", "Clear"

    assessment_id = models.PositiveBigIntegerField(db_index=True)
    assessment_name = models.CharField(max_length=64)
    student_membership_id = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=5, choices=Kind)
    #: The mark the phone sent. Empty for a clear.
    sent_value = models.PositiveSmallIntegerField(null=True, blank=True)
    #: The version the phone had been shown. Empty means it was shown no mark.
    expected_version = models.PositiveIntegerField(null=True, blank=True)
    #: The mark the server kept. Empty when the mark had been cleared.
    kept_value = models.PositiveSmallIntegerField(null=True, blank=True)
    kept_version = models.PositiveIntegerField(null=True, blank=True)
    #: The 409's sentence, as the phone was given it.
    detail = models.CharField(max_length=500)
    by_id = models.PositiveBigIntegerField(null=True, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self):
        return f"{self.kind} refused on {self.assessment_name} ({self.at:%Y-%m-%d})"


class SubjectTeacher(models.Model):
    """One teacher teaches one subject to one class, this term.

    The principal's answer to "who teaches what" (`docs/subject-teachers.md`). Once a
    term has had any of these, a teacher marks only the subject and class pairs they hold
    (`assignments.may_mark()`), until the principal opens the term to every teacher;
    before the first, any teacher marks any paper, as before.

    **Many to many on purpose.** A teacher teaches several pairs, and a pair can have
    two teachers (a shared class, a teacher covering a leave). So the row is unique on
    all four columns, not on the pair: `docs/cbt.md` drew it unique on the pair, and the
    decision of 23 October 2026 widened it.

    Per term, like `academics.ClassTeacher`, for that model's reason: who teaches a
    class changes between terms, and a term-free row would have to be edited to say so.

    In `gradebook` rather than `academics`, where `docs/cbt.md` put it, because it names
    a `Subject` and `gradebook` already depends on `academics`, not the other way round.

    A plain row that is added and removed. What makes that safe is
    `SubjectTeacherChange`, written beside every add and every removal in the same
    transaction (`assignments.py`): a removal leaves nothing here, so the record of it
    has to be somewhere that cannot be removed (`docs/operating-rules.md` rule 8).
    """

    term = models.ForeignKey(
        "academics.Term", related_name="subject_teachers", on_delete=models.PROTECT
    )
    class_group = models.ForeignKey(
        "academics.ClassGroup", related_name="subject_teachers", on_delete=models.PROTECT
    )
    subject = models.ForeignKey(
        Subject, related_name="subject_teachers", on_delete=models.PROTECT
    )
    # A bare id, not a ForeignKey: the teacher's TEACHER membership lives in the shared
    # `accounts` app (docs/tenancy.md), as `ClassTeacher.teacher_membership_id` does.
    # `assignments.assign_as()` checks it names a teacher of this school.
    teacher_membership_id = models.PositiveBigIntegerField(db_index=True)
    assigned_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Local columns only, for `ClassTeacher.Meta`'s reason: an ordering through a
        # relation turns every read into a join.
        ordering = ["term_id", "class_group_id", "subject_id", "teacher_membership_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["term", "class_group", "subject", "teacher_membership_id"],
                name="one_subject_teacher_row_per_pair_and_teacher",
            ),
        ]

    def __str__(self):
        return (
            f"membership {self.teacher_membership_id} teaches {self.subject_id} "
            f"to {self.class_group_id} ({self.term_id})"
        )


class SubjectTeacherChange(models.Model):
    """Who changed who teaches what, or whether marking is restricted, and when.
    Append-only.

    A trigger refuses UPDATE and DELETE
    (`gradebook/migrations/0005_who_teaches_what_and_every_change_to_it_is_kept`). Names are copied at
    write time (`docs/operating-rules.md` rule 2), so the log still reads correctly
    after a subject, a class or a person is renamed.

    **It is also where a term's marking stands** (`assignments.marking_in()`), so that
    the answer is a fold over rows nobody can edit rather than a column somebody
    could (rule 4). A term restricts with its first `ADDED` row, and from then on
    only an `OPENED` or a `RESTRICTED` row, which is the principal's switch, changes
    that. Taking the last assignment away writes a `REMOVED` row and opens nothing.

    A row the new term's carry-forward wrote (`assignments.carry_forward()`) names the
    term it came from and nobody (`by_id` empty): it was the system's, not a person's.
    `SKIPPED` is a row it did not copy, with the reason, because a copy that leaves
    somebody out leaves nothing else behind (rule 8).
    """

    class Kind(models.TextChoices):
        ADDED = "added", "Added"
        REMOVED = "removed", "Removed"
        SKIPPED = "skipped", "Not copied"
        OPENED = "opened", "Opened to all"
        RESTRICTED = "restricted", "Restricted"

    #: The principal's switch. These rows name no pair and no teacher.
    SWITCH = (Kind.OPENED, Kind.RESTRICTED)

    term = models.ForeignKey(
        "academics.Term", related_name="subject_teacher_changes", on_delete=models.PROTECT
    )
    kind = models.CharField(max_length=10, choices=Kind)
    class_group_id = models.PositiveBigIntegerField(null=True, blank=True)
    subject_id = models.PositiveBigIntegerField(null=True, blank=True)
    teacher_membership_id = models.PositiveBigIntegerField(null=True, blank=True)
    class_group_name = models.CharField(max_length=64, blank=True)
    subject_name = models.CharField(max_length=100, blank=True)
    teacher_name = models.CharField(max_length=255, blank=True)
    #: Empty for the system's own rows: a carry-forward, which `from_term` names.
    by_id = models.PositiveBigIntegerField(null=True, blank=True)
    by_name = models.CharField(max_length=255, blank=True)
    #: The term a carry-forward copied this from, and its name as it read then.
    from_term = models.ForeignKey(
        "academics.Term",
        related_name="+",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    from_term_name = models.CharField(max_length=64, blank=True, default="")
    #: Why a carry-forward left this one out (`SKIPPED` only).
    reason = models.CharField(max_length=100, blank=True, default="")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["added", "removed", "skipped", "opened", "restricted"]),
                name="a_subject_teacher_change_is_one_of_five",
            ),
            # Every kind but the switch is about one teacher and one pair.
            models.CheckConstraint(
                condition=Q(kind__in=["opened", "restricted"])
                | Q(
                    class_group_id__isnull=False,
                    subject_id__isnull=False,
                    teacher_membership_id__isnull=False,
                ),
                name="a_subject_teacher_change_names_its_pair",
            ),
            # Nobody's row is the carry-forward's, and only that.
            models.CheckConstraint(
                condition=Q(by_id__isnull=False) | Q(from_term__isnull=False),
                name="a_subject_teacher_change_is_by_somebody_or_carried",
            ),
            models.CheckConstraint(
                condition=~Q(kind="skipped") | Q(from_term__isnull=False),
                name="only_a_carry_forward_skips",
            ),
        ]

    def __str__(self):
        if self.kind in self.SWITCH:
            return f"{self.kind} ({self.term_id})"
        return f"{self.kind} {self.teacher_name}: {self.subject_name}, {self.class_group_name}"


class SubjectTeacherCarry(models.Model):
    """A term whose assignments were copied from the one before it, as it began.

    One row per term at most, written by `assignments.carry_forward()` in the same
    transaction as the copies. What it adds to the log is whether the principal has
    looked yet: Home shows "Assignments copied from last term" until `seen_at` is
    set, by the principal opening `/subject-teachers/` in that term or dismissing the
    card. A plain row, because that is a reminder and not a record; the record of
    what was copied is the log's.
    """

    term = models.OneToOneField(
        "academics.Term", related_name="subject_teacher_carry", on_delete=models.PROTECT
    )
    from_term = models.ForeignKey(
        "academics.Term", related_name="+", on_delete=models.PROTECT
    )
    copied = models.PositiveIntegerField()
    skipped = models.PositiveIntegerField()
    at = models.DateTimeField(auto_now_add=True)
    seen_at = models.DateTimeField(null=True, blank=True)
    seen_by_id = models.PositiveBigIntegerField(null=True, blank=True)

    def __str__(self):
        return f"{self.term_id} from {self.from_term_id}: {self.copied} copied"
