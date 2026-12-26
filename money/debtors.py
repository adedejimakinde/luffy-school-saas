"""Who owes, and how the total is made. `docs/money-reports.md`, "The debtor list".

Everything is folded from `fees_feeledgerentry` here and now: no total is stored. A
reversal counts as the kind it undoes, the ledger's own convention
(`home.summary`, `fees.api`). Only children above zero are debtors, and a family in
credit is never netted against one that owes (`fees.outstanding`).
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from django.db.models import F, Max, Q, Sum
from django.db.models.functions import Coalesce

from academics.models import ClassGroup, ClassPlacement, Departure
from accounts.models import (
    LIVE_STATUSES,
    ContactChannel,
    GuardianContact,
    Guardianship,
    Membership,
    MembershipStatus,
    Role,
)
from fees.models import FeeEntryKind, FeeLedgerEntry

from . import periods

#: The two sections that are not classes.
LEFT, UNPLACED = "left", "none"
LEFT_TITLE, UNPLACED_TITLE = "Left the school", "Not in a class this term"

#: The kind an entry counts as: its own, or for a reversal the kind it undoes.
COUNTS_AS = Coalesce(F("reverses__kind"), F("kind"))


@dataclass
class Debtor:
    student_membership_id: int
    student: str
    reference: str
    #: The class this term, or for a child who left the last one they were in.
    class_name: str
    guardian: str = ""
    phone: str = ""
    brought_forward_kobo: int = 0
    billed_kobo: int = 0
    discounts_kobo: int = 0
    paid_kobo: int = 0
    owed_kobo: int = 0
    last_payment_on: Optional[date] = None


#: The columns that are added up, per section and for the school.
SUMS = ("brought_forward_kobo", "billed_kobo", "discounts_kobo", "paid_kobo", "owed_kobo")


def add_up(rows) -> dict:
    return {name: sum(getattr(row, name) for row in rows) for name in SUMS}


@dataclass
class Section:
    #: A class's id as text, `LEFT` or `UNPLACED`.
    key: str
    title: str
    rows: list

    @property
    def totals(self) -> dict:
        return add_up(self.rows)


@dataclass(frozen=True)
class Working:
    """How the whole school's total owed is made, line by line, from the ledger's own rows.

    `brought_forward + billed - discounts - payments + refunds + reversals`, which is the
    sum of every entry up to this term, is `owed - credit`.
    """

    brought_forward_kobo: int
    billed_kobo: int
    discounts_kobo: int
    payments_kobo: int
    refunds_kobo: int
    #: Signed: what reversing charges, discounts and payments did to the balance.
    reversals_kobo: int
    credit_kobo: int
    owed_kobo: int


@dataclass(frozen=True)
class Filters:
    section: str = ""
    least_kobo: int = 0
    earlier_only: bool = False

    def __bool__(self):
        return bool(self.section or self.least_kobo or self.earlier_only)


@dataclass
class DebtorList:
    term: object
    filters: Filters
    sections: list = field(default_factory=list)
    #: The whole school's, so None once the list is narrowed.
    working: Optional[Working] = None

    @property
    def rows(self) -> list:
        return [row for section in self.sections for row in section.rows]

    @property
    def totals(self) -> dict:
        return add_up(self.rows)


def _accounts(earlier_ids, term):
    """One row per child with any entry up to and including `term`."""
    counts_as = {
        "billed": Q(term=term, counts_as=FeeEntryKind.CHARGE),
        "discounts": Q(term=term, counts_as=FeeEntryKind.DISCOUNT),
        "paid": Q(term=term, counts_as__in=(FeeEntryKind.PAYMENT, FeeEntryKind.REFUND)),
        "earlier": Q(term_id__in=earlier_ids),
    }
    return (
        FeeLedgerEntry.objects.filter(term_id__in=[*earlier_ids, term.pk])
        .annotate(counts_as=COUNTS_AS)
        .order_by()
        .values("student_membership_id")
        .annotate(
            owed=Sum("amount_kobo"),
            last_payment=Max(
                "effective_on", filter=Q(kind=FeeEntryKind.PAYMENT, reversed_by__isnull=True)
            ),
            **{name: Sum("amount_kobo", filter=which) for name, which in counts_as.items()},
        )
    )


def _working(earlier_ids, term, owed_kobo, credit_kobo) -> Working:
    kinds = {
        kind.value: Sum("amount_kobo", filter=Q(term=term, kind=kind)) for kind in FeeEntryKind
    }
    found = FeeLedgerEntry.objects.filter(term_id__in=[*earlier_ids, term.pk]).order_by().aggregate(
        earlier=Sum("amount_kobo", filter=Q(term_id__in=earlier_ids)), **kinds
    )
    sums = {name: total or 0 for name, total in found.items()}
    return Working(
        brought_forward_kobo=sums["earlier"],
        billed_kobo=sums["charge"],
        discounts_kobo=-sums["discount"],
        payments_kobo=-sums["payment"],
        refunds_kobo=sums["refund"],
        reversals_kobo=sums["reversal"],
        credit_kobo=credit_kobo,
        owed_kobo=owed_kobo,
    )


def _phone(contacts, entered) -> str:
    """The number the school entered, else the live link's own phone channel."""
    if entered:
        return "" if "@" in entered else entered
    return next((c.value for c in contacts if c.channel_type == ContactChannel.PHONE), "")


def guardians_of(school, student_ids) -> dict:
    """`{student membership id: (name, phone)}`, one guardian each. The bus list asks it too
    (`transport.lists`), so a school rings the same person from both.

    A guardian's own name and channels are shown only where their link to this school is
    live, the roll's rule (`accounts.enrolment_api._guardian_out`): otherwise only what
    this school typed in.
    """
    links = list(
        Guardianship.objects.filter(student_id__in=student_ids, student__school=school)
        .select_related("guardian")
        .order_by("-is_primary_contact", "-receives_invoices", "pk")
    )
    chosen = {}
    for link in links:
        chosen.setdefault(link.student_id, link)
    people = {link.guardian_id for link in chosen.values()}
    live = set(
        Membership.objects.filter(
            user_id__in=people, school=school, role=Role.PARENT, status=MembershipStatus.ACTIVE
        ).values_list("user_id", flat=True)
    )
    contacts = {}
    for contact in GuardianContact.objects.filter(
        guardian__user_id__in=live, revoked_at__isnull=True
    ).select_related("guardian"):
        contacts.setdefault(contact.guardian.user_id, []).append(contact)
    return {
        sid: (
            link.entered_name or (link.guardian.full_name if link.guardian_id in live else ""),
            _phone(contacts.get(link.guardian_id, []), link.entered_contact),
        )
        for sid, link in chosen.items()
    }


def _last_classes(student_ids) -> dict:
    """The last class each child who left was in, from their kept placements, or from the
    departure that took them out of it."""
    found = dict(
        ClassPlacement.objects.filter(student_membership_id__in=student_ids)
        .order_by("term__starts_on", "term_id")
        .values_list("student_membership_id", "class_group__name")
    )
    # A departure lists the unfinished terms it emptied, which come after any kept.
    for sid, left in Departure.objects.filter(student_membership_id__in=student_ids).order_by("id").values_list(
        "student_membership_id", "classes_left"
    ):
        if left:
            found[sid] = left.split(",")[0]
    return found


def _frozen(student_ids) -> dict:
    """Names from the ledger itself, for an id no membership of this school answers to."""
    rows = FeeLedgerEntry.objects.filter(student_membership_id__in=student_ids).order_by("id")
    return {
        e["student_membership_id"]: (e["student_name"], e["student_reference"])
        for e in rows.values("student_membership_id", "student_name", "student_reference")
    }


def total_owed(term, terms) -> int:
    """The debtor list's total for a term, without the list."""
    earlier_ids = [t.pk for t in periods.before(terms, term)]
    balances = (
        FeeLedgerEntry.objects.filter(term_id__in=[*earlier_ids, term.pk])
        .order_by().values("student_membership_id").annotate(owed=Sum("amount_kobo"))
    )
    return sum(row["owed"] for row in balances if row["owed"] > 0)


def totals_by_section(school, term, terms=None) -> DebtorList:
    """The whole list with no guardian looked up: what the overview adds up."""
    return build(school, term, terms=terms, contacts=False)


def build(school, term, filters=Filters(), *, terms=None, contacts=True) -> DebtorList:
    terms = terms if terms is not None else periods.in_order()
    earlier_ids = [t.pk for t in periods.before(terms, term)]

    accounts, credit = {}, 0
    for row in _accounts(earlier_ids, term):
        if row["owed"] > 0:
            accounts[row["student_membership_id"]] = row
        else:
            credit -= row["owed"]
    owed = sum(row["owed"] for row in accounts.values())

    members = {
        m.pk: m for m in Membership.objects.filter(pk__in=accounts, school=school).select_related("user")
    }
    missing = [sid for sid in accounts if sid not in members]
    frozen = _frozen(missing) if missing else {}
    placed = dict(
        ClassPlacement.objects.filter(term=term, student_membership_id__in=accounts).values_list(
            "student_membership_id", "class_group_id"
        )
    )
    # Not the classes of a section that is switched off (`docs/sections.md`). A child there who
    # owes is still listed, as in no class, so the list still adds up to the ledger.
    groups = {g.pk: g for g in ClassGroup.objects.filter(hidden_by_section=False).order_by("level", "name", "pk")}
    gone = [sid for sid in accounts if sid not in members or members[sid].status not in LIVE_STATUSES]
    last = _last_classes(gone) if gone else {}

    rows = {}
    gone = set(gone)
    for sid, account in accounts.items():
        member = members.get(sid)
        if sid in gone:
            key, class_name = LEFT, last.get(sid, "")
        elif placed.get(sid) in groups:
            key, class_name = str(placed[sid]), groups[placed[sid]].name
        else:
            key, class_name = UNPLACED, ""
        brought = account["earlier"] or 0
        if filters.section and key != filters.section:
            continue
        if account["owed"] < filters.least_kobo or (filters.earlier_only and brought <= 0):
            continue
        rows.setdefault(key, []).append(Debtor(
            student_membership_id=sid,
            student=member.name if member else frozen[sid][0],
            reference=(member.reference if member else frozen[sid][1]) or "",
            class_name=class_name,
            brought_forward_kobo=brought,
            billed_kobo=account["billed"] or 0,
            discounts_kobo=-(account["discounts"] or 0),
            paid_kobo=-(account["paid"] or 0),
            owed_kobo=account["owed"],
            last_payment_on=account["last_payment"],
        ))

    if contacts and rows:
        guardians = guardians_of(school, [r.student_membership_id for found in rows.values() for r in found])
        for found in rows.values():
            for row in found:
                row.guardian, row.phone = guardians.get(row.student_membership_id, ("", ""))

    titles = [(str(g.pk), g.name) for g in groups.values()] + [(LEFT, LEFT_TITLE), (UNPLACED, UNPLACED_TITLE)]
    sections = [
        Section(key, title, sorted(rows[key], key=lambda r: (-r.owed_kobo, r.student, r.student_membership_id)))
        for key, title in titles
        if key in rows
    ]
    return DebtorList(
        term=term,
        filters=filters,
        sections=sections,
        working=None if filters else _working(earlier_ids, term, owed, credit),
    )


__all__ = [
    "COUNTS_AS", "Debtor", "DebtorList", "Filters", "LEFT", "Section", "UNPLACED", "Working", "build",
    "total_owed", "totals_by_section",
]
