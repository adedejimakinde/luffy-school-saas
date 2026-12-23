"""The three papers a parent may send, kept by the upload service. `docs/admissions.md`.

Each lives in a slot named for its application, in the school's own schema and
under its own directory, as one of two private kinds whose `readers` are empty:
the general `/files/` route sends them to nobody, and only
`admissions.api.a_file` does, after asking who is asking.

The certificate and the report card may be a photo or a PDF, so the kind is
chosen from the file's own first bytes, never from its name.
"""

from dataclasses import dataclass

from files import pdf, service
from files.kinds import Kind

CERTIFICATE, REPORT, PHOTO = "birth-certificate", "report-card", "photo"


@dataclass(frozen=True)
class Paper:
    key: str
    #: The form's field name.
    field: str
    label: str


PAPERS = (
    Paper(CERTIFICATE, "birth_certificate", "Birth certificate"),
    Paper(REPORT, "report_card", "Last report card"),
    Paper(PHOTO, "photo", "Passport photo"),
)
BY_KEY = {paper.key: paper for paper in PAPERS}


def stored_for(application, key) -> str:
    """The slot one paper of one application is kept in."""
    return f"applicant:{application.pk}:{BY_KEY[key].key}"


def _kind(paper, upload):
    if paper.key == PHOTO:
        return Kind.APPLICANT_PHOTO
    return Kind.APPLICANT_PDF if pdf.looks_like_pdf(service._head(upload)) else Kind.APPLICANT_PAPER


def check_all(files) -> tuple:
    """`(uploads by key, errors by field)`: the upload service's own checks, before anything is kept."""
    uploads, errors = {}, {}
    for paper in PAPERS:
        upload = files.get(paper.field)
        if not upload:
            continue
        try:
            service.check(_kind(paper, upload), upload)
            uploads[paper.key] = upload
        except service.UploadRefused as exc:
            also = " You can send a PDF instead." if paper.key != PHOTO and "is a JPG" in str(exc) else ""
            errors[paper.field] = str(exc) + also
    return uploads, errors


def keep_all(application, uploads) -> list:
    """Keep each upload; returns the labels of any the store would not take (it is full)."""
    lost = []
    for key, upload in uploads.items():
        try:
            service.accept(_kind(BY_KEY[key], upload), upload, slot=stored_for(application, key))
        except service.UploadRefused:
            lost.append(BY_KEY[key].label)
    return lost


#: What the page opens for each kind of file: the made picture, or the PDF.
_SHOWN = ("master.jpg", "full.webp", "document.pdf")


def shown_variant(stored) -> str:
    return next((name for name in _SHOWN if stored.has(name)), "")


def described(application) -> list:
    """The papers of one application, for the staff page: which came, and whether each can be opened."""
    out = []
    for paper in PAPERS:
        slot = stored_for(application, paper.key)
        if service.latest(slot) is None:
            continue
        status = service.status_of(slot)
        out.append({
            "key": paper.key, "label": paper.label, "ready": status["ready"],
            "processing": status["processing"], "problem": status["problem"],
        })
    return out


__all__ = ["BY_KEY", "CERTIFICATE", "PAPERS", "PHOTO", "REPORT", "check_all", "described", "keep_all",
           "shown_variant", "stored_for"]
