"""Self sign-up's rows: the sign-up itself, and a school's teacher join link.

All in the public schema (`settings.SHARED_APPS`): a sign-up happens on the
portal before there is any school to put it in, and a join request is read by
the platform's funnel across schools. `docs/signup.md` is the description.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class Role(models.TextChoices):
    """What the person signing up does at the school ("Your role" on the form)."""

    PROPRIETOR = "proprietor", "Proprietor"
    PRINCIPAL = "principal", "Principal"
    ADMINISTRATOR = "administrator", "Administrator"
    OTHER = "other", "Other"


class HeardFrom(models.TextChoices):
    """"How did you hear about Classnode?" on the form. Optional."""

    GOOGLE = "google", "Google search"
    SOCIAL = "social", "Facebook or Instagram"
    WHATSAPP = "whatsapp", "WhatsApp"
    FRIEND = "friend", "A friend or another school"
    REPRESENTATIVE = "representative", "A Classnode representative"
    OTHER = "other", "Other"


class SignUp(models.Model):
    """One person asking for a school of their own, from `/signup/`.

    Nothing of the school exists until the email is confirmed: a sign-up that is
    never confirmed holds no school and no schema, only this row, and
    `signup.service.remove_unconfirmed()` empties it after seven days. Its
    personal details go then; the row stays, emptied, so the funnel still
    counts it.
    """

    email = models.EmailField(blank=True)
    full_name = models.CharField(max_length=200, blank=True)
    school_name = models.CharField(max_length=200, blank=True)
    #: "Phone number (WhatsApp if possible)", in E.164 (`accounts.identifiers.
    #: normalize_phone`): 0803 412 7781 is kept as +2348034127781. Required on
    #: the form; blank only on rows from before it was asked, and once emptied.
    phone = models.CharField(max_length=32, blank=True)
    role = models.CharField(max_length=16, choices=Role, blank=True)
    #: The sections they said the school runs (`schools.sections`): what the school
    #: starts with. Empty on rows from before it was asked: junior and senior.
    sections = models.JSONField(default=list, blank=True)
    #: Where they heard of Classnode, if they said (optional on the form).
    heard_from = models.CharField(max_length=16, choices=HeardFrom, blank=True)
    #: As typed, trimmed and in capitals. Not checked against any list yet.
    referral_code = models.CharField(max_length=40, blank=True)
    #: From the browser's first visit to /signup/ (`signup.views.SOURCE`), never
    #: shown as fields: the `utm_*` of that address, and the page it came from
    #: (scheme, host and path only: no query, which can carry anything).
    utm_source = models.CharField(max_length=100, blank=True)
    utm_medium = models.CharField(max_length=100, blank=True)
    utm_campaign = models.CharField(max_length=100, blank=True)
    referrer = models.CharField(max_length=300, blank=True)
    #: The password chosen at sign-up, hashed as Django hashes every password.
    #: Copied onto the login when the email is confirmed; never anywhere else.
    password = models.CharField(max_length=128, blank=True)
    #: SHA-256 of the six-digit code (`signup.codes`), never the code.
    code_hash = models.CharField(max_length=64, blank=True)
    code_sent_at = models.DateTimeField(null=True, blank=True)
    code_expires_at = models.DateTimeField(null=True, blank=True)
    #: Wrong codes typed against the code now live. A new code starts again.
    wrong_codes = models.PositiveSmallIntegerField(default=0)
    codes_sent = models.PositiveSmallIntegerField(default=0)
    #: The email already signs in to Classnode. Such a sign-up is sent a "sign
    #: in instead" email and never a code, so the page cannot be used to learn
    #: which addresses have an account.
    existing_account = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    #: When the box "I agree to the terms and the privacy policy" was ticked and
    #: sent, and which wording of each (`website.legal.version`). Every sign-up
    #: has them: `signup.service.start` refuses the form without the tick. Kept
    #: when an unconfirmed sign-up is emptied: none of it is personal.
    agreed_at = models.DateTimeField(null=True, blank=True)
    terms_version = models.CharField(max_length=40, blank=True)
    privacy_version = models.CharField(max_length=40, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    #: Confirmed while no ready school was waiting: a school is being made for
    #: it in the background (`signup.tasks.prepare_school`).
    preparing_since = models.DateTimeField(null=True, blank=True)
    school = models.ForeignKey(
        "schools.School", null=True, blank=True, on_delete=models.SET_NULL, related_name="signups"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    #: When an unconfirmed sign-up was emptied, seven days on.
    removed_at = models.DateTimeField(null=True, blank=True)
    #: The one-time link that signs the new administrator in on the school's own
    #: address (`signup.service.issue_handoff`): SHA-256 of its token, never the
    #: token, and when it stops working. Emptied the moment it is used, and
    #: replaced each time a new one is made, so at most one works at a time.
    handoff_hash = models.CharField(max_length=64, blank=True)
    handoff_expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One school waiting on one email at a time.
            models.UniqueConstraint(
                Lower("email"),
                condition=Q(verified_at__isnull=True, removed_at__isnull=True),
                name="one_pending_signup_per_email",
            ),
            models.CheckConstraint(
                name="a_removed_signup_keeps_nothing_personal",
                condition=Q(removed_at__isnull=True)
                | Q(email="", full_name="", school_name="", phone="", password="", code_hash=""),
            ),
            # Nobody is confirmed without having agreed, to a wording that is named.
            models.CheckConstraint(
                name="a_confirmed_signup_agreed_to_the_terms",
                condition=Q(verified_at__isnull=True)
                | (Q(agreed_at__isnull=False) & ~Q(terms_version="") & ~Q(privacy_version="")),
            ),
            models.CheckConstraint(
                name="a_signup_is_confirmed_or_removed_not_both",
                condition=Q(verified_at__isnull=True) | Q(removed_at__isnull=True),
            ),
        ]

    def __str__(self):
        return f"Sign-up {self.pk}: {self.school_name or '(removed)'}"


class JoinLink(models.Model):
    """The one link a school shares with its teachers (setup step 3).

    Anybody with it can ask to join; nobody joins until the administrator
    approves them (`JoinRequest`). Turning it off ends it for good, and a new
    one has a new code.
    """

    school = models.ForeignKey("schools.School", on_delete=models.PROTECT, related_name="join_links")
    code = models.CharField(max_length=16, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    turned_off_at = models.DateTimeField(null=True, blank=True)
    turned_off_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["school"],
                condition=Q(turned_off_at__isnull=True),
                name="one_live_join_link_per_school",
            ),
        ]

    def __str__(self):
        return f"Join link {self.code} for {self.school_id}"


class JoinDecision(models.TextChoices):
    APPROVED = "approved", "Approved"
    DECLINED = "declined", "Declined"


class JoinRequest(models.Model):
    """A teacher who used the join link, waiting for the administrator."""

    school = models.ForeignKey("schools.School", on_delete=models.PROTECT, related_name="join_requests")
    link = models.ForeignKey(JoinLink, on_delete=models.PROTECT, related_name="requests")
    full_name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=32, blank=True)
    subjects = models.CharField(max_length=200, blank=True)
    #: The password chosen on the join page, hashed. Set on a new login when the
    #: request is approved; an email that already signs in keeps its password.
    password = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision = models.CharField(max_length=16, choices=JoinDecision, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                "school",
                Lower("email"),
                condition=Q(decided_at__isnull=True),
                name="one_waiting_join_request_per_email",
            ),
            models.CheckConstraint(
                name="a_join_request_is_decided_whole",
                condition=Q(decided_at__isnull=True, decision="")
                | (Q(decided_at__isnull=False) & ~Q(decision="")),
            ),
            # Once decided, the password is not kept.
            models.CheckConstraint(
                name="a_decided_join_request_keeps_no_password",
                condition=Q(decided_at__isnull=True) | Q(password=""),
            ),
        ]

    def __str__(self):
        return f"{self.full_name} asking to join {self.school_id}"
