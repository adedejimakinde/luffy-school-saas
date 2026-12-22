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

**Replacing and removing** (`QuestionForm`): under each preview the question's page has
Replace picture and, where there is one, Remove picture. A new file passes the import's own
checks (`practice.pictures.from_upload`); a replaced picture keeps its description, and a
removed one takes its description with it. `static/practice-change/` holds each chosen
file in memory, so a phone cannot break the save.
"""

import hashlib
import json
from functools import wraps
from urllib.parse import unquote

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

import pages
from files import images, service
from files.views import PRIVATE, send

from . import exporting, importing, pictures, staging
from .models import IMAGE_FIELDS, PracticeCount, PracticeQuestion, QuestionImport
from .subjects import BY_SLUG, SUBJECTS

#: The import page's modules, entry point last (`pages.import_map`, `tests/test_pages.py`).
IMPORT_MODULES = ("web/html.js", "web/maths.js", "practice-import/api.js", "practice-import/app.js")
#: And a question's own page: what holds a chosen picture in memory.
CHANGE_MODULES = ("web/html.js", "web/maths.js", "practice-import/api.js", "practice-change/app.js")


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


def _csv_file(questions, name):
    """`questions` as a CSV download (`practice.exporting`)."""
    response = HttpResponse(exporting.as_csv(questions), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "no-store"
    return response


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
            '<img src="{}" alt="{}" style="display:block;max-width:min(240px,100%);max-height:160px;height:auto;'
            'border:1px solid #ccc;background:#fff">',
            src, getattr(obj, f"{field}_alt", ""),
        )

    show.__name__ = f"{field}_preview"
    return show


#: What a phone's file chooser offers: the types `pictures.prepare` takes. Naming them also
#: has an iPhone hand over a JPEG rather than its HEIC.
ACCEPT = ".png,.jpg,.jpeg,.webp,.svg,image/png,image/jpeg,image/webp,image/svg+xml"


class PictureNotKept(Exception):
    """The upload service would not take a checked picture: nothing is saved."""


def _replace_field():
    return forms.FileField(
        label="Replace picture", required=False, widget=forms.FileInput(attrs={"accept": ACCEPT}),
        help_text=f"A PNG, JPG, WebP or SVG picture, at most {pictures.MAX_PICTURE_BYTES // 1024} KB.",
    )


def _remove_field():
    return forms.BooleanField(
        label="Remove picture", required=False, help_text="Also clears its description.",
    )


class QuestionForm(forms.ModelForm):
    """A question, with a new file or a removal for each of its pictures."""

    stem_image_upload = _replace_field()
    option_a_image_upload = _replace_field()
    option_b_image_upload = _replace_field()
    option_c_image_upload = _replace_field()
    option_d_image_upload = _replace_field()
    stem_image_remove = _remove_field()
    option_a_image_remove = _remove_field()
    option_b_image_remove = _remove_field()
    option_c_image_remove = _remove_field()
    option_d_image_remove = _remove_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk is None:  # pictures are uploaded on a question already saved
            for name in IMAGE_FIELDS:
                del self.fields[f"{name}_upload"], self.fields[f"{name}_remove"]

    def clean(self):
        cleaned = super().clean()
        for name in IMAGE_FIELDS:
            upload, remove = cleaned.get(f"{name}_upload"), cleaned.get(f"{name}_remove")
            if upload and remove:
                self.add_error(f"{name}_upload", "Choose a new picture or tick Remove picture, not both.")
            elif upload:
                try:
                    picture = pictures.from_upload(upload)
                except images.Refused as exc:
                    self.add_error(f"{name}_upload", f"{upload.name} {str(exc).rstrip('.')}.")
                    continue
                self.new_pictures[name] = picture
                # A stand-in key, so the model's own checks see a picture there.
                setattr(self.instance, name, hashlib.sha256(picture.data).hexdigest()[:32])
            elif remove:
                self.removed_pictures.append(name)
                setattr(self.instance, name, "")
                cleaned[f"{name}_alt"] = ""
        return cleaned

    def full_clean(self):
        self.new_pictures, self.removed_pictures = {}, []
        keys = {name: getattr(self.instance, name) for name in IMAGE_FIELDS}
        try:
            super().full_clean()
        finally:
            # The page's previews read the instance: it keeps what it had until it is saved.
            for name, key in keys.items():
                setattr(self.instance, name, key)
        # A page cannot give a file field its file back, and a phone's user would not know.
        if self.errors and any(self.files.get(f"{name}_upload") for name in IMAGE_FIELDS):
            self.add_error(None, "Nothing was saved. Choose the new picture again before you save.")


@admin.register(PracticeQuestion)
class PracticeQuestionAdmin(SuperuserOnly, admin.ModelAdmin):
    list_display = ("short_stem", "subject", "topic", "answer", "status", "reviewer", "reviewed_on", "updated_at")
    list_filter = ("status", "subject")
    search_fields = ("stem", "topic", "explanation", "reviewer")
    readonly_fields = (
        "created_at", "updated_at", "source_import", "first_served_on", *(f"{f}_preview" for f in IMAGE_FIELDS)
    )
    form = QuestionForm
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
    actions = ("make_live", "retire", "back_to_draft", "export_selected")
    change_list_template = "admin/practice/practicequestion/change_list.html"

    @admin.display(description="Question")
    def short_stem(self, obj):
        return obj.stem if len(obj.stem) <= 80 else obj.stem[:79] + "…"

    def get_fieldsets(self, request, obj=None):
        """On a question's own page, Replace and Remove go under each picture's preview."""
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None:
            return fieldsets
        out = []
        for title, options in fieldsets:
            fields = []
            for name in options["fields"]:
                fields.append(name)
                if name.endswith("_preview"):
                    picture = name.removesuffix("_preview")
                    fields.append(f"{picture}_upload")
                    if getattr(obj, picture):
                        fields.append(f"{picture}_remove")
            out.append((title, {**options, "fields": tuple(fields)}))
        return out

    def render_change_form(self, request, context, *args, **kwargs):
        context["import_map"] = pages.import_map(*CHANGE_MODULES)
        return super().render_change_form(request, context, *args, **kwargs)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except PictureNotKept as exc:  # the save's transaction is rolled back by now
            self.message_user(request, f"Nothing was saved. A picture could not be kept: {exc}", messages.ERROR)
            return HttpResponseRedirect(request.get_full_path())

    def save_model(self, request, obj, form, change):
        before = set(obj.picture_keys)
        kept = {}
        for name, picture in form.new_pictures.items():
            if picture.data not in kept:
                try:
                    kept[picture.data] = pictures.store(picture, by=request.user)
                except ValueError as exc:
                    raise PictureNotKept(str(exc)) from None
            setattr(obj, name, kept[picture.data])
        for name in form.removed_pictures:
            setattr(obj, name, "")
            setattr(obj, f"{name}_alt", "")
        super().save_model(request, obj, form, change)
        pictures.drop_unnamed(before - set(obj.picture_keys))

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

    @admin.action(description="Export selected as CSV")
    def export_selected(self, request, queryset):
        return _csv_file(queryset, "practice-questions.csv")

    def export_view(self, request):
        """Every question of one subject, `?subject=`, as CSV."""
        if not staff_superuser(request):
            return HttpResponse("Only staff superusers can export practice questions.", status=403,
                                content_type="text/plain; charset=utf-8")
        subject = BY_SLUG.get(request.GET.get("subject", ""))
        if request.method != "GET" or subject is None:
            self.message_user(request, "Choose a subject to export.", messages.WARNING)
            return HttpResponseRedirect(reverse("admin:practice_practicequestion_changelist"))
        return _csv_file(PracticeQuestion.objects.filter(subject=subject.slug), f"practice-{subject.slug}.csv")

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {"subjects": SUBJECTS, **(extra_context or {})})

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
            path("import/mode/", route(self.import_mode), name=f"{name}_mode"),
            path("import/confirm/", route(self.import_confirm), name=f"{name}_confirm"),
            path("import/picture/", route(self.import_picture), name=f"{name}_picture"),
            path("import/problems.csv", route(self.import_problems), name=f"{name}_problems"),
            path("import/history/<int:import_id>/undo/", route(self.import_undo), name=f"{name}_undo"),
            path("export/", self.admin_site.admin_view(self.export_view), name="practice_practicequestion_export"),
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
        report = staging.report(request.user, fresh=fresh)  # first: it removes an expired upload
        return {
            "mode": staging.mode_of(request.user),
            "report": report,
            "history": staging.history(),
        }

    @import_route(page=True)
    def import_view(self, request):
        if request.method != "GET":
            return HttpResponse(status=405)
        name = "admin:practice_practicequestion_import"
        urls = {
            key: reverse(f"{name}_{key}")
            for key in ("state", "upload", "clear", "mode", "confirm", "picture", "problems")
        }
        urls["current"] = reverse("admin:practice_practicequestion_picture", args=["KEY"])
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
                "update_columns": (*importing.TEXT_FIELDS, *importing.PICTURE_COLUMNS),
                "modes": QuestionImport.Kind.choices,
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
    def import_mode(self, request):
        if request.method != "POST":
            return _json({"detail": "Use POST."}, 405)
        try:
            staging.set_mode(request.user, str(json.loads(request.body or b"{}").get("mode")))
        except (ValueError, AttributeError):
            return _json({"detail": "Say what the import should do."}, 400)
        except staging.Refused as exc:
            return _refused(exc)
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
        listed = reverse("admin:practice_practicequestion_changelist")
        if record.kind == QuestionImport.Kind.UPDATE:
            said = f"Updated {record.updated} question(s)."
            ids = [c["question"] for c in record.changes]
            # A very long list of ids is more than an address should carry.
            link = f"{listed}?id__in={','.join(map(str, ids))}" if len(ids) <= 100 else listed
        else:
            said = (
                f"Imported {record.created} question(s)"
                + (f" with {record.pictures} picture(s)" if record.pictures else "")
                + (f", and skipped {record.skipped} already in the bank." if record.skipped else ".")
            )
            link = f"{listed}?source_import={record.pk}"
        self.message_user(request, said, messages.SUCCESS)
        return _json({
            "imported": {
                "id": record.pk,
                "kind": record.kind,
                "created": record.created,
                "updated": record.updated,
                "skipped": record.skipped,
                "pictures": record.pictures,
                "files": record.file_names,
                "link": link,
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
        undone = {"id": record.pk, "kind": record.kind, "removed": record.removed}
        return _json({"undone": undone, **self._state(request)})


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
