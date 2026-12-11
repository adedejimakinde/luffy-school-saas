"""Delete a school that signed itself up, whole: for test sign-ups, never a real school.

    manage.py delete_signup_school <slug>                    # says what would go, changes nothing
    manage.py delete_signup_school <slug> --confirm <slug>   # does it

Only a school made by self sign-up (a confirmed `SignUp` points at it) can be
deleted here: an operator's school, Crestfield or a pooled school is refused.
What goes, in one transaction, all or nothing:

- the school's schema (`DROP SCHEMA ... CASCADE`), so every class, student,
  mark and setting in it;
- every row on the shared schema that points at the school: its `Domain`,
  memberships, join link and requests, and the like;
- its sign-up rows, and any other sign-up with the same email (so the email can
  sign up afresh);
- every login whose only memberships were at this school (the administrator,
  and students or teachers made there), through
  `accounts.deletion.hard_delete_user`, which refuses if anything still points
  at one. A login that also belongs to another school is kept.

Uploaded files on disk are not touched; a test school that uploaded none has
none (`files` keeps them under the school's schema name).
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import ProtectedError
from django.db.models.functions import Lower

from accounts.models import Membership, User
from schools.models import Domain, School
from signup.models import SignUp


def _plan(school):
    signups = SignUp.objects.filter(school=school)
    emails = {email.lower() for email in signups.values_list("email", flat=True) if email}
    every_signup = SignUp.objects.annotate(lower=Lower("email")).filter(lower__in=emails) | signups
    members = set(Membership.objects.filter(school=school).values_list("user_id", flat=True))
    elsewhere = set(
        Membership.objects.filter(user_id__in=members).exclude(school=school).values_list("user_id", flat=True)
    )
    return {
        "signups": every_signup.distinct(),
        "users": User.objects.filter(pk__in=members - elsewhere),
        "kept_users": User.objects.filter(pk__in=members & elsewhere),
        "domains": Domain.objects.filter(tenant=school),
        "memberships": Membership.objects.filter(school=school),
    }


def _shared_rows(school):
    """Every queryset on the shared schema that points at `school`, but its sign-ups."""
    for relation in School._meta.related_objects:
        model = relation.related_model
        if model is SignUp or not relation.field.concrete:
            continue
        yield model, model._base_manager.filter(**{relation.field.name: school})


def _delete_shared_rows(school):
    """Delete them, rows protected by another of them going after it: a few passes at most."""
    left = list(_shared_rows(school))
    for _ in range(len(left) + 1):
        blocked = []
        for model, rows in left:
            try:
                with transaction.atomic():
                    rows.delete()
            except ProtectedError:
                blocked.append((model, rows))
        if not blocked:
            return
        left = blocked
    names = ", ".join(model._meta.label for model, _ in left)
    raise CommandError(f"Could not delete the rows pointing at the school: {names}.")


class Command(BaseCommand):
    help = "Delete a self-signed-up test school whole: schema, sign-up, logins. Dry run unless --confirm <slug>."

    def add_arguments(self, parser):
        parser.add_argument("slug")
        parser.add_argument("--confirm", default="", help="The same slug again, to really delete.")

    def handle(self, *args, slug, confirm, **options):
        from accounts.deletion import hard_delete_user

        connection.set_schema_to_public()
        school = School.objects.filter(slug=slug).first()
        if school is None:
            raise CommandError(f"No school with the address {slug!r}.")
        if school.schema_name == "public" or school.sales_demo or school.in_pool:
            raise CommandError(f"{slug!r} is not a school a sign-up made. Nothing was changed.")
        if not SignUp.objects.filter(school=school, verified_at__isnull=False).exists():
            raise CommandError(f"{slug!r} was not made by self sign-up. Nothing was changed.")

        plan = _plan(school)
        out = self.stdout
        out.write(f"School:      {school.name} ({school.slug}), schema {school.schema_name}")
        out.write(f"Addresses:   {', '.join(plan['domains'].values_list('domain', flat=True)) or '(none)'}")
        out.write(f"Sign-ups:    {plan['signups'].count()} ({', '.join(sorted(set(plan['signups'].values_list('email', flat=True))))})")
        out.write(f"Memberships: {plan['memberships'].count()}")
        out.write(f"Logins to delete ({plan['users'].count()}): {', '.join(plan['users'].values_list('username', flat=True)[:20])}")
        if plan["kept_users"].exists():
            out.write(f"Logins kept, members elsewhere too: {', '.join(plan['kept_users'].values_list('username', flat=True))}")
        if confirm != slug:
            out.write(self.style.WARNING(f"Dry run: nothing changed. To delete, add --confirm {slug}"))
            return

        user_ids = list(plan["users"].values_list("pk", flat=True))
        schema = school.schema_name
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            plan["signups"].delete()
            _delete_shared_rows(school)
            School.objects.filter(pk=school.pk).delete()
            for user in User.objects.filter(pk__in=user_ids):
                hard_delete_user(user)
        out.write(self.style.SUCCESS(f"Deleted {slug}: schema {schema}, {len(user_ids)} login(s)."))
