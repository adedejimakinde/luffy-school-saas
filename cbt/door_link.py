"""Whether a school's own pages say "Take a test" (`/sit/`, the exam door).

There is no per-school CBT switch: every school's `/sit/` works, and the staff menu follows
roles alone. So a school "has CBT on" for its public pages when it has used it **this
term**: at least one test the principal or vice principal approved (`published`) or that
has since `closed`, set for the current term. A school that stops setting tests loses the
link when its next term becomes the current one. Where no term is marked current, any
approved or closed test will do.

Read for the school whose schema the connection is on (the website's page draw and the two
sign-in doors on a school's host), never for the portal. One statement. The website's page is cached for ten minutes
(`schoolsite.views.CACHE_SECONDS`), so a school's first approved test shows the link on
its pages within that, and its sign-in doors at once.
"""

from django.db.models import Exists, Q

from academics.models import Term

from .models import Test

#: The path on the school's own address. Never a portal path.
PATH = "/sit/"

#: The link's words.
LABEL = "Take a test"


def cbt_is_on() -> bool:
    """True if this school has an approved or closed test this term (or ever, with no current term)."""
    return (
        Test.objects.filter(state__in=(Test.State.PUBLISHED, Test.State.CLOSED))
        .filter(Q(term__is_current=True) | ~Exists(Term.objects.filter(is_current=True)))
        .exists()
    )


__all__ = ["LABEL", "PATH", "cbt_is_on"]
