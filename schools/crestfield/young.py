"""Crestfield's nursery and primary: five small classes beside the secondary school.

Small on purpose. A visit sees the section switcher, a primary class marked by its class
teacher on the Standard report card, and nursery registers and fees, without the secondary
demo changing: these pupils are dealt from a seed of their own, so every student, mark and
naira of JSS 1A to SS 3B is what it was. `docs/sections.md`.

- **Primary 3**: marked and released, so there is a primary report card to open.
- **Primary 6**: submitted and checked, waiting on the principal.
- **Primary 1**: still with its class teacher, so there are scores to enter.
- **Nursery 1 and Nursery 2**: registers, parents and fees. No report card yet.
"""

import random

from . import people as cast

#: `(class, level)`: the numbers are `schools.sections`' own.
CLASSES = (("Nursery 1", -97), ("Nursery 2", -96), ("Primary 1", -49), ("Primary 3", -47), ("Primary 6", -44))
PER_CLASS = 6
RELEASED = ("Primary 3",)
OPEN = ("Primary 1",)
#: Naira a term.
TUITION = {"Nursery": 55_000, "Primary": 65_000}
AGES = {"Nursery 1": 3, "Nursery 2": 4, "Primary 1": 5, "Primary 3": 7, "Primary 6": 10}

#: `(key, full name, the class they keep)`. Each enters every subject for their own class.
TEACHERS = (
    ("n1", "Mrs Folake Adewale", "Nursery 1"),
    ("n2", "Miss Amarachi Nwosu", "Nursery 2"),
    ("p1", "Mrs Bilkisu Lawal", "Primary 1"),
    ("p3", "Mr Kelechi Okoro", "Primary 3"),
    ("p6", "Mrs Titilayo Falola", "Primary 6"),
)
KEEPS = {class_name: key for key, _name, class_name in TEACHERS}


def roll(per_class, seed, taken):
    """`(pupils by class, guardians)`. One guardian each, and no name the school already has."""
    rng = random.Random(f"{seed}-young")
    taken = set(taken)
    by_class = {name: [] for name, _ in CLASSES}
    guardians = []
    for class_name in by_class:
        while len(by_class[class_name]) < min(PER_CLASS, per_class):
            people = cast.pick_people(rng)
            surname, sex = rng.choice(cast.SURNAMES[people]), rng.choice(("female", "male"))
            first = rng.choice(cast.FIRST[(people, sex)])
            if f"{first} {surname}" in taken:
                continue
            taken.add(f"{first} {surname}")
            child = cast.Child(class_name, len(by_class[class_name]), first, surname, sex, people)
            given = rng.choice(cast.FIRST[(people, "female")])
            guardians.append(cast.Guardian(f"Mrs {given} {surname}", "mother", [child]))
            by_class[class_name].append(child)
    return by_class, guardians


def build(school, term, days, staff, children, by_class, *, write=print):
    """The classes, their subjects, a term of registers, primary's marks and results, and fees."""
    from academics import details
    from academics import services as academics
    from gradebook import services as gradebook
    from gradebook.models import Assessment, Subject
    from onboarding.build import add_usual_subjects_as
    from schools.sections import NURSERY, PRIMARY, group_of_level

    from . import _fees, _registers, _results

    rng = random.Random(f"{school.slug}-young-school")
    principal, admin = staff["principal"].user, staff["admin"].user
    write("  nursery and primary ...")
    for group in (NURSERY, PRIMARY):
        add_usual_subjects_as(principal, school, group)
    # The demo teaches one religious studies in primary, as a small school does.
    Assessment.objects.filter(term=term, subject__section=PRIMARY, subject__code="IRS").delete()
    Subject.objects.filter(section=PRIMARY, code="IRS").update(is_active=False)
    groups = {
        name: academics.create_class_group(name, level, section=group_of_level(level)) for name, level in CLASSES
    }
    placed = {name: [children[id(c)] for c in by_class[name]] for name in groups}
    today = term.ends_on
    number = 0
    for name, group in groups.items():
        for child, member in zip(by_class[name], placed[name]):
            number += 1
            academics.place_student(group, term, member)
            born = today.replace(
                year=today.year - AGES[name] - 1, month=rng.randint(1, 12), day=rng.randint(1, 28)
            )
            details.record(
                member.pk, learner_id=f"OG-CFC-Y{number:03d}", sex=child.sex, date_of_birth=born, by=admin
            )
        academics.assign_class_teacher(group, term, staff[KEEPS[name]])
    _registers(groups, placed, term, days, staff, KEEPS, rng)

    primary = {name: group for name, group in groups.items() if group.section == PRIMARY}
    papers = list(
        Assessment.objects.filter(term=term, subject__section=PRIMARY).select_related("subject").order_by(
            "subject__name", "position"
        )
    )
    ability = {}
    for name in primary:
        for pupil in placed[name]:
            base = min(94, max(42, rng.gauss(68, 11)))
            ability[pupil.pk] = base
            for paper in papers:
                share = min(1, max(0.2, rng.gauss(base, 7) / 100))
                # By the class teacher, whom nobody assigned to a subject: primary's own rule.
                gradebook.set_score(paper, pupil, round(paper.max_score * share), by=staff[KEEPS[name]].user)
    _results(primary, placed, term, staff, KEEPS, ability, rng, released=RELEASED, still_with_teachers=OPEN)
    _fees(groups, placed, term, days, staff["bursar"].user, rng, tuition=TUITION)
    return groups


__all__ = ["CLASSES", "OPEN", "PER_CLASS", "RELEASED", "TEACHERS", "build", "roll"]
