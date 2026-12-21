"""The demo request form on the homepage."""

import re

from django import forms

from . import cbt_centre
from .models import DemoRequest, QuoteRequest

#: The honeypot's name. A person never sees the field (it is off screen and out
#: of the tab order); a script filling every input it finds fills this one too.
HONEYPOT = "website"

_PHONE = re.compile(r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$")


class DemoRequestForm(forms.ModelForm):
    website = forms.CharField(required=False)

    class Meta:
        model = DemoRequest
        fields = ["name", "school", "phone", "email", "students"]

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not _PHONE.match(phone):
            raise forms.ValidationError("phone")
        return phone

    def clean_students(self):
        students = self.cleaned_data["students"]
        if not 1 <= students <= 100_000:
            raise forms.ValidationError("students")
        return students

    def is_bait_taken(self):
        """Whether the honeypot was filled: a script, not a school."""
        return bool((self.data.get(HONEYPOT) or "").strip())


#: The states the quote form offers: where Classnode sets up centres first, in the page's own order
#: (`website.cbt_centre.AREAS`: Lagos and Ogun at the top), then the rest, so a school anywhere can
#: ask. Names as a school writes them. `FCT` is the Federal Capital Territory.
STATES_SERVED = cbt_centre.STATES_SERVED
_ALL_STATES = (
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa", "Benue", "Borno", "Cross River",
    "Delta", "Ebonyi", "Edo", "Ekiti", "Enugu", "FCT", "Gombe", "Imo", "Jigawa", "Kaduna", "Kano", "Katsina",
    "Kebbi", "Kogi", "Kwara", "Lagos", "Nasarawa", "Niger", "Ogun", "Ondo", "Osun", "Oyo", "Plateau", "Rivers",
    "Sokoto", "Taraba", "Yobe", "Zamfara",
)
STATES_OTHER = tuple(s for s in _ALL_STATES if s not in STATES_SERVED)
STATES = STATES_SERVED + STATES_OTHER
SEATS_MAX = 1000


class QuoteRequestForm(forms.ModelForm):
    """The CBT centre quote form. Server side validation is the only validation that counts:
    the page's own `required`, `min` and `max` attributes are a convenience."""

    website = forms.CharField(required=False)
    state = forms.ChoiceField(choices=[("", "Choose a state")] + [(s, s) for s in STATES])
    seats = forms.IntegerField(error_messages={"required": "Enter how many seats you want.", "invalid": "Enter a whole number of seats."})

    class Meta:
        model = QuoteRequest
        fields = ["school", "town", "state", "seats", "power", "name", "phone", "note"]
        error_messages = {
            "school": {"required": "Enter your school's name."},
            "town": {"required": "Enter the town your school is in."},
            "seats": {"required": "Enter how many seats you want."},
            "power": {"required": "Choose your current power situation."},
            "name": {"required": "Enter your name."},
            "phone": {"required": "Enter a phone or WhatsApp number we can reach."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["state"].error_messages["required"] = "Choose your state."
        self.fields["state"].error_messages["invalid_choice"] = "Choose your state from the list."
        self.fields["power"].choices = [("", "Choose one")] + list(QuoteRequest.POWER_CHOICES)
        self.fields["power"].error_messages["invalid_choice"] = "Choose one of the options listed."

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not _PHONE.match(phone):
            raise forms.ValidationError("Enter a phone or WhatsApp number with digits only, such as one that starts 0 or +234.")
        return phone

    def clean_seats(self):
        seats = self.cleaned_data["seats"]
        if not 1 <= seats <= SEATS_MAX:
            raise forms.ValidationError(f"Enter a number of seats from 1 to {SEATS_MAX:,}.")
        return seats

    def clean_note(self):
        return (self.cleaned_data.get("note") or "").strip()

    def is_bait_taken(self):
        """Whether the honeypot was filled: a script, not a school."""
        return bool((self.data.get(HONEYPOT) or "").strip())
