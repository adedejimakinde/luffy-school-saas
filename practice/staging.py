"""The staged import of practice questions: upload first, check and look, then import, and undo.

**Why staged.** A phone browser reads a chosen file again when a form is sent, and on
Android Chrome a file that moved or changed since it was chosen fails the whole form
(`ERR_UPLOAD_FILE_CHANGED`). So the page (`static/practice-import/`) reads each file into
memory the moment it is chosen and sends it here at once, in pieces (`receive`). Nothing is
read from the phone after that, and nothing here depends on the phone again.

**One waiting import a person** (`StagedImport`), kept for a day after its last file and
then removed (`clear_expired`, run by `manage.py clear_staged_imports` and at every visit).
It holds at most one CSV of questions and one zip of pictures, or one zip of both: a new
file replaces the one it stands in for, and the rest stay, so a fixed file is sent alone.

**The checks are the import's own** (`practice.importing.check`, `practice.pictures.read_zip`):
nothing here checks a row. `report` runs them on the staged files and says what an import
would do; `confirm` runs them again, then saves through `practice.importing.save`, in one
transaction with its record (`QuestionImport`): every row and every picture, or none.

**Undo** removes the questions one import made, and their pictures, and nothing else. Not
once any of them has been put in a practice paper (`PracticeQuestion.first_served_on`): from
then on a candidate may have answered it, and the answers are only in their browser.
"""

import base64
import csv
import hashlib
import io
import math
import uuid
import zipfile

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from files import images, service
from files.kinds import profile_for

from . import importing
from . import pictures as pics
from .importing import Problem
from .models import PracticeQuestion, QuestionImport, StagedChunk, StagedFile, StagedImport, _staged_until

#: Each piece of a file sent, at most: well under every limit on a request's body.
CHUNK_BYTES = 512 * 1024
#: What may be uploaded, by its file name's ending, and how large.
LIMITS = {".csv": importing.MAX_BYTES, ".zip": pics.MAX_ZIP_BYTES}
#: How many imports the page lists.
HISTORY = 20
#: A preview's thumbnail fits in this square.
THUMB_PX = 240

Role = StagedFile.Role


class Refused(Exception):
    """A request this cannot do, with the sentence the page shows and the status it is sent with."""

    def __init__(self, message, status=400, problems=None):
        super().__init__(message)
        self.status = status
        self.problems = problems or []


def _mb(n):
    return f"{n // (1024 * 1024)} MB"


def _size_words(n):
    return f"{n / (1024 * 1024):.1f} MB" if n >= 1024 * 1024 else f"{-(-n // 1024):,} KB"


def _extension(name):
    dot = name.rfind(".")
    return name[dot:].lower() if dot >= 0 else ""


def clear_expired(now=None):
    """Remove every waiting import a day past its last file. How many went."""
    _, counted = StagedImport.objects.filter(expires_at__lte=now or timezone.now()).delete()
    return counted.get("practice.StagedImport", 0)


def current(user):
    """The person's waiting import, or None. Expired ones are removed first."""
    clear_expired()
    return StagedImport.objects.filter(user=user).first()


def clear(user):
    StagedImport.objects.filter(user=user).delete()


# -- receiving a file, in pieces -----------------------------------------------------------


def _limit_problem(name, size):
    ext = _extension(name)
    if ext not in LIMITS:
        return f"{name} is not a CSV file or a zip. Choose a .csv file of questions or a .zip of pictures.", 415
    if size <= 0:
        return f"{name} is empty.", 400
    if size > LIMITS[ext]:
        kind = "A CSV file" if ext == ".csv" else "A zip"
        return f"{name} is {_size_words(size)}. {kind} may be at most {_mb(LIMITS[ext])}. Split it into smaller files.", 413
    return None


def _csv_entries(archive):
    return [e for e in archive.infolist() if not e.is_dir() and e.filename.lower().endswith(".csv")]


def _classify(name, data):
    """The file's role, and the CSV's name inside it when it is a zip of both."""
    if _extension(name) == ".csv":
        return Role.CSV, ""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            found = _csv_entries(archive)
    except (zipfile.BadZipFile, OSError, ValueError):
        return Role.PICTURES, ""  # `read_zip` says what is wrong with it
    return (Role.BUNDLE, found[0].filename) if found else (Role.PICTURES, "")


def _sources(files):
    """Of a waiting import's files, the one its questions come from and the one its pictures do."""
    questions = [f for f in files if f.role in (Role.CSV, Role.BUNDLE)]
    pictures = [f for f in files if f.role in (Role.PICTURES, Role.BUNDLE)]
    return (questions[-1] if questions else None), (pictures[-1] if pictures else None)


def _complete(staging):
    return list(staging.files.filter(complete=True).order_by("completed_at", "id"))


def _supersede(staging):
    """Remove each finished file that the newest ones stand in for: a CSV by a CSV, and so on."""
    files = _complete(staging)
    kept = {f.pk for f in _sources(files) if f is not None}
    StagedFile.objects.filter(pk__in=[f.pk for f in files if f.pk not in kept]).delete()


def receive(user, *, upload_id, name, size, index, count, data, sha256=""):
    """Keep one piece of a file. When the last piece is in, the file is joined and staged.

    A piece sent twice is kept once, so the page may send it again after a lost answer.
    Returns `(file, finished)`.
    """
    try:
        upload_id = uuid.UUID(str(upload_id))
    except ValueError:
        raise Refused("The upload has no id. Reload the page and choose the file again.") from None
    name = (name or "").strip()
    if not name or len(name) > 255 or "/" in name or "\\" in name:
        raise Refused("The file has no name this can keep. Rename it and choose it again.")
    wrong = _limit_problem(name, size)
    if wrong:
        raise Refused(*wrong)
    expected = max(1, math.ceil(size / CHUNK_BYTES))
    if count != expected or not 0 <= index < count:
        raise Refused("The file was sent in the wrong pieces. Reload the page and choose it again.")
    want = CHUNK_BYTES if index < count - 1 else size - CHUNK_BYTES * (count - 1)
    if len(data) != want:
        raise Refused("A piece of the file arrived short. Send it again.", 422)
    damaged = False
    StagedImport.objects.get_or_create(user=user)
    with transaction.atomic():
        staging = StagedImport.objects.select_for_update().filter(user=user).first()
        if staging is None:
            raise Refused("The waiting import was imported or cleared meanwhile. Choose the file again.", 409)
        file, _ = StagedFile.objects.get_or_create(
            upload_id=upload_id, defaults={"staging": staging, "name": name, "size": size, "chunks": count}
        )
        if (file.staging_id, file.name, file.size, file.chunks) != (staging.pk, name, size, count):
            raise Refused("That upload is for another file. Reload the page and choose the file again.", 409)
        if file.complete:
            return file, True
        StagedChunk.objects.update_or_create(file=file, index=index, defaults={"data": data})
        if file.pieces.count() < count:
            return file, False
        joined = b"".join(bytes(piece) for piece in file.pieces.order_by("index").values_list("data", flat=True))
        if len(joined) != size or (sha256 and hashlib.sha256(joined).hexdigest() != sha256.lower()):
            # Arrived different from the file chosen: forget it, so it is sent again whole.
            file.delete()
            damaged = True
        else:
            file.data = joined
            file.role, file.csv_name = _classify(name, joined)
            file.complete = True
            file.completed_at = timezone.now()
            file.save()
            file.pieces.all().delete()
            _supersede(staging)
            staging.version += 1
            staging.expires_at = _staged_until()
            staging.save(update_fields=["version", "expires_at"])
    if damaged:
        raise Refused(f"{name} arrived different from the file chosen. Send it again.", 422)
    return file, True


def remove(user, file_id):
    """Take one finished file out of the waiting import."""
    with transaction.atomic():
        staging = StagedImport.objects.select_for_update().filter(user=user).first()
        if staging is None or not staging.files.filter(pk=file_id).delete()[0]:
            raise Refused("That file is not waiting to be imported any more.", 404)
        staging.version += 1
        staging.save(update_fields=["version"])


# -- reading the staged files, and checking them --------------------------------------------


def _read(files):
    """The CSV's text and the zip of pictures, read, from the files that are used.

    `(text, pictures, problems)`: a file that cannot be read at all is a problem of its
    own, and then no row is checked, as the import has always done.
    """
    csv_file, picture_file = _sources(files)
    text = pictures = None
    problems = []
    leave_out = set()
    if csv_file is not None and csv_file.role == Role.CSV:
        try:
            text = importing.read(io.BytesIO(bytes(csv_file.data)))
        except ValueError as exc:
            problems.append(Problem(f"{csv_file.name}: {exc}", fix="Save the file again as CSV UTF-8, then add it."))
    elif csv_file is not None:
        with zipfile.ZipFile(io.BytesIO(bytes(csv_file.data))) as archive:
            found = _csv_entries(archive)
            leave_out = {e.filename for e in found}
            wrong = pics.name_problem(found[0].filename) if len(found) == 1 else ""
            if len(found) > 1:
                problems.append(Problem(
                    f"{csv_file.name} holds {len(found)} CSV files: {', '.join(e.filename for e in found)}.",
                    fix="Put one CSV file of questions in the zip, then add it again.",
                ))
            elif wrong:
                problems.append(Problem(f"In the zip, {found[0].filename!r} {wrong}.", fix="Correct the zip and add it again."))
            else:
                try:
                    with archive.open(found[0]) as handle:
                        text = importing.read(handle)
                except ValueError as exc:
                    problems.append(Problem(f"{found[0].filename}: {exc}", fix="Save the file again as CSV UTF-8, then zip it again."))
                except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError):
                    problems.append(Problem(f"{found[0].filename} could not be read from the zip.",
                                            fix="Zip it again, with no password, then add it."))
    if picture_file is not None:
        try:
            pictures = pics.read_zip(bytes(picture_file.data), leave_out=leave_out)
        except ValueError as exc:
            problems.append(Problem(f"{picture_file.name}: {exc}", fix="Correct the zip and add it again."))
    return text, pictures, problems


def _thumbs(checked, pictures):
    """A small WebP of each picture the first rows show, base64 by its name in lower case."""
    out = {}
    if pictures is None:
        return out
    profile = profile_for(pics.KIND)
    for row in checked.peek:
        for name in row["pictures"].values():
            key = name.casefold()
            found = pictures.get(name)
            if key in out or found is None:
                continue
            try:
                image = images.decode(found.data, profile)
            except images.Refused:
                continue
            image.thumbnail((THUMB_PX, THUMB_PX))
            buffer = io.BytesIO()
            image.save(buffer, format="WEBP", quality=80)
            out[key] = base64.b64encode(buffer.getvalue()).decode()
    return out


def _file_entry(file, used):
    return {
        "id": file.pk,
        "name": file.name,
        "size": file.size,
        "size_words": _size_words(file.size),
        "role": file.role,
        "role_words": Role(file.role).label if file.role else "",
        "used_for": used,
    }


def _build(staging):
    files = _complete(staging)
    csv_file, picture_file = _sources(files)
    text, pictures, problems = _read(files)
    report = {
        "version": staging.version,
        "files": [
            _file_entry(f, " and ".join(w for w, used in (("questions", f == csv_file), ("pictures", f == picture_file)) if used))
            for f in files
        ],
        "waiting_for_csv": csv_file is None,
        "rows": 0,
        "new": 0,
        "skipped": 0,
        "pictures": 0,
        "pictures_in_zip": len(pictures.found) if pictures is not None else 0,
        "topics": [],
        "peek": [],
        "problems": [],
        "ready": False,
        "expires_at": timezone.localtime(staging.expires_at).isoformat(),
        "expires_words": timezone.localtime(staging.expires_at).strftime("%d %b %Y, %H:%M"),
    }
    thumbs = {}
    if text is not None and not problems:
        checked = importing.check(text, pictures)
        problems = checked.problems
        thumbs = _thumbs(checked, pictures)
        report.update(
            rows=checked.rows,
            new=len(checked.ready),
            skipped=checked.skipped,
            pictures=len(checked.picture_names),
            topics=[{"subject": s, "topic": t, "count": n} for s, t, n in checked.topics],
            peek=[
                {**row, "thumbs": [n for n in row["pictures"].values() if n.casefold() in thumbs]}
                for row in checked.peek
            ],
        )
    report["problems"] = [p.as_dict() for p in problems]
    report["ready"] = csv_file is not None and not problems and report["new"] > 0
    return report, thumbs


def report(user, fresh=False):
    """What importing the person's waiting files would do, or None when nothing is waiting.

    Checked once for each change of the files, and kept; `fresh` checks again, for a bank
    that has changed since.
    """
    staging = current(user)
    if staging is None:
        return None
    if fresh or staging.report is None or staging.report_version != staging.version:
        built, thumbs = _build(staging)
        StagedImport.objects.filter(pk=staging.pk, version=staging.version).update(
            report=built, report_version=staging.version, thumbs=thumbs
        )
        return built
    return staging.report


def thumbnail(user, name):
    """The preview's thumbnail of one picture, as WebP bytes, or None."""
    row = StagedImport.objects.filter(user=user).values_list("thumbs", flat=True).first()
    data = (row or {}).get((name or "").casefold())
    return base64.b64decode(data) if data else None


_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _cell(value):
    """A cell a spreadsheet shows as text, never runs as a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(_FORMULA) else text


def problems_csv(built):
    """The problem list as a CSV file: row, column, problem, how to fix it."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["row", "column", "problem", "how to fix it"])
    for problem in built["problems"]:
        writer.writerow([_cell(problem["row"] or ""), _cell(problem["column"]), _cell(problem["reason"]), _cell(problem["fix"])])
    return out.getvalue()


# -- importing -----------------------------------------------------------------------------


class _NotSaved(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def confirm(user, version):
    """Import the waiting files, checked once more, in one transaction with their record.

    `version` is the files' version the page showed: if they changed since, nothing is
    saved. Returns the `QuestionImport`.
    """
    try:
        with transaction.atomic():
            staging = StagedImport.objects.select_for_update().filter(user=user).first()
            if staging is None or staging.expires_at <= timezone.now():
                raise Refused("Nothing is waiting to be imported. If you just imported it, it is in the list of imports.", 404)
            if staging.version != version:
                raise Refused("The files changed after they were checked. Look at the new check, then import.", 409)
            files = _complete(staging)
            csv_file, picture_file = _sources(files)
            if csv_file is None:
                raise Refused("Add the CSV file of questions first.", 422)
            text, pictures, problems = _read(files)
            checked = importing.check(text, pictures) if text is not None and not problems else None
            if checked is not None:
                problems = checked.problems
            if problems:
                raise Refused("Nothing was imported. Fix the problems listed, then add the file again.", 422,
                              [p.as_dict() for p in problems])
            if not checked.ready:
                raise Refused("Nothing was imported: every question in the file is already in the bank.", 422)
            used = [f for f in files if f in (csv_file, picture_file)]
            record = QuestionImport.objects.create(by=user, file_names=[f.name for f in used])
            outcome = importing.save(checked, pictures, by=user, source_import=record)
            if outcome.errors:
                raise _NotSaved(outcome.errors)
            record.created, record.skipped, record.pictures = outcome.created, outcome.skipped, outcome.pictures
            record.picture_keys = outcome.keys
            record.save(update_fields=["created", "skipped", "pictures", "picture_keys"])
            staging.delete()
    except _NotSaved as exc:
        raise Refused(" ".join(exc.errors), 422) from None
    return record


# -- the imports done, and undoing one ------------------------------------------------------


def _served_words(served):
    if served == 1:
        return "1 of its questions has been put in a practice paper, so a candidate may have answered it."
    return f"{served} of its questions have been put in a practice paper, so candidates may have answered them."


def _who(user):
    return (user.full_name or user.username) if user is not None else "Someone no longer here"


def _when(moment):
    return timezone.localtime(moment).strftime("%d %b %Y, %H:%M")


def history(limit=HISTORY):
    """The last imports, newest first, each with whether it can be undone and why not."""
    records = (
        QuestionImport.objects.select_related("by", "undone_by")
        .annotate(left=Count("questions"), served=Count("questions", filter=Q(questions__first_served_on__isnull=False)))
        .order_by("-created_at", "-id")[:limit]
    )
    out = []
    for record in records:
        why_not = ""
        if record.undone_at:
            why_not = f"Undone on {_when(record.undone_at)} by {_who(record.undone_by)}: {record.removed} question(s) removed."
        elif record.served:
            why_not = _served_words(record.served) + " Retire those questions instead."
        out.append({
            "id": record.pk,
            "when": _when(record.created_at),
            "when_iso": timezone.localtime(record.created_at).isoformat(),
            "by": _who(record.by),
            "files": record.file_names,
            "created": record.created,
            "skipped": record.skipped,
            "pictures": record.pictures,
            "left": record.left,
            "undone": bool(record.undone_at),
            "can_undo": not record.undone_at and not record.served,
            "why_not": why_not,
        })
    return out


def undo(user, import_id):
    """Remove the questions one import made, and the pictures only they named. Returns the record.

    Refused once any of its questions has been put in a practice paper.
    """
    with transaction.atomic():
        record = QuestionImport.objects.select_for_update().filter(pk=import_id).first()
        if record is None:
            raise Refused("There is no such import.", 404)
        if record.undone_at:
            raise Refused(f"That import was undone on {_when(record.undone_at)}.", 409)
        questions = list(PracticeQuestion.objects.select_for_update().filter(source_import=record))
        served = sum(1 for q in questions if q.first_served_on)
        if served:
            raise Refused(f"This import cannot be undone. {_served_words(served)} Retire those questions instead.", 409)
        keys = set(record.picture_keys) | {key for q in questions for key in q.picture_keys}
        PracticeQuestion.objects.filter(pk__in=[q.pk for q in questions]).delete()
        for key in sorted(keys):
            if pics.naming(key).exists():
                continue  # another question names it too: it stays
            stored = service.find(key)
            if stored is not None and stored.kind == pics.KIND:
                service.discard(stored)
        record.undone_at = timezone.now()
        record.undone_by = user
        record.removed = len(questions)
        record.save(update_fields=["undone_at", "undone_by", "removed"])
    return record
