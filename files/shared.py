"""A file staff share (`fileshare`): what it really is, read from its own bytes.

A shared file goes to a class's parents under the school's name, so what it is
may never be taken from its name or from the browser's word. `identify()` reads
the bytes and answers with one of nine types, or refuses:

- **PDF**: `%PDF-` at the very first byte. A PDF reader forgives junk in front
  of it, and an HTML page with `%PDF-` a little way in is how a file is two
  things at once.
- **.docx, .xlsx, .pptx**: a zip whose own list of contents names that kind of
  main document. Any other zip is an archive, and refused.
- **.doc, .xls, .ppt**: the older container (a compound file). The stream at its
  root says which. An .msi and a saved email are compound files too, and have
  none of them.
- **JPEG and PNG**: by Pillow, which must read the header (`files.images`).

**An Office file with macros in it is refused**, in either format: a macro is a
script. So is a new-format one with a password, which is an encrypted container
nobody here can look inside.

Everything read here is bounded: nothing in a zip is unpacked but its own list
of contents, and the compound file's directory is walked with a limit, because
both are written by whoever made the file.

A PDF is then rewritten and a picture is redrawn, as every other upload is
(`files.pdf`, `files.images`). An Office file is kept as it was sent.
"""

import io
import re
import struct
import zipfile
import zlib

from . import images, pdf
from .images import Refused
from .kinds import SHARED_PDF_MAX_PAGES

NOT_ALLOWED = (
    "That kind of file cannot be shared. Share a PDF, a Word, Excel or PowerPoint file, "
    "or a JPG or PNG picture. The name does not change what a file is."
)
MACROS = "That file has macros in it, which are small programs. Save a copy without macros and share that."
LOCKED = "That file has a password. Save a copy without one and share that."
DAMAGED = "That file is damaged or not complete. Save it again and share the new copy."

PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff"
ZIP = b"PK\x03\x04"
COMPOUND = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

#: How the types a kind may be narrowed to begin (`Profile.types`).
_STARTS = {"pdf": b"%PDF-", "png": PNG, "jpg": JPEG}

#: The name each type is kept under, and so the type it is sent as (`files.storage`).
VARIANTS = {
    "pdf": "document.pdf",
    "doc": "file.doc",
    "docx": "file.docx",
    "xls": "file.xls",
    "xlsx": "file.xlsx",
    "ppt": "file.ppt",
    "pptx": "file.pptx",
    "jpg": "picture.jpg",
    "png": "picture.png",
}

_OPEN_XML = {
    b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml": ("docx", "word/"),
    b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml": ("xlsx", "xl/"),
    b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml": ("pptx", "ppt/"),
}
#: Things that run, which no Office program puts in a document it saves.
_RUNS = re.compile(r"\.(exe|dll|com|scr|bat|cmd|ps1|vbs|js|jse|wsf|hta|html?|svg|jar|sh|msi|lnk)$", re.IGNORECASE)

_MAX_LISTING = 2 * 1024 * 1024
_MAX_ENTRIES = 5000
_MAX_CONTENT_TYPES = 1024 * 1024
_MAX_DIRECTORY_SECTORS = 2000


def _bytes_of(upload) -> bytes:
    if isinstance(upload, (bytes, bytearray)):
        return bytes(upload)
    upload.seek(0)
    raw = upload.read()
    upload.seek(0)
    return raw


def identify(upload, profile) -> dict:
    """`{"type": "docx"}`, with `width` and `height` for a picture. Raises `Refused`."""
    raw = _bytes_of(upload)
    if profile.types and not raw.startswith(tuple(_STARTS[kind] for kind in sorted(profile.types))):
        # A kind that takes only some of the types says so, whatever else is wrong with it.
        raise Refused(profile.not_allowed)
    if raw.startswith(b"%PDF-"):
        return {"type": "pdf"}
    if raw.startswith((PNG, JPEG)):
        fmt, width, height = images.header(raw, profile)
        return {"type": "png" if fmt == "PNG" else "jpg", "width": width, "height": height}
    if raw.startswith(ZIP):
        return {"type": _open_xml(raw)}
    if raw.startswith(COMPOUND):
        return {"type": _compound(raw)}
    raise Refused(NOT_ALLOWED)


# -- .docx, .xlsx, .pptx ---------------------------------------------------------


def _listing_is_bounded(raw) -> bool:
    """Whether the zip's own directory is a sane size, read before anything parses it."""
    end = raw.rfind(b"PK\x05\x06")
    if end < 0 or end + 22 > len(raw):
        raise Refused(DAMAGED)
    if raw.rfind(b"PK\x06\x07") >= 0:
        return False  # zip64: for archives past 4 GB or 65,535 files, not a document
    entries, size = struct.unpack("<HI", raw[end + 10: end + 16])
    return entries <= _MAX_ENTRIES and size <= _MAX_LISTING


def _open_xml(raw) -> str:
    if not _listing_is_bounded(raw):
        raise Refused(NOT_ALLOWED)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = archive.namelist()
            if "[Content_Types].xml" not in names:
                raise Refused(NOT_ALLOWED)
            with archive.open("[Content_Types].xml") as handle:
                listed = handle.read(_MAX_CONTENT_TYPES + 1)
    except (zipfile.BadZipFile, zlib.error, OSError, EOFError, ValueError, RuntimeError):
        raise Refused(DAMAGED)
    if len(listed) > _MAX_CONTENT_TYPES:
        raise Refused(NOT_ALLOWED)
    # `macroEnabled` main parts, `macrosheet` parts and the VBA project's own part.
    if b"macro" in listed.lower() or any(n.lower().endswith("vbaproject.bin") for n in names):
        raise Refused(MACROS)
    if any(_RUNS.search(name) for name in names):
        raise Refused(NOT_ALLOWED)
    types = set(re.findall(rb"""ContentType\s*=\s*["']([^"']+)["']""", listed))
    found = [
        kind for main, (kind, folder) in _OPEN_XML.items()
        if main in types and any(name.startswith(folder) for name in names)
    ]
    if len(found) != 1:
        raise Refused(NOT_ALLOWED)
    return found[0]


# -- .doc, .xls, .ppt --------------------------------------------------------------


def _directory(raw):
    """The compound file's directory entries: `[(name, left, right, child)]`."""
    shift = struct.unpack("<H", raw[30:32])[0]
    if shift not in (9, 12):
        raise Refused(DAMAGED)
    size = 1 << shift

    def sector(number):
        start = (number + 1) * size
        data = raw[start: start + size]
        if len(data) < size:
            raise Refused(DAMAGED)
        return data

    # Where the sector table is: 109 places in the header, then a chain of more.
    tables = list(struct.unpack("<109I", raw[76:512]))
    more = struct.unpack("<I", raw[68:72])[0]
    seen = set()
    while more < 0xFFFFFFFA and more not in seen and len(seen) < 200:
        seen.add(more)
        entries = struct.unpack(f"<{size // 4}I", sector(more))
        tables += entries[:-1]
        more = entries[-1]

    def next_of(number):
        index, offset = divmod(number, size // 4)
        if index >= len(tables) or tables[index] >= 0xFFFFFFFA:
            raise Refused(DAMAGED)
        return struct.unpack("<I", sector(tables[index])[offset * 4: offset * 4 + 4])[0]

    entries, number, seen = [], struct.unpack("<I", raw[48:52])[0], set()
    while number < 0xFFFFFFFA:
        if number in seen or len(seen) >= _MAX_DIRECTORY_SECTORS:
            raise Refused(DAMAGED)
        seen.add(number)
        data = sector(number)
        for at in range(0, size, 128):
            entry = data[at: at + 128]
            length = min(struct.unpack("<H", entry[64:66])[0], 64)
            name = entry[: max(length - 2, 0)].decode("utf-16-le", "replace")
            entries.append((name, *struct.unpack("<3I", entry[68:80])))
        number = next_of(number)
    return entries


def _root_names(entries) -> set:
    """The names directly under the root: a document embedded in another is deeper."""
    names, waiting, seen = set(), [entries[0][3]] if entries else [], set()
    while waiting:
        at = waiting.pop()
        if at in seen or at >= len(entries):
            continue
        seen.add(at)
        name, left, right, _ = entries[at]
        names.add(name)
        waiting += [left, right]
    return names


#: A .ppt keeps its macros inside its one stream, not beside it: this record there
#: (`VBAInfoAtom`, with its "has macros" field set) says it has some.
_PPT_MACROS = re.compile(rb"\x02\x00\x00\x04\x0c\x00\x00\x00.{4}\x01\x00\x00\x00", re.DOTALL)


def _compound(raw) -> str:
    if len(raw) < 512:
        raise Refused(DAMAGED)
    entries = _directory(raw)
    root = _root_names(entries)
    if "EncryptedPackage" in root:
        raise Refused(LOCKED)
    if any(name.upper() in ("_VBA_PROJECT", "_VBA_PROJECT_CUR") for name, *_ in entries):
        raise Refused(MACROS)
    if "WordDocument" in root:
        return "doc"
    if root & {"Workbook", "Book"}:
        return "xls"
    if "PowerPoint Document" in root:
        if _PPT_MACROS.search(raw):
            raise Refused(MACROS)
        return "ppt"
    raise Refused(NOT_ALLOWED)


# -- in the worker ------------------------------------------------------------------


def _picture(raw, kind, profile):
    source = images.decode(raw, profile, size_hint=(profile.master_side, profile.master_side))
    drawn = images.fit_long_side(source, profile.master_side)
    data = images.png(drawn) if kind == "png" else images.jpeg(drawn)
    name = VARIANTS[kind]
    return {
        "variants": {name: {"bytes": len(data), "width": drawn.width, "height": drawn.height}},
        "data": {name: data},
        "master": name,
        "width": drawn.width,
        "height": drawn.height,
    }


def process(raw: bytes, profile) -> dict:
    """What is kept of one shared file, in the shape every processor answers with."""
    kind = identify(raw, profile)["type"]
    if kind == "pdf":
        return pdf.optimise(raw, profile, max_pages=SHARED_PDF_MAX_PAGES)
    if kind in ("jpg", "png"):
        return _picture(raw, kind, profile)
    name = VARIANTS[kind]
    return {"variants": {name: {"bytes": len(raw)}}, "data": {name: raw}, "master": name}


def type_of(stored) -> str:
    """The type a ready shared file was found to be, from the name it is kept under."""
    for kind, name in VARIANTS.items():
        if stored.has(name):
            return kind
    raise ValueError(f"{stored.key} is not a shared file")


__all__ = ["NOT_ALLOWED", "VARIANTS", "identify", "process", "type_of"]
