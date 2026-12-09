"""The crest, asked for once, just before the school first prints report cards.

Self sign-up keeps Step 1 short, so the crest is not asked for there. It is
needed the first time a card leaves the school: when the office presses
"Print report cards" or "Release to parents" on `/results/`. That page then
opens one dialog (`results/parts/crest_ask.html`, started by
`static/results/crest-app.js`) with two answers:

- **Upload crest** goes to `/setup/#report-card`, where the crest is uploaded
  as it always was (`results.look`).
- **Print without a crest** is today's "Add later" (`onboarding.later`): it is
  remembered, the dialog is not shown again, and the dashboard keeps its
  reminder card until a crest is given.

Asked only of whoever may set the school up (`SETUP_ROLES`), only while the
school has no crest and has not said it will add one later, and only before
its first release: a school that already sends cards out has made its choice.
The questions are asked cheapest first, so a page that will not show it
spends no query on it.
"""

from django.http import HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from academics.services import SETUP_ROLES

from . import later


def due(request) -> bool:
    """Should `/results/` ask this viewer for the crest before printing?"""
    school = getattr(request, "school", None)
    if school is None or school.crest_later_at is not None:
        return False
    if not (set(getattr(request, "school_roles", ())) & SETUP_ROLES):
        return False
    from results.look import crest_file, settings
    from results.models import ResultSheet, SheetState

    if crest_file() is not None or settings().crest:
        return False
    return not ResultSheet.objects.filter(state=SheetState.RELEASED).exists()


@require_POST
def print_without(request):
    """"Print without a crest": remember it, so the question is not asked again.

    The dialog posts with `fetch` and carries on to the button that was
    pressed; without script the form posts and comes back to `/results/`."""
    school = getattr(request, "school", None)
    if school is None:
        return HttpResponse(status=404)
    try:
        later.put_off_as(request.user, school, "crest")
    except later.NotAllowedToPutOff:
        return HttpResponse("Only the principal or the administrator can choose this.", status=403)
    if request.headers.get("X-Requested-With") == "fetch":
        return HttpResponse(status=204)
    return redirect("/results/")


__all__ = ["due", "print_without"]
