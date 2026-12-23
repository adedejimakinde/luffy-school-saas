"""The setup pages: Step 1 of 3, Step 2 of 3, Step 3 of 3, and "Your school is ready".

`/start/` sends the administrator to the first step not done, so closing the
page and coming back resumes where they left off. Every step is a plain form
that posts back to itself; `static/signup/setup-app.js` saves Step 1's answers as
they change and turns the arms buttons into a stepper, and the page works the
same without it.

Who may open them is asked before a single step is read, as on every page
here: signed out, the page says where to sign in; signed in as somebody setup
is not for, it says so in one sentence (`onboarding.views._refusal`). The
principal may open all three; steps 2 and 3 are the administrator's to do, and
say so to the principal.
"""

from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from academics.models import ClassGroup, Term
from academics.sections import SectionError
from accounts import bulk
from accounts.models import LIVE_STATUSES, Membership, MembershipStatus, Role
from schools.hosts import school_host
from schools.models import School
from signup import join, nigeria

from . import again, build
from . import progress as steps
from .views import _refusal, _share_with_the_chip

FLOW = "onboarding/flow.html"
#: The steps' one script, with no imports, so it is its own entry point
#: (`tests/test_pages.py` holds every module on disk to a page's list).
SETUP_MODULES = ("signup/setup-app.js",)
#: The checked roll, kept between "Check file" and "Add students": the rows as
#: read (`bulk.read_upload`), never the file. Plain lists of strings.
ROLL = "setup.roll"


def _base(request, progress, key):
    here = progress.by_key.get(key)
    return {
        "state": "step",
        "progress": progress,
        "here": here,
        "key": key,
        "number": here.number if here else None,
        "may_do": steps.may_do(here.step, request.school_roles) if here else True,
        "school_name": request.school.name,
    }


def _origin(request):
    port = request.get_port()
    default = "443" if request.is_secure() else "80"
    return f"{request.scheme}://{{host}}" + ("" if str(port) == default else f":{port}")


def _with_initials(requests) -> list:
    """Each waiting teacher with the two letters their row shows: "IM" for Ibrahim Musa."""
    from results.look import initials

    rows = list(requests)
    for r in rows:
        words = r.full_name.split()
        r.initials = initials(f"{words[0]} {words[-1]}" if words else "")
    return rows


def _guard(request):
    return _refusal(request, FLOW, steps.ONBOARDING_ROLES, "start")


def start_here(request):
    """Resume: the first step not done, or the ready page once setup is finished."""
    refused = _guard(request)
    if refused is not None:
        return refused
    school = request.school
    progress = steps.progress_for(school)
    if progress.complete:
        return redirect("/start/ready/")
    return redirect(progress.next.step.href)


def step_page(request, key):
    refused = _guard(request)
    if refused is not None:
        return refused
    pages = {"school": school_step, "students": students_step, "teachers": teachers_step, "ready": ready_page}
    if key not in pages:
        raise Http404("No such step.")
    return pages[key](request)


# -- Step 1, Your school ---------------------------------------------------------


def school_step(request):
    school = request.school
    today = timezone.localdate()
    errors = {}
    if request.method == "POST":
        answers = build.from_form(request.POST, school, today)
        if request.POST.get("autosave") or request.POST.get("adjust"):
            build.save(school, answers)
            if request.POST.get("autosave"):
                return JsonResponse({"saved": True, **_summary_json(build.summary(answers, school))})
            return redirect("/start/school/")
        errors = build.problems(school, answers, today)
        if not errors:
            try:
                built = build.build_as(request.user, school, answers)
            except build.NotAllowed:
                return render(request, FLOW, {"state": "not-yours", "current": "start"}, status=403)
            except SectionError as exc:
                errors = {"sections": str(exc)}
                built = None
        if not errors:
            if built.moved_to:
                # The school answers on its new address now; the portal's session
                # goes with the person (`schools.sessions`).
                return redirect(_origin(request).format(host=built.moved_to) + "/start/students/")
            return redirect("/start/students/")
        build.save(school, answers)
    else:
        answers = build.answers_for(school, today)
    progress = steps.progress_for(school)
    _share_with_the_chip(request, progress)
    current = Term.objects.filter(is_current=True).first()
    context = _base(request, progress, "school")
    context.update({
        "answers": answers,
        "summary": build.summary(answers, school),
        "sections": build.section_rows(answers),
        "errors": errors,
        "states": nigeria.STATES,
        "ogun": nigeria.OGUN,
        "sessions": nigeria.session_choices(today),
        "terms": list(nigeria.TERM_NAMES.items()),
        "term_label": nigeria.dates_of(answers.session, answers.term).label,
        "current_term": current,
        "domain": _domain(),
        "max_arms": nigeria.MAX_ARMS,
        "has_classes": ClassGroup.objects.exists(),
        "may_start_again": again.may_start_again(request.user, school),
        "started_again": request.GET.get("started-again") == "1",
    })
    return render(request, FLOW, context, status=400 if errors else 200)


def _domain():
    from django.conf import settings

    return settings.PLATFORM_DOMAIN or ""


def _summary_json(summary):
    return {
        "classes": summary.classes,
        "class_range": summary.class_range,
        "subjects": summary.subjects,
        "session": summary.session,
        "term": summary.term,
        "report_card": summary.report_card,
        "subject_list": summary.subject_list,
    }


# -- Step 2, Add students --------------------------------------------------------


def _held(request):
    held = request.session.get(ROLL)
    if not held:
        return None, None
    return held.get("name", ""), [(line, cells) for line, cells in held.get("table", [])]


def _found(report):
    classes = {p.class_group.pk for p in report.planned if p.class_group is not None}
    phones = sum(1 for p in report.planned if p.guardian_contact)
    by_line = {}
    for problem in report.problems:
        by_line.setdefault(problem.line, []).append(problem.detail)
    return {
        "ready": report.count(bulk.NEW) + report.count(bulk.UPDATED),
        "classes": len(classes),
        "phones": phones,
        "look": [{"line": line, "detail": " ".join(details)} for line, details in sorted(by_line.items())],
    }


def students_step(request):
    school = request.school
    may = steps.may_do(steps.BY_KEY["students"], request.school_roles)
    error = ""
    term = Term.objects.filter(is_current=True).first()
    if request.method == "POST":
        if not may:
            return render(request, FLOW, {"state": "not-yours", "current": "start"}, status=403)
        action = request.POST.get("action")
        if action == "later":
            request.session.pop(ROLL, None)
            School.objects.filter(pk=school.pk).update(students_later_at=timezone.now())
            return redirect("/start/teachers/")
        if action == "clear":
            request.session.pop(ROLL, None)
            return redirect("/start/students/")
        if action == "check":
            upload = request.FILES.get("roll")
            if upload is None:
                error = "Choose your Excel or CSV file first."
            elif upload.size > bulk.MAX_FILE_BYTES:
                error = "That file is over 2 MB. A roll is far smaller: save only the students and try again."
            else:
                try:
                    table = bulk.read_upload(upload.read())
                except bulk.BulkError as exc:
                    error = str(exc)
                else:
                    request.session[ROLL] = {"name": upload.name[:120], "table": [list(row) for row in table]}
                    return redirect("/start/students/")
        if action == "add":
            name, table = _held(request)
            if table is None:
                return redirect("/start/students/")
            try:
                report = bulk.admit(request.user, school, term, table)
            except bulk.BulkError as exc:
                error = str(exc)
            else:
                if report.ok:
                    request.session.pop(ROLL, None)
                    return redirect("/start/teachers/")
                error = "Some rows need a look first."
    name, table = _held(request)
    report = found = None
    if table is not None:
        try:
            report = bulk.check(school, table, term)
        except bulk.BulkError as exc:
            error = error or str(exc)
            request.session.pop(ROLL, None)
            name = table = None
        else:
            found = _found(report)
    progress = steps.progress_for(school)
    _share_with_the_chip(request, progress)
    context = _base(request, progress, "students")
    context.update({
        "file_name": name,
        "report": report,
        "found": found,
        "error": error,
        "students": progress.facts["students"],
        "max_mb": bulk.MAX_FILE_BYTES // (1024 * 1024),
    })
    return render(request, FLOW, context, status=400 if error else 200)


# -- Step 3, Invite teachers -----------------------------------------------------


def staff_join_page(request):
    """`/staff/join/`: the join link and the teachers waiting, after setup as well.

    Step 3's own content without the step around it: where the dashboard's
    "waiting for you" item and the staff page send the administrator."""
    refused = _guard(request)
    if refused is not None:
        return refused
    return teachers_step(request, standalone=True)


def teachers_step(request, *, standalone=False):
    here_path = "/staff/join/" if standalone else "/start/teachers/"
    school = request.school
    may = steps.may_do(steps.BY_KEY["teachers"], request.school_roles)
    note = error = ""
    if request.method == "POST":
        if not may:
            return render(request, FLOW, {"state": "not-yours", "current": "start"}, status=403)
        action = request.POST.get("action", "")
        try:
            if action == "make-link":
                join.make_link_as(request.user, school)
            elif action == "turn-off":
                join.turn_off_as(request.user, school)
                note = "The link is off. Nobody can use it to ask to join."
            elif action == "approve":
                done = join.approve_as(request.user, school, int(request.POST.get("request", 0)))
                note = f"{done.full_name} is now a teacher here."
            elif action == "decline":
                done = join.decline_as(request.user, school, int(request.POST.get("request", 0)))
                note = f"You declined {done.full_name}."
            elif action == "invite":
                sent = _invite(request, school)
                note = f"Invitation sent to {sent}." if sent else ""
            elif action == "finish" and not standalone:
                School.objects.filter(pk=school.pk, setup_completed_at__isnull=True).update(
                    setup_completed_at=timezone.now()
                )
                return redirect("/start/ready/")
        except (join.Refused, _InviteRefused) as exc:
            error = exc.message
        except join.NotAllowed:
            return render(request, FLOW, {"state": "not-yours", "current": "start"}, status=403)
        except ValueError:
            error = "That request is not waiting any more."
        if not error:
            request.session["setup.note"] = note
            return redirect(here_path)
    note = note or request.session.pop("setup.note", "")
    link = join.live_link(school) if may else None
    host = school_host(school)
    progress = steps.progress_for(school)
    _share_with_the_chip(request, progress)
    teachers = Membership.objects.filter(school=school, role=Role.TEACHER, status__in=LIVE_STATUSES)
    context = _base(request, progress, "teachers")
    context.update({
        "link": link,
        "link_url": f"{host}/join/{link.code}" if link and host else "",
        "waiting": _with_initials(join.waiting(school)) if may else [],
        "approved": teachers.filter(status=MembershipStatus.ACTIVE).count(),
        "invited": teachers.filter(status=MembershipStatus.INVITED).count(),
        "note": note,
        "error": error,
        "standalone": standalone,
        "here_path": here_path,
    })
    if standalone:
        context["key"] = "join"
    return render(request, FLOW, context, status=400 if error else 200)


class _InviteRefused(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def _invite(request, school):
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email
    from django.db import transaction

    from schools.delivery import DeliveryNotConfigured
    from schools.invitations import invite_staff
    from schools.models import InvitationError

    email = (request.POST.get("email") or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise _InviteRefused("Enter the teacher's email, like name@email.com.") from None
    try:
        # One transaction, so a refused delivery leaves no invitation behind.
        with transaction.atomic():
            invite_staff(request.user, school, Role.TEACHER, email=email)
    except InvitationError as exc:
        raise _InviteRefused(str(exc)) from None
    except DeliveryNotConfigured:
        raise _InviteRefused("Email is not set up yet, so the invitation could not be sent. Share the link instead.") from None
    return email


# -- Your school is ready --------------------------------------------------------


def ready_page(request):
    school = request.school
    progress = steps.progress_for(school)
    if not progress.complete:
        return redirect(progress.next.step.href)
    _share_with_the_chip(request, progress)
    facts = progress.facts
    current = Term.objects.filter(is_current=True).first()
    context = _base(request, progress, "ready")
    context.update({
        "state": "ready",
        "host": school_host(school),
        "classes": facts["classes"],
        "subjects": facts["subjects"],
        "students": facts["students"],
        "teachers": facts["teachers"],
        "waiting": join.waiting(school).count(),
        "term": current,
        "term_label": nigeria.TERM_NAMES.get(current.name, "") if current else "",
    })
    return render(request, FLOW, context)


__all__ = ["staff_join_page", "start_here", "step_page"]
