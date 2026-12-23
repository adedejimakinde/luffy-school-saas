"""What is still missing from each child's enrolment details, class by class.

The details Oyo schools are asked for: the name as on the birth certificate, the
date of birth, the state and LGA of origin, a photo, the NIN and the NLIN. A
child is listed when any of them is blank, with each blank named. It writes
nothing, and names no NIN: only that there is none.

For the office that keeps a child's details (`may_see()`, the same roles as
`academics.details`), so never a teacher or a parent.
"""

import csv
import io

from accounts.models import Membership, Role

from . import details, national
from .models import ClassPlacement
from .services import can_place_students

MAY_NOT_SEE = "The enrolment details check is for a principal or an administrator of the school."


def may_see(actor, school) -> bool:
    return can_place_students(actor, school)


def missing_of(row, ids) -> list:
    """What a child lacks. `row` is their `details_for()` row or None, `ids` their
    `national.ids_for()` entry or None."""
    missing = []
    if not (row and row.name_as_on_birth_certificate):
        missing.append("name on birth certificate")
    if not (row and row.date_of_birth):
        missing.append("date of birth")
    if not (row and row.state_of_origin):
        missing.append("state of origin")
    if not (row and row.lga_of_origin):
        missing.append("LGA of origin")
    if not (row and row.has_photo):
        missing.append("photo")
    if not (ids and ids["has_nin"]):
        missing.append("NIN")
    if not (ids and ids["nlin"]):
        missing.append("NLIN")
    return missing


def check(school, term, classes) -> list:
    """One entry per class: who in it lacks what. A fixed number of queries.

    Each entry is `{class_group_id, name, size, students}`, and each student
    `{student_membership_id, name, reference, missing}`, by name. A child whose
    enrolment has ended is not listed.
    """
    placed = {}
    for class_id, student_id in ClassPlacement.objects.filter(term=term, class_group__in=classes).values_list(
        "class_group_id", "student_membership_id"
    ):
        placed.setdefault(class_id, []).append(student_id)
    ids = [s for students in placed.values() for s in students]
    members = {
        m.pk: m
        for m in Membership.objects.filter(pk__in=ids, school=school, role=Role.STUDENT)
        .live()
        .select_related("user")
    }
    rows = details.details_for(members)
    numbers = national.ids_for(members, show_nin=True)

    out = []
    for group in classes:
        here = [members[s] for s in placed.get(group.pk, []) if s in members]
        students = []
        for member in here:
            missing = missing_of(rows.get(member.pk), numbers.get(member.pk))
            if missing:
                students.append(
                    {
                        "student_membership_id": member.pk,
                        "name": member.display_name or member.user.full_name or member.user.username,
                        "reference": member.reference,
                        "missing": missing,
                    }
                )
        students.sort(key=lambda s: (s["name"].lower(), s["student_membership_id"]))
        out.append({"class_group_id": group.pk, "name": group.name, "size": len(here), "students": students})
    return out


COLUMNS = ("Class", "Admission number", "Student name", "Missing")


def write_csv(entries) -> bytes:
    """One row per child with something missing. UTF-8 with a byte-order mark,
    so Excel opens names with their accents intact."""
    from results.national_ca import _csv_cell

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for entry in entries:
        for student in entry["students"]:
            writer.writerow(
                [
                    _csv_cell(v)
                    for v in (entry["name"], student["reference"], student["name"], ", ".join(student["missing"]))
                ]
            )
    return ("\ufeff" + out.getvalue()).encode("utf-8")
