"""The closed list of things this platform says to a family, and the words. D3.

**No free text.** A text box would make the platform a bulk sender for whatever
a school typed, with no template a WhatsApp provider could have approved and
nobody having read what it gives away on a shared handset (`docs/messaging.md`
M2). So every message is one of these kinds, and its wording is here, in code.

**Each kind was read for what it gives away on a lock screen.** The code kinds
carry the code and the school's name, and no child's name: a school can type a
number wrong, and the stranger who holds it learns nothing about anybody's
child. None of them says anything a person holding the phone could not safely
read.

**Counted in segments.** An SMS is 160 characters of the GSM 03.38 alphabet, or
153 a segment once it is split. One character outside that alphabet makes the
whole message UCS-2, at 70 characters (67 split), and a message costs by the
segment. `₦` is outside it, and so are many diacritics in the names a school
holds. `segments()` is what a budget counts (D7).
"""

import math

from django.conf import settings
from django.db import models


class Kind(models.TextChoices):
    """What a message is. The value is what a provider maps to a template."""

    CHANNEL_CHECK = "channel_check", "Channel check"
    SIGN_IN_CODE = "sign_in_code", "Sign-in code"
    REACTIVATION = "reactivation", "Reactivation"
    SCHOOL_ANSWER = "school_answer", "School answer"
    RESULT_NOTICE = "result_notice", "Result notice"
    #: A result notice for a card the school is withholding. Its own kind, so a
    #: WhatsApp provider can hold a template for each.
    RESULT_HELD = "result_held", "Result notice, card held"
    FEE_REMINDER = "fee_reminder", "Fee reminder"
    #: A payment, receipted. Email only — see `notices.receipts` — so it is
    #: never counted in `segments()`'s SMS terms.
    PAYMENT_RECEIPT = "payment_receipt", "Payment receipt"
    #: A child marked absent. Email only — see `notices.absence_alerts` — for
    #: the same reason a receipt is.
    ABSENCE_ALERT = "absence_alert", "Absence alert"
    #: The school's own staff digest. Email only, and to nobody a guardian
    #: channel could name — see `notices.daily_summary`.
    DAILY_MONEY_SUMMARY = "daily_money_summary", "Daily money summary"
    #: The platform's invitation to a school's first administrator, by SMS when
    #: that person is known only by phone number. Carries a link, which is a
    #: credential: sent to the one number it was made for and stored nowhere.
    STAFF_INVITATION = "staff_invitation", "Staff invitation"
    #: "Forgot password" (`accounts.password_reset`). Email only. The first
    #: carries a link that sets a new password, once: sent to the one address
    #: on the account it is for and stored nowhere. The second says a password
    #: was changed, to the same address, and carries nothing.
    PASSWORD_RESET = "password_reset", "Password reset link"
    PASSWORD_CHANGED = "password_changed", "Password changed"
    #: Self sign-up (`signup.service`). Email only. The code confirms the
    #: address; the second goes instead of a code to an address that already
    #: signs in, so the sign-up page says the same thing either way. The third
    #: tells a teacher who used a school's join link that they were let in.
    SIGNUP_CODE = "signup_code", "Sign-up code"
    SIGNUP_EXISTING = "signup_existing", "Sign-up, account exists"
    JOIN_APPROVED = "join_approved", "Join request approved"
    #: A school shared a file with this person (`fileshare.emails`), and the
    #: reminder to somebody who has not opened it. Email only.
    FILE_SHARED = "file_shared", "File shared"
    FILE_REMINDER = "file_reminder", "File not opened yet"
    #: A member of staff's pay or bank details were changed (`payroll.alerts`). Email only.
    PAY_DETAILS_CHANGED = "pay_details_changed", "Pay or bank details changed"


#: The kinds that carry a one-time code. Their text is never stored anywhere
#: (D6), and `codes.py` is the only thing that sends them.
CODE_KINDS = frozenset(
    {Kind.CHANNEL_CHECK, Kind.SIGN_IN_CODE, Kind.REACTIVATION, Kind.SCHOOL_ANSWER}
)

#: The choices a code delivery's `kind` may take: the code kinds and nothing
#: else, so that a new kind of notice is not a migration on the code table.
CODE_KIND_CHOICES = [(kind.value, kind.label) for kind in Kind if kind in CODE_KINDS]

_NEVER_ASKED = "Nobody from the school will ask you for it."

_TEXT = {
    Kind.CHANNEL_CHECK: (
        "{school} has added this {what} to a parent record on Classnode. "
        "Your code is {code}. It lasts {minutes} minutes.{where} " + _NEVER_ASKED
    ),
    Kind.SIGN_IN_CODE: (
        "Your Classnode sign-in code is {code}. It lasts {minutes} minutes. "
        + _NEVER_ASKED
    ),
    Kind.REACTIVATION: (
        "{school} has asked Classnode to open this {what} again for a parent "
        "record. Your code is {code}. It lasts {minutes} minutes.{where} "
        + _NEVER_ASKED
    ),
    Kind.SCHOOL_ANSWER: (
        "{school} has added you as a parent on Classnode. To accept, your code is "
        "{code}. It lasts {minutes} minutes.{where} " + _NEVER_ASKED
    ),
}

# **No results in a result notice** (D9, requirement 7): the school, the child as
# the card names them, the term, and where to read it. Nothing from the card.
_TEXT[Kind.RESULT_NOTICE] = (
    "{school}: {child}'s {term} report card is ready. Sign in {where_to_read} to read it."
)
# A held card says the school is holding it and who to call, and not why: the
# gate says a card is held, and a lock screen is more public than a signed-in
# page (docs/withholding.md, "What the 403 carries").
_TEXT[Kind.RESULT_HELD] = (
    "{school} is holding {child}'s {term} report card. Please contact the school: {contact}"
)

# **The whole account, as the account** (decided 2026-09-25). The amount is the
# ledger's fold over every term, which is what the bursar's class page shows,
# and it is worded as the account's standing rather than a term's fees: a term
# named beside it would claim last term's arrears were this term's. `NGN`, not
# `₦`, which would make every SMS UCS-2 (D3).
_TEXT[Kind.FEE_REMINDER] = (
    "{school}: {child}'s fees account shows {amount} owing.{pay_into} {ask}"
)

# **What was received, when, and by what method — no balance.** A receipt is
# frozen the moment the entry it is about was posted (`docs/fees.md`, "The
# receipt"), so unlike a fee reminder it names no running total: restating one
# here would be a second, unreconciled copy of a number the ledger already
# freezes on the entry itself.
_TEXT[Kind.PAYMENT_RECEIPT] = (
    "{school}: receipt {receipt_number} for {child}, {amount} received"
    "{by_method} on {date}. {narration}{pay_into}"
)

# **No mark, grade or count of the term's other absences** — the same rule D9
# holds a result notice to, read for the same reason: this is a lock-screen
# text, and a running tally about a named child is not.
_TEXT[Kind.ABSENCE_ALERT] = (
    "{school}: {child} ({class_name}) was marked absent on {date}. If this is "
    "wrong, please contact the school."
)

# Staff's own digest, so it may say what a family message never does: a plain
# total, with no child named. {word} is "payment" or "payments" — see
# `notices.daily_summary.summary_text()`.
_TEXT[Kind.DAILY_MONEY_SUMMARY] = (
    "{school}: money summary for {date}. {collected} collected across "
    "{payments} {word}, {billed} billed."
)

_TEXT[Kind.STAFF_INVITATION] = (
    "{school}: you are invited to join Classnode as its administrator. "
    "Accept here: {link}"
)

# **Says nothing about who asked, and nothing about the account but where it
# is.** {place} is the school's name on a school's host and "Classnode" on the
# portal: the reader already knows they have an account there, because this is
# only ever sent to an account's own address. The last sentence is the one that
# matters to somebody who did not ask: nothing has changed, and nothing will.
_TEXT[Kind.PASSWORD_RESET] = (
    "Someone asked to reset the password for your {place} account.\n\n"
    "Choose a new password here:\n{link}\n\n"
    "The link works once, for {minutes} minutes, and only on {host}. If you ask "
    "for another, this one stops working.\n\n"
    "If you did not ask for this, you can ignore this email. Your password has "
    "not changed."
)

# {who} is who to tell: the school, with its contact email when it has one.
_TEXT[Kind.PASSWORD_CHANGED] = (
    "The password for your {place} account was changed on {when}.\n\n"
    "Every device that was signed in to it has been signed out. Sign in again "
    "at {host} with your new password.\n\n"
    "If you did not do this, choose a new password straight away at "
    "{host}/forgot-password/ and tell {who}."
)

# The code is the whole message: what it is for, how long it lasts, and what
# to do if it was not you.
_TEXT[Kind.SIGNUP_CODE] = (
    "Your Classnode code is {code}.\n\n"
    "Type it on the sign-up page to confirm your email and set up {school}. "
    "It works for {minutes} minutes.\n\n"
    "If you did not sign up, you can ignore this email. Nothing is set up "
    "until the code is typed."
)

_TEXT[Kind.SIGNUP_EXISTING] = (
    "Someone used this email to sign up a school on Classnode, but this email "
    "already has a Classnode account.\n\n"
    "Sign in at {host} instead. To add another school to your account, write to "
    "{support}.\n\n"
    "If this was not you, you can ignore this email. Nothing has changed."
)

_TEXT[Kind.JOIN_APPROVED] = (
    "{school} has approved you as a teacher on Classnode.\n\n"
    "Sign in at {host} with your email and the password you chose."
)

# **No title, no message and no file name** (`docs/file-share.md`): each is what
# somebody at the school typed, and D3 is that nothing typed goes out. The link
# opens a page that asks who is signed in, so it is no use to anybody else.
_TEXT[Kind.FILE_SHARED] = (
    "{school} has shared a file with you on Classnode.\n\n"
    "Sign in to open it:\n{link}"
)
_TEXT[Kind.FILE_REMINDER] = (
    "{school} shared a file with you on Classnode, and you have not opened it yet.\n\n"
    "Sign in to open it:\n{link}"
)

# **No amount, and an account by its last four digits** (`docs/payroll.md`): this is
# the warning that somebody is about to be paid into the wrong account, so it says
# what to do about it, and an inbox is not where a salary should be read.
_TEXT[Kind.PAY_DETAILS_CHANGED] = (
    "Your {changed} on the payroll at {school} {verb} changed on {when}.{account}\n\n"
    "If you did not expect this, tell {who} straight away, before the next salary is paid.\n\n"
    "Sign in to see what was changed and by whom:\n{link}"
)

_SUBJECT = {
    Kind.CHANNEL_CHECK: "Your Classnode code",
    Kind.SIGN_IN_CODE: "Your Classnode sign-in code",
    Kind.REACTIVATION: "Your Classnode code",
    Kind.SCHOOL_ANSWER: "Your Classnode code",
    Kind.RESULT_NOTICE: "A report card is ready",
    Kind.RESULT_HELD: "About a report card",
    Kind.FEE_REMINDER: "About school fees",
    Kind.PAYMENT_RECEIPT: "Payment receipt",
    Kind.ABSENCE_ALERT: "Absence alert",
    Kind.DAILY_MONEY_SUMMARY: "Daily money summary",
    Kind.STAFF_INVITATION: "You have been invited to Classnode",
    Kind.PASSWORD_RESET: "Reset your password",
    Kind.PASSWORD_CHANGED: "Your password was changed",
    Kind.SIGNUP_CODE: "Your Classnode code",
    Kind.SIGNUP_EXISTING: "You already have a Classnode account",
    Kind.JOIN_APPROVED: "You can now sign in to Classnode",
    Kind.FILE_SHARED: "Your school has shared a file with you",
    Kind.FILE_REMINDER: "A file from your school is waiting for you",
    Kind.PAY_DETAILS_CHANGED: "Your pay or bank details were changed",
}


def _host(school_host=""):
    """Where a message's reader signs in: the current school's own host, else the portal.

    A message is built inside the school it is from, so its link is that school's
    host and never `app.<domain>` (`schools.hosts.sign_in_host`). Messages with no
    school (a blog writer's code) get the portal, as before.
    """
    from schools.hosts import current_school_host

    return school_host or current_school_host() or getattr(settings, "PORTAL_HOST", None)


def _where(school_host=""):
    """Where a code a school sent is typed. The school's own host."""
    host = _host(school_host)
    return f" Enter it at {host}." if host else ""


def _where_to_read(school_host=""):
    host = _host(school_host)
    return f"at {host}" if host else "on Classnode"


def naira(kobo: int) -> str:
    """`NGN 45,000`, or `NGN 45,000.50` when there are kobo. For a message body."""
    whole, part = divmod(int(kobo), 100)
    return f"NGN {whole:,}" + (f".{part:02d}" if part else "")


def render(kind, *, channel_type, school_host="", **params) -> str:
    """The text of one message of `kind`. Raises `KeyError` for a parameter it lacks.

    `school_host` is the host the reader signs in on when the caller is not inside
    that school (a code task runs on the shared schema); otherwise the current
    school's, and the portal's only where there is no school at all.
    """
    what = "number" if channel_type == "phone" else "address"
    # ` Pay into: Wema Bank 1234567890, Ada Bello.` in a fee reminder and a
    # receipt, when the child has a virtual account; nothing when they have none,
    # and for every kind whose text has no place for it.
    params.setdefault("pay_into", "")
    return _TEXT[Kind(kind)].format(
        what=what, where=_where(school_host), where_to_read=_where_to_read(school_host), **params
    )


def subject(kind) -> str:
    """An email's subject line. A phone message has none."""
    return _SUBJECT[Kind(kind)]


# -- what a message costs ----------------------------------------------------

#: GSM 03.38's basic alphabet: one septet each.
_GSM_BASIC = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
#: Its extension table: two septets each, an escape and the character.
_GSM_EXTENDED = frozenset("^{}\\[~]|€\f")


def segments(text: str) -> tuple[str, int]:
    """`(encoding, segments)` for `text` as one SMS.

    `"gsm7"` when every character is in the GSM alphabet, counting an extension
    character as two; otherwise `"ucs2"`, counting UTF-16 code units, so a
    character outside the Basic Multilingual Plane counts as the two it is on
    the wire.
    """
    if all(ch in _GSM_BASIC or ch in _GSM_EXTENDED for ch in text):
        length = sum(2 if ch in _GSM_EXTENDED else 1 for ch in text)
        single, split = 160, 153
        encoding = "gsm7"
    else:
        length = len(text.encode("utf-16-le")) // 2
        single, split = 70, 67
        encoding = "ucs2"
    if length <= single:
        return encoding, 1
    return encoding, math.ceil(length / split)
