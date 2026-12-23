"""The results settings: grade bands, and what position follows a tie.

The page is `/results/settings/` (`docs/grades.md`). `results.grades` holds the
rules; this is the door. Every route is for `grades.CONFIGURING_ROLES`, the principal
and the administrator, asked before anything is read, as `conduct_api` does.

**Nothing is saved without having been shown first.** `POST preview/` checks what was
typed and says what it would do; `PUT` saves it. Both carry `version`, a mark of the
settings the page was drawn from, so two people changing them at once cannot save over
each other's work unread: the second is told, and shown the settings as they now are.

An approved or released class is never reached (`results.rules`), and the preview says
so beside the classes that are.
"""

import hashlib
import json
from typing import List

from django.db import transaction
from django.http import Http404
from ninja import Field, Router, Schema

from academics.models import ClassGroup, ClassPlacement, Term
from accounts.session import session_auth
from audit.models import Change
from schools.sections import NURSERY

from . import grades, positions, rules
from .card_api import ordinal
from .models import ResultSheet, SheetState, TieRule

router = Router(auth=session_auth)

_MAY_NOT = "Grade bands and positions are set by the principal or an administrator of the school."
_MOVED = (
    "Somebody else changed these settings after you opened this page. Nothing was saved. "
    "Open the page again to see them as they are now."
)

#: The class the tie rule is shown on: a tie in the middle, which is where the two differ.
EXAMPLE = (88, 61, 61, 50)

#: No school's scale is near this long; it bounds what one request can ask for.
MOST_BANDS = 40


class MessageOut(Schema):
    detail: str


class BandOut(Schema):
    minimum: str
    letter: str
    remark: str
    #: "75 to 100": the marks this band covers, as the card's grade key prints it.
    covers: str


class PlaceOut(Schema):
    score: int
    position: str


class TieChoiceOut(Schema):
    value: str
    label: str
    example: List[PlaceOut]


class ChangeOut(Schema):
    at: str
    by: str
    summary: str


class SettingsOut(Schema):
    bands: List[BandOut]
    tie_rule: str
    tie_choices: List[TieChoiceOut]
    changes: List[ChangeOut]
    version: str


class BandIn(Schema):
    #: Text, as typed: `grades.checked_scale()` says in words what is wrong with it.
    minimum: str = ""
    letter: str = ""
    remark: str = ""


class SettingsIn(Schema):
    bands: List[BandIn] = Field(max_length=MOST_BANDS)
    tie_rule: str
    version: str


class PreviewOut(Schema):
    bands_changed: bool
    tie_changed: bool
    bands: List[BandOut]
    tie_rule: str
    tie_label: str
    example: List[PlaceOut]
    #: Which results the change reaches, in words, and which classes those are.
    reaches: str
    classes: List[str]
    #: Which it does not.
    keeps: str


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No results settings on this host.")
    return school


def _refuse_outsiders(request):
    if not grades.can_configure_grades(request.user, _school_of(request)):
        return 403, MessageOut(detail=_MAY_NOT)
    return None


def _version(now: rules.Rules) -> str:
    kept = json.dumps([grades.as_kept(now.bands), now.tie_rule], sort_keys=True)
    return hashlib.sha256(kept.encode()).hexdigest()[:16]


def _bands_out(bands) -> list:
    from .pdf import grade_key

    return [
        BandOut(
            minimum=grades.plain(band.minimum),
            letter=band.letter,
            remark=band.remark,
            covers=line[len(band.letter) + 1:],
        )
        for band, line in zip(bands, grade_key(bands))
    ]


def _example(tie_rule) -> list:
    places = positions.rank(dict(enumerate(EXAMPLE)), tie_rule)
    return [PlaceOut(score=score, position=ordinal(places[i])) for i, score in enumerate(EXAMPLE)]


def settings_payload() -> SettingsOut:
    now = rules.live()
    return SettingsOut(
        bands=_bands_out(now.bands),
        tie_rule=now.tie_rule,
        tie_choices=[
            TieChoiceOut(value=rule.value, label=rule.label, example=_example(rule.value)) for rule in TieRule
        ],
        changes=[
            ChangeOut(at=change.at.isoformat(), by=change.by_name, summary=change.summary)
            for change in Change.objects.filter(kind__in=["grade-bands", "tie-rule", "result-rules"])[:10]
        ],
        version=_version(now),
    )


def _open_classes() -> list:
    """"JSS 1A, First term 2026/2027 (checked)" for every class whose results are not
    approved: each sheet still in the chain, and each class of the current term with
    children in it and no sheet yet."""
    labels = {
        SheetState.DRAFT.value: "draft",
        SheetState.SUBMITTED.value: "submitted",
        SheetState.CHECKED.value: "checked",
    }
    found = [
        f"{sheet.class_group}, {sheet.term} ({labels[sheet.state]})"
        for sheet in ResultSheet.objects.filter(state__in=labels, class_group__hidden_by_section=False).select_related(
            "class_group", "term"
        )
    ]
    current = Term.objects.filter(is_current=True).first()
    if current is not None:
        waiting = (
            ClassGroup.objects.filter(
                pk__in=ClassPlacement.objects.filter(term=current).order_by().values("class_group_id")
            )
            .exclude(section=NURSERY)  # no results there yet (`docs/sections.md`)
            .exclude(hidden_by_section=True)
            .exclude(pk__in=ResultSheet.objects.filter(term=current).order_by().values("class_group_id"))
        )
        found += [f"{group}, {current} (draft)" for group in waiting]
    return found


def _preview(payload: SettingsIn, now: rules.Rules) -> PreviewOut:
    """What saving this would do. Raises what saving it would raise."""
    if payload.tie_rule not in TieRule.values:
        raise grades.InvalidTieRule("Choose what position follows a tie: it follows on, or it is skipped.")
    offered = tuple(
        rules.Band(*band) for band in grades.checked_scale([(b.minimum, b.letter, b.remark) for b in payload.bands])
    )
    bands_changed = grades.as_kept(offered) != grades.as_kept(now.bands)
    tie_changed = payload.tie_rule != now.tie_rule
    what = " and ".join(
        words for words, changed in (("grade bands", bands_changed), ("tie rule", tie_changed)) if changed
    ) or "settings"
    classes = _open_classes()
    reaches = (
        f"The new {what} will apply to these results, because they are not approved yet "
        "(draft, submitted or checked)."
        if classes
        else f"No results are in draft, submitted or checked now. The new {what} will apply to the next "
        "results you approve."
    )
    return PreviewOut(
        bands_changed=bands_changed,
        tie_changed=tie_changed,
        bands=_bands_out(offered),
        tie_rule=payload.tie_rule,
        tie_label=TieRule(payload.tie_rule).label,
        example=_example(payload.tie_rule),
        reaches=reaches,
        classes=classes,
        keeps=(
            "Approved and released results do not change. They keep the grade bands and tie rule they were "
            "approved under. To use the new ones for approved results, send them back and approve them again."
        ),
    )


@router.get("/settings/", response={200: SettingsOut, 403: MessageOut})
def results_settings(request):
    """The bands and the tie rule as they are, and the latest changes."""
    refused = _refuse_outsiders(request)
    if refused is not None:
        return refused
    return 200, settings_payload()


_REFUSALS = {403: MessageOut, 409: MessageOut, 422: MessageOut}


@router.post("/settings/preview/", response={200: PreviewOut, **_REFUSALS})
def preview_settings(request, payload: SettingsIn):
    """What these settings would do. Saves nothing."""
    refused = _refuse_outsiders(request)
    if refused is not None:
        return refused
    now = rules.live()
    if payload.version != _version(now):
        return 409, MessageOut(detail=_MOVED)
    try:
        return 200, _preview(payload, now)
    except grades.GradesError as exc:
        return 422, MessageOut(detail=str(exc))


@router.put("/settings/", response={200: SettingsOut, **_REFUSALS})
def save_settings(request, payload: SettingsIn):
    """Save the bands and the tie rule, both or neither. The log says who, what and when."""
    refused = _refuse_outsiders(request)
    if refused is not None:
        return refused
    try:
        with transaction.atomic():
            grades.locked_settings()
            if payload.version != _version(rules.live()):
                return 409, MessageOut(detail=_MOVED)
            grades.set_scale_as(request.user, [(b.minimum, b.letter, b.remark) for b in payload.bands])
            grades.set_tie_rule_as(request.user, payload.tie_rule)
    except grades.NotAllowedToConfigureGrades:
        return 403, MessageOut(detail=_MAY_NOT)
    except grades.GradesError as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, settings_payload()
