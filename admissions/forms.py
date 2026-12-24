"""What a parent typed, read and checked. `docs/admissions.md`, "What is collected".

`read()` returns the clean fields and, by field name, a sentence for each one
that cannot be used, so the page can put each beside its box. Nothing is saved
here and nobody's authority is asked.
"""

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from academics.details import DetailsRefused, read_date_of_birth
from accounts.identifiers import normalize_email, try_normalize_phone
from accounts.models import Relationship
from signup.nigeria import STATES

from .models import ApplicantSex

OUTSIDE = "Outside Nigeria"
STATE_CHOICES = (*STATES, OUTSIDE)

#: Field, its longest length, and what to say when it is needed and blank (None: it may be blank).
_TEXTS = (
    ("first_name", 60, "Enter your child's first name."),
    ("other_names", 80, None),
    ("surname", 58, "Enter your child's surname."),
    ("previous_school", 160, None),
    ("lga_of_origin", 60, None),
    ("guardian_name", 200, "Enter your full name."),
    ("guardian_address", 300, "Enter your home address."),
)

#: Every box on the form, in its order: what the page draws again after a refusal.
FIELDS = (
    "first_name", "other_names", "surname", "date_of_birth", "sex", "class_applied_for", "previous_school",
    "state_of_origin", "lga_of_origin", "guardian_name", "relationship", "guardian_phone", "guardian_email",
    "guardian_address",
)


def _line(value) -> str:
    """One line of text: no control characters, one space between words."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(value or "")).split())


def read(data, *, open_levels):
    """`(fields, errors)`. `fields` is only whole when `errors` is empty. The class is a level's number."""
    fields, errors = {}, {}
    for name, longest, needed in _TEXTS:
        value = _line(data.get(name))
        if needed and not value:
            errors[name] = needed
        elif len(value) > longest:
            errors[name] = f"That is too long. Use at most {longest} characters."
        fields[name] = value

    try:
        fields["date_of_birth"] = read_date_of_birth(data.get("date_of_birth"))
        if fields["date_of_birth"] is None:
            errors["date_of_birth"] = "Enter your child's date of birth."
    except DetailsRefused as exc:
        errors["date_of_birth"] = str(exc)

    fields["sex"] = data.get("sex") or ""
    if fields["sex"] not in ApplicantSex.values:
        errors["sex"] = "Choose female or male."

    chosen = _line(data.get("class_applied_for"))
    fields["level"] = next((level.number for level in open_levels if str(level.number) == chosen), None)
    if not chosen:
        errors["class_applied_for"] = "Choose the class you are applying for."
    elif fields["level"] is None:
        errors["class_applied_for"] = "That class is not open for applications. Choose one from the list."

    fields["state_of_origin"] = _line(data.get("state_of_origin"))
    if fields["state_of_origin"] not in STATE_CHOICES:
        errors["state_of_origin"] = "Choose your child's state of origin."
    if fields["state_of_origin"] != OUTSIDE and not fields["lga_of_origin"]:
        errors["lga_of_origin"] = "Enter your child's local government area of origin."

    fields["relationship"] = data.get("relationship") or ""
    if fields["relationship"] not in Relationship.values:
        errors["relationship"] = "Choose how you are related to the child."

    fields["guardian_phone"] = try_normalize_phone(_line(data.get("guardian_phone"))) or ""
    if not fields["guardian_phone"]:
        errors["guardian_phone"] = "Enter a phone number like 0803 123 4567."

    email = _line(data.get("guardian_email"))
    fields["guardian_email"] = ""
    if email:
        try:
            validate_email(email)
            if len(email) > 254:
                raise ValidationError("too long")
            fields["guardian_email"] = normalize_email(email)
        except ValidationError:
            errors["guardian_email"] = "Enter an email address like name@email.com, or leave it blank."

    if data.get("consent") != "yes":
        errors["consent"] = "Tick the box to say you agree to the privacy notice."
    return fields, errors


__all__ = ["FIELDS", "OUTSIDE", "STATE_CHOICES", "read"]
