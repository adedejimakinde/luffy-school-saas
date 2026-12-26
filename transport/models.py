"""Routes, stops, buses, who rides, what each was charged, and who boarded.

`docs/transport.md` holds the rules. Everything is in the school's own schema. People are
bare ids (`docs/tenancy.md`): a pupil by their STUDENT membership, an attendant by their
staff membership, whoever did something by their user id.

The money is not here. `RiderCharge` and `RiderCredit` point at rows of the fee ledger that
`fees.services` wrote, so an amount is stored once and in one place.
"""

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower


class Direction(models.TextChoices):
    MORNING = "morning", "Morning"
    AFTERNOON = "afternoon", "Afternoon"


class FeeKind(models.TextChoices):
    ONE_WAY = "one_way", "one way"
    BOTH_WAYS = "both_ways", "both ways"


class TransportSettings(models.Model):
    """The school's own choices. One row (`pk=1`), made the first time one is changed."""

    boarding_check = models.BooleanField(default=False)
    #: The school's number for parents to ring about the bus. Shown to them.
    contact_number = models.CharField(max_length=20, blank=True, default="")
    #: The driver's name and own number, shown to parents only when the school says so.
    show_driver_to_parents = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="one_transport_settings_row_per_school"),
        ]


class Bus(models.Model):
    name = models.CharField(max_length=60)
    plate_number = models.CharField(max_length=20)
    seats = models.PositiveSmallIntegerField()
    #: The driver: a name and a number, and nothing else about them is kept.
    driver_name = models.CharField(max_length=120, blank=True, default="")
    driver_phone = models.CharField(max_length=20, blank=True, default="")
    #: A member of staff here, by their membership. They see this bus's list and no other.
    attendant_membership_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    in_use = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [
            models.UniqueConstraint(Lower("name"), condition=Q(in_use=True), name="one_bus_of_each_name"),
            models.UniqueConstraint(Lower("plate_number"), condition=Q(in_use=True), name="one_bus_of_each_plate"),
            models.CheckConstraint(condition=Q(seats__gte=1), name="a_bus_has_a_seat"),
        ]

    def __str__(self):
        return self.name


class Route(models.Model):
    name = models.CharField(max_length=60)
    bus = models.ForeignKey(Bus, related_name="routes", on_delete=models.PROTECT)
    #: For a term. Whole kobo, as the ledger holds it.
    one_way_kobo = models.PositiveBigIntegerField()
    both_ways_kobo = models.PositiveBigIntegerField()
    in_use = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [
            models.UniqueConstraint(Lower("name"), condition=Q(in_use=True), name="one_route_of_each_name"),
            models.CheckConstraint(
                condition=Q(one_way_kobo__gt=0) & Q(both_ways_kobo__gt=0), name="a_route_has_both_its_fees"
            ),
        ]

    def __str__(self):
        return self.name

    def fee(self, kind) -> int:
        return self.both_ways_kobo if kind == FeeKind.BOTH_WAYS else self.one_way_kobo


class Stop(models.Model):
    route = models.ForeignKey(Route, related_name="stops", on_delete=models.PROTECT)
    name = models.CharField(max_length=80)
    landmark = models.CharField(max_length=120, blank=True, default="")
    morning_at = models.TimeField()
    afternoon_at = models.TimeField()
    position = models.PositiveSmallIntegerField()
    in_use = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.name

    def at(self, direction):
        return self.morning_at if direction == Direction.MORNING else self.afternoon_at


class Rider(models.Model):
    """One pupil's place on a route, for one term. Never deleted: a move ends one and
    starts another (`transport.places`)."""

    student_membership_id = models.PositiveBigIntegerField(db_index=True)
    term = models.ForeignKey("academics.Term", related_name="riders", on_delete=models.PROTECT)
    stop = models.ForeignKey(Stop, related_name="riders", on_delete=models.PROTECT)
    morning = models.BooleanField()
    afternoon = models.BooleanField()
    starts_on = models.DateField()
    #: The first day they do not ride. Empty while they do.
    ended_on = models.DateField(null=True, blank=True)

    #: The form that made it and the form that ended it: the same form twice is one.
    form_key = models.UUIDField(editable=False)
    end_form_key = models.UUIDField(null=True, blank=True, editable=False)

    created_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ended_by_id = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["student_membership_id", "term"], condition=Q(ended_on__isnull=True),
                name="one_place_on_a_bus_per_pupil_per_term",
            ),
            models.UniqueConstraint(fields=["form_key"], name="a_bus_form_makes_one_place"),
            models.UniqueConstraint(fields=["end_form_key"], name="a_bus_form_ends_one_place"),
            models.CheckConstraint(condition=Q(morning=True) | Q(afternoon=True), name="a_rider_rides_some_way"),
            models.CheckConstraint(
                condition=Q(ended_on__isnull=True) | Q(ended_on__gte=F("starts_on")),
                name="a_place_ends_after_it_starts",
            ),
        ]

    @property
    def kind(self):
        return FeeKind.BOTH_WAYS if self.morning and self.afternoon else FeeKind.ONE_WAY

    @property
    def ways(self) -> str:
        """"both ways", "morning only" or "afternoon only", as the bill and the page say it."""
        if self.morning and self.afternoon:
            return "both ways"
        return "morning only" if self.morning else "afternoon only"


class _AddedToOnly(models.Model):
    """A row that says what the ledger was asked to do. Never changed and never deleted:
    here for a developer, and by a trigger (`migrations/0002`) for everybody else."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError(f"{type(self).__name__} {self.pk} is a record and does not change.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError(f"{type(self).__name__} {self.pk} is a record and is never deleted.")


class RiderCharge(_AddedToOnly):
    """The one charge a place put on the pupil's bill."""

    rider = models.OneToOneField(Rider, related_name="charge", on_delete=models.PROTECT)
    entry = models.OneToOneField("fees.FeeLedgerEntry", related_name="+", on_delete=models.PROTECT)
    kind = models.CharField(max_length=16, choices=FeeKind)
    #: The route's fee for the whole term that day. What a later credit is worked out from
    #: (`docs/transport.md`, "The weeks"); the entry holds what was charged.
    full_kobo = models.PositiveBigIntegerField()


class RiderCredit(_AddedToOnly):
    """The credit given when a place ended, when the bursar gave one."""

    rider = models.OneToOneField(Rider, related_name="credit", on_delete=models.PROTECT)
    entry = models.OneToOneField("fees.FeeLedgerEntry", related_name="+", on_delete=models.PROTECT)


class Boarding(models.Model):
    """One pupil, one day, one direction: whether they got on and got off.

    The bus is the one they were ticked on, and the stop's name is copied, so a route
    changed next week does not rewrite today (`docs/operating-rules.md`, rule 2).
    """

    student_membership_id = models.PositiveBigIntegerField()
    day = models.DateField()
    direction = models.CharField(max_length=16, choices=Direction)
    bus = models.ForeignKey(Bus, related_name="boardings", on_delete=models.PROTECT)
    stop_name = models.CharField(max_length=80)

    boarded_at = models.DateTimeField(null=True, blank=True)
    boarded_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    dropped_at = models.DateTimeField(null=True, blank=True)
    dropped_by_id = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["day", "direction", "student_membership_id"], name="one_boarding_per_pupil_per_run"
            ),
            models.CheckConstraint(
                condition=Q(dropped_at__isnull=True) | Q(boarded_at__isnull=False), name="nobody_is_dropped_unboarded"
            ),
        ]
