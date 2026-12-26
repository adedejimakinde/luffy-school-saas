"""The tenant itself, and the invitations that bring people into one.

`School` and `Domain` are django_tenants plumbing. `Invitation` is here for a
less obvious reason: it lives in the **public** schema, like `Membership` and
for the same cause. An invitation is a (person, school, role) triple, and the
person half is global — a teacher at St Mary's invited to Grace Academy is one
`accounts.User` gaining a second `Membership`, not a new account. A per-school
invitations table could not express that without reaching across schemas, which
is the pattern `docs/tenancy.md` still blocks.

Being shared is also what lets the foreign keys below be real foreign keys,
with real referential integrity, exactly as `Membership.user` is.
"""

import hashlib
import secrets
from datetime import timedelta

from zoneinfo import ZoneInfo

from django.db import models, transaction
from django.db.models.functions import TruncDate
from django.utils import timezone
from django_tenants.models import DomainMixin, TenantMixin


class InvitationError(Exception):
    """An invitation could not be issued, redeemed or cancelled as asked.

    The base for every refusal in the flow, on both sides of the seam: the
    states this module enforces (spent, expired, membership no longer invited)
    and the ones `invitations.py` enforces (not a staff role, ambiguous invitee,
    already a member). It lives here rather than there because the dependency
    already runs this way — `invitations.py` imports this module, not the
    reverse — so `except InvitationError` catches the whole flow no matter which
    of the two a caller imported it from.
    """


class PasswordRequired(InvitationError):
    """Accepting needs a password because the invitee has no usable one yet.

    Its own type so a caller can tell "you must choose a password" — which the
    invitee can act on — apart from "this link is spent", which they cannot.
    """


class WeakPassword(InvitationError):
    """The password offered at acceptance failed `AUTH_PASSWORD_VALIDATORS`.

    Separate from `PasswordRequired` for the same reason that one is separate
    from the rest: "choose a better one" is something the invitee can act on,
    and it carries the validators' own messages so they can be shown what to fix.
    """


class InviteeDeactivated(InvitationError):
    """The account this invitation is for has had its access taken away.

    `deactivate_user()` is the supported way to remove somebody, and it is
    deliberately reversible rather than a delete — which means the row is still
    there for `matching_identifier()` to find. Nothing in the flow used to ask,
    so inviting a deactivated person read as an ordinary invite: the membership
    went to INVITED, the mail went out, and acceptance promoted it to ACTIVE and
    wrote a fresh password onto an account the platform had disabled. The school
    then had a teacher on its roster and in `active_staff()` who could never sign
    in, because `is_active` is refused at the door by `IdentifierBackend`.

    Reinstating them is `reactivate_user()`, which is a decision somebody should
    make deliberately rather than one an invitation quietly makes for them.
    """


#: How long an invite link stays good for. Long enough to survive a weekend and
#: a forwarded email; short enough that a leaked link goes stale on its own.
DEFAULT_INVITATION_TTL = timedelta(days=7)

#: Bytes of entropy behind each token, before urlsafe-base64 expands it.
TOKEN_BYTES = 32


LAGOS = ZoneInfo("Africa/Lagos")


def short_name_of(short_name: str, name: str) -> str:
    """The header's name for a school: its own short name, else the full name
    cut before the first comma ("Crestfield College, Abeokuta" is "Crestfield College")."""
    chosen = " ".join((short_name or "").split())
    if chosen:
        return chosen
    return " ".join((name or "").split(",")[0].split()) or (name or "")


def both_secondary_sections():
    """What a school runs until its administrator says otherwise."""
    return ["junior", "senior"]


class School(TenantMixin):
    """One customer school. Lives in the public schema; owns a private schema.

    A School row is the thing every Membership points at, so it is also the
    unit of access control: being able to see a school's data means holding a
    live Membership here.
    """

    name = models.CharField(max_length=200)
    #: What the portal's header calls the school, short enough never to cut off
    #: on a phone ("Crestfield College"). Blank means the name before its first
    #: comma (`display_short_name`). The full name stays on the sign-in page and
    #: on printed documents.
    short_name = models.CharField(max_length=60, blank=True, default="")
    slug = models.SlugField(max_length=60, unique=True)
    is_active = models.BooleanField(default=True)
    #: This school's own address for a family or a provider to write back to.
    #: Blank until the office sets it up (`schools.contact.set_contact_email_as()`).
    #: Every email the platform sends on this school's behalf carries it as
    #: `Reply-To` — `messaging.providers.Outbound.reply_to` — so a reply lands
    #: with the school, not with this platform's own sending address.
    contact_email = models.EmailField(blank=True, default="")
    #: What the school's public page says (`schools.contact.set_public_details_as()`):
    #: a short "about", a postal address and a phone number. All blank until the
    #: office writes them, and a blank one is left off the page, not shown empty.
    about = models.TextField(blank=True, default="")
    address = models.CharField(max_length=300, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    #: The local government area the school sits in, as the Ogun State report
    #: sheet prints it beside the school's name ("Abeokuta South L.G.A.").
    #: Blank until the office sets it (`schools.contact.set_lga_as()`).
    lga = models.CharField(max_length=60, blank=True, default="")
    #: The school's code with the state (OGSERA's "[B13003]"), printed in
    #: brackets after the LGA on the Ogun State card. Optional; blank until set.
    school_code = models.CharField(max_length=20, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def display_short_name(self) -> str:
        """The short name, or the name before its first comma."""
        return short_name_of(self.short_name, self.name)

    #: When the administrator's setup steps were first all found done
    #: (`onboarding.progress`). Not a tick anybody sets: the steps are read
    #: from the school's own tables, and this only records the first time they
    #: all held, so a finished school is never sent back to Start here and
    #: pays no query for the setup chip again.
    setup_completed_at = models.DateTimeField(null=True, blank=True)
    #: When the office chose "Add later" for the contact email and for the
    #: crest on the first setup step (`onboarding.progress`). Neither is needed
    #: to sign in or to recover an account, so the step counts as done once
    #: each is either given or put off; the dashboard keeps a reminder card
    #: until it is given. Null when it was never put off.
    contact_email_later_at = models.DateTimeField(null=True, blank=True)
    crest_later_at = models.DateTimeField(null=True, blank=True)
    #: One of the blank schools kept ready for self sign-up (`signup.pool`):
    #: migrated, with no name of its own, no `Domain` and nobody in it. Always
    #: inactive (the constraint below), so it is never served or listed until a
    #: sign-up claims it and this goes False.
    in_pool = models.BooleanField(default=False)
    #: The Nigerian state the school is in, chosen on setup step 1
    #: (`signup.nigeria.STATES`). It picks the report card (Ogun State's sheet
    #: in Ogun) and the Nigerian language among the default subjects. Blank for a
    #: school set up before step 1 asked.
    state = models.CharField(max_length=32, blank=True, default="")
    #: Setup step 1's answers as they are typed (`onboarding.flow`), saved on
    #: every change so the administrator can stop and come back to them. Only a
    #: draft: what step 1 makes is the school's own rows, read from there.
    setup_answers = models.JSONField(default=dict, blank=True)
    #: The sections switched on (`schools.sections`, `docs/sections.md`): nursery,
    #: primary, junior, senior. Only the administrator switches them
    #: (`academics.sections.switch_as`). Every school from before sections runs the
    #: two secondary ones.
    sections = models.JSONField(default=both_secondary_sections)
    #: Each section's own settings, by section; an absent one is its default. An entry, even
    #: an empty one, also says the school has run that section.
    section_setup = models.JSONField(default=dict, blank=True)
    #: School transport (`transport`, `docs/transport.md`). Off until the administrator
    #: switches it on (`transport.switch.switch_as`). Here and not in the school's own
    #: tables, as `sections` is, so the menu knows without one more query on every page.
    transport_on = models.BooleanField(default=False, db_default=False)
    #: Payroll (`docs/payroll.md`), off until the administrator switches it on, and the two
    #: choices about who else may open it (`payroll.choices`). Here, not in the school's own
    #: schema, so that the menu can ask on every page without a query.
    payroll_on = models.BooleanField(default=False, db_default=False)
    payroll_bursar_prepares = models.BooleanField(default=False, db_default=False)
    payroll_principal_views = models.BooleanField(default=False, db_default=False)
    #: When setup step 1 first made the school's classes, term and subjects.
    #: For the platform's sign-up funnel (`signup.funnel`); the step itself is
    #: judged from the school's own tables, like every step.
    school_step_done_at = models.DateTimeField(null=True, blank=True)
    #: When the administrator chose "Skip for now" on setup step 2 (students).
    students_later_at = models.DateTimeField(null=True, blank=True)
    #: The date the signed pilot agreement came back, recorded by platform
    #: staff on the handover page (`onboarding.handover`), with who recorded it
    #: and when. Never shown to the school. All three are set together or not
    #: at all, and the date is never later than the day it was recorded.
    pilot_agreement_signed_on = models.DateField(null=True, blank=True)
    pilot_agreement_recorded_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    pilot_agreement_recorded_at = models.DateTimeField(null=True, blank=True)
    #: Classnode's own sales demo, Crestfield College (`schools.crestfield`),
    #: made and reset by `manage.py crestfield` and by nothing else. A sales
    #: demo sends no email and no SMS (`schools.quiet`), is never indexed or
    #: listed (`schoolsite.views`), and can be wiped back to its starting state.
    #: Only the one slug may carry it (the constraint below), so the switch
    #: cannot be thrown on a real school, by a typo or otherwise.
    sales_demo = models.BooleanField(default=False)

    #: How many bytes of files this school may keep on the server: masters and
    #: every variant, counted by `files.service.usage()`. Null is the platform's
    #: default (`settings.FILES_DEFAULT_QUOTA_BYTES`, 2 GB); the platform operator
    #: sets a school's own from the platform page (`schools.platform_api`).
    storage_quota_bytes = models.PositiveBigIntegerField(null=True, blank=True)

    # Schemas are created on save in real use; tests turn this off per instance.
    auto_create_schema = True
    auto_drop_schema = False

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                name="pilot_agreement_is_recorded_whole",
                condition=(
                    models.Q(
                        pilot_agreement_signed_on__isnull=True,
                        pilot_agreement_recorded_by__isnull=True,
                        pilot_agreement_recorded_at__isnull=True,
                    )
                    | models.Q(
                        pilot_agreement_signed_on__isnull=False,
                        pilot_agreement_recorded_by__isnull=False,
                        pilot_agreement_recorded_at__isnull=False,
                    )
                ),
            ),
            # "Not in the future" as a constraint can read it: not after the
            # Lagos day it was recorded on. `now()` is not something a CHECK
            # may lean on; the recording time beside it is.
            models.CheckConstraint(
                name="pilot_agreement_is_not_signed_after_it_was_recorded",
                condition=models.Q(
                    pilot_agreement_signed_on__lte=TruncDate(
                        "pilot_agreement_recorded_at", tzinfo=LAGOS
                    )
                )
                | models.Q(pilot_agreement_signed_on__isnull=True),
            ),
            # A school waiting in the pool is never served: nobody has claimed it.
            models.CheckConstraint(
                name="a_pooled_school_is_inactive",
                condition=models.Q(in_pool=False) | models.Q(is_active=False),
            ),
            # `schools.crestfield.SLUG`, spelled out: a constraint cannot import it.
            models.CheckConstraint(
                name="only_crestfield_is_the_sales_demo",
                condition=models.Q(sales_demo=False) | models.Q(slug="crestfield"),
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """Refuse a demo school's name on a server that is not allowed one.

        Before `TenantMixin.save()`, which would build and migrate a schema:
        the refusal must come ahead of the DDL, not after it. See
        `schools.demo_slugs`, which also says why start-up asks the same
        question of rows this method never sees.
        """
        from .demo_slugs import refuse_creating

        refuse_creating(self.slug, self.schema_name)
        super().save(*args, **kwargs)


class Domain(DomainMixin):
    """Hostname a school is reached on, e.g. stmarys.luffy.school."""

    pass


def hash_token(raw_token: str) -> str:
    """The only representation of a token this system is allowed to keep."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class InvitationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    EXPIRED = "expired", "Expired"
    REVOKED = "revoked", "Revoked"


class InvitationQuerySet(models.QuerySet):
    def pending(self):
        return self.filter(status=InvitationStatus.PENDING)

    def for_school(self, school):
        return self.filter(membership__school=school)


class Invitation(models.Model):
    """A pending offer of a role at a school, and the token that redeems it.

    Points at the `Membership` rather than repeating the person, the school and
    the role as three columns of its own. That one foreign key already pins all
    three, and it cannot drift out of step with the membership it is supposed to
    activate — which three loose columns could. `user`, `school` and
    `intended_role` below read them back off it.

    The membership exists first, at `INVITED`, and acceptance moves it to
    `ACTIVE`. So the invitation is a *credential* for a relationship that
    already exists in the data, not a promise of one to be created later.

    Nothing here is unique but `token_hash`. In particular there is deliberately
    no "one invitation per person" or per contact detail: a resend issues a
    second row, and a phone number shared between two people (a household with
    one handset — the case that arrives with parents) must not collide.
    """

    membership = models.ForeignKey(
        "accounts.Membership",
        related_name="invitations",
        on_delete=models.PROTECT,
        help_text="The INVITED membership this token activates.",
    )
    invited_by = models.ForeignKey(
        "accounts.User", related_name="invitations_sent", on_delete=models.PROTECT
    )

    # Only ever the SHA-256 of the token, never the token. Same reasoning as a
    # password digest: whoever can read this table still cannot mint a working
    # link from it. A leaked backup is not a set of live invitations.
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)

    status = models.CharField(
        max_length=16, choices=InvitationStatus, default=InvitationStatus.PENDING
    )
    # The address the issuing admin typed, normalised — and the only "who" a
    # school is ever shown about an invitation. The `User` it resolved to may be
    # somebody else's teacher with a real name and a second identifier, and
    # neither is the inviting school's to read (`api.InvitationOut`). Blank on
    # every invitation issued before this column existed.
    sent_to = models.CharField(max_length=254, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    objects = InvitationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["membership", "status"]),
        ]

    def __str__(self):
        return f"{self.get_status_display()} invitation for {self.membership}"

    # -- read the triple back off the membership -----------------------------

    @property
    def user(self):
        return self.membership.user

    @property
    def school(self):
        return self.membership.school

    @property
    def intended_role(self) -> str:
        return self.membership.role

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    @property
    def needs_password(self) -> bool:
        """Whether accepting this has to set a password.

        The question is about the *person*, not this school: someone who already
        signs in somewhere else keeps the password they have. This is the
        `User`-level half of the two orthogonal states in docs/membership.md,
        and it is what the preview endpoint reports so the form knows whether to
        show a password field at all.
        """
        return not self.membership.user.has_usable_password()

    # -- minting and redeeming -----------------------------------------------

    @classmethod
    def create_with_token(
        cls, membership, invited_by, *, ttl=DEFAULT_INVITATION_TTL, sent_to=""
    ):
        """Create an invitation and return `(invitation, raw_token)`.

        The raw token is returned and never stored. It exists in memory for as
        long as it takes a delivery channel to put it in a link, and after that
        only in whatever the recipient received — so a lost token is reissued,
        never recovered.
        """
        raw_token = secrets.token_urlsafe(TOKEN_BYTES)
        invitation = cls.objects.create(
            membership=membership,
            invited_by=invited_by,
            token_hash=hash_token(raw_token),
            expires_at=timezone.now() + ttl,
            sent_to=sent_to,
        )
        return invitation, raw_token

    @classmethod
    def validate_token(cls, raw_token):
        """The pending invitation `raw_token` redeems, or None.

        Returns None for a token that is unknown, already used, revoked, past
        its expiry, whose membership is no longer INVITED, or whose invitee has
        been deactivated — the caller cannot tell which, and should not:
        distinguishing "no such invitation" from "that one is spent" tells an
        attacker holding a guessed token whether they guessed a real one.

        That last condition is why the membership's status is in the query. A
        PENDING invitation is not enough on its own: ending or suspending a
        membership leaves any outstanding invitation untouched, so without this
        the link would still open, and redeeming it would set a password on an
        account whose reason for existing has been withdrawn. Falling into the
        same flat None as every other dead token is also the right answer to the
        holder — "your membership was ended" is not their business to learn from
        a link.

        `is_active` is in the query for the same two reasons at the `User` level.
        Deactivation takes away a person's access without erasing anything, so a
        link minted before it must stop working; and the holder learns only that
        the link is dead, not that the account behind it was disabled.

        Expiry is settled here rather than by a scheduled job. An invitation is
        only ever looked at when someone presents its token, so the lazy sweep
        is enough, and it means a row cannot sit in PENDING past its date while
        a cron job is broken.
        """
        if not raw_token:
            return None

        # Local for the same app-registry reason as the import in accept().
        from accounts.models import MembershipStatus

        invitation = (
            cls.objects.select_related("membership__user", "membership__school")
            .filter(
                token_hash=hash_token(raw_token),
                status=InvitationStatus.PENDING,
                membership__status=MembershipStatus.INVITED,
                membership__user__is_active=True,
            )
            .first()
        )
        if invitation is None:
            return None
        if invitation.is_expired:
            invitation.status = InvitationStatus.EXPIRED
            invitation.save(update_fields=["status"])
            return None
        return invitation

    @transaction.atomic
    def accept(self, password=None):
        """Redeem this invitation. Returns the now-active `Membership`.

        Two states move, and they are not the same state — which is the whole
        reason this method is careful. The *person* may or may not already have
        a usable credential; *this school's* relationship goes from INVITED to
        ACTIVE regardless. A teacher accepting their second school has a
        password already and must not be asked for another; a brand-new hire has
        the unusable placeholder from `create_user(username, None)` and has to
        set one now.

        `has_usable_password()` is the test rather than "is this their first
        membership", because the two can disagree: someone can hold a membership
        and still have never set a password.
        """
        # Imported here, not at module scope. `schools` is loaded before
        # `accounts` (see SHARED_APPS), so importing accounts.models while this
        # module is being read would ask for an app registry that is still
        # filling. The foreign keys above use string references for the same
        # reason and never need the class at import time.
        from accounts.models import Membership, MembershipStatus, User

        # These two are local only to sit beside that one, not for any registry
        # reason of their own.
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError

        # Locked and re-read *before* a single guard runs, because `self` and
        # `self.membership` were loaded by `validate_token()` in an earlier
        # transaction and every check below is a question about current state.
        # Reading them off the in-memory copies was a lost update twice over:
        #
        #   - an accept that began before an admin's `end()` committed sailed
        #     past the membership check on its stale INVITED and wrote ACTIVE
        #     over the just-committed ENDED, resurrecting the relationship the
        #     admin had closed and leaving `ended_on` set on a live row; and
        #   - two clicks on one link both passed "is it still PENDING" before
        #     either reached the lock, so the second returned success for a spent
        #     token and overwrote `accepted_at`.
        #
        # Membership first, then Invitation, then User. `invite_staff()` takes
        # the first two in that same order, and two transactions taking one pair
        # of rows in opposite orders is a deadlock. `.order_by()` on the
        # membership lookup is not cosmetic: `Membership.Meta.ordering` sorts by
        # `school__name` and `user__full_name`, and a joined `FOR UPDATE` locks a
        # row in every joined table — which would mean holding the School row for
        # the length of every acceptance. `Invitation` and `User` order by their
        # own columns, so neither joins and neither needs it.
        membership = (
            Membership.objects.select_for_update()
            .order_by()
            .get(pk=self.membership_id)
        )
        locked = Invitation.objects.select_for_update().get(pk=self.pk)
        user = User.objects.select_for_update().get(pk=membership.user_id)

        # Bring `self` up to date with what the lock just read, so the guards
        # below and the caller's own object agree with the database.
        self.status = locked.status
        self.accepted_at = locked.accepted_at
        self.expires_at = locked.expires_at
        self.membership = membership

        if self.status != InvitationStatus.PENDING:
            raise InvitationError(f"This invitation is {self.get_status_display().lower()}.")
        if self.is_expired:
            self.status = InvitationStatus.EXPIRED
            self.save(update_fields=["status"])
            raise InvitationError("This invitation has expired.")

        # PENDING is not sufficient. The invitation is a credential for a
        # relationship, and that relationship must still be open — a membership
        # ended or suspended after the link went out must not be revivable by
        # redeeming it, and the token must not become a way to set a password on
        # an account whose reason for existing has been withdrawn. `validate_token()`
        # already filters on this; asked again here because `accept()` is callable
        # directly, and the rule is worth more than the path that reaches it.
        if membership.status != MembershipStatus.INVITED:
            raise InvitationError(
                f"The membership this invitation activates is "
                f"{membership.get_status_display().lower()}, not invited."
            )

        # Asked here as well as in `validate_token()`, and for the same reason
        # the membership is: this method is callable directly, and a deactivated
        # account must not be handed a password by anything.
        if not user.is_active:
            raise InviteeDeactivated(
                f"{user}'s account has been deactivated. Reinstate it before "
                f"the invitation can be accepted."
            )

        if not user.has_usable_password():
            if not password:
                raise PasswordRequired(
                    "This is your first sign-in, so a password is required."
                )
            # Validated here rather than at the endpoint because this is the
            # only place in the codebase that sets a password on somebody's
            # behalf, and what it writes is a *global* credential: it signs them
            # in at every school they hold a membership at, not just this one.
            # A rule worth having is not worth having only over HTTP.
            try:
                validate_password(password, user)
            except DjangoValidationError as exc:
                raise WeakPassword(" ".join(exc.messages)) from exc
            user.set_password(password)
            user.save(update_fields=["password"])
        # ...and if they already have one, `password` is ignored rather than
        # rejected: the form had no reason to send it, but a client that does
        # must not be able to silently reset an existing account's credential
        # through an invite link.

        # Unconditional: the guard above established that this is the INVITED
        # membership acceptance exists to promote, and it read that off a row
        # this transaction has held locked ever since.
        membership.status = MembershipStatus.ACTIVE
        membership.save(update_fields=["status", "updated_at"])

        self.status = InvitationStatus.ACCEPTED
        self.accepted_at = timezone.now()
        self.save(update_fields=["status", "accepted_at"])
        return membership

    def revoke(self):
        """Cancel a pending invitation. Its token stops working immediately.

        Leaves the INVITED membership alone. Revoking an invite is "that link is
        dead", not "this person is not joining" — a resend issues a new token
        against the same membership, which is exactly why the two are separate.
        `end_membership` on the service side is the other decision.
        """
        if self.status != InvitationStatus.PENDING:
            raise InvitationError(
                f"Only a pending invitation can be revoked; this one is "
                f"{self.get_status_display().lower()}."
            )
        self.status = InvitationStatus.REVOKED
        self.save(update_fields=["status"])
        return self


class PaystackRoute(models.Model):
    """Which school a Paystack virtual account belongs to.

    Public schema, because a webhook arrives on the portal with nothing but an
    account number: without this it would have to look in every school's schema
    to find whose it is. Written in the same transaction as the school's own
    `fees.VirtualAccount` row. One row per account number, never edited.
    """

    account_number = models.CharField(max_length=10, unique=True)
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="paystack_routes")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.account_number} -> {self.school_id}"


class UnroutedPayment(models.Model):
    """Money Paystack confirmed for an account number no school owns.

    Nobody's bursar can see it, so it is the platform's to look into: a payment
    to an account this platform never made, or one whose route is missing. Never
    guessed onto a school. `reference` is Paystack's, unique, so a replay lists
    it once.
    """

    reference = models.CharField(max_length=64, unique=True)
    amount_kobo = models.BigIntegerField()
    account_number = models.CharField(max_length=32, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.reference}: {self.amount_kobo} kobo"
