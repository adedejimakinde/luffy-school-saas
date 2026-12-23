"""The chain a term's results walk before a parent sees them, and its audit.

Two tables. `ResultSheet` is one class's results for one term and holds *where
they have got to*; `ResultSheetTransition` is the append-only log of how they
got there. The split is the whole design, and it is the opposite of the obvious
one.

**The obvious one is columns.** Put `submitted_by`, `checked_by` and
`approved_by` on the sheet and read them back. It survives exactly until the
first send-back: a vice principal returns the sheet, the teacher fixes a score
and resubmits, and `submitted_by` is overwritten. The sheet then says who
submitted it *this time* and has silently forgotten that it was ever refused,
who refused it, and why. A results system whose whole promise is "this is what
was released, and here is how it came to be released" cannot have a memory that
edits itself.

So every transition is a row, written once and never changed — the same rule
`fees.FeeLedgerEntry` holds, enforced the same two ways: a model that refuses,
for the developer, and a database trigger, for the import and the `psql`
session that never touch the model.

## The states

    draft ──submit──▶ submitted ──check──▶ checked ──approve──▶ approved
      ▲                   │                   │                    │
      └───────────────────┴───────────────────┴────────────────────┘
                        send back (with a reason)
                                                                   │
                                                              release
                                                                   ▼
                                                              released ✱

`released` is terminal, and that is enforced rather than conventional. It takes
**two** guards, on two tables, and it is worth saying why one is not enough:

- `nothing_moves_out_of_released` is a check constraint on the *log*, refusing
  any transition row whose `from_state` is `released`.
- the trigger in migration 0003 is on the *sheet*, refusing an UPDATE that moves
  `state` off `released`.

The first alone was the original design, and it does not hold the rule. It stops
a reversal being *recorded*; it does nothing to stop one being *performed*.
`ResultSheet.objects.filter(state="released").update(state="draft")` — from a
psql session, an import, or a bulk fix — touches no transition row and so meets
no constraint, and the sheet silently reverts with the audit showing nothing at
all. That is worse than an unguarded revert, because the log now reads as though
the result is still released.

A released result is one a parent is holding; correcting it is a *revision*,
which makes a new version and leaves this one standing, and that is built
separately. Neither guard is in a revision's way: a revision never moves this
version out of `released`.

## Cycles, and why the log carries one

`cycle` counts how many times the sheet has been sent back. Every transition
row records the cycle it happened in, and a send-back is the last act of its
cycle — it writes its own row, then bumps the sheet.

It exists to make the same-signatory rule expressible in SQL. The rule is that
one person may not perform two different steps on one sheet: a teacher who is
also the acting vice principal must not both submit and check. As a unique
index on `(sheet, actor)` that would be wrong, because a teacher who submits,
is sent back, and resubmits appears twice quite legitimately. On
`(sheet, cycle, actor)` it is right: within one pass through the chain each
person signs at most once, and a send-back opens a fresh pass.

Only *advancing* steps count as signatures on that index — see
`ADVANCING_STATES` below, which sets out why a send-back and a release are
deliberately not signatures, and what breaks if a send-back is counted as one.
"""

from decimal import Decimal

from academics.models import TermName
from django.db import models
from django.db.models import F, Q, Value
from django.db.models.functions import Length


class SheetState(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted by teacher"
    CHECKED = "checked", "Checked by vice principal"
    APPROVED = "approved", "Approved by principal"
    RELEASED = "released", "Released to parents"


#: The states a sheet can be sent back *from*. Not `draft`, which is where a
#: send-back goes, and not `released` — see `nothing_moves_out_of_released`.
#:
#: Holds the same three members as `ADVANCING_STATES` below, and the two are
#: kept apart rather than aliased because they answer different questions: this
#: one is about a `from_state`, that one about a `to_state`, and they would stop
#: agreeing the moment a state is added that can be signed but not returned
#: from, or the reverse.
SENDABLE_BACK_FROM = frozenset(
    {SheetState.SUBMITTED.value, SheetState.CHECKED.value, SheetState.APPROVED.value}
)

#: Arriving at one of these is a **signature**: somebody moved the sheet closer
#: to a parent, on their own authority. These are the steps the same-signatory
#: rule counts, and the reason it counts only these is worth stating.
#:
#: Sending back is not a signature. It is a retraction, and a retraction can
#: only ever *reduce* how far a result has travelled — so letting the same
#: person do it twice, or do it after signing, risks nothing. Counting it would
#: do real harm: at `approved` in a small school the teacher, the vice principal
#: and the principal have all signed that pass, so if a send-back were a
#: signature there would be nobody left who could take one. A sheet with a known
#: wrong score would be stuck, with release as its only exit.
#:
#: Release is not a signature either — it publishes a decision already taken, so
#: the principal who approved may also release.
ADVANCING_STATES = frozenset(
    {SheetState.SUBMITTED.value, SheetState.CHECKED.value, SheetState.APPROVED.value}
)


class TieRule(models.TextChoices):
    """What position follows two children who tie. `docs/positions.md`."""

    FOLLOWS_ON = "follows_on", "Next position follows on (1st, 2nd, 2nd, 3rd)"
    SKIPPED = "skipped", "Next position is skipped (1st, 2nd, 2nd, 4th)"


class TransitionsAreAppendOnly(Exception):
    """Something tried to edit or delete a transition that already exists."""


class ResultSheet(models.Model):
    """One class's results for one term, and where they have got to.

    The unit of approval is `(class_group, term)` rather than a subject or a
    student. A subject-scoped chain would give a report card no single moment of
    release — it would become releasable only once every subject had passed
    independently, and there would be nothing for a snapshot to be frozen
    against. A student-scoped one would make a principal approve forty-five
    times to release a class.
    """

    # Both tenant-local, so both are real foreign keys with real integrity —
    # the note `gradebook.Assessment` and `academics.ClassPlacement` carry.
    class_group = models.ForeignKey(
        "academics.ClassGroup", related_name="result_sheets", on_delete=models.PROTECT
    )
    term = models.ForeignKey(
        "academics.Term", related_name="result_sheets", on_delete=models.PROTECT
    )

    #: Where the results have got to. Guarded in the database by the trigger in
    #: migration 0003, which refuses any UPDATE moving this off `released` — the
    #: log's `nothing_moves_out_of_released` guards the audit, and this guards
    #: the fact the audit is about. See the module docstring for why the log
    #: constraint alone left a released sheet revertible with no trace.
    state = models.CharField(
        max_length=16, choices=SheetState, default=SheetState.DRAFT
    )

    #: How many times this sheet has been sent back. Not history — the history
    #: is in the log — but the number each log row is stamped with, which is
    #: what makes the same-signatory index correct across a resubmission.
    cycle = models.PositiveIntegerField(default=0)

    #: The grade bands and the tie rule this class was approved under, so that a
    #: later change of either never reaches it (`results.rules`). **Written by the
    #: database and by nothing else**: the trigger in migration 0045 copies them in
    #: when the sheet becomes `approved`, refuses every later change, and takes them
    #: out only for a send-back whose transition row is already written.
    #:
    #: `[{"minimum": "75.00", "letter": "A1", "remark": "Excellent"}, ...]`, highest
    #: first. Null, and "", on a sheet that is not approved: it reads the live settings.
    grade_bands = models.JSONField(null=True, blank=True, editable=False)
    tie_rule = models.CharField(
        max_length=16, choices=TieRule, blank=True, default="", db_default="", editable=False
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["term", "class_group"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(state__in=["approved", "released"], grade_bands__isnull=False)
                    & Q(tie_rule__in=["follows_on", "skipped"])
                )
                | (
                    Q(state__in=["draft", "submitted", "checked"], grade_bands__isnull=True)
                    & Q(tie_rule="")
                ),
                name="a_sheet_keeps_its_rules_from_approval",
            ),
            # One chain per class per term. Two sheets for one class would mean
            # two answers to "have this term's results been released?", and the
            # snapshot frozen at release would have two things to be frozen
            # from.
            models.UniqueConstraint(
                fields=["class_group", "term"], name="one_result_sheet_per_class_term"
            ),
        ]

    def __str__(self):
        return f"{self.class_group} — {self.term} ({self.get_state_display()})"

    @property
    def is_released(self) -> bool:
        return self.state == SheetState.RELEASED


class ResultSheetTransition(models.Model):
    """One recorded step. Written once, never changed, never deleted.

    Carries `from_state` as well as `to_state` even though the previous row's
    `to_state` implies it. That redundancy is on purpose: it is what lets
    `nothing_moves_out_of_released` be a check constraint on *this row* rather
    than a rule that has to walk the log, and a constraint that needs no context
    is one no future query can get wrong.
    """

    sheet = models.ForeignKey(
        ResultSheet,
        related_name="transitions",
        # PROTECT, not CASCADE. A sheet with an approval history is not a row
        # anybody should be able to delete out from under its own audit — and a
        # cascade would do it silently, which is the failure this table exists
        # to prevent.
        on_delete=models.PROTECT,
    )

    from_state = models.CharField(max_length=16, choices=SheetState)
    to_state = models.CharField(max_length=16, choices=SheetState)

    #: The sheet's cycle when this happened. See the module docstring.
    cycle = models.PositiveIntegerField()

    # A bare id, not a ForeignKey, pointing at the actor's `accounts.User` in
    # the public schema — the policy docs/tenancy.md settles and `Score` and
    # `ClassPlacement` already follow: `on_delete` resolves against whichever
    # schema the connection is on, so a key across the boundary neither
    # protects nor cascades correctly.
    #
    # Not nullable, unlike `Score.recorded_by_id`. A mark can arrive from an
    # import with nobody behind it; an approval cannot. The entire value of this
    # table is that every step names the person who took it.
    actor_id = models.PositiveBigIntegerField(db_index=True)

    #: Why, in the actor's own words. Required on a send-back and optional
    #: elsewhere — a refusal that does not say what is wrong sends the teacher
    #: back to a sheet of forty-five scores with no idea which one to look at.
    reason = models.TextField(blank=True)

    #: How many papers the class still had unmarked when this step was taken
    #: (`results.unmarked`), counted under the sheet's lock. Above nought means
    #: the signatory was shown that number and went on anyway, and this row is
    #: the record that they did. Null on a send-back and a release, which count
    #: nothing, and on every row written before the count existed. Audit
    #: finding F-05.
    unmarked_papers = models.PositiveIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # `sheet_id`, not `sheet`. Ordering by the *relation* makes Django sort
        # by `ResultSheet.Meta.ordering`, which itself sorts by two more
        # relations — so `history()` and the same-signatory lookup both compiled
        # to a four-table join sorted by the term's session and the class's
        # level. Neither query wants that, and one of them runs inside the row
        # lock, where every joined table lengthens the hold.
        #
        # It also made `history()`'s "oldest first" true only by accident: the
        # leading sort keys were the term and class, constant only because the
        # query happens to be single-sheet. On local columns it is true because
        # it is what the ordering says.
        ordering = ["sheet_id", "created_at", "pk"]
        constraints = [
            # **Release is terminal**, as a rule Postgres holds. Task 8's
            # revision does not violate this: a revision makes a new version
            # rather than moving this one out of `released`.
            models.CheckConstraint(
                condition=~Q(from_state=SheetState.RELEASED),
                name="nothing_moves_out_of_released",
            ),
            # **The same person may not sign twice in one pass through the
            # chain.** The application refuses this first, with a sentence
            # naming what they already did; this is what holds when the refusal
            # is bypassed, and what holds under concurrency where two requests
            # can both read "they have not signed yet".
            #
            # Scoped to `ADVANCING_STATES` — see that constant for why a
            # send-back and a release are deliberately not signatures.
            models.UniqueConstraint(
                fields=["sheet", "cycle", "actor_id"],
                condition=Q(to_state__in=sorted(ADVANCING_STATES)),
                name="one_signature_per_person_per_review_cycle",
            ),
            # One arrival at each state per pass. The backstop for two people
            # approving at the same instant: `select_for_update()` serialises
            # them, and this is what would refuse the second even if it did not.
            models.UniqueConstraint(
                fields=["sheet", "cycle", "to_state"],
                name="one_transition_to_each_state_per_cycle",
            ),
            # There is deliberately no `Meta.indexes` entry for
            # `(sheet, cycle)`. The two unique constraints above already build
            # btrees led by exactly those columns, so an explicit one answers no
            # query they cannot — it is a third index per tenant schema, one per
            # school on the platform, maintained on every insert for nothing.
            # A send-back must say why. Enforced here rather than in a form,
            # because the import and the shell session that skip the service
            # are exactly the callers most likely to leave it blank.
            #
            # The test is "contains a non-whitespace character", not "is not the
            # empty string". `send_back()` compares `reason.strip()`, so a
            # reason of three spaces is refused by the service and — under the
            # first spelling of this constraint, `~Q(reason="")` — accepted by
            # the database. That is the worst of the two: the gap is exactly the
            # caller the constraint exists for, and what reaches the teacher is
            # a send-back whose reason renders blank, which is the failure the
            # rule was written to prevent. The two layers now refuse the same
            # inputs.
            models.CheckConstraint(
                condition=~Q(to_state=SheetState.DRAFT) | Q(reason__regex=r"\S"),
                name="a_send_back_says_why",
            ),
        ]

    def __str__(self):
        return (
            f"{self.sheet_id}: {self.from_state} -> {self.to_state} "
            f"by {self.actor_id}"
        )

    def save(self, *args, **kwargs):
        """Refuse to rewrite a row that already exists.

        The trigger installed by migration 0002 is the rule that actually
        holds; this is the one that produces a readable error before Postgres
        produces a less readable one. Both exist on purpose — the same split
        `fees.FeeLedgerEntry` makes, for the same reason.
        """
        if self.pk is not None and not self._state.adding:
            raise TransitionsAreAppendOnly(
                f"Transition {self.pk} has already been recorded and cannot be "
                f"changed. Record the next step instead. An approval history "
                f"that can be edited is not an approval history."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TransitionsAreAppendOnly(
            f"Transition {self.pk} cannot be deleted. The chain has to keep "
            f"saying what it said."
        )


class TraitGroup(models.TextChoices):
    """The two halves of the conduct section, stored and rendered separately.

    A school may print one, both or neither. They are separate settings rather
    than one because they are separate sections on a real card, with separate
    headings, and a school that prints "Affective Domain" and not "Psychomotor
    Domain" is the ordinary case rather than an edge one.

    Declaration order is the order the sections print in. Not the alphabetical
    order of the stored values, which happens to agree today and would stop
    agreeing the first time a third group is added.
    """

    AFFECTIVE = "affective", "Affective (conduct)"
    PSYCHOMOTOR = "psychomotor", "Psychomotor (skills)"


#: The scale, which is 1-5 for every school. Only the *labels* are
#: configurable — see `RatingScalePoint`. The range is fixed because it is what
#: the stored integer means: a school that moved to 1-10 would silently
#: reinterpret every rating already recorded, including released ones.
LOWEST_RATING = 1
HIGHEST_RATING = 5


class CardTemplate(models.TextChoices):
    """Which report card this school prints, and what it was set up with.

    `STANDARD` is the One Blue card every school has had. `OGUN` is the Ogun
    State MOEST/OGSERA report sheet (`docs/ogun-template.md`): choosing it
    applies that sheet's assessments, traits and scale once
    (`results.ogun.apply_presets()`), and the card prints in its layout.
    """

    STANDARD = "standard", "Standard"
    OGUN = "ogun", "Ogun State"
    #: The Oyo State Ministry's sheet (`docs/oyo-template.md`): six CA parts of
    #: 10, halved to a CA out of 30, and an exam out of 70. Its arithmetic lives
    #: on the papers (`gradebook.Assessment.weight`), so a term keeps the scheme
    #: its marks were entered under (`TermScheme`).
    OYO = "oyo", "Oyo State"


class ReportCardSettings(models.Model):
    """Which optional sections this school prints. One row per schema.

    **Both default to off**, and that is the load-bearing default. The affective
    and psychomotor sections are standard on many Nigerian report cards and
    absent from plenty of others, so a school that has never heard of this
    feature must see no trace of it: no section, no heading, and no placeholder
    where one would go.

    "Off" therefore means *absent*, not *blank*. `ratings.card_sections()`
    returns no section at all for a group that is off, rather than a section
    with no rows — a distinction that only shows up in the rendered card, which
    is exactly where it matters.

    ## The fee gate is here too, and it is not a trait group

    `withhold_for_fees_enabled` and `withholding_contact` sit **outside
    `FIELD_FOR`**. That map is a trait-group-indexed API — `enabled(group)`
    refuses a group it does not know — and neither column is a trait group;
    `enabled("withhold_for_fees")` must not become a thing.

    They are here rather than in a third settings singleton beside this table
    and `SessionSettings` because withholding is a property of *how this school
    handles report cards*, which is what this table is. `SessionSettings` earned
    its own row by owning an arithmetic, not because settings split by subject,
    and one boolean plus one string does not earn a table. A third singleton
    would be a third place to look for "how does this school behave".
    """

    #: Pinned to 1 so "the settings" is one row and not a table somebody appends
    #: a second opinion to. Seeded by migration for every school; `load()`
    #: falls back to an unsaved default rather than writing on a read path.
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)

    affective_enabled = models.BooleanField(
        default=False,
        help_text="Print the affective (conduct) section on report cards.",
    )
    psychomotor_enabled = models.BooleanField(
        default=False,
        help_text="Print the psychomotor (skills) section on report cards.",
    )

    #: Does this school hold a released card back from a family over fees?
    #:
    #: **Off by default, and that default is load-bearing** for the same reason
    #: both trait sections default to off: a school that has never heard of this
    #: feature must see no trace of it. Without it, every existing school
    #: acquires a fee gate on the day this ships.
    #:
    #: It gates whether `WithholdingDecision` rows are *consulted*, not whether
    #: they exist — see `results.withholding.is_withheld()`. Turning it off
    #: serves every card immediately without walking back four hundred rows, and
    #: turning it back on restores the state rather than having lost it.
    withhold_for_fees_enabled = models.BooleanField(
        default=False,
        help_text="Hold a released card back from the family while fees are owed.",
    )

    #: Who a family should contact about a card being held. **Plain free text**,
    #: holding what the school would say on the phone — "Call the bursar's
    #: office on 0803 …".
    #:
    #: Required whenever the switch above is on, and by the constraint below
    #: rather than by a form validator: a validator is a promise kept by one
    #: code path, and the admin, a shell, a data migration and a test fixture
    #: are four others. `schools.School` has no contact fields at all, so
    #: without this the 403 in `results.card_api` would promise a family
    #: somebody to call that the platform cannot name. A school that enables
    #: withholding without saying who to call has built a dead end.
    withholding_contact = models.CharField(
        max_length=255,
        blank=True,
        help_text="Who a family should contact about a held card. Required to hold one.",
    )

    #: The school's crest, as the card prints it: a PNG, square, re-encoded by
    #: `results.look.set_crest_as()` from whatever was uploaded. Null until a
    #: school sets one, and the card then prints the school's initials.
    #:
    #: **In this schema, and nowhere else.** A crest is one school's, so it is
    #: kept where only that school's connection can read it: there is no file
    #: path a second school could be handed, and no shared store to get wrong.
    crest = models.BinaryField(null=True, blank=True)

    #: The one colour the card is allowed: its header band and its rules. Body
    #: text stays dark ink, for the cheap printer most cards come off.
    #: `results.look` refuses a colour too light to carry white text.
    colour = models.CharField(max_length=7, default="#143D8C")

    #: `show_position`, for primary classes: off until the school asks for it
    #: (`docs/sections.md`). `show_position` itself is the secondary classes'.
    show_position_primary = models.BooleanField(default=False)

    #: Which card this school prints. Standard for every school that has not
    #: chosen; `results.ogun.set_template_as()` is the one writer.
    template = models.CharField(
        max_length=16, choices=CardTemplate, default=CardTemplate.STANDARD
    )

    #: Does the card print the child's position in class? **Off by default**,
    #: for the reason the trait sections are: a school that has never asked
    #: for it sees no trace of it, which is the card as it has always been.
    #: Choosing the Ogun State card turns it on (`results.ogun`); a school may
    #: turn it off again. Read at release and frozen onto each card as
    #: `ReleasedCard.position_printed`, so switching it later never changes a
    #: card that has gone home.
    show_position = models.BooleanField(default=False)

    #: What position follows a tie, in every position this school is shown.
    #: "Follows on" is what every school had before it could choose. Read for a
    #: class that is not approved yet; an approved one has its own copy
    #: (`ResultSheet.tie_rule`, `results.rules`). `grades.set_tie_rule_as()` writes it.
    tie_rule = models.CharField(
        max_length=16, choices=TieRule, default=TieRule.FOLLOWS_ON, db_default=TieRule.FOLLOWS_ON.value
    )

    #: Does the Ogun State card open with "Ogun State Government / Ministry of
    #: Education, Science and Technology"? **Off by default**, and choosing the
    #: Ogun template leaves it off: a private school's card is its own, and
    #: leads with its name, crest, LGA and code. A school whose sheet goes out
    #: under the ministry's name turns it on. The Standard card never prints it.
    show_ministry = models.BooleanField(default=False)

    #: Oyo State template: does the Attendance part come from the register?
    #: **Off by default.** When on, a subject teacher can fill a class's
    #: Attendance marks with days present / days opened x 10, rounded half up to
    #: a whole mark (`gradebook.attendance_fill`); each mark stays editable until
    #: the class is approved.
    fill_attendance_from_register = models.BooleanField(default=False, db_default=False)

    #: The school's Ministry approval number, printed in the head of the Oyo
    #: State sheet. Optional; blank prints nothing.
    ministry_approval_no = models.CharField(max_length=40, blank=True, default="", db_default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    #: Which column holds which group's switch. A map rather than
    #: `getattr(self, f"{group}_enabled")`, because a string built at runtime is
    #: a column name nothing checks: a group renamed in `TraitGroup` would go on
    #: reading a field that no longer exists, and the first sign of it would be
    #: an `AttributeError` on somebody's report card. Here the pair is written
    #: down, and `enabled()` refuses a group it does not know.
    FIELD_FOR = {
        TraitGroup.AFFECTIVE.value: "affective_enabled",
        TraitGroup.PSYCHOMOTOR.value: "psychomotor_enabled",
    }

    class Meta:
        verbose_name_plural = "report card settings"
        constraints = [
            models.CheckConstraint(
                condition=Q(id=1), name="one_report_card_settings_row"
            ),
            # The switch cannot be on without somebody to call. Stated as a
            # database rule because the promise it keeps is made to a parent
            # reading a 403, and every path that can turn the switch on has to
            # keep it — not only the one that goes through a form.
            models.CheckConstraint(
                condition=(
                    ~Q(withhold_for_fees_enabled=True)
                    | Q(withholding_contact__regex=r"\S")
                ),
                name="a_withholding_school_names_who_to_call",
            ),
            # Six hex digits, upper case: the one spelling `results.look`
            # writes, so two schools' identical colours compare equal.
            models.CheckConstraint(
                condition=Q(colour__regex=r"^#[0-9A-F]{6}$"),
                name="a_card_colour_is_six_hex_digits",
            ),
            models.CheckConstraint(
                condition=Q(template__in=["standard", "ogun", "oyo"]),
                name="a_card_template_is_one_this_prints",
            ),
            models.CheckConstraint(
                condition=Q(tie_rule__in=["follows_on", "skipped"]),
                name="a_tie_rule_is_one_this_reckons",
            ),
        ]

    def __str__(self):
        printed = [
            TraitGroup(group).label
            for group, field in self.FIELD_FOR.items()
            if getattr(self, field)
        ]
        return f"Report card sections: {', '.join(printed) or 'none'}"

    def enabled(self, group) -> bool:
        """Does this school print this group's section?"""
        field = self.FIELD_FOR.get(TraitGroup(group).value)
        if field is None:  # pragma: no cover - unreachable while FIELD_FOR is total
            raise KeyError(f"No settings column for trait group {group!r}.")
        return getattr(self, field)


class TermScheme(models.Model):
    """The report card scheme a term's marks were entered under. One row per term at most.

    `docs/oyo-template.md`. A school chooses its template for itself
    (`ReportCardSettings.template`), and **the choice reaches only terms with no
    marks in them yet**: a term that already has marks keeps the scheme they were
    entered under, because the Oyo scheme halves the CA and the others do not, and a
    total entered under one cannot be read under the other.

    Written by `results.oyo.pin_terms()`, from `results.ogun.set_template_as()`,
    when a choice involves the Oyo sheet: every term with marks and no row is pinned to the scheme it had, and
    every term without marks follows the new choice. A term with no row follows
    the school's template, which is every term at every school that has never
    chosen the Oyo sheet, so the Standard and Ogun cards are unchanged.

    **The database holds it.** A trigger (`results/0043`) refuses an UPDATE that
    moves the scheme, and a DELETE, while the term has a mark.
    """

    term = models.OneToOneField(
        "academics.Term", related_name="scheme", on_delete=models.PROTECT
    )
    scheme = models.CharField(max_length=16, choices=CardTemplate)
    set_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    set_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(scheme__in=["standard", "ogun", "oyo"]),
                name="a_term_scheme_is_one_this_prints",
            ),
        ]

    def __str__(self):
        return f"{self.term_id}: {self.scheme}"


class TraitQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(is_hidden=False)

    def in_group(self, group):
        return self.filter(group=group)


class Trait(models.Model):
    """One line of the conduct section: "Punctuality", "Handwriting".

    **Rows, not choices**, and that is the requirement rather than a preference:
    adding, hiding or reordering a trait must not require a migration. A school
    that wants "Respect for school property" adds a row; a school that never
    grades handwriting hides one. Both are Tuesday-afternoon administration, and
    neither should need a deploy.

    Seeded with the list most Nigerian schools start from, per schema, by
    migration. A seed is a starting point and not a promise: every seeded row is
    editable and hideable, and nothing in the code names one.
    """

    group = models.CharField(max_length=16, choices=TraitGroup)

    name = models.CharField(max_length=64)

    #: Where it prints, smallest first. **Explicit, never alphabetical** — the
    #: order on a report card is the school's own and carries meaning, and
    #: "Attentiveness in class" is not meant to lead the section merely because
    #: A sorts first.
    #:
    #: Deliberately **not** unique per group. A unique `(group, position)` reads
    #: tidier and makes the ordinary edit — swap two traits round — impossible
    #: without a temporary value or a deferred constraint, which is how
    #: reordering code ends up with a hole in the middle of it. Duplicates are
    #: therefore legal and `Meta.ordering` breaks the tie deterministically, so
    #: two traits sharing a position still print in the same order every time.
    position = models.PositiveSmallIntegerField(default=0)

    #: Hidden, not deleted. A trait that has ever been rated is named by those
    #: ratings and by every released card that carried it, so removing the row
    #: is not available — `TraitRating.trait` and `ReleasedTraitRating.trait`
    #: are both PROTECT. Hiding takes it off next term's sheet and leaves every
    #: card that already printed it alone.
    is_hidden = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TraitQuerySet.as_manager()

    class Meta:
        # `id` last, so the order is total. Without it two traits sharing a
        # position and a name — which the constraints below do allow across
        # groups — could swap places between two renders of the same card.
        ordering = ["group", "position", "name", "id"]
        constraints = [
            # Per group, not per school: "Attendance" is a reasonable affective
            # trait and nothing stops a school also wanting it as a psychomotor
            # one. Two rows with one name *inside* one group are the real
            # problem — the section prints the same line twice and a teacher has
            # two boxes to tick for one judgement.
            models.UniqueConstraint(
                fields=["group", "name"], name="uniq_trait_name_per_group"
            ),
            models.CheckConstraint(
                condition=Q(name__regex=r"\S"), name="a_trait_has_a_name"
            ),
        ]

    def __str__(self):
        return self.name


class RatingScalePoint(models.Model):
    """What each of the five numbers is called. Editable; the numbers are not.

    A school prints "5 — Excellent" in the key at the foot of the card, and
    "Excellent" is the school's word: some say "Very Good" where others say
    "Good", and a few use "Exemplary". So the label is a row.

    The **value** is not configurable, and the difference matters. The integer
    is what `TraitRating.score` stores, so changing what 1-5 means would
    reinterpret every rating already recorded, including the ones on cards that
    have gone home. A school wanting a 1-10 scale is asking for a different
    scale, not a relabelled one, and that is a change to make deliberately.
    """

    value = models.PositiveSmallIntegerField(unique=True)
    label = models.CharField(max_length=32)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # Highest first: the key on a report card reads 5 down to 1.
        ordering = ["-value"]
        constraints = [
            models.CheckConstraint(
                condition=Q(value__gte=LOWEST_RATING, value__lte=HIGHEST_RATING),
                name="a_scale_point_is_within_the_scale",
            ),
            # Non-whitespace, not merely non-empty — `a_send_back_says_why` in
            # this same app records why the two are different rules, and a label
            # of three spaces renders as a blank key entry.
            models.CheckConstraint(
                condition=Q(label__regex=r"\S"), name="a_scale_point_has_a_label"
            ),
        ]

    def __str__(self):
        return f"{self.value} — {self.label}"


class TraitRatingQuerySet(models.QuerySet):
    def for_student(self, membership_id, term):
        return self.filter(term=term, student_membership_id=membership_id)

    def for_students(self, membership_ids, term):
        return self.filter(term=term, student_membership_id__in=membership_ids)


class TraitRating(models.Model):
    """One class teacher's judgement of one child on one trait, this term.

    **Keyed on (term, student, trait) — the class group is not stored**, and
    that is the decision this table turns on. The spec says a rating is per
    (student, class group, term), and it is: a child sits in exactly one group
    per term, by `academics.ClassPlacement`'s
    `one_class_placement_per_student_per_term`. Storing the group as well would
    be storing a *second* answer to a question the placement already answers,
    and the two disagree the moment a child moves arms in January — the rating
    would stay pinned to JSS 1A while the child, the sheet and the report card
    all moved to JSS 1B, so the new class teacher could neither see the old
    rating nor replace it, and the card would print nothing.

    So the group is derived, on the same reasoning `positions.roster_ids()`
    derives a roster rather than caching one.

    **No row means not rated**, exactly as `gradebook.Score` means it: there is
    no null score and clearing a rating deletes the row. A nullable score would
    let a row mean "not rated yet", which is the conflation that makes a card
    print a blank where a teacher believes they entered something.
    """

    term = models.ForeignKey(
        "academics.Term", related_name="trait_ratings", on_delete=models.PROTECT
    )

    #: PROTECT, so a trait that has been rated cannot be deleted out from under
    #: its ratings. Hiding is what a school wants and what the field above is
    #: for; deleting would take the evidence with it.
    trait = models.ForeignKey(Trait, related_name="ratings", on_delete=models.PROTECT)

    # A bare id into the shared membership table — docs/tenancy.md's policy, and
    # the fifth table to follow it. `ratings.rate()` checks the id names a
    # student of *this* school before anything is written; see
    # `accounts.students.why_not_a_student_here()`.
    student_membership_id = models.PositiveBigIntegerField(db_index=True)

    #: 1-5. The range is checked here as well as against `RatingScalePoint`,
    #: and the two are not the same check: a school can delete or relabel a
    #: scale point, and a rating whose label had gone missing would still have
    #: to be a number between one and five.
    score = models.PositiveSmallIntegerField()

    # Bare ids again. Nullable for the reason `Score.recorded_by_id` is: a
    # rating can arrive from an import of last year's cards with nobody behind
    # it, and naming a fictional rater is worse than naming none.
    #
    # Two columns because they answer two questions, and `rate()` keeps them
    # apart the way `gradebook.services` does: `rated_by_id` is written once, at
    # the insert, and names the teacher whose judgement this is; `updated_by_id`
    # moves on every correction. Stamped on both by the same value the first
    # time, which is why only a later correction tells them apart.
    #
    # **These hold `User` ids, not `Membership` ids** — `rate_as()` stamps the
    # actor, and the actor is a user. The column above holds a membership id,
    # and both are small dense integers, so a screen resolving the wrong one
    # would confidently name an unrelated person rather than fail.
    # `ResultSheetTransition.actor_id` is a user id for the same reason.
    rated_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    updated_by_id = models.PositiveBigIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TraitRatingQuerySet.as_manager()

    class Meta:
        ordering = ["term_id", "student_membership_id", "trait_id"]
        # There is deliberately no `Meta.indexes` entry for
        # `(term, student_membership_id)` — the card read. The unique constraint
        # below builds a btree led by exactly those two columns, so a declared
        # index answers no query it cannot and is a second index per tenant
        # schema, one per school on the platform, maintained on every insert for
        # nothing. `ResultSheetTransition.Meta` in this file made the same call
        # first; this one was written before that note was read.
        constraints = [
            models.UniqueConstraint(
                fields=["term", "student_membership_id", "trait"],
                name="one_rating_per_student_per_trait_per_term",
            ),
            models.CheckConstraint(
                condition=Q(score__gte=LOWEST_RATING, score__lte=HIGHEST_RATING),
                name="a_rating_is_within_the_scale",
            ),
        ]

    def __str__(self):
        return f"membership {self.student_membership_id}: {self.trait_id} = {self.score}"


class RatingsAreFrozenAtRelease(Exception):
    """Something tried to edit or delete a rating a parent is already holding."""


class ReleasedTraitRating(models.Model):
    """The conduct section of one child's card, as it read at the moment of release.

    This is the half of the freeze that task 4 owns. Task 3 freezes the scores,
    the averages and the attendance; the shape here is meant to be extended
    alongside, not replaced — one table per thing frozen, all hung off the
    `ResultSheet` whose release wrote them.

    ## Why a copy, when every field is a join away

    Because every one of those joins goes through a row a school may edit next
    term, and the requirement is the opposite of that: **a released card does
    not change.** Four separate edits would otherwise rewrite a card that has
    already gone home —

    | the school does this | the released card would have |
    | --- | --- |
    | renames "Neatness" to "Tidiness" | a line it never printed |
    | hides "Honesty" | one line fewer |
    | reorders the section | the same lines in a different order |
    | relabels 4 from "Very Good" to "Good" | a worse judgement than the teacher gave |

    None of those are misuse. They are a school tidying its own configuration,
    and every one of them silently reaches backwards through a join into a term
    that is closed. So the name, the position, the score and the label of the
    score are all **copied** here at release, and a released card is rendered
    from this table and nothing else.

    `trait` stays as a real foreign key even though its name is copied, because
    it is in the same schema and PROTECT is the right answer: a trait that has
    been printed on a released card is not a row anybody may delete. The copy is
    what the card renders; the key is provenance, and answers "which trait is
    this line, today" for a school comparing two terms.

    ## One row per (child, trait), including the traits nobody rated

    A row is written for **every visible trait of every enabled group**, rated
    or not, because the frozen thing is the *section* and not merely the marks
    in it. "Which traits existed and in what order" is the part a later edit
    would otherwise rewrite, and it has to be recorded even where the answer is
    a blank line.

    That repeats the trait list once per child — around five hundred short rows
    for a class of forty-five with eleven traits. The alternative, a per-sheet
    list joined to per-child scores, saves those rows and buys a second table
    that can disagree with the first. One table means a released card is exactly
    "these rows, in this order", which is a property that can be looked at.

    ## Append-only

    Enforced the two ways `ResultSheetTransition` and `fees.FeeLedgerEntry` are:
    `save()` and `delete()` refuse, which is the error a developer sees, and a
    trigger refuses, which is the error the import and the `psql` session run
    into. A frozen card that can be edited is not frozen.
    """

    sheet = models.ForeignKey(
        ResultSheet,
        related_name="released_trait_ratings",
        # PROTECT for the reason `ResultSheetTransition.sheet` is PROTECT: a
        # sheet whose release froze a card is not a row to delete from under it.
        on_delete=models.PROTECT,
    )

    student_membership_id = models.PositiveBigIntegerField(db_index=True)

    trait = models.ForeignKey(
        Trait, related_name="released_ratings", on_delete=models.PROTECT
    )

    #: Copied. See the docstring — these four are the card.
    group = models.CharField(max_length=16, choices=TraitGroup)
    trait_name = models.CharField(max_length=64)
    position = models.PositiveSmallIntegerField()

    #: Null where the trait existed and nobody rated it: the line printed blank,
    #: and the frozen card has to print it blank again. This is the one place a
    #: null score is right, and it is right for the opposite reason to
    #: `TraitRating`'s — there, no row means unrated; here, the row *is* the
    #: record that the line existed.
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    score_label = models.CharField(max_length=32, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    #: **Every frozen row hangs off the card it was frozen for.** Added by task
    #: 3 and backfilled by migration `0017`. Before it there were four ways to
    #: ask "did a card go home for this child?" — this table, two others, and a
    #: placement join — and four answers to one question is the condition that
    #: produced issue #27's guard reading the child's *current* class. There is
    #: one answer now, and it is `ReleasedCard`.
    #:
    #: Nullable in `0016` and tightened to NOT NULL in `0017`, because the
    #: backfill has to run between the two. **Required from `0017` onwards.**
    card = models.ForeignKey(
        "ReleasedCard",
        related_name="trait_ratings",
        on_delete=models.PROTECT,
        # `db_index=False`: the unique constraint in `Meta` already leads with
        # this column, so Django's automatic index on the foreign key is a
        # second btree over the same answer — which is what
        # `NoIndexIsBuiltTwiceTests` refuses, and what it caught the moment this
        # table was re-keyed onto the card. Every read this index would serve —
        # a card's rows, and the `PROTECT` check asking whether any child
        # references a card — is served by that constraint's leading column.
        db_index=False,
    )

    class Meta:
        # Local columns, and total. The section order is decided by
        # `TraitGroup`'s declaration order in `ratings.card_sections()`, not by
        # sorting `group` as a string — which agrees today and would stop
        # agreeing the first time a group is added whose value sorts wrong.
        ordering = ["sheet_id", "student_membership_id", "position", "trait_name", "id"]
        # No declared index, for the reason `TraitRating.Meta` gives: the unique
        # constraint below is already a btree on `(card, trait)`, and the card
        # read — every frozen line of one card — is its leading column. It used
        # to lead with `(sheet, student_membership_id)`, which stopped being
        # either correct or sufficient when task 8 made a second version of a
        # card possible; see the constraint. `freeze_for_release()` bulk-inserts
        # about five hundred rows per class per release, and each index is paid for on
        # every one of them.
        constraints = [
            models.UniqueConstraint(
                # **Keyed on the card, not on `(sheet, student)`.** Task 8:
                # a revision writes a second `ReleasedCard` for the same child
                # on the same sheet, and the old key refused its conduct
                # section outright. Nothing is weakened by the swap —
                # `one_card_per_student_per_release` already makes a card
                # unique per `(sheet, student, version)`, so "one row per trait
                # per card" still implies one per student per trait per
                # release. It only stops being blind to which version.
                fields=["card", "trait"],
                name="one_frozen_rating_per_card_per_trait",
            ),
            models.CheckConstraint(
                condition=Q(score__isnull=True)
                | Q(score__gte=LOWEST_RATING, score__lte=HIGHEST_RATING),
                name="a_frozen_rating_is_within_the_scale",
            ),
            # A score and its label travel together. A frozen row with a number
            # and no word for it would print a bare "4" in a column of words;
            # one with a word and no number is a label attached to nothing.
            models.CheckConstraint(
                condition=Q(score__isnull=True, score_label="")
                | (Q(score__isnull=False) & ~Q(score_label="")),
                name="a_frozen_rating_carries_its_label",
            ),
        ]

    def __str__(self):
        return f"{self.trait_name}: {self.score_label or '—'}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise RatingsAreFrozenAtRelease(
                f"Frozen rating {self.pk} is part of a card that has been "
                f"released. It cannot be changed. Correcting a released result "
                f"is a revision, which makes a new version and leaves this one "
                f"standing."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RatingsAreFrozenAtRelease(
            f"Frozen rating {self.pk} cannot be deleted. The card has to keep "
            f"saying what it said."
        )


class CommentAuthor(models.TextChoices):
    """The two people who sign a report card, and the order they print in.

    A Nigerian card carries the class teacher's remark and the principal's, one
    under the other, each labelled with whose it is. They are not two rows of
    one list: they are written by different people, refused to different
    people, and read as two different judgements — the teacher's about the term
    they taught, the principal's about the card as a whole.

    Declaration order is print order. Not the alphabetical order of the stored
    values, which agrees today and would stop agreeing the first time a third
    signatory is added.
    """

    CLASS_TEACHER = "class_teacher", "Class teacher's remark"
    PRINCIPAL = "principal", "Principal's remark"


#: How long a remark may be. A limit rather than a `TextField`, because a report
#: card has a box of a fixed size on it and a remark that does not fit is a
#: layout problem discovered at print time. 250 characters is about three lines
#: in the space these cards leave.
#:
#: Published as a constant so the screen can count down against the same number
#: the database enforces. A form that says "250 characters" while the column
#: takes 200 is a truncation nobody sees until a parent reads half a sentence.
MAX_COMMENT_LENGTH = 250


class CommentPhraseQuerySet(models.QuerySet):
    def for_author(self, author):
        return self.filter(author=CommentAuthor(author).value)


class CommentPhrase(models.Model):
    """One canned remark a school offers, for one of the two signatories.

    "Clickable to insert, then edit": a teacher picks a phrase, it lands in the
    box, and they change it. So a phrase is a **starting point for typing**, not
    a value a comment refers to — which is why `ReportCardComment` keeps no
    foreign key back here and stores the text the teacher actually left. Editing
    or deleting a phrase therefore cannot reach a comment already written, let
    alone one on a card that has gone home. The release freeze guards the other
    direction: edits to the comment itself.

    **The two sets are separate, not one pool filtered.** `author` is mandatory
    and every read goes through `for_author()`; there is deliberately no
    accessor that returns both. A teacher choosing a remark must never be shown
    "Has performed creditably this term and should maintain the standard"
    written for a principal to sign, and the way to guarantee that is for the
    question "which phrases exist" to be unanswerable without saying whose.

    Unlike `Trait`, a phrase is **deleted rather than hidden**. Hiding exists
    there because ratings and released cards name the trait row, so removing it
    would take evidence with it. Nothing names a phrase — the text is copied at
    write time — so a school that no longer offers a remark can simply stop
    offering it.
    """

    author = models.CharField(max_length=16, choices=CommentAuthor)

    text = models.CharField(max_length=MAX_COMMENT_LENGTH)

    #: Where it sits in the list the screen shows. Explicit, and not unique per
    #: author, for `Trait.position`'s reasons: swapping two entries round must
    #: not need a temporary value, and `Meta.ordering` breaks the tie.
    position = models.PositiveSmallIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CommentPhraseQuerySet.as_manager()

    class Meta:
        # `id` last, so the order is total: two phrases sharing a position and a
        # text cannot swap places between two renders of the same list.
        ordering = ["author", "position", "text", "id"]
        constraints = [
            # Per author, not per school. The same sentence can reasonably be
            # offered to both signatories; two identical entries in *one* list
            # is the real problem, because the screen then shows the same line
            # twice and a teacher has two identical things to click.
            models.UniqueConstraint(
                fields=["author", "text"], name="uniq_comment_phrase_per_author"
            ),
            models.CheckConstraint(
                condition=Q(text__regex=r"\S"), name="a_comment_phrase_says_something"
            ),
        ]

    def __str__(self):
        return self.text


class ReportCardCommentQuerySet(models.QuerySet):
    def for_student(self, membership_id, term):
        return self.filter(term=term, student_membership_id=membership_id)

    def for_students(self, membership_ids, term):
        return self.filter(term=term, student_membership_id__in=membership_ids)


class ReportCardComment(models.Model):
    """One signatory's remark about one child, this term.

    Keyed on **(term, student, author)** and storing no class group, for
    `TraitRating`'s reasons: `academics.ClassPlacement` already holds exactly
    one answer per child per term, and a second copy strands the remark on the
    arm the child left in January.

    **No row means no remark**, and that is the whole of how "empty" is spelled.
    There is no blank body: `a_comment_says_something` refuses whitespace, and
    clearing a comment deletes the row. A card with no teacher's remark prints
    no teacher's remark — not a labelled box with nothing in it, which is what a
    nullable body would eventually render as.

    The two authors are written by two different people and neither may write
    the other's — `comments.write_as()` refuses — but they are one table because
    they are one thing: a remark about a child on a card, differing only in
    whose it is. Two tables would be the same four columns twice, and every
    read, freeze and card render would do its work twice to put them back
    together.
    """

    term = models.ForeignKey(
        "academics.Term", related_name="report_card_comments", on_delete=models.PROTECT
    )

    # A bare id into the shared membership table — docs/tenancy.md's policy.
    # `comments.write()` checks the id names a student of *this* school before
    # anything is written; see `accounts.students.why_not_a_student_here()`.
    student_membership_id = models.PositiveBigIntegerField()

    author = models.CharField(max_length=16, choices=CommentAuthor)

    #: What the teacher actually left, phrase-derived or typed from nothing.
    #: See `CommentPhrase` for why there is no key back to the phrase.
    body = models.CharField(max_length=MAX_COMMENT_LENGTH)

    # Bare ids again, nullable for `Score.recorded_by_id`'s reason: a comment
    # can arrive from an import of last year's cards with nobody behind it, and
    # naming a fictional author is worse than naming none.
    #
    # Two columns because they answer two questions. `written_by_id` is stamped
    # once, at the insert, and names whose remark this is; `updated_by_id` moves
    # on every correction. Stamped with the same value the first time, which is
    # why only a later correction tells them apart.
    #
    # **These hold `User` ids, not `Membership` ids** — `write_as()` stamps the
    # actor, and the actor is a user. The column above holds a membership id,
    # and both are small dense integers, so a screen resolving the wrong one
    # would confidently name an unrelated person rather than fail.
    # `TraitRating.rated_by_id` carries the same note, added after review read
    # this comment's ancestor as saying the opposite.
    written_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    updated_by_id = models.PositiveBigIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ReportCardCommentQuerySet.as_manager()

    class Meta:
        ordering = ["term_id", "student_membership_id", "author"]
        # No declared index. The card read — both remarks for one child this
        # term — is the leading pair of the unique constraint below, so a
        # declared one answers nothing extra and is a second btree per tenant
        # schema, per school, maintained on every write. `TraitRating.Meta` and
        # `ResultSheetTransition.Meta` make the same call, the second of them
        # after review caught the first.
        constraints = [
            models.UniqueConstraint(
                fields=["term", "student_membership_id", "author"],
                name="one_comment_per_author_per_student_per_term",
            ),
            # Non-whitespace, not merely non-empty — `a_send_back_says_why` in
            # this same app records why the two are different rules. A remark of
            # three spaces is a labelled empty box with extra steps.
            models.CheckConstraint(
                condition=Q(body__regex=r"\S"), name="a_comment_says_something"
            ),
        ]

    def __str__(self):
        return f"{CommentAuthor(self.author).label}: {self.body[:40]}"


class CommentsAreFrozenAtRelease(Exception):
    """Something tried to edit or delete a remark a parent is already holding."""


class ReleasedComment(models.Model):
    """The remarks on one child's card, as they read at the moment of release.

    The same half-of-the-snapshot `ReleasedTraitRating` is, and the same
    reasoning: a released card does not change, and every route back to the live
    row is a route a later edit can take. A teacher correcting a remark next
    term must not rewrite the sentence a parent read in March.

    **A child with no remark gets no row**, which is the difference from the
    frozen ratings. There, a row is written even for a trait nobody rated,
    because what is frozen is the *section* — which lines existed and in what
    order — and that survives only if it is recorded. Here there is no list to
    preserve: two authors, fixed in code, and an absent remark prints as absent.
    A row carrying an empty body would be the labelled empty box this design
    refuses everywhere else.

    Append-only, enforced the two ways `ResultSheetTransition`,
    `fees.FeeLedgerEntry` and `ReleasedTraitRating` are: `save()` and `delete()`
    refuse, which is the error a developer sees, and a trigger refuses, which is
    the error a `psql` session, an import or a bulk `.update()` runs into.
    """

    sheet = models.ForeignKey(
        ResultSheet,
        related_name="released_comments",
        # PROTECT for `ResultSheetTransition.sheet`'s reason: a sheet whose
        # release froze a card is not a row to delete from under it.
        on_delete=models.PROTECT,
    )

    student_membership_id = models.PositiveBigIntegerField()

    author = models.CharField(max_length=16, choices=CommentAuthor)

    body = models.CharField(max_length=MAX_COMMENT_LENGTH)

    created_at = models.DateTimeField(auto_now_add=True)

    #: **Every frozen row hangs off the card it was frozen for.** Added by task
    #: 3 and backfilled by migration `0017`. Before it there were four ways to
    #: ask "did a card go home for this child?" — this table, two others, and a
    #: placement join — and four answers to one question is the condition that
    #: produced issue #27's guard reading the child's *current* class. There is
    #: one answer now, and it is `ReleasedCard`.
    #:
    #: Nullable in `0016` and tightened to NOT NULL in `0017`, because the
    #: backfill has to run between the two. **Required from `0017` onwards.**
    card = models.ForeignKey(
        "ReleasedCard",
        related_name="comments",
        on_delete=models.PROTECT,
        # `db_index=False`: the unique constraint in `Meta` already leads with
        # this column, so Django's automatic index on the foreign key is a
        # second btree over the same answer — which is what
        # `NoIndexIsBuiltTwiceTests` refuses, and what it caught the moment this
        # table was re-keyed onto the card. Every read this index would serve —
        # a card's rows, and the `PROTECT` check asking whether any child
        # references a card — is served by that constraint's leading column.
        db_index=False,
    )

    class Meta:
        # Local columns, and total. Print order is `CommentAuthor`'s declaration
        # order, decided in `comments.card_comments()` rather than by sorting
        # the stored string — which agrees today and would stop agreeing the
        # first time a signatory is added whose value sorts wrong.
        ordering = ["sheet_id", "student_membership_id", "author", "id"]
        # No declared index, for the reason above: the unique constraint below
        # already leads with `card`, which is how a card's remarks are read.
        constraints = [
            models.UniqueConstraint(
                # Keyed on the card — see `ReleasedTraitRating`'s constraint
                # for the argument. One remark per signatory per *version*.
                fields=["card", "author"],
                name="one_frozen_comment_per_card_per_author",
            ),
            models.CheckConstraint(
                condition=Q(body__regex=r"\S"),
                name="a_frozen_comment_says_something",
            ),
        ]

    def __str__(self):
        return f"{CommentAuthor(self.author).label}: {self.body[:40]}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise CommentsAreFrozenAtRelease(
                f"Frozen comment {self.pk} is part of a card that has been "
                f"released. It cannot be changed. Correcting a released result "
                f"is a revision, which makes a new version and leaves this one "
                f"standing."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise CommentsAreFrozenAtRelease(
            f"Frozen comment {self.pk} cannot be deleted. The card has to keep "
            f"saying what it said."
        )


# ---------------------------------------------------------------------------
# The session: three terms, one average, and one decision about a child's year.
#
# Everything above this line is reckoned per *term*. A Nigerian report card's
# last line is not: it is the average of the year and what the school decided
# to do about it, and both are the school's own arithmetic rather than a
# universal one. See `docs/sessions.md`.
# ---------------------------------------------------------------------------


class SessionAveraging(models.TextChoices):
    """How a school reckons a session average out of its three terms.

    Both are real, and the choice decides promotions, so neither can be
    hardcoded. `EQUAL` is the default because it is the one a school that has
    never thought about it means.
    """

    EQUAL = "equal", "Straight mean of the terms sat"
    WEIGHTED = "weighted", "Weighted (for example 20/20/60)"


class TermAbsence(models.TextChoices):
    """Why a term contributed nothing to a session average.

    **The arithmetic does not branch on this and the reader does.** All three
    causes renormalise identically — an absent term is never a zero, because a
    zero invents a failing grade the child never earned and would drive a wrong
    promotion suggestion. What differs is what a member of staff should do
    about it:

    | cause | what it means | what staff do |
    | --- | --- | --- |
    | `NOT_ENROLLED` | the child was not here that term | nothing; a transfer |
    | `UNMARKED` | a card went home with no average on it: no subject was marked whole | nothing now; the card stands |
    | `NOT_RELEASED` | the child was in a class and the term's results never reached release | release the term |
    | `NO_TERM` | the school has no such term this session | create the term |

    `NOT_RELEASED` is audit finding G-02. A term counts towards the year only
    through the card that went home for it (`sessions._lines_for()`), so a term
    left in draft, or sent back and never finished, contributes nothing and
    says so here, whatever marks it holds.

    Collapsing them into a bare `None` would make a marking backlog look
    exactly like a mid-session transfer, which is the one thing a head of year
    reading a session sheet most needs to tell apart.

    **Never printed on a parent's card.** It is staff-only, the same rule
    position lives under: a parent reading "no marks were entered" is being
    shown the school's filing, not their child's year.
    """

    NOT_ENROLLED = "not_enrolled", "Not enrolled this term"
    UNMARKED = "unmarked", "Enrolled, but no marks were entered"
    NOT_RELEASED = "not_released", "Enrolled, but the term's results were not released"
    NO_TERM = "no_term", "The school has no such term this session"


class PromotionStatus(models.TextChoices):
    """What the school decided about a child's year.

    There is deliberately **no `UNDECIDED` member**. Undecided is the absence
    of a `PromotionDecision` row, not a value one can hold — the same way
    "not marked" is the absence of a `Score`. A stored `UNDECIDED` would be a
    default somebody could write by accident, and the whole point of the
    recorded/suggested split is that nothing writes a decision except a person.
    """

    PROMOTED = "promoted", "Promoted"
    ON_TRIAL = "on_trial", "Promoted on trial"
    REPEATED = "repeated", "Repeating the class"
    #: Finished the school's last class. The principal's decision like the
    #: others (audit finding G-04): end-of-session promotion ends a graduate's
    #: enrolment only when this is what was decided.
    GRADUATED = "graduated", "Graduated"
    #: Leaving the school, from any class. Promotion's "leaving".
    WITHDRAWN = "withdrawn", "Withdrawn"


#: The mark a session average has to reach for `PROMOTED` to be *suggested*.
#: Fifty is the common Nigerian default. It decides a suggestion and never a
#: decision — see `PromotionDecision`.
DEFAULT_PASS_MARK = Decimal("50.00")


def _a_term_is_present_or_explained(prefix):
    """One term's three columns agree, or the row is refused.

    An average, the weight actually applied to it, and a reason it is missing:
    exactly one of "present" and "explained" is true. A row with an average and
    an absence reason is two answers to one question; a row with neither is a
    term that vanished with no account of itself, which is precisely the state
    `TermAbsence` exists to prevent.

    Built by a function because it is the same constraint three times and the
    only thing that differs is which term. Written out longhand it is fifteen
    lines of near-identical `Q`, which is fifteen lines for a reviewer to
    diff by eye.
    """
    average, weight, absence = (
        f"{prefix}_average",
        f"{prefix}_weight_used",
        f"{prefix}_absence",
    )
    return models.CheckConstraint(
        condition=(
            Q(**{f"{average}__isnull": False, f"{weight}__isnull": False, absence: ""})
            | (
                Q(**{f"{average}__isnull": True, f"{weight}__isnull": True})
                & ~Q(**{absence: ""})
            )
        ),
        name=f"the_{prefix}_term_is_present_or_explained",
    )


def _the_term_carried_weight(prefix):
    """`prefix`'s applied weight is a number above nought. **NULL-safe.**

    `weight_used > 0` on its own is NULL for a term the child did not sit, and
    a CHECK whose condition evaluates to NULL *passes* — so the null test is
    not decoration. Without it, a session average with no weighting at all
    behind it, which is the one thing
    `a_session_average_has_a_term_behind_it` exists to refuse, would sail
    through on an unknown.
    """
    field = f"{prefix}_weight_used"
    return Q(**{f"{field}__isnull": False, f"{field}__gt": 0})


def _the_term_carried_nothing(prefix):
    """The exact complement of `_the_term_carried_weight()`: null, or nought.

    Written out rather than negating the other one, for the same NULL reason:
    `~Q(...)` over a nullable column is a three-valued expression that has to
    be read twice to be believed, and this is read by whoever is debugging a
    refused release.
    """
    field = f"{prefix}_weight_used"
    return Q(**{f"{field}__isnull": True}) | Q(**{field: 0})


class SessionSettings(models.Model):
    """How this school reckons a session. One row per schema.

    Two numbers that a school owns and the platform must not assume: how the
    three terms combine into a year's average, and the mark that average has to
    reach before promotion is *suggested*.

    ## The weights are null in `EQUAL` mode, not zero and not 33.33

    A straight mean of three terms is not expressible as three integers summing
    to 100, and 33.33/33.33/33.34 is not a straight mean — it is a weighting
    that quietly favours third term by a hundredth. So the mode is stored, and
    the weights are **absent** when it is `EQUAL`.

    Absent rather than left at their old values, because a stale 20/20/60
    sitting in a row whose mode says `EQUAL` is a field that lies to the next
    reader: it looks like configuration and is not read by anything. The same
    reasoning as `TraitRating` having no row for an unrated child.

    ## Sum to a hundred, in the database

    A weighting that sums to 90 is a school that typed one number wrong, and
    every session average it produces is wrong by a factor nobody would notice
    — the numbers all still look like percentages. `weights_sum_to_one_hundred`
    refuses it, so an import and a `psql` session are refused too.

    Note this is the *configured* weighting. What actually produced any given
    average is the **renormalised** one, which depends on which terms the child
    sat, and is recorded per child on `ReleasedSessionResult`.
    """

    #: Pinned to 1 for `ReportCardSettings`' reason: "the settings" is one row,
    #: not a table somebody appends a second opinion to.
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)

    averaging = models.CharField(
        max_length=16,
        choices=SessionAveraging,
        default=SessionAveraging.EQUAL,
        help_text="How the three terms combine into a session average.",
    )

    #: All three null in `EQUAL` mode, all three set and summing to 100 in
    #: `WEIGHTED`. Enforced below; there is no half-configured weighting.
    first_weight = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    second_weight = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    third_weight = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    pass_mark = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=DEFAULT_PASS_MARK,
        help_text=(
            "The session average at which promotion is suggested. A suggestion "
            "only — the decision is a person's."
        ),
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "session settings"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="one_session_settings_row"),
            models.CheckConstraint(
                condition=Q(pass_mark__gte=0) & Q(pass_mark__lte=100),
                name="a_pass_mark_is_a_percentage",
            ),
            # `EQUAL` carries no weights; `WEIGHTED` carries three that sum to
            # a hundred. The arithmetic is expressed against `first_weight`
            # rather than as a three-way sum because a CHECK comparing a column
            # to an expression of the other two is one Postgres can evaluate
            # per row with no function call.
            models.CheckConstraint(
                condition=(
                    Q(
                        averaging=SessionAveraging.EQUAL,
                        first_weight__isnull=True,
                        second_weight__isnull=True,
                        third_weight__isnull=True,
                    )
                    | (
                        Q(averaging=SessionAveraging.WEIGHTED)
                        & Q(
                            first_weight__isnull=False,
                            second_weight__isnull=False,
                            third_weight__isnull=False,
                        )
                        & Q(
                            first_weight=Value(Decimal(100))
                            - F("second_weight")
                            - F("third_weight")
                        )
                    )
                ),
                name="weights_sum_to_one_hundred",
            ),
        ]

    def __str__(self):
        if self.averaging == SessionAveraging.EQUAL:
            return f"Session average: straight mean, pass at {self.pass_mark}"
        return (
            f"Session average: {self.first_weight}/{self.second_weight}/"
            f"{self.third_weight}, pass at {self.pass_mark}"
        )


class SessionResultsAreFrozenAtRelease(Exception):
    """A frozen session line was edited or deleted. See `ReleasedSessionResult`."""


class ReleasedSessionResult(models.Model):
    """One child's year, as it read at the moment the third term went home.

    The session half of the freeze `ReleasedTraitRating` does for conduct and
    `ReleasedReportCardComment` does for remarks, written by
    `sessions.freeze_for_release()` inside the transaction that releases the
    **third** term's sheet. First and second term releases write nothing here:
    a session average is not a thing until the year it averages is over.

    ## Why a copy, when the terms are all still in the database

    Because a session average reaches backwards through two years of rows that
    a school may legitimately change:

    | the school does this | the session average would |
    | --- | --- |
    | switches from 20/20/60 to a straight mean | move, on every past session |
    | revises a first-term result (task 8) | move, after the card went home |
    | corrects a placement for a term long closed | gain or lose a whole term |

    None of those are misuse. Every one of them silently rewrites a number a
    parent is holding, and the last line of a report card is the one they read
    first. So the terms' averages, the weighting actually applied and the
    result are copied here, and a released session line is rendered from this
    row and nothing else.

    ## The weighting recorded is the one applied, not the one configured

    A child who sat two terms had the school's weights **renormalised** over the
    terms they actually sat, so `SessionSettings`' configured pair is not what
    produced this number and recording it would misdescribe the arithmetic.
    The `*_weight_used` columns hold what was applied, and they sum to a
    hundred across the present terms — except where the school weights every
    term this child sat at nothing, where they are all `0.00` and there is no
    session average to have weighted. See the columns below.

    They are the weighting **as applied, rounded to two places for reading**,
    and the average is not recomputed from them: it is calculated at full
    precision and rounded once, so a straight mean of three terms is a true
    third each rather than 33.33/33.33/33.34. Recomputing from the stored pair
    can therefore differ in the last penny, and that is the deliberate trade —
    a session average that decides promotions should be the exact mean, not the
    mean of three rounded weights. What the row is a record of is *the
    weighting*, which is what a school changing its mind next session must not
    be able to alter.

    ## An absent term says why

    Not merely that it is absent. `TermAbsence` has the argument; the short
    version is that a marking backlog and a mid-session transfer produce
    identical arithmetic and need opposite responses from staff.
    """

    sheet = models.ForeignKey(
        ResultSheet,
        related_name="released_session_results",
        # PROTECT, like every other frozen table here: the sheet whose release
        # wrote this row is not one to delete from under it.
        on_delete=models.PROTECT,
    )

    student_membership_id = models.PositiveBigIntegerField(db_index=True)

    #: Copied off the term rather than reached through `sheet.term.session`, so
    #: the row answers "which year is this?" without a join — and goes on
    #: answering it if a term is ever re-labelled.
    session = models.CharField(max_length=9)

    #: Each term's own overall average, as `positions.overall_percentages()`
    #: read it at release. Null exactly when the term contributed nothing, in
    #: which case the matching `*_absence` says why and `*_weight_used` is null
    #: too — `the_*_term_is_present_or_explained` enforces the three agreeing.
    first_average = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    second_average = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    third_average = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    first_absence = models.CharField(max_length=16, choices=TermAbsence, blank=True)
    second_absence = models.CharField(max_length=16, choices=TermAbsence, blank=True)
    third_absence = models.CharField(max_length=16, choices=TermAbsence, blank=True)

    #: The weighting **actually applied**, after renormalising over the terms
    #: the child sat. Sums to 100 across the present terms; all three are null
    #: when the child sat none; and all of the present ones are `0.00` when the
    #: school weights every term this child sat at nothing, which is the one
    #: case with no session average beside a recorded weighting. See
    #: `sessions._weigh()`.
    first_weight_used = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    second_weight_used = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    third_weight_used = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    #: The school's mode at release, copied for the same reason the weights are.
    averaging = models.CharField(max_length=16, choices=SessionAveraging)

    #: Null when the child sat no term of this session with any mark in it.
    #: A card printing a blank there is the honest rendering, and it is the
    #: reason this is nullable rather than defaulted to zero.
    session_average = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    #: **Every frozen row hangs off the card it was frozen for.** Added by task
    #: 3 and backfilled by migration `0017`. Before it there were four ways to
    #: ask "did a card go home for this child?" — this table, two others, and a
    #: placement join — and four answers to one question is the condition that
    #: produced issue #27's guard reading the child's *current* class. There is
    #: one answer now, and it is `ReleasedCard`.
    #:
    #: Nullable in `0016` and tightened to NOT NULL in `0017`, because the
    #: backfill has to run between the two. **Required from `0017` onwards.**
    card = models.ForeignKey(
        "ReleasedCard",
        related_name="session_results",
        on_delete=models.PROTECT,
        # `db_index=False`: the unique constraint in `Meta` already leads with
        # this column, so Django's automatic index on the foreign key is a
        # second btree over the same answer — which is what
        # `NoIndexIsBuiltTwiceTests` refuses, and what it caught the moment this
        # table was re-keyed onto the card. Every read this index would serve —
        # a card's rows, and the `PROTECT` check asking whether any child
        # references a card — is served by that constraint's leading column.
        db_index=False,
    )

    class Meta:
        # Local columns only. `ResultSheet.Meta.ordering` names two relations
        # and has cost this codebase a three-table join in four separate
        # places; nothing here reaches past its own row.
        ordering = ["sheet_id", "student_membership_id", "id"]
        constraints = [
            models.UniqueConstraint(
                # Keyed on the card — see `ReleasedTraitRating`'s constraint.
                fields=["card"],
                name="one_frozen_session_line_per_card",
            ),
            _a_term_is_present_or_explained("first"),
            _a_term_is_present_or_explained("second"),
            _a_term_is_present_or_explained("third"),
            # There is an average exactly when some term carried weight. Both
            # directions matter: an average with nothing behind it is the
            # arithmetic having invented a number, and a term weighted 60 with
            # no average is one the arithmetic dropped.
            #
            # **Weight above zero, not weight recorded.** A term the school
            # counts for nothing is recorded with a `0.00` weight rather than a
            # null — it was sat, it was marked, and the weight applied to it
            # was nought, which is a different fact from "no such term" and the
            # `*_absence` column is where that one is said. So a child whose
            # every sat term is weighted nothing has three weights on the row
            # and no average, and reading "is any weight recorded?" would call
            # that row a lie. Migration `0014` has the release this refused.
            models.CheckConstraint(
                condition=(
                    (
                        Q(session_average__isnull=False)
                        & (
                            _the_term_carried_weight("first")
                            | _the_term_carried_weight("second")
                            | _the_term_carried_weight("third")
                        )
                    )
                    | (
                        Q(session_average__isnull=True)
                        & _the_term_carried_nothing("first")
                        & _the_term_carried_nothing("second")
                        & _the_term_carried_nothing("third")
                    )
                ),
                name="a_session_average_has_a_term_behind_it",
            ),
            models.CheckConstraint(
                condition=Q(session_average__isnull=True)
                | (Q(session_average__gte=0) & Q(session_average__lte=100)),
                name="a_frozen_session_average_is_a_percentage",
            ),
        ]

    def __str__(self):
        shown = "—" if self.session_average is None else f"{self.session_average}"
        return f"{self.session}: {shown}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise SessionResultsAreFrozenAtRelease(
                f"Frozen session line {self.pk} is part of a card that has been "
                f"released. It cannot be changed. Correcting a released result "
                f"is a revision, which makes a new version and leaves this one "
                f"standing."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise SessionResultsAreFrozenAtRelease(
            f"Frozen session line {self.pk} cannot be deleted. The card has to "
            f"keep saying what it said."
        )


class PromotionDecisionsAreAppendOnly(Exception):
    """A decision row was edited or deleted. See `PromotionDecision`."""


class PromotionDecision(models.Model):
    """One recorded decision about one child's year. Written once, never changed.

    ## Undecided is the absence of a row

    There is no `UNDECIDED` status and no current-status column anywhere. A
    child nobody has decided about has no row here, and every reader has to
    handle that — which is the point. The alternative, a status column
    defaulting to something, is a school-wide promotion performed by a default
    value: a principal who reviews nothing would promote four hundred children
    without an act, and the audit would show it as decided.

    ## Suggested and recorded are two columns, and the gap between them is the record

    `suggested` is what the arithmetic proposed; `status` is what a person
    decided. They are usually equal and the interesting rows are the ones where
    they are not — a child the numbers promote and the school holds back, or
    the reverse.

    **`suggested` is stored, not recomputed on read**, and that is load-bearing.
    It is a function of the session average, which is a function of a weighting
    the school may change. Recompute it and the same row reads as agreement or
    override depending on when it is asked: a school switching from 20/20/60 to
    a straight mean would retroactively invent overrides no principal ever
    performed, on exactly the rows kept to prove who decided what. So the
    suggestion is frozen with the two things that produced it — the session
    average and the pass mark in force — and the row can be read on its own.

    The *weighting* behind that average is deliberately not copied here. It
    lives on `ReleasedSessionResult`, which is where the arithmetic is
    auditable; this row's job is to explain the suggestion, and the average is
    the suggestion's whole input. Copying the weights too would put a second
    answer to "how was this year averaged?" in a table that is not the
    authority on it.

    ## Append-only, and the latest row wins

    A principal changing their mind writes a second row; both stand. That is
    the approval chain's argument reused: a decision record that edits itself
    has silently forgotten that it was ever different, who changed it and when,
    which is the one thing an appeal from a parent turns on.

    Enforced the two ways this codebase always does it — `save()` and
    `delete()` refuse, which is the error a developer sees, and a trigger
    refuses, which is the error the import and the `psql` session run into.
    """

    student_membership_id = models.PositiveBigIntegerField()

    #: The session decided about, as `Term.session` spells it. A string rather
    #: than a key, because `Term` is per-term and a session is three of them —
    #: there is no session row to point at, which is the same reason
    #: `Term.session` is a string in the first place.
    session = models.CharField(max_length=9)

    #: What the school decided. This is the only column that prints.
    status = models.CharField(max_length=16, choices=PromotionStatus)

    #: What the arithmetic proposed at the moment of the decision. Blank when
    #: no suggestion could be made — a child with no marks in any term of the
    #: session has no average, so there is nothing to compare to a pass mark,
    #: and blank says that rather than guessing `REPEATED`.
    suggested = models.CharField(max_length=16, choices=PromotionStatus, blank=True)

    #: The two inputs to `suggested`, frozen beside it. Null together with a
    #: blank `suggested`.
    session_average = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    pass_mark_used = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    #: Why, in the principal's words. Not required — most decisions agree with
    #: the suggestion and need no explanation — but the place an override says
    #: what it saw that the arithmetic did not.
    note = models.TextField(blank=True)

    #: Oyo State sheet (`docs/oyo-template.md`): the promotion status frozen on the
    #: child's released third term sheet, where this decision differs from it.
    #: `PromotionStatus`, or "not_stated" for a sheet that went home with none; blank
    #: when there is no such sheet or the decision agrees with it. A decision that
    #: differs needs a reason (`sessions.decide_many_as()`), and the released sheet
    #: never changes: this row is the record that the two disagree.
    released_status = models.CharField(max_length=16, blank=True, default="", db_default="")

    # A bare id, and nullable, for `TraitRating.rated_by_id`'s reasons: a
    # decision can arrive from an import of last year's records with nobody
    # behind it, and naming a fictional principal is worse than naming none.
    #
    # **This holds a `User` id, not a `Membership` id** — `decide_as()` stamps
    # the actor, and the actor is a user. The column above holds a membership
    # id, and both are small dense integers, so a screen resolving the wrong
    # one would confidently name an unrelated person rather than fail.
    decided_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Newest first, and `-id` is not decoration: `auto_now_add` is a
        # timestamp, two decisions in one request can share it to the
        # microsecond, and "the latest decision" resolving arbitrarily between
        # two rows is a promotion status that changes when nothing changed.
        ordering = ["student_membership_id", "session", "-decided_at", "-id"]
        indexes = [
            # The read this table exists for: the latest row for one child in
            # one session. Leading pair is the lookup, and the descending tail
            # is the ordering, so the index answers both halves.
            models.Index(
                fields=["student_membership_id", "session", "-decided_at", "-id"],
                name="the_latest_decision_per_child",
            ),
        ]
        constraints = [
            # Deliberately **no** unique constraint on (student, session): more
            # than one row is the feature, not a fault.
            models.CheckConstraint(
                condition=(
                    Q(suggested="", session_average__isnull=True, pass_mark_used__isnull=True)
                    | (
                        ~Q(suggested="")
                        & Q(session_average__isnull=False, pass_mark_used__isnull=False)
                    )
                ),
                name="a_suggestion_carries_what_produced_it",
            ),
            models.CheckConstraint(
                condition=Q(session_average__isnull=True)
                | (Q(session_average__gte=0) & Q(session_average__lte=100)),
                name="a_decided_session_average_is_a_percentage",
            ),
        ]

    def __str__(self):
        return f"{self.session}: {PromotionStatus(self.status).label}"

    @property
    def overrode_the_suggestion(self) -> bool:
        """Did a person decide against the arithmetic? Staff-only, like position.

        Blank `suggested` is not an override: nothing was proposed, so nothing
        was gone against.
        """
        return bool(self.suggested) and self.suggested != self.status

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise PromotionDecisionsAreAppendOnly(
                f"Promotion decision {self.pk} has been recorded and cannot be "
                f"changed. Record a new decision instead. Both stand, and the "
                f"later one is what holds."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PromotionDecisionsAreAppendOnly(
            f"Promotion decision {self.pk} cannot be deleted. A record of who "
            f"decided what has to keep saying it."
        )


class WithholdingStatus(models.TextChoices):
    """Whether the school is holding a child's card, or has stopped.

    **`LIFTED`, not `RELEASED`.** "Released" is taken by the academic act —
    `SheetState.RELEASED` is what put the card in existence — and a collision
    here would be genuinely confusing. This is about whether the family gets it,
    which is a different question from whether it exists.

    There is no `UNDECIDED` and no default, for `PromotionStatus`'s reason:
    not-withheld is the absence of a row.
    """

    WITHHELD = "withheld", "Held back from the family"
    LIFTED = "lifted", "Released to the family"


class WithholdingDecisionsAreAppendOnly(Exception):
    """A withholding row was edited or deleted. See `WithholdingDecision`."""


class WithholdingDecision(models.Model):
    """One recorded decision about one child's card in one term. Written once.

    `PromotionDecision`'s pattern, because this is the same kind of thing: one
    act by one person about one child, kept so it can be read back in a year.

    ## Keyed on (child, term), not on the card row — and that is a trap

    A revision writes a new `ReleasedCard` at the next version, and there can
    already be two cards in one term when a child moves class. A decision keyed
    on the card would not cover a version made after it, so correcting a
    withheld child's mark would serve the card the school had withheld. The key
    is the child and the term, and every card either of them has.

    `term` is a **real ForeignKey**, unlike `PromotionDecision.session`. That
    model stores a string because a session is three terms and there is no
    session row to point at. Here there is a term row in the same schema, so the
    key is real and `PROTECT` really protects.

    ## Absence of a row means not withheld

    No `UNDECIDED`, no default status, no current-state column anywhere.
    `PromotionDecision`'s argument transfers intact: a status column defaulting
    to something is a school-wide policy performed by a default value.

    ## More than one row per (child, term) is the feature

    So there is deliberately **no unique constraint**. Withheld on the 3rd and
    lifted on the 12th when the family paid is two rows and both stand — which
    is the whole reason this is not a boolean. A boolean flipped twice has
    forgotten that it was ever different, who changed it and when, and that is
    precisely what a parent's complaint six months later turns on.

    ## The balance is frozen, and it never decides anything

    There is deliberately no `suggested` column, unlike `PromotionDecision`.
    There the arithmetic really did propose something; here it proposes nothing,
    because **the balance never gates**. A rule like *withhold while balance > 0*
    would withhold from a family ₦500 short on a payment plan, and part-payment
    is the normal case. `balance_kobo_at_decision` is frozen so the row reads on
    its own in a year — not so it can be checked against the decision, and a
    `suggested` column would invite exactly that reading.

    ## Append-only

    Enforced the two ways this codebase always does it — `save()` and `delete()`
    refuse, which is the error a developer sees, and a trigger refuses, which is
    the error a `psql` session, a data import or a bulk `.update()` runs into.
    """

    #: A bare id into `accounts.Membership`, as every other per-child column in
    #: this app is. Cross-app and cross-schema, so not a ForeignKey.
    student_membership_id = models.PositiveBigIntegerField()

    term = models.ForeignKey(
        "academics.Term",
        on_delete=models.PROTECT,
        related_name="withholding_decisions",
    )

    status = models.CharField(max_length=16, choices=WithholdingStatus)

    #: Why, in the school's words. **Staff-only** in the sense
    #: `ReleasedCard.position` is staff-only — excluded at the serializer, not
    #: merely absent from a template — because a bursar's internal note may be
    #: unguarded about a family. Required on a withholding by the constraint
    #: below; a lifting may be silent.
    reason = models.TextField(blank=True)

    #: What the books said at the moment somebody decided, in kobo, signed —
    #: positive means the family owed. Frozen so the row explains itself later.
    #:
    #: **Everything outstanding, not this term only.** A child carrying arrears
    #: from last term is exactly who a school withholds over.
    #:
    #: Nullable, because a decision can be recorded where the ledger has nothing
    #: to say and naming a fictional zero would be a claim nobody made.
    balance_kobo_at_decision = models.BigIntegerField(null=True, blank=True)

    #: A `User` id, not a `Membership` id — the actor is a user, as it is on
    #: `PromotionDecision.decided_by_id`. Nullable for the same reason: a row
    #: can arrive from an import with nobody behind it, and naming a fictional
    #: bursar is worse than naming none.
    decided_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # `term_id`, the column, and never `term`, the relation. Ordering by the
        # relation makes Django sort by `Term.Meta.ordering`, which is
        # `["-session", "starts_on"]`, so every default read would join
        # `academics_term` and sort by columns the index below does not carry.
        # `ReleasedCard.Meta` records the same rule — local columns only — and
        # it matters twice over here, because a joined `SELECT ... FOR UPDATE`
        # locks a row in every table it joins (issue #78).
        #
        # `-id` is not decoration: `auto_now_add` can tie to the microsecond,
        # and "the latest decision" resolving arbitrarily between two rows is a
        # card that is served or withheld depending on nothing.
        ordering = ["student_membership_id", "term_id", "-decided_at", "-id"]
        indexes = [
            # The read this table exists for: the latest row for one child in
            # one term. Leading pair is the lookup, descending tail is the
            # ordering, so one index answers both halves.
            models.Index(
                fields=["student_membership_id", "term", "-decided_at", "-id"],
                name="the_latest_withholding",
            ),
        ]
        constraints = [
            # Deliberately **no** unique constraint on (student, term): more
            # than one row is the feature, not a fault.
            #
            # A withholding must say why; a lifting may be silent. The shape and
            # the name follow `a_revision_says_why`, including the regex rather
            # than `~Q(reason="")` — a reason of one space is not a reason.
            models.CheckConstraint(
                condition=~Q(status=WithholdingStatus.WITHHELD)
                | Q(reason__regex=r"\S"),
                name="a_withholding_says_why",
            ),
        ]

    def __str__(self):
        return (
            f"{WithholdingStatus(self.status).label} — membership "
            f"{self.student_membership_id}, term {self.term_id}"
        )

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise WithholdingDecisionsAreAppendOnly(
                f"Withholding decision {self.pk} has been recorded and cannot "
                f"be changed. Record a new decision instead. Both stand, and "
                f"the later one is what holds."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise WithholdingDecisionsAreAppendOnly(
            f"Withholding decision {self.pk} cannot be deleted. A record of who "
            f"held a card back, and why, has to keep saying it."
        )


class ReleaseOmissionsAreAppendOnly(Exception):
    """An omission row was edited or deleted. See `ReleaseOmission`."""


class ReleaseOmission(models.Model):
    """A child on the class as a release finished, with no card from it. Written once.

    ## Why this exists: the freeze leaves an absence, and absences need a record

    `release()` freezes a card for every child on the roster **its one read of
    the class** found (#43, #60). A child the office places into the class while
    the release runs is not on that read, so she gets no card — the truthful
    outcome, and #31's dead end rather than a defect. But the release leaves
    nothing behind about her: no card, no row, no log. `docs/operating-rules.md`
    rule 8 is exactly this case — a decision that produces an absence needs a
    record — and issue #47 was that rule's freeze row saying "no" where the
    rule says "yes".

    ## Written by the release, by a read that decides nothing frozen

    `omissions.check()` is the last step of the release's transaction. After
    every card is written it reads the class's roster **afresh**, deliberately
    a second read and outside the one-read rule on purpose, and writes a row
    for every child on it who has no card on this sheet. The frozen side of the
    comparison is the cards the release wrote. Comparing against the snapshot
    the freeze used instead would be vacuous by construction, which is why #60
    deleted the last detector rather than rewrite it that way (`docs/cards.md`,
    "The detector that went with it"). If the check fails, the release does not
    happen.

    What it cannot see is a placement that lands after its own read. That child
    is in the class with no card too, and nothing here records her (#165).

    ## The name is copied, not joined

    `student_name` and `student_reference` are frozen when the row is written,
    for the reason `ReleasedCard.student_name` is (rule 2): a record read in a
    year has to say who it was about as the school knew her then.

    ## Append-only

    Both layers, as everywhere in this app: `save()` and `delete()` refuse, and a
    trigger refuses what never calls them.
    """

    #: The release that omitted her. A real foreign key: tenant to tenant, in
    #: one schema, so `PROTECT` protects.
    sheet = models.ForeignKey(
        ResultSheet, on_delete=models.PROTECT, related_name="omissions"
    )

    #: A bare id into `accounts.Membership`, as every per-child column here is.
    student_membership_id = models.PositiveBigIntegerField()

    student_name = models.CharField(max_length=255, blank=True)
    student_reference = models.CharField(max_length=64, blank=True)

    #: When the release's check found her — not when she was placed, which
    #: `ClassPlacement` knows, and not when the release began, which the
    #: sheet's `ResultSheetTransition` knows.
    noticed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Local columns only, for the reason `WithholdingDecision.Meta` gives.
        ordering = ["sheet_id", "student_name", "student_membership_id"]
        constraints = [
            # One release omits a child once. The unique index is also the only
            # index this table needs: every read is "the omissions of these
            # sheets".
            models.UniqueConstraint(
                fields=["sheet", "student_membership_id"],
                name="a_release_omits_a_child_once",
            ),
        ]

    def __str__(self):
        return f"{self.student_name or self.student_membership_id}: no card on sheet {self.sheet_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise ReleaseOmissionsAreAppendOnly(
                f"Omission {self.pk} has been recorded and cannot be changed. It "
                f"says who a release left without a card, and when that was seen."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ReleaseOmissionsAreAppendOnly(
            f"Omission {self.pk} cannot be deleted. A child a release left out "
            f"has to stay written down, including after she is given a card."
        )


class ReleaseCheck(models.Model):
    """That a release checked who it left without a card, for one sheet.

    Written by `omissions.record()` in the release's own transaction, with the
    omissions it found, and written when it found none. Without it, "nobody was
    left out" and "nobody checked" were the same empty list on the principal's
    page (the review of #164). A check that fails now stops the release, so a
    release made through `services.release()` always has this row. A released
    sheet without one, whatever released it, is shown as "couldn't check who
    was left out" rather than "none".

    Append-only, as the omissions are: a check row that could be written after
    the fact would say the class was checked when nobody knows who was on it.
    """

    sheet = models.OneToOneField(
        ResultSheet, on_delete=models.PROTECT, related_name="release_check"
    )
    checked_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"sheet {self.sheet_id} checked at {self.checked_at:%Y-%m-%d %H:%M}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise ReleaseOmissionsAreAppendOnly(
                f"The check of sheet {self.sheet_id} has been recorded and cannot be changed."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ReleaseOmissionsAreAppendOnly(
            f"The check of sheet {self.sheet_id} cannot be deleted: it is what says "
            f"its list of children left without a card is complete."
        )


# ---------------------------------------------------------------------------
# The grading scale: what letter a percentage prints as.
#
# Report-card configuration, the same class of thing as `Trait` and
# `RatingScalePoint` — rows a school edits on a Tuesday afternoon, not choices
# that need a deploy. See `docs/grades.md`.
# ---------------------------------------------------------------------------


class GradeBand(models.Model):
    """One band of this school's grading scale: "A1, 75 and above, Excellent".

    Per schema, because scales genuinely differ: a school running the WAEC
    nine-point scale and one running a five-letter scale are both ordinary, and
    the letter is printed on a card a parent keeps.

    ## A band stores where it *starts*, and nothing else

    There is no `maximum` column. A band runs from its `minimum` up to the next
    band's `minimum`, and the highest band runs to 100.

    That is not a saving of one column, it is the requirement being met by
    construction rather than by inspection. The brief was "bands neither overlap
    nor leave gaps across 0–100", and those are two invariants that cannot both
    be written as row-level `CHECK`s — a gap is a fact about a *pair* of rows,
    and Postgres will not look at another row from inside a check. Written the
    obvious way, with `minimum` and `maximum` on each row, the honest options are
    an `EXCLUDE` constraint for the overlap half (which needs `btree_gist`) plus
    a trigger or a service-level sweep for the gap half — and a checked invariant
    is one that can be false between checks.

    Stored this way, both are **unrepresentable**:

    | the hazard | what it would take | why it cannot happen |
    | --- | --- | --- |
    | two bands overlapping | two bands covering one mark | a mark resolves to exactly one band — the greatest `minimum` at or below it |
    | a gap between bands | a mark covered by none | every mark at or above the lowest `minimum` is covered by that rule |

    What is left is a single **coverage** question — is there a band at zero? —
    and that is genuinely a fact about the table rather than about a row, so it
    lives in `grades.set_scale()`, which replaces the scale wholesale and refuses
    a scale that does not start at nought.

    ## The cost, stated

    Deleting a band silently widens the one below it: drop "B2 at 70" and "B3 at
    65" now runs to 74. With explicit maxima that deletion would leave a gap
    instead. A widened band is the better failure — it is what the school asked
    for by removing the row, and every mark still prints something — but it is a
    real difference from what a reader of an explicit-range table would expect,
    which is why `set_scale()` replaces the whole scale rather than offering a
    per-band delete.

    ## Seeded, and the seed is not a promise

    Migration `0015` seeds the WAEC nine-point scale, which is what most
    Nigerian secondary schools start from. Every row is editable, nothing in the
    code names a band, and a school that grades differently replaces the lot.
    """

    #: The lowest percentage that earns this band, inclusive. Two places,
    #: because it is compared against percentages `positions.round_percentage()`
    #: produced and an equality at the boundary has to land.
    minimum = models.DecimalField(max_digits=5, decimal_places=2)

    #: What prints. "A1", "B2", "C", "F9" — a school's own vocabulary.
    letter = models.CharField(max_length=4)

    #: The word beside it: "Excellent", "Credit", "Fail". Blank is allowed —
    #: plenty of schools print the letter alone.
    remark = models.CharField(max_length=32, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # Highest band first, which is the order a scale is read and printed in.
        # `letter` then `id` so the order is total: `minimum` is unique below,
        # so the tail never actually decides anything, and it is there so that
        # it cannot start deciding if that constraint is ever relaxed.
        ordering = ["-minimum", "letter", "id"]
        constraints = [
            # The structural half of "no overlaps": two bands starting at the
            # same mark would be two answers for that mark, which is the only
            # way this shape can express an overlap at all.
            models.UniqueConstraint(
                fields=["minimum"], name="one_grade_band_starts_at_each_mark"
            ),
            # A scale that prints "C" twice is a scale a parent cannot read.
            models.UniqueConstraint(
                fields=["letter"], name="uniq_grade_band_letter"
            ),
            models.CheckConstraint(
                condition=Q(minimum__gte=0) & Q(minimum__lte=100),
                name="a_grade_band_starts_within_the_percentage_range",
            ),
            models.CheckConstraint(
                condition=Q(letter__regex=r"\S"), name="a_grade_band_has_a_letter"
            ),
        ]

    def __str__(self):
        return f"{self.letter} ({self.minimum} and above)"


# ---------------------------------------------------------------------------
# The report card snapshot: what one child's card said, at the moment it said it.
#
# Task 3, and the table everything else in this app keys off. `ReleasedCard` is
# the **artefact** — the per-child record that a card went home — and the two
# tables under it are what was printed on it. See `docs/cards.md`.
# ---------------------------------------------------------------------------


class CardsAreFrozenAtRelease(Exception):
    """A frozen card, subject line or score was edited or deleted."""


class ReleasedCard(models.Model):
    """One child's report card, as it read at the moment it went home.

    **This row is the artefact.** Every guard in this app that asks "has a card
    gone home for this child?" keys off it, and the answer is one lookup rather
    than four.

    ## It is written unconditionally, and that is the whole point

    One row for **every child on the roster at release**, inside the release
    transaction, whatever else is or is not true: no marks, no ratings, the
    conduct section switched off school-wide, no comments, nothing decided. A
    card went home for that child, and this row is what says so.

    That is a requirement rather than a convenience, and it was arrived at the
    hard way. Issue #27's first draft needed to answer *has a card gone home for
    this child?* and reasoned: the snapshot has not shipped, so nothing freezes
    the marks, so there is no artefact to key on — therefore key on
    `academics.ClassPlacement`. The premise was false: `ReleasedTraitRating`
    already answered exactly that question. *"The marks are not frozen"* and
    *"no artefact records the release"* are different claims and the first does
    not imply the second.

    Keying on placement instead cost a real guarantee. `ClassPlacement` holds one
    group per child per term, so a mid-term move **rewrites** the row — the
    record of where the child sat at release is destroyed, not superseded.
    Release JSS 1A, move the child to JSS 3B whose sheet is an untouched draft,
    and a released remark could be rewritten. The child who stayed put was
    protected and the child who moved was not, on the same term, by the same
    guard.

    `0010` and `0011` fixed that by keying on the frozen rows. What was left was
    a **per-school** hole rather than a per-child one: a school with the conduct
    section off freezes nothing for anybody, so nothing recorded its releases at
    all. Issues #31, #33 and #34 each arrived at this row from a different
    direction. It closes that hole by being unconditional.

    **The unconditional-ness is a property of the code, not of a constraint.**
    No check can express "a row exists for every child on a roster this
    transaction has already moved on from". It is held by
    `cards.freeze_for_release()` and pinned by a test that releases a school
    with everything switched off and no marks anywhere, and by the control that
    shows that test failing when the write is made conditional.

    ## Everything the card prints is copied here

    Not joined to. A released card does not change, and every join out of this
    row goes through something a school may legitimately edit next term — its
    own name, the class's name, the child's name, the grading scale, the trait
    list. `ReleasedTraitRating`'s docstring tabulates the same argument for
    trait names; this is that argument applied to the rest of the page.

    `student_name` and `school_name` are the two most easily missed, and both
    reach a released card through `accounts`, which is a **shared** schema whose
    rows change for reasons that have nothing to do with this school.

    ## What is deliberately *not* frozen

    **`class_average`.** Position is frozen and the class average is computed on
    demand, and the asymmetry is deliberate rather than an oversight:

    | | what it is a statement about |
    | --- | --- |
    | `position` | *this* child — where they came, which is fixed at release |
    | class average | the other forty-four children |

    Freeze the class average and one child's revision (task 8) leaves
    forty-four unrevised cards asserting a number that disagrees with the
    revised one — the school's-screen-versus-card disagreement this whole phase
    exists to kill. Both are staff-only and neither prints on a parent's card,
    so nothing about reproducibility is lost by computing it. Position cannot be
    recomputed later without changing, because it depends on everybody else's
    marks at the moment of release; the class average can, and should be.

    **The promotion decision.** Read live from `PromotionDecision`, which is
    append-only and already freezes its own inputs at decision time. A decision
    usually does not exist at release, and the hazard that drives freezing
    everything else — a later configuration edit reaching backwards — cannot
    apply to a table nothing edits.

    ## Which row is *the* card

    There can be more than one, in two ways that compose:

        two sheets, one term    release JSS 1A, move the child, release JSS 3B
        two versions, one sheet a revision (task 8)

    The card is the **earliest** `(created_at, id)` among `version=1` rows for
    the term, and then the **highest version** of that sheet. Task 9 settled the
    first half — a released card keeps saying what it said, and a later release
    cannot reach backwards into one already in a parent's hand. `cards.card_for()`
    orders explicitly and never leaves it to `Meta.ordering`, because a "which
    card is this" that resolves arbitrarily between two rows is one that changes
    when nothing changed.
    """

    sheet = models.ForeignKey(
        ResultSheet,
        related_name="released_cards",
        # PROTECT, like every frozen table here: the sheet whose release wrote
        # this row is not one to delete from under it.
        on_delete=models.PROTECT,
    )

    student_membership_id = models.PositiveBigIntegerField(db_index=True)

    #: A real key rather than a reach through `sheet.term`, because the question
    #: this table exists to answer is *has a card gone home for this (child,
    #: term)?* and a guard asking it should not need a join to find out.
    term = models.ForeignKey(
        "academics.Term", related_name="released_cards", on_delete=models.PROTECT
    )

    #: Task 8's. `1` for a first release; a revision writes a new row at the
    #: next number and both stand.
    #:
    #: It was added early on the reasoning that task 8 would then need no
    #: migration on the content tables, since a revision is a new parent row
    #: plus new children. **That was wrong, and task 8 found out.** Three of the
    #: five content tables were unique on `(sheet, student_membership_id, ...)`
    #: rather than on `card`, so a second version's conduct section, remarks and
    #: session line were refused outright by keys that predate `card` existing.
    #: They are keyed on the card now; see `ReleasedTraitRating.Meta`. The column
    #: being here early still bought something — the parent table needed no
    #: change — just not what the note claimed.
    version = models.PositiveSmallIntegerField(default=1)

    # -- copied, because every one of these is editable next term ------------

    session = models.CharField(max_length=9)
    term_name = models.CharField(max_length=16, choices=TermName)
    class_group = models.ForeignKey(
        "academics.ClassGroup", related_name="released_cards", on_delete=models.PROTECT
    )
    class_group_name = models.CharField(max_length=64)
    school_name = models.CharField(max_length=255)
    #: From a **shared** schema. A name corrected in `accounts` next year must
    #: not rewrite the card a parent is holding.
    student_name = models.CharField(max_length=255)
    #: The words the school gave the five points of the rating scale when this
    #: card was written: `[[5, "Excellent"], ..., [1, "Unsatisfactory"]]`, highest
    #: first. The Ogun sheet prints them as its rating key, and a school may
    #: relabel a point next term, so the key is copied here like everything else
    #: the card prints. Null on a card written before the scale was frozen; the
    #: key is then read back from the labels its own frozen ratings carry
    #: (`ratings.scale_of_card()`).
    rating_scale = models.JSONField(null=True, blank=True)

    #: The layout this card prints in, as the school's template stood when it was
    #: released (`CardTemplate`): the page and the PDF both follow it, so a school
    #: switching to the Ogun State sheet next term does not redraw a card already
    #: in a family's hands. **Blank on every card released before it was frozen**,
    #: which keeps following the school's current template, as it always did.
    template = models.CharField(
        max_length=16, choices=CardTemplate, blank=True, default="", db_default=""
    )

    #: Whether this card was frozen under the rule that a subject with a paper
    #: unmarked has no total and is left out of the card's summary, and that only
    #: a child whole in every subject is ranked (`positions`, "A subject with a
    #: paper unmarked"). **False on every card released before the rule**, which
    #: is how those cards keep printing exactly what they did: every reader that
    #: acts on the rule asks this first. On a card with it True, `total_scored`,
    #: `total_available` and `own_average` below are over the whole subjects
    #: only, `position` is null for a child who is not ranked, and
    #: `roster_size` is the number ranked.
    whole_subjects_only = models.BooleanField(default=False, db_default=False)

    # -- the child's own numbers ---------------------------------------------

    total_scored = models.PositiveIntegerField(default=0)
    total_available = models.PositiveIntegerField(default=0)

    #: The child's **own** average across the subjects they were marked in — not
    #: a class average, and not total-scored-over-total-available. See
    #: `positions`' module docstring for the worked example separating the two
    #: readings. Null where they were marked in nothing, which prints blank.
    own_average = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    #: **Staff-only.** Never on a parent card and never in a parent- or
    #: student-facing payload — excluded at the serializer, not merely at the
    #: template, because a field omitted from the page but sitting in the JSON
    #: has not been omitted. Null where the child had no marks to be ranked on.
    position = models.PositiveSmallIntegerField(null=True, blank=True)

    #: How many children the position was out of. Staff-only for the same
    #: reason, and stored because "4th" means nothing without it.
    roster_size = models.PositiveSmallIntegerField(default=0)

    #: Whether this card prints its position, as the school's setting stood
    #: when it was released (`ReportCardSettings.show_position`). False on
    #: every card released before the setting existed, which is what they
    #: printed. When it is False, `position` and `roster_size` stay staff-only.
    position_printed = models.BooleanField(default=False, db_default=False)

    # -- attendance: nullable until Phase 2, and blank on the card ------------

    days_present = models.PositiveSmallIntegerField(null=True, blank=True)
    days_absent = models.PositiveSmallIntegerField(null=True, blank=True)
    days_open = models.PositiveSmallIntegerField(null=True, blank=True)

    # -- the Oyo State sheet (`docs/oyo-template.md`) ---------------------------

    #: The principal's promotion decision as it stood at release, on an Oyo third
    #: term card: `PromotionStatus`, or blank for none ("Not stated"). Frozen so the
    #: sheet never changes after it goes home; a later decision is recorded, with a
    #: reason where it differs from this (`sessions.decide_many_as()`), and moves
    #: children up, but it does not reach this card. Blank on every other card.
    promotion_status = models.CharField(
        max_length=16, choices=PromotionStatus, blank=True, default="", db_default=""
    )
    #: Whether `promotion_status` was frozen (an Oyo third term card), so a blank
    #: there reads "Not stated" and not "no such line".
    promotion_frozen = models.BooleanField(default=False, db_default=False)

    #: The overall cumulative average, Oyo third term only: the mean of the
    #: subjects' cumulative averages (`results.cumulative`). **Exact**: twenty
    #: decimal places, which the docstring of `results.cumulative` shows is more
    #: than any comparison with a two place boundary can need. Printed to two
    #: places, half up; graded and ranked from this. Null with none.
    cumulative_average = models.DecimalField(
        max_digits=23, decimal_places=20, null=True, blank=True
    )

    # -- the release itself ---------------------------------------------------

    #: A `User` id, not a `Membership` id — `services.release()` stamps the
    #: actor and the actor is a user. `PromotionDecision.decided_by_id` carries
    #: the same warning: both are small dense integers, so a screen resolving
    #: the wrong one names an unrelated person rather than failing.
    released_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Local columns only. `ResultSheet.Meta.ordering` names two relations and
        # has cost this codebase a three-table join in four places.
        ordering = ["sheet_id", "student_membership_id", "version", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["sheet", "student_membership_id", "version"],
                name="one_card_per_student_per_release",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1), name="a_card_version_starts_at_one"
            ),
            models.CheckConstraint(
                condition=Q(own_average__isnull=True)
                | (Q(own_average__gte=0) & Q(own_average__lte=100)),
                name="a_card_average_is_a_percentage",
            ),
            # A total scored above the total available is a mark scheme that
            # does not add up, and every percentage taken of it is wrong in a
            # way that still looks like a percentage.
            models.CheckConstraint(
                condition=Q(total_scored__lte=F("total_available")),
                name="a_card_cannot_score_above_what_was_available",
            ),
            # An average with nothing behind it is the arithmetic having
            # invented a number; marks with no average is one it dropped.
            models.CheckConstraint(
                condition=(
                    Q(own_average__isnull=False, total_available__gt=0)
                    | Q(own_average__isnull=True, total_available=0)
                ),
                name="a_card_average_has_marks_behind_it",
            ),
        ]

    def __str__(self):
        shown = "—" if self.own_average is None else f"{self.own_average}"
        return f"{self.student_name}, {self.class_group_name} {self.term_name}: {shown}"

    @property
    def is_revised(self) -> bool:
        """Whether this card prints "Revised". **The only source of that word.**

        Task 8. A card is a revision when it supersedes an earlier version of
        itself, which is exactly `version > 1` — and that is deliberately *not*
        "a `CardRevision` row points at this card", although both are written by
        the same act and it is tempting to read the audit instead.

        The two disagree on one real case, and it is the case task 8 exists to
        open. A child placed into a term after it was released (issue #31) gets
        her first card **from the revision path**, at version 1, with a
        `CardRevision` row recording who gave it to her and why. Keying on the
        audit row would stamp "Revised" across the only card she has ever been
        given, telling her family a correction was made to something they never
        received. Keying on the version says what is true: this is her card.

        On the row rather than through a join, because task 7's PDF job walks
        forty-five of these and a join per card is forty-five round trips inside
        a Celery task. `card_api` and the renderer both read this property, so
        there is one place that decides and no second opinion to drift from it.
        """
        return self.version > 1

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise CardsAreFrozenAtRelease(
                f"Card {self.pk} has been released. It cannot be changed. "
                f"Correcting a released result is a revision, which makes a new "
                f"version and leaves this one standing."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise CardsAreFrozenAtRelease(
            f"Card {self.pk} cannot be deleted. The card has to keep saying what "
            f"it said."
        )


class ReleasedSubjectResult(models.Model):
    """One subject line of one card: "Mathematics 58/70, 82.86%, A1, 3rd".

    One row per (card, subject) for **every subject the class was marked in**,
    including the ones this child has no mark in — the frozen thing is the
    *line*, and "this subject was on the card and this child had no mark in it"
    is something the card has to go on saying. `ReleasedTraitRating` writes a
    row for every visible trait on the same argument.

    ## The grade letter is copied, and a renderer must never re-derive it

    `grade_letter` and `grade_remark` are copied from `results.grades` at
    release. **Nothing may call `grades.grade_for()` on a frozen percentage.**

    The hazard is the one `GradeBand`'s own docstring names: a school replacing
    its scale — an ordinary Tuesday-afternoon act — would otherwise rewrite the
    letters on every card already in a parent's hand, silently, with the
    percentages beside them unchanged. A card that said B2 would begin saying B3
    with no record that it had ever said anything else.

    A blank `grade_letter` beside a **present** percentage is legal and means
    the scale had no band covering that mark at release. It is not the same as a
    blank beside a null percentage, which is a subject nobody marked, and the
    constraint below keeps the two apart.
    """

    card = models.ForeignKey(
        ReleasedCard,
        related_name="subject_results",
        on_delete=models.PROTECT,
        # `db_index=False`: the unique constraint in `Meta` already leads with
        # this column, so Django's automatic index on the foreign key is a
        # second btree over the same answer — which is what
        # `NoIndexIsBuiltTwiceTests` refuses, and what it caught the moment this
        # table was re-keyed onto the card. Every read this index would serve —
        # a card's rows, and the `PROTECT` check asking whether any child
        # references a card — is served by that constraint's leading column.
        db_index=False,
    )

    subject = models.ForeignKey(
        "gradebook.Subject", related_name="released_results", on_delete=models.PROTECT
    )

    #: Copied. A subject renamed or retired next session must not relabel a line
    #: on a card that has gone home. The key stays for provenance, and answers
    #: "which subject is this line, today".
    subject_name = models.CharField(max_length=100)
    subject_code = models.CharField(max_length=16)

    #: Where it prints, smallest first. Frozen because the order is part of the
    #: page: a school reordering its subject list must not reshuffle a card.
    position = models.PositiveSmallIntegerField()

    total_scored = models.PositiveIntegerField(default=0)
    #: What this child was actually assessed on in this subject, not the
    #: subject's full mark scheme — a child who missed a CA has a smaller
    #: denominator. See `positions._subject_totals()`.
    total_available = models.PositiveIntegerField(default=0)

    #: Null where the child has no mark in this subject: the line printed blank,
    #: and the frozen card has to print it blank again. Not zero — a zero is a
    #: failing mark the child never earned.
    percentage = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    #: Whether every paper of this subject had a mark for this child when the
    #: card was frozen. When it is False the line above is what **staff** see on
    #: the broadsheet, marked incomplete: the marks that were in, over what they
    #: were out of. A family's card shows "-" for the total, the percentage and
    #: the grade (`card_api`), the grade below is blank, there is no
    #: `subject_position`, and the card's own totals leave the line out. True on
    #: every line written before the rule, which printed what it printed.
    is_complete = models.BooleanField(default=True, db_default=True)

    #: Copied from the scale in force at release. Blank beside a present
    #: percentage means no band covered that mark.
    grade_letter = models.CharField(max_length=4, blank=True)
    grade_remark = models.CharField(max_length=32, blank=True)

    #: **Staff-only**, like `ReleasedCard.position`. Null where unmarked.
    subject_position = models.PositiveSmallIntegerField(null=True, blank=True)

    # -- the Oyo State sheet (`docs/oyo-template.md`), null on every other card --

    #: The six CA parts' sum halved, exactly (x.5 allowed). Null unless all six
    #: parts are marked.
    ca_out_of_30 = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    #: CA /30 + Exam, exactly. Null unless the subject is whole.
    total_out_of_100 = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    #: Third term: the subject's 1st and 2nd term totals out of 100, off the
    #: child's released cards for those terms when this card was frozen. Null for
    #: a term with none.
    first_term_total = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    second_term_total = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    #: Third term: the average of the terms above and this one that have a total,
    #: exact (see `ReleasedCard.cumulative_average`), and how many terms it is of.
    cumulative_average = models.DecimalField(
        max_digits=23, decimal_places=20, null=True, blank=True
    )
    cumulative_terms = models.PositiveSmallIntegerField(null=True, blank=True)
    #: The grade of the exact cumulative average, copied at release like the
    #: term's own grade.
    cumulative_letter = models.CharField(max_length=4, blank=True, default="", db_default="")
    cumulative_remark = models.CharField(max_length=32, blank=True, default="", db_default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["card_id", "position", "subject_name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["card", "subject"], name="one_subject_line_per_card"
            ),
            models.CheckConstraint(
                condition=Q(percentage__isnull=True)
                | (Q(percentage__gte=0) & Q(percentage__lte=100)),
                name="a_subject_percentage_is_a_percentage",
            ),
            models.CheckConstraint(
                condition=Q(total_scored__lte=F("total_available")),
                name="a_subject_cannot_score_above_what_was_available",
            ),
            # A percentage exactly when there were marks to take one of.
            models.CheckConstraint(
                condition=(
                    Q(percentage__isnull=False, total_available__gt=0)
                    | Q(percentage__isnull=True, total_available=0)
                ),
                name="a_subject_percentage_has_marks_behind_it",
            ),
            # An unmarked line carries no grade and no position. A *marked* line
            # may still carry a blank letter — that is a scale with no band for
            # the mark, which is a different fact.
            models.CheckConstraint(
                condition=Q(percentage__isnull=False)
                | Q(grade_letter="", grade_remark="", subject_position__isnull=True),
                name="an_unmarked_subject_line_carries_no_grade",
            ),
        ]

    def __str__(self):
        shown = "—" if self.percentage is None else f"{self.percentage}"
        return f"{self.subject_name}: {shown} {self.grade_letter}".strip()

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise CardsAreFrozenAtRelease(
                f"Frozen subject line {self.pk} is part of a card that has been released. It "
                f"cannot be changed. Correcting a released result is a revision, "
                f"which makes a new version and leaves this one standing."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise CardsAreFrozenAtRelease(
            f"Frozen subject line {self.pk} cannot be deleted. The card has to keep saying "
            f"what it said."
        )



class ReleasedAssessmentScore(models.Model):
    """One mark behind one subject line: "First CA, 18/20".

    The finest grain on the card, and the columns a Nigerian report card prints
    across before the total: each CA, then the exam. One row per (card,
    assessment) for every assessment of every subject the class was marked in,
    **including the ones this child has no score for** — a blank cell is part of
    the line and has to go on being blank.

    ## Rows rather than a JSON column on the subject line

    A class of forty-five with ten subjects and three assessments each writes
    about 1,350 of these per release. That is the deliberate trade:
    `ReleasedTraitRating`'s docstring already made it once — one table means a
    released card is exactly "these rows, in this order", which is a property
    that can be looked at, indexed, and asserted against. A JSON blob on the
    subject row is a second shape that can disagree with the columns beside it,
    and nothing would notice.

    The cost is paid on the read path instead, where it is cheap: everything for
    a card is fetched by `card_id` in a bounded number of queries. See
    `cards.card_lines()`.

    ## The column order is the school's own, and it is frozen here

    `Assessment.position` says where a paper prints — issue #42, and the reason
    it was a `must-fix-before-release` is this class: the order is copied onto
    each line at release, so a card already in a parent's hand keeps the order
    it went out with and no later edit can correct it.

    Before `position` existed the freeze ordered by `(subject name, assessment
    id)` — creation order — because `Meta.ordering` ended in `name`, which is
    alphabetical and would have printed "Exam, First CA, Second CA". Migration
    `gradebook.0003` numbered existing papers *by* creation order for that
    reason, so cards released after it agree row for row with cards released
    before it. What changed is that a school can now say what the order should
    be; what did not change is any order already frozen.
    """

    card = models.ForeignKey(
        ReleasedCard,
        related_name="assessment_scores",
        on_delete=models.PROTECT,
        # `db_index=False`: the unique constraint in `Meta` already leads with
        # this column, so Django's automatic index on the foreign key is a
        # second btree over the same answer — which is what
        # `NoIndexIsBuiltTwiceTests` refuses, and what it caught the moment this
        # table was re-keyed onto the card. Every read this index would serve —
        # a card's rows, and the `PROTECT` check asking whether any child
        # references a card — is served by that constraint's leading column.
        db_index=False,
    )

    #: Denormalised off the assessment so the card's cells can be grouped under
    #: their subject line without a join out to `gradebook`.
    subject = models.ForeignKey(
        "gradebook.Subject", related_name="released_scores", on_delete=models.PROTECT
    )

    assessment = models.ForeignKey(
        "gradebook.Assessment", related_name="released_scores", on_delete=models.PROTECT
    )

    #: Copied. An assessment renamed or re-weighted next term must not relabel a
    #: column on a card that has gone home.
    assessment_name = models.CharField(max_length=64)
    max_score = models.PositiveSmallIntegerField()

    position = models.PositiveSmallIntegerField()

    #: Null where the child has no score for this assessment. The cell printed
    #: blank. Not zero.
    score = models.PositiveSmallIntegerField(null=True, blank=True)

    #: Copied off the paper (`gradebook.Assessment.part` and `weight`), so an Oyo
    #: card reads its CA parts by what they are and not by their names.
    part = models.CharField(max_length=16, blank=True, default="", db_default="")
    weight = models.PositiveSmallIntegerField(default=1, db_default=1)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["card_id", "position", "assessment_name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["card", "assessment"], name="one_score_cell_per_card"
            ),
            models.CheckConstraint(
                condition=Q(max_score__gte=1),
                name="a_frozen_assessment_is_worth_at_least_one_mark",
            ),
            # A mark above the paper's own maximum is a percentage over 100 on
            # the line above it.
            models.CheckConstraint(
                condition=Q(score__isnull=True) | Q(score__lte=F("max_score")),
                name="a_frozen_score_fits_its_paper",
            ),
        ]

    def __str__(self):
        shown = "—" if self.score is None else f"{self.score}"
        return f"{self.assessment_name}: {shown}/{self.max_score}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise CardsAreFrozenAtRelease(
                f"Frozen score cell {self.pk} is part of a card that has been released. It "
                f"cannot be changed. Correcting a released result is a revision, "
                f"which makes a new version and leaves this one standing."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise CardsAreFrozenAtRelease(
            f"Frozen score cell {self.pk} cannot be deleted. The card has to keep saying "
            f"what it said."
        )


class RevisionsAreAppendOnly(Exception):
    """Something tried to edit or delete the record of a revision."""


class CardRevision(models.Model):
    """Who reissued a released card, when, and why. One row per new version.

    Task 8. `ReleasedCard` is append-only, so a correction to a card that has
    gone home is not an edit — it is a **new version**, and both stand. This is
    the row that says a person decided to make one, which the card itself cannot
    say: `version = 2` records that a second card exists, not who asked for it or
    what was wrong with the first.

    ## Why the reason is required rather than nice to have

    A revision is the one act on this platform that changes what a family has
    already been told. `ResultSheetTransition` makes a send-back carry its reason
    for the same argument one step earlier in the chain, and the same argument
    holds harder here, because by this point the wrong number is not on a screen
    in the office — it is on paper in somebody's hand. A revision with no stated
    reason is indistinguishable, six months later, from a mistake.

    ## `previous_card` is nullable, and the null is not an absence of care

    A revision normally supersedes a card: `previous_card` is the version this
    one replaces, and the pair is the whole audit. But the revision path is also
    how a child **placed into a term after it was released** is finally given a
    card at all — issue #31, and issue #47's dead end reached by another road.
    That child's card is a first version superseding nothing, and forcing a
    `previous_card` there would mean either inventing a row that never existed or
    refusing her a card. The null says "there was nothing before this", which is
    the fact.

    It is also why `ReleasedCard.is_revised` reads `version > 1` rather than the
    existence of a row here: her card carries a `CardRevision` and must not
    print "Revised".

    ## Two ways in, and only one of them is a school's own act

    `revised_by_id` is a `User` id, like `ReleasedCard.released_by_id` and
    `PromotionDecision.decided_by_id` — and it carries the same warning all three
    do: these are small dense integers, so a screen resolving one against the
    wrong table names an unrelated person rather than failing.

    `by_platform_staff` separates the principal's revision from the one taken by
    somebody at this platform on a school's behalf. That path exists because a
    school locked out of its own correction has no other recourse, and it is
    recorded as a different thing rather than as a principal-shaped act, because
    a school reading its own audit should never be told that its principal did
    something its principal did not do.
    """

    #: The version this revision produced. `OneToOne` because a card is made by
    #: exactly one act; two rows pointing at one card would be two answers to
    #: "why does this exist".
    card = models.OneToOneField(
        ReleasedCard, related_name="revision", on_delete=models.PROTECT
    )

    #: The version it supersedes, or null where it supersedes nothing — see the
    #: docstring. `PROTECT` like every other reach into a frozen table.
    previous_card = models.ForeignKey(
        ReleasedCard,
        related_name="superseded_by",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )

    reason = models.TextField()

    #: A `User` id, not a `Membership` id. See the docstring.
    revised_by_id = models.PositiveBigIntegerField()

    by_platform_staff = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Local columns only, for the reason `ReleasedCard.Meta` gives.
        ordering = ["-created_at", "-id"]
        constraints = [
            # A blank reason is the same as no reason, and `TextField` accepts
            # both. `ResultSheetTransition` guards its send-back reason the same
            # way and for the same reason.
            models.CheckConstraint(
                condition=Q(reason__regex=r"\S"), name="a_revision_says_why"
            ),
            # A card cannot supersede itself. Cheap to state, and the shape of
            # bug that produces it — passing the new card where the old one was
            # meant — is silent otherwise.
            models.CheckConstraint(
                condition=Q(previous_card__isnull=True)
                | ~Q(previous_card=F("card")),
                name="a_revision_supersedes_a_different_card",
            ),
        ]

    def __str__(self):
        who = "platform staff" if self.by_platform_staff else "the school"
        return f"v{self.card.version} of {self.card_id}, by {who}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise RevisionsAreAppendOnly(
                f"Revision {self.pk} cannot be changed. It is the record of a "
                f"card being reissued, and a record that can be rewritten is "
                f"not one."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RevisionsAreAppendOnly(
            f"Revision {self.pk} cannot be deleted. The card it produced is "
            f"still in somebody's hand."
        )


class PdfState(models.TextChoices):
    """Where one card's file has got to. Three states, and deliberately no fourth.

    `PENDING` is written **at release**, inside the release transaction, before
    any job has run. That is the whole of issue #56's hardest half: a render
    that failed was always visible, because `RenderACard.on_failure` writes the
    reason down — but a render nobody ever asked for looked exactly like a card
    released a second ago, and the first person to find out was a parent who
    could not open their child's report card weeks later. A row written at
    release makes "released and never rendered" a positive fact somebody can
    query for, rather than an absence that has to be inferred.

    **There is no `QUEUED` between `PENDING` and `BUILT`**, and leaving it out
    is the decision worth arguing. A state written by the enqueuer and cleared
    by the worker would say whether a job is in flight — and a worker that died
    between the two would leave that card stuck in it for ever, with nothing to
    move it on, because the recovery path for a lost job is precisely "a GET on
    a `PENDING` card enqueues one" and a fourth state switches that path off for
    the cards that need it most. The cost is that `PENDING` cannot distinguish
    "queued a second ago" from "queued never"; `last_enqueued_at` and the
    debounce it drives are what stop that costing anything.
    """

    PENDING = "pending", "Not built yet"
    BUILT = "built", "Built"
    FAILED = "failed", "Failed"


class ReleasedCardPdf(models.Model):
    """The rendered file for one released card, or the record that there is none.

    Task 7 built it; task 10 (issue #56) gave it its first state. One row per
    `ReleasedCard`, holding the PDF a school prints and a family keeps — or,
    where a render failed, the reason it does not hold one, or, before any
    render has been attempted, the fact that one is owed.

    ## The row is written at release, not by the job

    `results.renders.mark_and_enqueue()` writes it `PENDING` inside the release
    transaction, so **every released card has a row from the moment it is
    released**. `PdfState` argues the three states; the consequence for this
    table is that the absence of a row is no longer a state the platform has to
    interpret. It means a card that was never released.

    ## Rebuildable, and therefore *not* append-only

    Every other frozen table in this app refuses a second write, because what it
    holds is what a card **said** and that must never move. This one is
    different in kind: it holds a *rendering* of a card, and the card it renders
    is already immutable. Re-rendering after a template fix changes the layout
    and cannot change a number, because every number comes from rows that refuse
    to be written twice. So a rebuild is safe in a way that rewriting
    `ReleasedSubjectResult` never is, and the guard that protects those tables
    would here only mean a typo in the stylesheet could never be corrected.

    `built_at` is `auto_now` rather than `auto_now_add` for the same reason: it
    records when this file was made, not when the card was released.

    ## The bytes are in Postgres, and that is a decision with a ceiling

    This platform configures no object storage and no `MEDIA_ROOT`, and a
    schema-per-school layout would need a per-tenant path convention invented
    to go with them. A card is tens of kilobytes; a class of forty-five is a
    couple of megabytes; a school's year is perhaps forty. That fits in a column
    with room to spare, and it comes with tenant isolation, transactional
    writes and backups already solved, none of which a directory does.

    It does not scale to a platform of a thousand schools keeping every year for
    ever, and the row to move first is this one. Issue for that rather than a
    `FileField` pointing at a path nothing has configured.

    ## A failed render is a row, not a silence

    `error` holds what went wrong, written by the task's `on_failure` — which
    runs inside the school's schema only because `schools.tasks.TenantTask`
    wraps the handlers a subclass brings. Without that this write would land on
    `public`, which for a tenant table is a `ProgrammingError` naming a missing
    relation, a long way from the card that failed to render.

    ## What the constraint holds, which is not what it used to hold

    It used to say: exactly one of `content` and `error` is set — a row with
    neither being "a job that reported nothing", and a row with both being two
    answers to what happened. The first half of that is now the ordinary state
    of a card between its release and its render, so the constraint is written
    per state instead, and it refuses the three lies the states can tell:
    `BUILT` with no bytes, `FAILED` with no reason, and `PENDING` already
    carrying either. `state` is the column readers branch on; `content` and
    `error` are what it promises about.
    """

    card = models.OneToOneField(
        ReleasedCard, related_name="pdf", on_delete=models.PROTECT
    )

    #: The PDF itself. Null where the render failed — see `error`.
    content = models.BinaryField(null=True, blank=True)

    #: The same card with its physical development and health section filled
    #: in: an Ogun State card whose child has a `HealthRecord` for the term,
    #: and nothing otherwise. Served only to the four people
    #: `results.health.may_see()` names; `content` goes to everyone else.
    health_content = models.BinaryField(null=True, blank=True)

    #: Denormalised off `content` so that "how big is a card" is answerable
    #: without reading every card's bytes out of the database to find out. The
    #: constraint below holds it to the actual length rather than to merely
    #: being set, because a denormalised number nothing checks is a number that
    #: eventually lies — and this table is deliberately rewritable, so a
    #: `.update(content=...)` that forgets `byte_size` is a real path to it.
    byte_size = models.PositiveIntegerField(null=True, blank=True)

    #: Why there is no file. The task's own exception, as text.
    error = models.TextField(blank=True, default="")

    #: Which of the three this row is, and the only thing a reader should branch
    #: on. Defaulted to `PENDING` so that creating a row for a card *is* the
    #: marker — the release writes `ReleasedCardPdf(card=card)` and nothing else.
    state = models.CharField(
        max_length=16, choices=PdfState.choices, default=PdfState.PENDING
    )

    #: When a render for this card was last **put on the queue**, or null if one
    #: never has been.
    #:
    #: A separate column rather than a reading of `built_at`, which means when
    #: the file was made and must go on meaning only that. The two differ for
    #: every card that is enqueued and not yet rendered, which during results
    #: week is every card in the school for a minute or two, and a column whose
    #: name stops describing what it holds is how a stale claim survives review.
    #:
    #: Read by `renders.enqueue_if_pending()`, which will not queue a second job
    #: for a card queued inside `RE_ENQUEUE_AFTER`. Written by the enqueuer and
    #: by nothing else: a render that succeeds writes `built_at` through
    #: `auto_now` and leaves this alone, so "asked for at 09:00, made at 09:01"
    #: stays legible afterwards.
    last_enqueued_at = models.DateTimeField(null=True, blank=True)

    built_at = models.DateTimeField(auto_now=True)

    class Meta:
        # Local columns only, for the reason `ReleasedCard.Meta` gives.
        ordering = ["-built_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(state=PdfState.PENDING, content__isnull=True, error="")
                    | Q(state=PdfState.BUILT, content__isnull=False, error="")
                    | (Q(state=PdfState.FAILED, content__isnull=True) & ~Q(error=""))
                ),
                name="a_card_pdf_is_pending_a_file_or_a_reason",
            ),
            models.CheckConstraint(
                # `byte_size__isnull=False` is not redundant beside the
                # `Length` comparison, and removing it silently reopens the
                # hole. With `byte_size` NULL the comparison is NULL, not
                # false, and Postgres counts a CHECK that evaluates to NULL as
                # satisfied — so the length test alone would accept the very
                # row this constraint was first written to refuse. An explicit
                # `IS NOT NULL` in the same AND makes that branch false.
                condition=Q(content__isnull=True, byte_size__isnull=True)
                | Q(
                    content__isnull=False,
                    byte_size__isnull=False,
                    byte_size=Length("content"),
                ),
                name="a_card_pdf_knows_its_own_size",
            ),
        ]

    def __str__(self):
        if self.state == PdfState.PENDING:
            return f"{self.card_id}: not built yet"
        if self.content is None:
            return f"{self.card_id}: no file — {self.error[:40]}"
        return f"{self.card_id}: {self.byte_size} bytes"


class CheckerPinsAreAppendOnly(Exception):
    """A checker PIN row was edited or deleted. See `CheckerPin`."""


class CheckerPin(models.Model):
    """The digest of one result-checker PIN, for one child and one term. D11.

    `docs/messaging.md` D11: a family with no account opens their child's card on
    the school's own host with the admission number and a twelve-digit PIN from
    a paper slip. `results.checker` mints the PINs and checks them.

    **Only the digest is kept**, `schools.models.hash_token()`'s SHA-256, as
    codes and invitation tokens are kept. The raw PIN exists in one place, the
    slips PDF the principal downloads, and that is not stored either. Like a
    sign-in code and unlike an invitation token, a PIN is short enough that a
    lookup by digest alone could land on somebody else's, so every lookup is
    scoped to the child the admission number names first
    (`GuardianContactCode` makes the same argument).

    ## The newest row is the live one, and that is how a PIN is revoked

    Printing a new slip for a lost one writes a new row; the older rows for the
    same child and term stop opening anything, because `results.checker` reads
    only the newest. So revoking is writing, and nothing here is ever updated.
    A `revoked_at` column would be a mutable column where the history matters
    (operating rule 4), and this way the table also says every slip that was
    ever printed for a child, by whom, and when.

    ## Append-only

    Both layers, as everywhere in this app: `save()` and `delete()` refuse, and
    a trigger refuses what never calls them.
    """

    #: A bare id into `accounts.Membership`, as every per-child column here is.
    student_membership_id = models.PositiveBigIntegerField()

    #: The term whose card this PIN opens. `cards.card_for()` picks the card, the
    #: same call the card route makes, so a revised card is the one served.
    term = models.ForeignKey(
        "academics.Term", related_name="checker_pins", on_delete=models.PROTECT
    )

    #: SHA-256 of the twelve digits. Not unique: see the class docstring.
    pin_hash = models.CharField(max_length=64)

    #: The `User` who printed the slip, like `ReleasedCard.released_by_id`.
    minted_by_id = models.PositiveBigIntegerField()
    minted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["student_membership_id", "term_id", "id"]
        indexes = [
            # Every read is "the newest PIN of these children", so this is the
            # one index the table needs.
            models.Index(
                fields=["student_membership_id", "term", "-id"],
                name="checker_pin_newest_first",
            ),
        ]

    def __str__(self):
        return f"PIN for {self.student_membership_id}, term {self.term_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise CheckerPinsAreAppendOnly(
                f"PIN {self.pk} has been printed and cannot be changed. Print a "
                f"new slip instead, which stops this one opening anything."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise CheckerPinsAreAppendOnly(
            f"PIN {self.pk} cannot be deleted. Print a new slip instead, which "
            f"stops this one opening anything."
        )


class HealthLocked(Exception):
    """A health record for a term whose card has gone home was written."""


class HealthRecord(models.Model):
    """One child's physical development and health for one term.

    The Ogun State report sheet's section of that name (`docs/ogun-template.md`
    part 3): height in metres and weight in kilograms at the beginning and the
    end of term, days absent through illness, and the nature of the illness.
    Entered by the class teacher (`results.health`).

    **Sensitive children's health data, and readable by four people only:** the
    child's class teacher for that term, the principal, a school administrator,
    and the child's guardians (`health.may_see()`). It is in no payload anybody
    else reads: not the card payload (`card_api.ReportCardOut`, which the
    result checker's PIN holder and every member of staff are served), not a
    broadsheet, a class list or an export. Those surfaces have no field for it,
    and the tests in `results/tests/test_health.py` read their raw bytes.

    Every column may be blank: a teacher fills in what was measured.

    **It stops changing when the card goes home.** A trigger
    (`0029`'s `results_health_stops_at_release`) refuses INSERT, UPDATE and
    DELETE for a (child, term) that has a `ReleasedCard`, the artefact rule
    `docs/operating-rules.md` rule 1 states. So the card reads this row live
    and still says what it said when it was released.
    """

    term = models.ForeignKey(
        "academics.Term", related_name="health_records", on_delete=models.PROTECT
    )
    student_membership_id = models.PositiveBigIntegerField(db_index=True)

    height_start_m = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    height_end_m = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    weight_start_kg = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    weight_end_kg = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    days_absent_ill = models.PositiveSmallIntegerField(null=True, blank=True)
    illness = models.CharField(max_length=120, blank=True, default="")

    entered_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    #: The bounds the constraints below hold, for the service to say in words.
    HEIGHT_RANGE = (Decimal("0.50"), Decimal("2.50"))
    WEIGHT_RANGE = (Decimal("5.0"), Decimal("250.0"))
    MAX_DAYS_ILL = 200

    class Meta:
        ordering = ["term_id", "student_membership_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["term", "student_membership_id"],
                name="one_health_record_per_child_per_term",
            ),
            models.CheckConstraint(
                condition=(Q(height_start_m__isnull=True) | Q(height_start_m__range=(Decimal("0.50"), Decimal("2.50"))))
                & (Q(height_end_m__isnull=True) | Q(height_end_m__range=(Decimal("0.50"), Decimal("2.50")))),
                name="a_childs_height_is_in_metres",
            ),
            models.CheckConstraint(
                condition=(Q(weight_start_kg__isnull=True) | Q(weight_start_kg__range=(Decimal("5.0"), Decimal("250.0"))))
                & (Q(weight_end_kg__isnull=True) | Q(weight_end_kg__range=(Decimal("5.0"), Decimal("250.0")))),
                name="a_childs_weight_is_in_kilograms",
            ),
            models.CheckConstraint(
                condition=Q(days_absent_ill__isnull=True) | Q(days_absent_ill__lte=200),
                name="days_ill_fit_in_a_term",
            ),
        ]

    def __str__(self):
        return f"health of membership {self.student_membership_id} ({self.term_id})"


class OgseraMapping(models.Model):
    """Which column of an OGSERA spreadsheet holds which Classnode value.

    `docs/ogun-template.md` part 6. One row per school, in its own schema, so
    one school's mapping is never another's to read. `columns` maps a heading,
    as `results.ogsera.heading_key()` normalises it, to a field key from
    `ogsera.FIELDS` or a trait (`trait:<id>`); a heading not in it is left
    alone. `headings` keeps each heading as the template spelt it, for the
    page to show. Edited by the office whenever OGSERA changes a template.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    columns = models.JSONField(default=dict)
    headings = models.JSONField(default=dict)
    updated_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="one_ogsera_mapping_per_school"),
        ]

    def __str__(self):
        return f"OGSERA mapping: {len(self.columns)} columns"


class ConductSettingChange(models.Model):
    """One change to what the conduct and skills sections print. Written once.

    The log behind the report card settings page: who changed it and when.
    `docs/operating-rules.md` rule 8 says a decision that leaves an artefact
    needs no log and one that leaves only an edited row does. Turning a section
    off, hiding a trait, renaming one or relabelling a point of the scale leaves
    exactly that: a changed row, with the previous value gone. So the change is
    a row of its own.

    ## The words are copied, not joined (rule 2)

    `summary` is a sentence written at the time ("Renamed Neatness to Tidiness"),
    and `by_name` is the person's name as it stood then. A trait is renamed
    again next term and a person's name is corrected; neither may reach back
    into this record. `by_id` is a bare `User` id, nullable, on
    `docs/tenancy.md`'s policy: a change can come from the Ogun template's
    setup, which has the school's choice behind it and no further person.

    ## Append-only

    `save()` refuses an edit and a trigger (migration `0034`) refuses what never
    calls it.
    """

    class Kind(models.TextChoices):
        SECTION_ON = "section_on", "Section switched on"
        SECTION_OFF = "section_off", "Section switched off"
        TRAIT_ADDED = "trait_added", "Trait added"
        TRAIT_RENAMED = "trait_renamed", "Trait renamed"
        TRAIT_HIDDEN = "trait_hidden", "Trait hidden"
        TRAIT_SHOWN = "trait_shown", "Trait shown"
        TRAITS_REORDERED = "traits_reordered", "Traits reordered"
        SCALE_LABEL = "scale_label", "Scale label changed"
        TEMPLATE_APPLIED = "template_applied", "Ogun State template applied"

    kind = models.CharField(max_length=24, choices=Kind)
    #: A `TraitGroup` value, or blank for a change that is not about one section.
    group = models.CharField(max_length=16, blank=True)
    summary = models.CharField(max_length=255)

    by_id = models.PositiveBigIntegerField(null=True, blank=True)
    by_name = models.CharField(max_length=255, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise ValueError("A settings change is written once and never edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("A settings change is a record and is never deleted.")

    def __str__(self):
        return f"{self.at:%Y-%m-%d %H:%M} {self.summary}"


class PrintState(models.TextChoices):
    """Where one "Print report cards" job has got to.

    `BUILDING` carries a heartbeat (`ClassCardPrint.heartbeat_at`), written after
    every card. The queue hands a message to a second worker when the first has
    held it past the broker's visibility timeout, and a long class can take that
    long on a slow server: the second worker reads a fresh heartbeat and leaves
    the job to the first. A heartbeat gone stale means the first worker died,
    and then the job is taken over (`results.class_print.claim`).
    """

    PENDING = "pending", "Waiting to start"
    BUILDING = "building", "Being made"
    READY = "ready", "Ready to download"
    FAILED = "failed", "Could not be made"


class PrintKind(models.TextChoices):
    """What a `ClassCardPrint` row made. All three go through the one job path."""

    CARDS = "cards", "Report cards"
    #: The master broadsheet as a landscape PDF (`results.broadsheet_files`).
    BROADSHEET_PDF = "broadsheet_pdf", "Broadsheet (PDF)"
    #: The same table as an Excel file.
    BROADSHEET_XLSX = "broadsheet_xlsx", "Broadsheet (Excel)"


class ClassCardPrint(models.Model):
    """One press of "Print report cards": who asked, for what, and what was made.

    **This row is the print log, and it is kept.** The file it made is removed
    a day later (`files.service.sweep`), and this row stays, saying who printed
    which class's cards for which term, whether they were a preview or the
    released cards, and how many. `docs/class-print.md`.

    Names are copied when the row is written, so the log still reads correctly
    after a class or a person is renamed (`docs/operating-rules.md` rule 2).
    The person is a bare id: users are in `public`, and a school's table does
    not point across schemas (`docs/tenancy.md`).
    """

    class_group = models.ForeignKey(
        "academics.ClassGroup", related_name="card_prints", on_delete=models.PROTECT
    )
    term = models.ForeignKey(
        "academics.Term", related_name="card_prints", on_delete=models.PROTECT
    )
    class_group_name = models.CharField(max_length=255)
    term_label = models.CharField(max_length=255)

    requested_by_id = models.PositiveBigIntegerField()
    requested_by_name = models.CharField(max_length=255)
    #: The roles they printed in, as they were then ("principal", "teacher").
    requested_by_roles = models.CharField(max_length=100, blank=True, default="")

    #: What was asked for. The report cards, or the class's master broadsheet
    #: as a PDF or as an Excel file: one log and one job path for all three
    #: (`docs/broadsheet.md`). A broadsheet is always the whole class.
    kind = models.CharField(max_length=16, choices=PrintKind, default=PrintKind.CARDS)
    #: The paper a broadsheet PDF was made for ("A3" or "A4", landscape). Blank
    #: for report cards, which are A4 portrait, and for an Excel file.
    paper = models.CharField(max_length=2, blank=True, default="")

    #: The children asked for, by membership id; empty for the whole class.
    student_ids = models.JSONField(default=list, blank=True)
    #: What the job found and printed: a preview (not yet released, and
    #: watermarked on every page) or the released cards. Null until it knows.
    preview = models.BooleanField(null=True, blank=True)
    #: How many cards are in the file (for a broadsheet, how many children it
    #: has a row for). Null until it is made.
    card_count = models.PositiveIntegerField(null=True, blank=True)

    state = models.CharField(max_length=8, choices=PrintState, default=PrintState.PENDING)
    #: Progress, for the page: cards done of cards to do.
    done = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    #: The `files.StoredFile` key of the PDF, once made.
    file_key = models.CharField(max_length=32, blank=True, default="")
    #: What went wrong, for whoever debugs it. Not shown to the person.
    error = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    last_enqueued_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(state="ready") | (~Q(file_key="") & Q(card_count__isnull=False) & Q(preview__isnull=False)),
                name="results_a_ready_print_has_its_file",
            ),
            models.CheckConstraint(
                condition=~Q(state="failed") | ~Q(error=""),
                name="results_a_failed_print_says_why",
            ),
        ]

    def __str__(self):
        kind = "preview" if self.preview else "cards"
        return f"{self.class_group_name} {self.term_label} {kind} ({self.state})"


# -- The national CA upload (`docs/national-ca.md`) -----------------------------


class NationalCaRecordIsKept(Exception):
    """A national CA record was asked to change or go. It never does."""


class _AppendOnly(models.Model):
    """Refuses a second save and a delete, for the developer. The rule is the trigger."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise NationalCaRecordIsKept(f"{type(self).__name__} {self.pk} is a record and does not change.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise NationalCaRecordIsKept(f"{type(self).__name__} {self.pk} is a record and is never deleted.")


class NationalCaUpload(_AppendOnly):
    """A class's CA for one term was uploaded to the exam bodies' portal. Append-only.

    The principal or the EMIS officer says so on the national CA page, after
    uploading the file this platform made. From then on the CA marks it covered
    may not change (the guidelines: past CA must not be altered), unless the
    principal reopens it, which is a `NationalCaReopen` row with a reason.

    **What it covers is written down cell by cell** (`NationalCaUploadCell`), every
    CA paper of the class's subjects for every child on the roster when it was
    marked. The lock asks those rows, never the child's class today: a child moved
    after the upload is still covered for the CA that went up, and a child placed
    since is not (`docs/operating-rules.md` rule 1). Names are copied (rule 2).
    """

    class_group = models.ForeignKey("academics.ClassGroup", related_name="+", on_delete=models.PROTECT)
    term = models.ForeignKey("academics.Term", related_name="+", on_delete=models.PROTECT)
    class_group_name = models.CharField(max_length=64)
    term_label = models.CharField(max_length=64)
    marked_by_id = models.PositiveBigIntegerField()
    marked_by_name = models.CharField(max_length=255)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["term", "class_group"])]

    def __str__(self):
        return f"{self.class_group_name} {self.term_label} uploaded by {self.marked_by_name}"


class NationalCaUploadCell(models.Model):
    """One CA paper of one child that an upload covered. Written with it; append-only.

    Bare ids, not keys: a paper with no marks may still be removed from the
    curriculum, and its record of having been uploaded empty stays.
    """

    upload = models.ForeignKey(NationalCaUpload, related_name="cells", on_delete=models.PROTECT)
    assessment_id = models.PositiveBigIntegerField()
    student_membership_id = models.PositiveBigIntegerField()

    class Meta:
        indexes = [models.Index(fields=["assessment_id", "student_membership_id"])]
        constraints = [
            models.UniqueConstraint(
                fields=["upload", "assessment_id", "student_membership_id"],
                name="an_upload_covers_a_cell_once",
            ),
        ]


class NationalCaReopen(_AppendOnly):
    """The principal reopened an uploaded class's CA, and why. Append-only.

    One per upload at most: reopened is the end of that upload. Marking the class
    uploaded again makes a new `NationalCaUpload`.
    """

    upload = models.OneToOneField(NationalCaUpload, related_name="reopen", on_delete=models.PROTECT)
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    #: In the principal's words. Required, here and in the service.
    reason = models.TextField()
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(reason__regex=r"\S"), name="a_ca_reopen_says_why"),
        ]

    def __str__(self):
        return f"reopened by {self.by_name}"


class ClassYear(models.TextChoices):
    """The six years of secondary school, in order. What the CA ledger keys a term on."""

    JSS1 = "jss1", "JSS 1"
    JSS2 = "jss2", "JSS 2"
    JSS3 = "jss3", "JSS 3"
    SS1 = "ss1", "SS 1"
    SS2 = "ss2", "SS 2"
    SS3 = "ss3", "SS 3"


class PriorSchoolCa(_AppendOnly):
    """CA a child earned at the school they transferred from. Read-only history.

    Added on the child's record by the principal or the EMIS officer, per session,
    term and subject, with the previous school's name and NSIN. Never edited and
    never deleted, by a trigger. A second row for the same session, term and
    subject is a correction: the latest is the one the national CA file carries,
    and the record shows both.

    The child is a bare id into the shared `Membership` table; the subject's name
    is copied (rule 2), so it reads the same after a subject is renamed.
    """

    student_membership_id = models.PositiveBigIntegerField(db_index=True)
    student_name = models.CharField(max_length=255)
    session = models.CharField(max_length=9)
    term_name = models.CharField(max_length=16, choices=TermName)
    subject_id = models.PositiveBigIntegerField(null=True, blank=True)
    subject_name = models.CharField(max_length=100)
    #: The class they were in there that year, for the CA ledger. Blank on a row
    #: added before it was asked: the ledger then counts back and says so.
    class_year = models.CharField(max_length=4, choices=ClassYear, blank=True, default="", db_default="")
    ca_total = models.PositiveSmallIntegerField()
    ca_maximum = models.PositiveSmallIntegerField()
    previous_school_name = models.CharField(max_length=200)
    previous_school_nsin = models.CharField(max_length=64, blank=True, default="")
    teacher_name = models.CharField(max_length=255, blank=True, default="")
    recorded_by_id = models.PositiveBigIntegerField()
    recorded_by_name = models.CharField(max_length=255)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-session", "term_name", "subject_name", "-at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(session__regex=r"^[0-9]{4}/[0-9]{4}$"), name="a_prior_ca_session_is_a_session"),
            models.CheckConstraint(condition=Q(term_name__in=["first", "second", "third"]), name="a_prior_ca_term_is_a_term"),
            models.CheckConstraint(condition=Q(ca_maximum__gte=1), name="a_prior_ca_is_out_of_something"),
            models.CheckConstraint(condition=Q(ca_total__lte=F("ca_maximum")), name="a_prior_ca_fits_its_maximum"),
            models.CheckConstraint(condition=Q(previous_school_name__regex=r"\S"), name="a_prior_ca_names_its_school"),
            models.CheckConstraint(condition=Q(subject_name__regex=r"\S"), name="a_prior_ca_names_its_subject"),
            models.CheckConstraint(condition=Q(class_year__in=["", *ClassYear.values]), name="a_prior_ca_year_is_a_class_year"),
        ]

    def __str__(self):
        return f"{self.student_name}: {self.subject_name} {self.term_name} {self.session} at {self.previous_school_name}"


# -- The CA ledger (`docs/ca-ledger.md`) -------------------------------------------


class CaExam(models.TextChoices):
    """Which sheet: SS 1 to SS 3 for WAEC, JSS 1 to JSS 3 for NECO."""

    WAEC = "waec", "WAEC CASS"
    NECO = "neco", "NECO BECE"


class CaSheetSubmission(_AppendOnly):
    """One subject's CASS or BECE sheet for one class was submitted. Append-only.

    What went is written down term by term (`CaSheetTerm`), and those rows are what
    the lock asks, never a student's class today. In force until a `CaSheetReopen`.
    Marked again when a later term is approved: the new row covers it, and the
    earlier ones stay in force. Names are copied.
    """

    exam = models.CharField(max_length=8, choices=CaExam)
    class_group = models.ForeignKey("academics.ClassGroup", related_name="+", on_delete=models.PROTECT)
    class_group_name = models.CharField(max_length=64)
    session = models.CharField(max_length=9)
    subject = models.ForeignKey("gradebook.Subject", related_name="+", on_delete=models.PROTECT)
    subject_name = models.CharField(max_length=100)
    marked_by_id = models.PositiveBigIntegerField()
    marked_by_name = models.CharField(max_length=255)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["class_group", "session", "exam"], name="ca_sheet_of_a_class")]
        constraints = [
            models.CheckConstraint(condition=Q(exam__in=CaExam.values), name="a_ca_sheet_is_waec_or_neco"),
        ]

    def __str__(self):
        return f"{self.subject_name}, {self.class_group_name} {self.session} ({self.get_exam_display()})"


class CaSheetTerm(_AppendOnly):
    """One student's CA for one term, as a submitted sheet carried it. Append-only.

    The score and maximum are blank where the term was approved with a CA mark
    missing: the sheet showed it missing, and it stays so until reopened. `term_id`
    is blank for CA from a previous school, which `source_school` then names.
    """

    submission = models.ForeignKey(CaSheetSubmission, related_name="terms", on_delete=models.PROTECT)
    student_membership_id = models.PositiveBigIntegerField()
    student_name = models.CharField(max_length=255)
    class_year = models.CharField(max_length=4, choices=ClassYear)
    session = models.CharField(max_length=9)
    term_name = models.CharField(max_length=16, choices=TermName)
    #: A bare id: the record outlives anything done to the term.
    term_id = models.PositiveBigIntegerField(null=True, blank=True)
    score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    maximum = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    source_school = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        indexes = [models.Index(fields=["student_membership_id", "term_id"], name="ca_sheet_term_of_a_student")]
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "student_membership_id", "session", "term_name"],
                name="a_ca_sheet_carries_a_term_once",
            ),
            models.CheckConstraint(
                condition=Q(score__isnull=True, maximum__isnull=True) | Q(score__isnull=False, maximum__gt=0),
                name="a_submitted_ca_is_out_of_something",
            ),
        ]


class CaSheetReopen(_AppendOnly):
    """The principal reopened a submitted sheet, and why. One per submission."""

    submission = models.OneToOneField(CaSheetSubmission, related_name="reopen", on_delete=models.PROTECT)
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    reason = models.TextField()
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(reason__regex=r"\S"), name="a_ca_sheet_reopen_says_why"),
        ]


class CaYearChoice(_AppendOnly):
    """Which session of a repeated year a student's sheets use, and why. Append-only.

    The latest row for a student and year is the one in use. With none, the sheets
    use the latest session at that year.
    """

    student_membership_id = models.PositiveBigIntegerField()
    student_name = models.CharField(max_length=255)
    class_year = models.CharField(max_length=4, choices=ClassYear)
    session = models.CharField(max_length=9)
    reason = models.TextField()
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["student_membership_id", "class_year"], name="ca_year_choice_of_a_student")]
        constraints = [
            models.CheckConstraint(condition=Q(reason__regex=r"\S"), name="a_ca_year_choice_says_why"),
            models.CheckConstraint(condition=Q(class_year__in=ClassYear.values), name="a_ca_year_choice_is_a_class_year"),
        ]
