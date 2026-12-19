"""What the public site keeps: the demo requests a school leaves on it."""

from django.db import models
from django.utils import timezone


class DemoRequest(models.Model):
    """A school asking to be called about a demo.

    In the public schema, because the school is not on the platform yet: there
    is no schema of its own to put this in. Platform staff are emailed one when
    it is saved (`website.notify`), and the admin lists them, so an email that
    did not arrive loses nothing.

    `address` is the network address it came from, as
    `accounts.throttling.client_address()` reads it. It is what the hourly
    limit counts (`website.views`), and the one field a burst of junk requests
    is investigated from.
    """

    name = models.CharField(max_length=120)
    school = models.CharField(max_length=200)
    phone = models.CharField(max_length=32)
    email = models.EmailField(blank=True)
    students = models.PositiveIntegerField()
    address = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["address", "created_at"], name="demo_request_by_address")]

    def __str__(self):
        return f"{self.school} ({self.name})"


class QuoteRequest(models.Model):
    """A school asking for a quote for a CBT centre (`/cbt-centre-setup/`, `website.cbt_centre`).

    A separate table from `DemoRequest` because the two ask for different things: a
    demo wants a call about the software, a quote wants a site survey for a room,
    its seats and its power. Public schema, for the same reason, and emailed the
    same way (`website.notify.quote_requested`); the admin lists them, read only.

    `address` is the network address it came from, as for `DemoRequest`: what the
    hourly limit counts. No price is stored or asked: the quote follows a free
    site survey.
    """

    POWER_CHOICES = [
        ("mostly_nepa", "Mostly NEPA"),
        ("generator", "Generator"),
        ("some_solar", "Some solar"),
        ("none_reliable", "None reliable"),
    ]

    school = models.CharField(max_length=200)
    town = models.CharField(max_length=120)
    state = models.CharField(max_length=40)
    seats = models.PositiveIntegerField()
    power = models.CharField(max_length=20, choices=POWER_CHOICES)
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=32)
    note = models.TextField(blank=True, max_length=1000)
    address = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["address", "created_at"], name="quote_request_by_address")]

    def __str__(self):
        return f"{self.school}, {self.town} ({self.seats} seats)"
