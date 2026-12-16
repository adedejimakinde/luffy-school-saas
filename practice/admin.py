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

Pictures come in with the CSV, in a zip beside it (`practice.importing`,
`practice.pictures`). The question's page shows a small preview of each, sent by this
admin's own route (`picture_view`) to a staff superuser only, so a draft's picture is
seen here and nowhere else. A picture's key is not edited by hand; its description is.
"""

from django import forms
from django.contrib import admin, messages
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from files import service
from files.views import PRIVATE, send

from . import importing, pictures
from .models import IMAGE_FIELDS, PracticeCount, PracticeQuestion


def staff_superuser(request):
    user = request.user
    return bool(user.is_active and getattr(user, "is_platform_staff", False) and user.is_superuser)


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


class ImportForm(forms.Form):
    file = forms.FileField(label="CSV file", help_text="UTF-8, with a header row. At most 2 MB.")
    pictures = forms.FileField(
        label="Pictures (zip)", required=False,
        help_text="Only if the file names pictures: a .zip of them, at most 20 MB. PNG, JPG, WebP or SVG, "
        "at most 500 KB each, named as the file names them, with no folders.",
    )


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
    readonly_fields = ("created_at", "updated_at", *(f"{f}_preview" for f in IMAGE_FIELDS))
    fieldsets = (
        (None, {"fields": ("subject", "topic", "stem", "stem_image_preview", "stem_image_alt")}),
        ("Options", {"fields": (
            *(n for x in "abcd" for n in (f"option_{x}", f"option_{x}_image_preview", f"option_{x}_image_alt")),
            "answer", "explanation",
        )}),
        ("Review", {"fields": ("reviewer", "reviewed_on", "status", "created_at", "updated_at")}),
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
        return [
            path("import/", self.admin_site.admin_view(self.import_view), name="practice_practicequestion_import"),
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

    def import_view(self, request):
        if not self.has_add_permission(request):
            return redirect("admin:index")
        outcome = None
        form = ImportForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            text = found = None
            try:
                text = importing.read(form.cleaned_data["file"])
            except ValueError as exc:
                form.add_error("file", str(exc))
            if form.cleaned_data.get("pictures"):
                try:
                    found = pictures.read_zip(form.cleaned_data["pictures"])
                except ValueError as exc:
                    form.add_error("pictures", str(exc))
            if not form.errors:
                outcome = importing.import_csv(text, found, by=request.user)
                if not outcome.errors:
                    self.message_user(
                        request,
                        f"Imported {outcome.created} question(s)"
                        + (f" with {outcome.pictures} picture(s)" if outcome.pictures else "")
                        + (f", and skipped {outcome.skipped} already in the bank." if outcome.skipped else "."),
                        messages.SUCCESS,
                    )
                    return redirect(reverse("admin:practice_practicequestion_changelist"))
        return TemplateResponse(
            request,
            "admin/practice/practicequestion/import.html",
            {
                **self.admin_site.each_context(request),
                "title": "Import practice questions",
                "opts": self.model._meta,
                "form": form,
                "outcome": outcome,
                "columns": importing.COLUMNS,
                "picture_columns": importing.PICTURE_COLUMNS,
                "max_picture_kb": pictures.MAX_PICTURE_BYTES // 1024,
                "max_zip_mb": pictures.MAX_ZIP_BYTES // (1024 * 1024),
            },
        )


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
