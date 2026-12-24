"""The school's privacy notice: the starter text it edits, and each version it saves.

Every saved version is a row and none ever changes, so an application can name
the exact words its parent agreed to (`Application.privacy_notice`).
"""

from django.db import transaction

from audit import log

from .access import MAY_NOT_SAVE_NOTICE, may_save_notice
from .models import PrivacyNotice

MAX_LENGTH = 6000

STARTER_LABEL = "Starter text: have your school check it before you switch on online applications"


class NoticeRefused(Exception):
    """The notice cannot be saved as typed. The message is for the person typing."""


class NotAllowedToSave(Exception):
    pass


def starter(school) -> str:
    """A short notice for the school to edit. Never shown to a parent until it is saved."""
    ways = []
    if (school.phone or "").strip():
        ways.append(f"call {school.phone.strip()}")
    if (school.contact_email or "").strip():
        ways.append(f"write to {school.contact_email.strip()}")
    ways.append("visit the school office")
    contact = ", ".join(ways[:-1]) + (" or " if len(ways) > 1 else "") + ways[-1]
    return (
        f"Privacy notice for applications to {school.name}\n\n"
        "What we collect\n"
        "The details on the application form: your child's name, date of birth, sex, previous school, state and "
        "local government area of origin and the class you want; your name, relationship to the child, phone "
        "number, email and address; and a birth certificate, report card or passport photo if you send one.\n\n"
        "Why we collect it\n"
        "To consider your child for a place, to contact you about it and, if your child is admitted, to start "
        "their record at the school.\n\n"
        "Who sees it\n"
        "The principal, the vice principal (academic) and the school's administrator. Classnode "
        "(www.classnode.co) stores it for us and does not use it for anything else. We do not sell it or share "
        "it with anybody else unless the law requires it.\n\n"
        "How long we keep it\n"
        "If your child is admitted, it becomes part of their record at the school. If not, we keep it until the "
        "school deletes it.\n\n"
        "Your choices\n"
        "You may ask to see what we hold, to correct it, or to have it deleted.\n\n"
        "Whom to contact\n"
        f"To ask for any of these, {contact}.\n"
    )


def current():
    """The notice parents are shown, or None if the school has never saved one."""
    return PrivacyNotice.objects.order_by("-id").first()


def save_as(actor, school, text) -> PrivacyNotice:
    if not may_save_notice(actor, school):
        raise NotAllowedToSave(MAY_NOT_SAVE_NOTICE)
    text = "\n".join(line.rstrip() for line in str(text or "").replace("\r\n", "\n").split("\n")).strip()
    if not text:
        raise NoticeRefused("Write the privacy notice before you save it.")
    if len(text) > MAX_LENGTH:
        raise NoticeRefused(f"The privacy notice can be at most {MAX_LENGTH} characters. This is {len(text)}.")
    latest = current()
    if latest is not None and latest.text == text:
        return latest
    with transaction.atomic():
        saved = PrivacyNotice.objects.create(text=text, saved_by_id=actor.pk, saved_by_name=log.name_of(actor)[:255])
        log.record(actor, school, action="saved", kind="privacy-notice", item=saved,
                   item_name="Admissions privacy notice", summary="Saved the admissions privacy notice.")
    return saved


__all__ = ["MAX_LENGTH", "NotAllowedToSave", "NoticeRefused", "STARTER_LABEL", "current", "save_as", "starter"]
