"""Crestfield's applicants (`docs/admissions.md`): ten families, one at almost every stage and
one for each section.

Sent and moved along through `admissions.services`, the calls the public form and the
office's page make, so each has its reference (CFC-APP-2027-0001) and a history that says
who did what. Everybody is made up: names in plain spelling, phones in the 555-01xx range,
email at `example.com`. None is accepted, because accepting adds a student and the demo's
roll stays at 300: the offer waiting is there to accept in a visit.
"""

from datetime import date, time, timedelta

from django.utils import timezone

LETTERS = "CFC"
FEE = "5,000"
OPEN = ("Nursery 1", "Primary 3", "JSS 1", "SS 1")
AGES = {"Nursery 1": 3, "Primary 3": 7, "JSS 1": 11, "SS 1": 14}
VENUE = "Crestfield College hall"

#: `(first, other names, surname, sex, class, previous school, state, LGA,
#:   guardian, relationship, how far it has gone)`
APPLICANTS = (
    ("Damilola", "Grace", "Ogunleye", "female", "JSS 1", "Bright Steps Primary School", "Ogun", "Abeokuta South",
     "Mrs Bisi Ogunleye", "mother", "new"),
    ("Chinedu", "", "Okafor", "male", "SS 1", "Hillside Junior School", "Anambra", "Nnewi North",
     "Mr Emeka Okafor", "father", "new"),
    ("Aisha", "Maryam", "Sule", "female", "JSS 1", "Sunrise Primary School", "Kano", "Nassarawa",
     "Mr Ibrahim Sule", "father", "invited"),
    ("Tunde", "Samuel", "Ajibade", "male", "JSS 1", "Bright Steps Primary School", "Oyo", "Ibadan North",
     "Mrs Kemi Ajibade", "mother", "invited"),
    ("Oluchi", "", "Nwosu", "female", "SS 1", "Hillside Junior School", "Imo", "Owerri Municipal",
     "Mrs Ada Nwosu", "mother", "scored"),
    ("Kabiru", "Bashir", "Lawal", "male", "JSS 1", "Al-Hikmah Primary School", "Kwara", "Ilorin West",
     "Alhaji Bashir Lawal", "father", "offered"),
    ("Yemisi", "Adeola", "Falola", "female", "SS 1", "Riverside Junior School", "Ogun", "Ijebu Ode",
     "Mrs Tola Falola", "guardian", "declined"),
    ("Uzoma", "", "Igwe", "male", "JSS 1", "Sunrise Primary School", "Enugu", "Nsukka",
     "Mr Peter Igwe", "father", "not_admitted"),
    ("Zainab", "", "Garba", "female", "Nursery 1", "", "Kaduna", "Zaria",
     "Mrs Halima Garba", "mother", "new"),
    ("Tobi", "Daniel", "Adeniyi", "male", "Primary 3", "Little Acorns Primary School", "Osun", "Ife Central",
     "Mrs Ronke Adeniyi", "mother", "offered"),
)
SCORES = {"scored": "74", "offered": "81", "declined": "88", "not_admitted": "32"}


def phone(n: int) -> str:
    """The `n`th applicant's guardian: an area code no student's guardian has."""
    return f"+120855501{n:02d}"


def add(school, *, principal, vp, admin, resumes_on, letters=LETTERS, years=OPEN):
    """Open online applications for `years`, and take each family as far as it has gone.

    In the school's schema. `seed_ui` calls it too, for a demo that teaches only some of them."""
    from admissions import levels, notice, services

    today = timezone.localdate()
    numbers = {level.name: level.number for level in levels.offered(school) if level.name in years}
    notice.save_as(principal, school, notice.starter(school))
    services.save_settings_as(
        admin, school, is_on=True, open_levels=list(numbers.values()), closes_on=today + timedelta(days=90),
        reference_letters=letters, form_fee=FEE, offer_text="",
    )
    # The first Saturday at least a week away.
    test_on = today + timedelta(days=7)
    test_on += timedelta(days=(5 - test_on.weekday()) % 7)
    for n, (first, others, surname, sex, year, before, state, lga, guardian, how, stage) in enumerate(APPLICANTS):
        if year not in years:
            continue
        application, _ = services.submit(school, {
            "first_name": first, "other_names": others, "surname": surname, "sex": sex, "level": numbers[year],
            "date_of_birth": date(today.year - AGES[year], 1 + n, 3 + 2 * n), "previous_school": before,
            "state_of_origin": state, "lga_of_origin": lga, "guardian_name": guardian, "relationship": how,
            "guardian_phone": phone(n), "guardian_email": f"applicant{n + 1}.crestfield@example.com",
            "guardian_address": f"{12 + n} Ibara Road, Abeokuta",
        }, nonce=f"crestfield-{n}", privacy_notice=notice.current())
        pk = application.pk
        if stage != "new" or n == 0:
            services.note_fee_as(admin, school, pk, received=True, method="transfer", reference=f"CFC-FORM-{n + 1:02d}")
        if stage == "new":
            continue
        services.invite_as(vp, school, pk, on=test_on, at=time(9, 0), venue=VENUE)
        if stage in SCORES:
            services.score_as(vp, school, pk, score=SCORES[stage])
        if stage in ("offered", "declined"):
            services.offer_as(principal, school, pk, offered_level=numbers[year], resumes_on=resumes_on)
        if stage == "declined":
            services.close_as(admin, school, pk, "declined", note="Moving to Lagos")
        if stage == "not_admitted":
            services.close_as(principal, school, pk, "not_admitted")
