"""School sections, drawn on the server: what the school runs, and each section's settings.

`/setup/sections/` lists the four sections; `/setup/sections/<section>/` is one section's own
page (its levels, who enters scores, its classes); `/section/` is the switcher's form. Plain
forms and no script: a proprietor uses these a few times a year, and Setup itself has no room
for them (`tests/test_budget.py`). Every rule is `academics.sections`'.

Who may open them is asked before anything is read, in the words of `onboarding.views`.
"""

from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from schools import sections as vocabulary
from schools.sections import NURSERY, PRIMARY, SECTIONS, group_of

from . import sections
from .models import ClassGroup

PAGE = "academics/sections_page.html"
ONE = "academics/section_page.html"
CONFIRM = "academics/section_confirm.html"


def _refusal(request, template):
    from onboarding.views import _refusal as refuse

    return refuse(request, template, sections.SETTING_ROLES, "setup")


def choose_section(request):
    """The switcher: remember the choice and go back to the page it was made on."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if getattr(request, "school", None) is None:
        raise Http404("No school on this host.")
    if request.user.is_authenticated:
        sections.choose(request, request.POST.get("section", ""))
    back = request.POST.get("next") or "/home/"
    if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        back = "/home/"
    from menu import BY_KEY, hidden_in

    if request.user.is_authenticated and any(
        back.startswith(BY_KEY[key].href) for key in hidden_in(sections.view_for(request))
    ):
        # The page is not for the section just chosen, so its menu no longer offers it.
        back = "/home/"
    return redirect(back)


def _rows(school):
    on = vocabulary.running(school)
    counts = dict.fromkeys(SECTIONS, 0)
    for section, closed_by_section, active in ClassGroup.objects.values_list(
        "section", "hidden_by_section", "is_active"
    ):
        if active or closed_by_section:
            counts[section] += 1
    return [
        {
            "key": s,
            "label": vocabulary.LABELS[s],
            "adds": vocabulary.ADDS[s],
            "on": s in on,
            "classes": counts[s],
            "last": on == (s,),
        }
        for s in SECTIONS
    ]


def sections_page(request):
    refused = _refusal(request, PAGE)
    if refused is not None:
        return refused
    school, problem = request.school, ""
    if request.method == "POST":
        section, on = request.POST.get("section", ""), request.POST.get("on") == "1"
        said = request.POST.get("confirmed", "")
        try:
            sections.switch_as(
                request.user, school, section, on, confirmed=int(said) if said.isdigit() else None
            )
        except sections.PupilsStillThere as exc:
            return render(request, CONFIRM, {
                "state": "confirm", "current": "setup", "section": section,
                "label": vocabulary.LABELS[section], "count": exc.count, "changed": bool(said),
                "word": vocabulary.child_word(group_of(section), exc.count),
                "word_many": vocabulary.child_word(group_of(section), 2),
            }, status=409)
        except sections.NotAllowedToSwitch as exc:
            problem, status = str(exc), 403
        except sections.SectionError as exc:
            problem, status = str(exc), 422
        else:
            if on and section in (NURSERY, PRIMARY):
                return redirect(f"/setup/sections/{section}/")
            return redirect("/setup/sections/")
    return render(request, PAGE, {
        "state": "sections",
        "current": "setup",
        "rows": _rows(school),
        "may_switch": sections.can_switch(request.user, school),
        "problem": problem,
    }, status=status if problem else 200)


def _levels_from(data):
    """The nursery list the form holds, in its own order: `name-0`, `on-0`, `name-1`, ..."""
    rows = []
    for i in range(vocabulary.MAX_NURSERY_LEVELS + 1):
        if f"name-{i}" not in data:
            break
        rows.append({"name": data[f"name-{i}"], "on": bool(data.get(f"on-{i}"))})
    return rows


def section_page(request, section):
    refused = _refusal(request, ONE)
    if refused is not None:
        return refused
    school = request.school
    if section not in vocabulary.running(school):
        # Off, or no such section: the list says which are on.
        return redirect("/setup/sections/")
    problem, where, status = "", "", 200
    if request.method == "POST":
        where = request.POST.get("form", "")
        try:
            if where == "scores":
                sections.change_as(request.user, school, section, class_teacher=request.POST.get("enters") == "class")
            elif where == "names":
                sections.change_as(request.user, school, section, basic=request.POST.get("names") == "basic")
            elif where == "levels":
                sections.change_as(request.user, school, section, levels=_levels_from(request.POST))
            elif where == "positions" and section == PRIMARY:
                from results import look

                look.set_show_position_primary_as(request.user, school, bool(request.POST.get("show")))
            elif where == "subjects" and section in (NURSERY, PRIMARY):
                from onboarding.build import add_usual_subjects_as

                add_usual_subjects_as(request.user, school, section)
            elif where == "class":
                level = request.POST.get("level", "")
                sections.add_class_as(
                    request.user, school, section,
                    int(level) if level.lstrip("-").isdigit() else 0, request.POST.get("arm", ""),
                )
        except sections.SectionError as exc:
            problem, status = str(exc), 422
        else:
            return redirect(f"/setup/sections/{section}/?saved={where}#{where}")
    classes = list(ClassGroup.objects.filter(section=section, is_active=True))
    levels = vocabulary.levels(school, section)
    offered = [lv for lv in levels if lv.on]
    used = {g.level for g in classes}
    from gradebook.models import Subject
    from results.models import ReportCardSettings

    return render(request, ONE, {
        "state": "section",
        "current": "setup",
        "section": section,
        "label": vocabulary.LABELS[section],
        "word": vocabulary.child_word(group_of(section), 2),
        "nursery": section == NURSERY,
        "primary": section == PRIMARY,
        "class_teacher": vocabulary.class_teacher_enters(school, section),
        "basic": vocabulary.shown_as_basic(school),
        "levels": levels,
        "offered": offered,
        "next_level": next((lv for lv in offered if lv.number not in used), offered[0] if offered else None),
        "classes": classes,
        # Only a section with no subject of its own is offered the usual list.
        "offer_subjects": section in (NURSERY, PRIMARY) and not Subject.objects.filter(section=section).exists(),
        "positions": section == PRIMARY and bool(
            ReportCardSettings.objects.filter(pk=1).values_list("show_position_primary", flat=True).first()
        ),
        "problem": problem,
        "where": where or request.GET.get("saved", ""),
        "saved": not problem and request.GET.get("saved", ""),
    }, status=status)


__all__ = ["choose_section", "section_page", "sections_page"]
