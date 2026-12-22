"""The practice questions in the admin: add, edit, import a CSV, put live and retire.

**Staff superusers only**: platform staff (`is_platform_staff`, which is what the admin's
own sign-in asks) who are also superusers. Every other account is refused every view,
the list included, whatever permissions it has been given. The admin is on the portal
host only (`urls_public.py`), where the connection is on the public schema, which is
where these tables are.

Only a live question is ever served (`practice.paper`), and a question goes live only
with a reviewer and the date they reviewed it (the model's check and its database
constraint). Questions are retired, not deleted, so the bank keeps its history; a draft
may be deleted.

**The import is staged** (`practice.staging`, `static/practice-import/`): each file is sent
the moment it is chosen, checked with the import's own checks, shown, and only then
imported, all or nothing, and an import can be undone until its questions are served.
Every route of it answers a staff superuser only, and 403 to anyone else signed in.

Pictures come in with the CSV, in a zip beside it or in one zip with it (`practice.importing`,
`practice.pictures`). The question's page shows a small preview of each, sent by this
admin's own route (`picture_view`) to a staff superuser only, so a draft's picture is
seen here and nowhere else. A picture's key is not edited by hand; its description is.
"""

import json
from functools import wraps
from urllib.parse import unquote

from django.contrib import admin, messages
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpResponse, JsonResponse
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

import pages
from files import service
from files.views import PRIVATE, send

from . import importing, pictures, staging
from .models import IMAGE_FIELDS, PracticeCount, PracticeQuestion

#: The import page's modules, entry point last (`pages.import_map`, `tests/test_pages.py`).
IMPORT_MODULES = ("web/html.js", "practice-import/api.js", "practice-import/app.js")


def staff_superuser(request):
    user = request.user
    return bool(user.is_active and getattr(user, "is_platform_staff", False) and user.is_superuser)


def _json(body, status=200):
    response = JsonResponse(body, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _refused(exc):
    return _json({"detail": str(exc), "problems": exc.problems}, exc.status)


def import_route(page=False):
    """A route of the import: staff superusers only, the CSRF check on every POST, never cached.

    Anyone else signed in is refused with 403; someone signed out is sent to sign in from
    the page, and refused with 403 by every other route.
    """

    def decorate(view):
        @wraps(view)
        def guarded(self, request, *args, **kwargs):
            if not staff_superuser(request):
                if page and not request.user.is_authenticated:
                    return redirect_to_login(request.get_full_path(), reverse("admin:login"))
                if page:
                    return HttpResponse("Only staff superusers can import practice questions.", status=403,
                                        content_type="text/plain; charset=utf-8")
                return _json({"detail": "Only staff superusers can import practice questions."}, 403)
            return view(self, request, *args, **kwargs)

        return guarded

    return decorate


class SuperuserOnly:
    def has_module_permission(self, request):
        return staff_superuser(request)

    def has_view_permission(self, request, obj=None):
        return staff_superuser(request)

    def has_add_permission(self, request):
        return staff_superuser(request)

    def has_change_permission(self, request, obj=None):
        return staff_superuser(request)

    def has_delete_permission(self, request, obj=None):
        return staff_superuser(request)


def _preview(field):
    @admin.display(description=PracticeQuestion._meta.get_field(field).verbose_name)
    def show(self, obj):
        key = getattr(obj, field, "") if obj else ""
        if not key:
            return "No picture"
        src = reverse("admin:practice_practicequestion_picture", args=[key])
        return format_html(
            '<img src="{}" alt="{}" style="display:block;max-width:240px;max-height:160px;height:auto;'
            'border:1px solid #ccc;background:#fff">',
            src, getattr(obj, f"{field}_alt", ""),
        )

    show.__name__ = f"{field}_preview"
    return show


@admin.register(PracticeQuestion)
class PracticeQuestionAdmin(SuperuserOnly, admin.ModelAdmin):
    list_display = ("short_stem", "subject", "topic", "answer", "status", "reviewer", "reviewed_on", "updated_at")
    list_filter = ("status", "subject")
    search_fields = ("stem", "topic", "explanation", "reviewer")
    readonly_fields = (
        "created_at", "updated_at", "source_import", "first_served_on", *(f"{f}_preview" for f in IMAGE_FIELDS)
    )
    fieldsets = (
        (None, {"fields": ("subject", "topic", "stem", "stem_image_preview", "stem_image_alt")}),
        ("Options", {"fields": (
            *(n for x in "abcd" for n in (f"option_{x}", f"option_{x}_image_preview", f"option_{x}_image_alt")),
            "answer", "explanation",
        )}),
        ("Review", {"fields": (
            "reviewer", "reviewed_on", "status", "source_import", "first_served_on", "created_at", "updated_at",
        )}),
    )
    stem_image_preview = _preview("stem_image")
    option_a_image_preview = _preview("option_a_image")
    option_b_image_preview = _preview("option_b_image")
    option_c_image_preview = _preview("option_c_image")
    option_d_image_preview = _preview("option_d_image")
    actions = ("make_live", "retire", "back_to_draft")
    change_list_template = "admin/practice/practicequestion/change_list.html"

    @admin.display(description="Question")
    def short_stem(self, obj):
        return obj.stem if len(obj.stem) <= 80 else obj.stem[:79] + "…"

    def has_delete_permission(self, request, obj=None):
        """A draft may go; a question that was live is retired instead, and kept."""
        if not staff_superuser(request):
            return False
        return obj is None or obj.status == PracticeQuestion.Status.DRAFT

    def delete_queryset(self, request, queryset):
        queryset.filter(status=PracticeQuestion.Status.DRAFT).delete()

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    @admin.action(description="Put the selected questions live")
    def make_live(self, request, queryset):
        unreviewed = queryset.filter(reviewer="") | queryset.filter(reviewed_on__isnull=True)
        refused = unreviewed.count()
        changed = queryset.exclude(pk__in=unreviewed.values("pk")).update(status=PracticeQuestion.Status.LIVE)
        if changed:
            self.message_user(request, f"{changed} question(s) are live.", messages.SUCCESS)
        if refused:
            self.message_user(
                request, f"{refused} question(s) were left as they were: a live question needs a reviewer and a review date.",
                messages.WARNING,
            )

    @admin.action(description="Retire the selected questions")
    def retire(self, request, queryset):
        changed = queryset.update(status=PracticeQuestion.Status.RETIRED)
        self.message_user(request, f"{changed} question(s) retired. They are no longer served.", messages.SUCCESS)

    @admin.action(description="Move the selected questions back to draft")
    def back_to_draft(self, request, queryset):
        changed = queryset.update(status=PracticeQuestion.Status.DRAFT)
        self.message_user(request, f"{changed} question(s) are drafts. They are no longer served.", messages.SUCCESS)

    def get_urls(self):
        def route(view):
            return never_cache(csrf_protect(view))

        name = "practice_practicequestion_import"
        return [
            path("import/", route(self.import_view), name=name),
            path("import/state/", route(self.import_state), name=f"{name}_state"),
            path("import/upload/", route(self.import_upload), name=f"{name}_upload"),
            path("import/files/<int:file_id>/remove/", route(self.import_remove), name=f"{name}_remove"),
            path("import/clear/", route(self.import_clear), name=f"{name}_clear"),
            path("import/confirm/", route(self.import_confirm), name=f"{name}_confirm"),
            path("import/picture/", route(self.import_picture), name=f"{name}_picture"),
            path("import/problems.csv", route(self.import_problems), name=f"{name}_problems"),
            path("import/history/<int:import_id>/undo/", route(self.import_undo), name=f"{name}_undo"),
            path(
                "picture/<str:key>/", self.admin_site.admin_view(self.picture_view),
                name="practice_practicequestion_picture",
            ),
            *super().get_urls(),
        ]

    def picture_view(self, request, key):
        """A question's picture, for its preview here: any question's, live or not, to staff superusers only."""
        if not staff_superuser(request):
            raise Http404("No such picture.")
        stored = service.find(key)
        if stored is None or stored.kind != pictures.KIND or not pictures.naming(key).exists():
            raise Http404("No such picture.")
        return send(stored, "small.webp", cache_control=PRIVATE)

    # -- the staged import (`practice.staging`) ------------------------------------------

    def _state(self, request, fresh=False):
        return {
            "report": staging.report(request.user, fresh=fresh),
            "history": staging.history(),
        }

    @import_route(page=True)
    def import_view(self, request):
        if request.method != "GET":
            return HttpResponse(status=405)
        name = "admin:practice_practicequestion_import"
        urls = {
            key: reverse(f"{name}_{key}") for key in ("state", "upload", "clear", "confirm", "picture", "problems")
        }
        urls["remove"] = reverse(f"{name}_remove", args=[0])
        urls["undo"] = reverse(f"{name}_undo", args=[0])
        urls["list"] = reverse("admin:practice_practicequestion_changelist")
        return TemplateResponse(
            request,
            "admin/practice/practicequestion/import.html",
            {
                **self.admin_site.each_context(request),
                "title": "Import practice questions",
                "opts": self.model._meta,
                "columns": importing.COLUMNS,
                "picture_columns": importing.PICTURE_COLUMNS,
                "max_csv_mb": importing.MAX_BYTES // (1024 * 1024),
                "max_picture_kb": pictures.MAX_PICTURE_BYTES // 1024,
                "max_zip_mb": pictures.MAX_ZIP_BYTES // (1024 * 1024),
                "setup": json.dumps({
                    "urls": urls,
                    "chunk": staging.CHUNK_BYTES,
                    "limits": {
                        "csv": importing.MAX_BYTES, "zip": pictures.MAX_ZIP_BYTES, "picture": pictures.MAX_PICTURE_BYTES,
                    },
                }),
                "import_map": pages.import_map(*IMPORT_MODULES),
            },
        )

    @import_route()
    def import_state(self, request):
        if request.method != "GET":
            return _json({"detail": "Use GET."}, 405)
        return _json(self._state(request, fresh=request.GET.get("fresh") == "1"))

    @import_route()
    def import_upload(self, request):
        """One piece of a file, as the request's body; what it is, in the X-headers the page sets."""
        if request.method != "POST":
            return _json({"detail": "Use POST."}, 405)
        if request.content_type != "application/octet-stream":
            return _json({"detail": "Send the file's bytes as application/octet-stream."}, 415)
        meta = request.META
        try:
            numbers = [int(meta.get(f"HTTP_X_{h}", "")) for h in ("FILE_SIZE", "CHUNK_INDEX", "CHUNK_COUNT")]
        except ValueError:
            return _json({"detail": "The upload is missing what file it is. Reload the page and choose it again."}, 400)
        size, index, count = numbers
        try:
            file, finished = staging.receive(
                request.user,
                upload_id=meta.get("HTTP_X_UPLOAD_ID", ""),
                name=unquote(meta.get("HTTP_X_FILE_NAME", "")),
                size=size, index=index, count=count, data=request.body,
                sha256=meta.get("HTTP_X_FILE_SHA256", ""),
            )
        except staging.Refused as exc:
            return _refused(exc)
        body = {"finished": finished, "file": file.pk}
        if finished:
            body.update(self._state(request))
        return _json(body)

    @import_route()
    def import_remove(self, request, file_id):
        if request.method != "POST":
            return _json({"detail": "Use POST."}, 405)
        try:
            staging.remove(request.user, file_id)
        except staging.Refused as exc:
            return _refused(exc)
        return _json(self._state(request))

    @import_route()
    def import_clear(self, request):
        if request.method != "POST":
            return _json({"detail": "Use POST."}, 405)
        staging.clear(request.user)
        return _json(self._state(request))

    @import_route()
    def import_confirm(self, request):
        if request.method != "POST":
            return _json({"detail": "Use POST."}, 405)
        try:
            version = int(json.loads(request.body or b"{}").get("version"))
        except (ValueError, TypeError, AttributeError):
            return _json({"detail": "Say which check of the files to import."}, 400)
        try:
            record = staging.confirm(request.user, version)
        except staging.Refused as exc:
            return _refused(exc)
        self.message_user(
            request,
            f"Imported {record.created} question(s)"
            + (f" with {record.pictures} picture(s)" if record.pictures else "")
            + (f", and skipped {record.skipped} already in the bank." if record.skipped else "."),
            messages.SUCCESS,
        )
        return _json({
            "imported": {
                "id": record.pk,
                "created": record.created,
                "skipped": record.skipped,
                "pictures": record.pictures,
                "files": record.file_names,
                "link": f"{reverse('admin:practice_practicequestion_changelist')}?source_import={record.pk}",
            },
            **self._state(request),
        })

    @import_route()
    def import_picture(self, request):
        if request.method != "GET":
            return _json({"detail": "Use GET."}, 405)
        data = staging.thumbnail(request.user, request.GET.get("name", ""))
        if data is None:
            raise Http404("No such picture.")
        response = HttpResponse(data, content_type="image/webp")
        response["Cache-Control"] = "private, max-age=600"
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @import_route()
    def import_problems(self, request):
        if request.method != "GET":
            return _json({"detail": "Use GET."}, 405)
        built = staging.report(request.user)
        if built is None:
            raise Http404("Nothing is waiting to be imported.")
        response = HttpResponse(staging.problems_csv(built), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="practice-import-problems.csv"'
        response["Cache-Control"] = "no-store"
        return response

    @import_route()
    def import_undo(self, request, import_id):
        if request.method != "POST":
            return _json({"detail": "Use POST."}, 405)
        try:
            record = staging.undo(request.user, import_id)
        except staging.Refused as exc:
            return _refused(exc)
        return _json({"undone": {"id": record.pk, "removed": record.removed}, **self._state(request)})


@admin.register(PracticeCount)
class PracticeCountAdmin(SuperuserOnly, admin.ModelAdmin):
    """Read only: the counts are the site's, added one at a time, and nobody edits them."""

    list_display = ("day", "subject", "mode", "started", "finished")
    list_filter = ("mode", "subject")
    date_hierarchy = "day"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
