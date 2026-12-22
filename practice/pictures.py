"""Pictures in the practice's questions: taken from a zip beside the CSV, checked, kept and sent.

**Kept as a school's CBT question picture is.** Each one goes through the one upload
service (`files.service.accept`, kind `question_image`), on the platform's own schema
(`public`, where the practice is): checked by its own bytes, then drawn by the media
worker as a WebP at most 960 px wide and one half as wide, with nothing of the original
kept (`files.images`). There is no second store and no second drawing.

**SVG is drawn as a PNG first** (`files.svg`): cleaned of scripts, event handlers,
`foreignObject`, links and outside references, then drawn, and only the PNG goes on to
the service. No SVG is kept or served.

**The limits**, checked for every picture before anything is saved (`read_zip()`): PNG,
JPG, WebP or SVG by the file's own bytes; at most `MAX_PICTURE_BYTES` each and
`MAX_ZIP_BYTES` for the zip, packed or unpacked; a plain file name, with no folder and
no `..`. A picture is found by its file name, ignoring case.

**One picture uploaded on a question's page** (`from_upload()`) passes the same checks as
one in a zip: its name, its size and `prepare()`. A picture no question names any more is
removed (`drop_unnamed()`), unless an update import still needs it to be undone.

**Sent only for a live question** (`sendable()`, `practice.views.picture`): a key that no
live question names is a 404, whatever else names it, and a draft's picture is seen only
in the admin (`practice.admin`).
"""

import io
import zipfile
from dataclasses import dataclass, field

from django.db.models import Q

from files import images, service, svg
from files.kinds import Kind, profile_for
from files.models import State

from .models import IMAGE_FIELDS, PracticeQuestion, QuestionImport

KIND = Kind.QUESTION_IMAGE
#: One picture, as it is in the zip.
MAX_PICTURE_BYTES = 500 * 1024
#: The zip, as it is uploaded and as it unpacks.
MAX_ZIP_BYTES = 20 * 1024 * 1024
#: More files than a bank's import ever needs; past it the zip is refused unread.
MAX_FILES = 2000
#: The most pixels a picture may have: about 4000 by 4000, far more than 960 px wide needs,
#: and few enough to decode in the request.
MAX_PIXELS = 16_000_000
#: The file names taken, and what each is read as.
TYPES = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".svg": "SVG"}
TYPE_WORDS = "a PNG, JPG, WebP or SVG picture"


def name_problem(name: str) -> str:
    """Why `name` is not a plain picture file name, or `""` when it is one."""
    if not name or not name.strip():
        return "has no file name"
    if ".." in name:
        return 'has ".." in its name. Name each picture by its file name alone'
    if "/" in name or "\\" in name:
        return "is in a folder. Zip the pictures themselves, not a folder, and name each by its file name alone"
    if any(ord(c) < 32 for c in name):
        return "has a character in its name that a file name cannot have"
    if name.startswith("."):
        return "is a hidden file"
    return ""


def type_of(name: str) -> str:
    """`PNG`, `JPEG`, `WEBP` or `SVG` from the file name, or `""`."""
    dot = name.rfind(".")
    return TYPES.get(name[dot:].lower(), "") if dot >= 0 else ""


@dataclass
class Picture:
    """One picture from the zip, checked: `data` is what goes to the upload service."""

    name: str
    data: bytes


@dataclass
class Pictures:
    """A zip, read: its pictures and its problems, each by file name ignoring case."""

    found: dict = field(default_factory=dict)
    #: A file that is not a picture this takes: `(its name, why)`.
    problems: dict = field(default_factory=dict)
    #: Problems of the zip as a whole, or of a file in it that no name could reach.
    errors: list = field(default_factory=list)

    def get(self, name):
        return self.found.get(name.casefold())

    def problem(self, name):
        return self.problems.get(name.casefold(), ("", ""))[1]


def prepare(name: str, raw: bytes) -> bytes:
    """The bytes the upload service is given for this file, or `images.Refused` saying why not.

    A raster picture is checked by its own bytes and decoded in full, so a broken one is
    refused here, before anything is saved, and not later by the media worker. An SVG is
    cleaned and drawn as a PNG (`files.svg.to_png`), and the PNG checked the same way.
    """
    expected = type_of(name)
    if not expected:
        raise images.Refused(f"is not {TYPE_WORDS}")
    if not raw:
        raise images.Refused("is empty")
    if len(raw) > MAX_PICTURE_BYTES:
        raise images.Refused(_too_big(len(raw)))
    if expected == "SVG":
        if not svg.looks_like_svg(raw):
            raise images.Refused("is named .svg but is not an SVG picture")
        try:
            raw = svg.to_png(raw)
        except images.Refused as exc:
            raise images.Refused(f"could not be used: {exc}")
    elif svg.looks_like_svg(raw):
        raise images.Refused(f"is an SVG picture with a {name[name.rfind('.'):]} name. Name it .svg")
    profile = profile_for(KIND)
    try:
        fmt, width, height = images.header(raw, profile)
    except images.Refused:
        raise images.Refused(f"is not {TYPE_WORDS}")
    if width * height > MAX_PIXELS:
        raise images.Refused(f"is {width} by {height} pixels, far larger than a question picture needs. Save it smaller")
    try:
        images.decode(raw, profile)
    except images.Refused:
        raise images.Refused(f"is not {TYPE_WORDS} this can read. Save it again")
    return raw


def from_upload(upload) -> Picture:
    """One picture uploaded by itself, checked as a picture in a zip is, or `images.Refused`."""
    wrong = name_problem(upload.name)
    if wrong:
        raise images.Refused(wrong)
    if upload.size > MAX_PICTURE_BYTES:  # said before it is read
        raise images.Refused(_too_big(upload.size))
    return Picture(name=upload.name, data=prepare(upload.name, upload.read()))


def _kb(n: int) -> str:
    return f"{-(-n // 1024):,} KB"


def _too_big(n: int) -> str:
    return f"is {_kb(n)}, and a picture may be at most {_kb(MAX_PICTURE_BYTES)}"


def read_zip(upload, leave_out=()) -> Pictures:
    """Every file in the zip, checked. A `ValueError` for a zip that cannot be read at all.

    `leave_out` names files in the zip that are not pictures and are read elsewhere: the
    CSV of a zip that holds the CSV and its pictures together (`practice.staging`).
    """
    size = getattr(upload, "size", None)
    if size is None:
        size = len(upload)
    if size > MAX_ZIP_BYTES:
        raise ValueError(f"The zip of pictures is bigger than {MAX_ZIP_BYTES // (1024 * 1024)} MB. Split the import into smaller files.")
    source = io.BytesIO(upload) if isinstance(upload, (bytes, bytearray)) else upload
    try:
        if hasattr(source, "seek"):
            source.seek(0)
        archive = zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError, ValueError):
        raise ValueError("The pictures file is not a zip. Put the pictures in a .zip file and try again.") from None
    with archive:
        entries = [e for e in archive.infolist() if e.filename not in leave_out]
        if len(entries) > MAX_FILES:
            raise ValueError(f"The zip has {len(entries):,} files, and an import takes at most {MAX_FILES:,}.")
        if sum(e.file_size for e in entries) > MAX_ZIP_BYTES:
            raise ValueError(f"The pictures in the zip come to more than {MAX_ZIP_BYTES // (1024 * 1024)} MB unpacked. Split the import into smaller files.")
        out = Pictures()
        unpacked = 0
        for entry in entries:
            name = entry.filename
            wrong = "is a folder. Zip the pictures themselves, not a folder" if entry.is_dir() else name_problem(name)
            if wrong:
                out.errors.append(f"In the zip, {name!r} {wrong}.")
                continue
            key = name.casefold()
            if key in out.found or key in out.problems:
                out.errors.append(f"In the zip, {name!r} is there twice. Give each picture its own name.")
                continue
            if entry.flag_bits & 0x1:
                out.problems[key] = (name, "is locked with a password. Zip it again without one")
                continue
            if entry.file_size > MAX_PICTURE_BYTES:
                out.problems[key] = (name, _too_big(entry.file_size))
                continue
            if not type_of(name):
                out.problems[key] = (name, f"is not {TYPE_WORDS}")
                continue
            try:
                with archive.open(entry) as handle:
                    raw = handle.read(MAX_PICTURE_BYTES + 1)
            except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError):
                out.problems[key] = (name, "could not be read from the zip. Zip it again")
                continue
            unpacked += len(raw)
            if unpacked > MAX_ZIP_BYTES:
                raise ValueError(f"The pictures in the zip come to more than {MAX_ZIP_BYTES // (1024 * 1024)} MB unpacked. Split the import into smaller files.")
            try:
                out.found[key] = Picture(name=name, data=prepare(name, raw))
            except images.Refused as exc:
                out.problems[key] = (name, str(exc).rstrip("."))
        return out


def store(picture: Picture, *, by) -> str:
    """Hand a checked picture to the upload service, on the platform's schema. Its key."""
    try:
        stored = service.accept(KIND, picture.data, by=by, public=False)
    except service.UploadRefused as exc:
        raise ValueError(f"{picture.name}: {exc}")
    if stored.state == State.FAILED:
        raise ValueError(f"{picture.name}: {stored.error}")
    return stored.key


# -- what a page is sent ------------------------------------------------------------------


def url(key: str, small: bool = False) -> str:
    return f"/tools/cbt-practice/pictures/{key}{'-small' if small else ''}.webp"


def shown(stored) -> dict:
    """A picture as the paper carries it: where it is, and its size once drawn.

    A picture still being drawn has the size it will be drawn at (`files.images`), so the
    page keeps its place while it loads.
    """
    full = (stored.variants or {}).get("full.webp")
    small = (stored.variants or {}).get("small.webp")
    if full:
        width, height = full.get("width"), full.get("height")
        small_width = (small or {}).get("width")
    else:
        (width, height), (small_width, _) = images.predicted_blog_size(stored.width or 1, stored.height or 1, profile_for(KIND))
    return {"src": url(stored.key), "small": url(stored.key, small=True), "width": width, "height": height, "small_width": small_width}


def usable(found: dict, key: str) -> bool:
    """A picture that is, or soon will be, there to send: ready, or still being drawn."""
    stored = found.get(key)
    return stored is not None and stored.state in (State.READY, State.PENDING)


def naming(key: str):
    """The questions that name this picture, as their stem's or an option's."""
    condition = Q()
    for name in IMAGE_FIELDS:
        condition |= Q(**{name: key})
    return PracticeQuestion.objects.filter(condition)


def held_for_undo() -> set:
    """The keys an update import replaced, on questions still in the bank, not yet undone."""
    was = {}
    records = QuestionImport.objects.filter(kind=QuestionImport.Kind.UPDATE, undone_at__isnull=True)
    for changes in records.values_list("changes", flat=True):
        for change in changes or []:
            for name, (old, _) in change["fields"].items():
                if name in IMAGE_FIELDS and old:
                    was.setdefault(change["question"], set()).add(old)
    there = PracticeQuestion.objects.filter(pk__in=list(was)).values_list("pk", flat=True)
    return {key for pk in there for key in was[pk]}


def drop_unnamed(keys):
    """Remove each of these pictures that no question names and no undo would put back."""
    keys = sorted(k for k in set(keys) if k)
    held = held_for_undo() if keys else set()
    for key in keys:
        if key in held or naming(key).exists():
            continue
        stored = service.find(key)
        if stored is not None and stored.kind == KIND:
            service.discard(stored)


def sendable(key: str):
    """The stored picture, if a live question names it and it is drawn; otherwise None."""
    if not naming(key).filter(status=PracticeQuestion.Status.LIVE).exists():
        return None
    stored = service.find(key)
    if stored is None or stored.kind != KIND or stored.state != State.READY:
        return None
    return stored


__all__ = [
    "KIND",
    "MAX_PICTURE_BYTES",
    "MAX_ZIP_BYTES",
    "Picture",
    "Pictures",
    "drop_unnamed",
    "from_upload",
    "held_for_undo",
    "name_problem",
    "naming",
    "prepare",
    "read_zip",
    "sendable",
    "shown",
    "store",
    "type_of",
    "url",
    "usable",
]
