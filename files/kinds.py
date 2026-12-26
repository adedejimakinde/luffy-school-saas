"""What may be uploaded, how much of it, who may see it, and what is kept.

Every upload on the platform names one `Kind`, and the kind decides everything
else: the largest file looked at, the formats accepted (read from the file's
own bytes, never from its name or the browser's word for it), whether the
result is public on the school's host or private to its office, and which
processing profile turns the upload into what is kept (`files.processing`).

The numbers are the owner's (docs/school-sites.md §9, decided 31 October
2026) and they exist to keep a 100 GB server small:

- **Photos** keep one master and two or three sizes for phones. No original is
  kept. A portrait's master is 1200 px on its long side, which is about four
  times what a report card prints; a website photo's is 2400 px, for print.
- **Crests, logos, signatures and stamps** are trimmed lossless PNG. SVG is
  refused everywhere: it can carry script, and a PNG does the job. (The practice's
  question import draws an SVG diagram as a PNG before it gets here, `files.svg`.)
- **PDFs** are optimised losslessly; scanned pages are brought down to 200 dpi.
- **Video** is a short muted hero loop only, at most about ten seconds and
  3 MB once encoded. Anything longer is a YouTube or Vimeo link.
"""

from dataclasses import dataclass, field
from typing import FrozenSet, Tuple

from django.db import models

MB = 1024 * 1024


class Kind(models.TextChoices):
    STUDENT_PHOTO = "student_photo", "Student photo"
    STAFF_PHOTO = "staff_photo", "Staff photo"
    CREST = "crest", "Crest"
    LOGO = "logo", "Logo"
    SIGNATURE = "signature", "Principal's signature"
    STAMP = "stamp", "School stamp"
    HERO_IMAGE = "hero_image", "Website hero image"
    GALLERY_IMAGE = "gallery_image", "Website gallery image"
    HERO_VIDEO = "hero_video", "Website hero video"
    #: The principal's portrait in the website's "From the principal" section.
    SITE_PORTRAIT = "site_portrait", "Website portrait"
    DOCUMENT = "document", "Document"
    #: Classnode's own blog (`blog`), on the platform's schema, not a school's.
    BLOG_COVER = "blog_cover", "Blog cover"
    BLOG_IMAGE = "blog_image", "Blog picture"
    #: A class's report cards as one PDF, made by `results.class_print` for
    #: the one person who asked. Never uploaded, never sent on `/files/`, and
    #: removed a day after it was made (`PRINT_KEPT_FOR`).
    CLASS_CARDS = "class_cards", "Report cards for a class"
    #: A class's master broadsheet, as a PDF or an Excel file, made by
    #: `results.broadsheet_files` the same way and kept the same day.
    CLASS_BROADSHEET = "class_broadsheet", "Broadsheet for a class"
    #: A class's student ID cards as one A4 PDF, made by `idcards.printing` the
    #: same way and kept the same day: private to the person who asked, never
    #: sent on `/files/`, removed a day after it was made.
    ID_CARDS = "id_cards", "ID cards for a class"
    #: A picture in a CBT question (`cbt.images`). Private, and never sent on the
    #: generic `/files/` route: `cbt`'s own route asks who may read the bank or the
    #: test that names it. The free CBT practice's question pictures are this kind too,
    #: on the platform's schema (`practice.pictures`), sent by the practice's own route
    #: only while a live question names them.
    QUESTION_IMAGE = "question_image", "Question picture"
    #: An expense's receipt, photographed or as a PDF (`money`). Private, and never sent
    #: on the generic `/files/` route: `money.api` asks who may read the money reports.
    RECEIPT_PHOTO = "receipt_photo", "Receipt photo"
    RECEIPT_PDF = "receipt_pdf", "Receipt PDF"
    #: The rent receipt or tenancy agreement behind a member of staff's rent relief
    #: (`payroll`). Private, and sent only by `payroll.api` to an administrator.
    RENT_PHOTO = "rent_photo", "Rent document, as a photo"
    RENT_PDF = "rent_pdf", "Rent document, as a PDF"
    #: What a parent sends with an online application (`admissions.uploads`): the child's
    #: passport photo, and the birth certificate or last report card as a photo or a PDF.
    #: Private, and sent only by the admissions route that asks who may see applicants.
    APPLICANT_PHOTO = "applicant_photo", "Applicant's photo"
    APPLICANT_PAPER = "applicant_paper", "Applicant's document, as a photo"
    APPLICANT_PDF = "applicant_pdf", "Applicant's document, as a PDF"
    #: A file staff share with staff or a class's parents (`fileshare`). Private,
    #: and never sent on `/files/`: only the share's own route, to its recipients.
    SHARED_FILE = "shared_file", "Shared file"
    #: A teacher's file on a note or an assignment (`homework`), and a pupil's work sent in
    #: for one. Private, and never sent on `/files/`: only `homework`'s own routes, which ask
    #: who teaches the class or whose child it is.
    LESSON_FILE = "lesson_file", "File on a note or assignment"
    SUBMISSION_FILE = "submission_file", "A pupil's work"


class Family(models.TextChoices):
    """Which processing a kind gets. Kinds in one family differ in sizes only."""

    PORTRAIT = "portrait"
    SITE_PHOTO = "site_photo"
    MARK = "mark"
    DOCUMENT = "document"
    VIDEO = "video"
    BLOG = "blog"
    #: A CBT question's picture: drawn as the blog's are (a full WebP and one half
    #: as wide), and narrower, because it downloads with every student's paper.
    QUESTION = "question"
    #: Made on the server, not uploaded: nothing processes it.
    MADE = "made"
    #: What staff share: a PDF, an Office file or a picture, told apart by its bytes.
    SHARED = "shared"


#: Raster formats Pillow decodes for us, by the name Pillow gives them. GIF is
#: not here (use a video), nor SVG, which Pillow cannot open at all.
PHOTO_FORMATS = frozenset({"JPEG", "PNG", "WEBP", "HEIF"})
MARK_FORMATS = frozenset({"PNG", "JPEG", "WEBP"})

#: The office: who may see a private file through the generic route. Kinds a
#: feature serves through its own route (a child's photo on the roll) keep that
#: route's rule; this is the floor for everything else.
OFFICE = frozenset({"principal", "admin"})


#: The two allowances a school has. Everything is in the first but pupils' work.
SCHOOL_POOL = "school"
SUBMISSIONS_POOL = "submissions"


@dataclass(frozen=True)
class Profile:
    kind: str
    family: str
    noun: str
    max_bytes: int
    #: Read from the header before a pixel is decoded: a decompression bomb is
    #: refused while it is still a few kilobytes.
    max_pixels: int = 60_000_000
    formats: FrozenSet[str] = PHOTO_FORMATS
    #: Public files are served on the school's own host to anybody, with a
    #: year's cache. Private ones only on the portal path, to `readers`.
    public: bool = False
    readers: FrozenSet[str] = OFFICE
    #: The long side of the master kept for printing, in pixels.
    master_side: int = 0
    #: Widths made for screens, never wider than the master.
    widths: Tuple[int, ...] = ()
    #: Fixed-size variants (name, width, height) where a frame is fitted.
    frames: Tuple[Tuple[str, int, int], ...] = field(default_factory=tuple)
    #: Square sides of the installed app's icon (`icon-<side>.png`): the mark inside
    #: the maskable safe zone, on white, so a phone can cut it to any shape
    #: (`files.images.app_icon`, `docs/pwa.md`).
    icons: Tuple[int, ...] = ()
    #: About what one processed upload of this kind keeps, for the quota check
    #: made before anything is processed. The real size is checked afterwards.
    typical_bytes: int = 200 * 1024
    #: For `Family.SHARED`: the only types taken (`files.shared.VARIANTS`), and what is said
    #: about any other. Empty is every type a share may have.
    types: FrozenSet[str] = frozenset()
    not_allowed: str = ""
    #: Which allowance its bytes count in: the school's own, or one kept apart so that
    #: filling it never blocks the other (`files.service.quota_for`).
    pool: str = SCHOOL_POOL

    @property
    def max_mb(self) -> int:
        return self.max_bytes // MB


#: The two sizes a browser asks of an installable app's icons.
APP_ICON_SIDES = (192, 512)

PROFILES = {
    p.kind: p
    for p in (
        # A passport frame, 7:9, at the size a card prints (23 mm at 300 dpi
        # is 272 px), and half that for a list on a phone.
        Profile(
            Kind.STUDENT_PHOTO, Family.PORTRAIT, "A photo", 15 * MB,
            master_side=1200, frames=(("card", 280, 360), ("small", 140, 180)),
            typical_bytes=200 * 1024,
        ),
        Profile(
            Kind.STAFF_PHOTO, Family.PORTRAIT, "A photo", 15 * MB,
            master_side=1200, frames=(("card", 280, 360), ("small", 140, 180)),
            typical_bytes=200 * 1024,
        ),
        # The card prints the crest 21 mm square (248 px at 300 dpi); the
        # website draws it 96 CSS px, so 128 keeps it sharp at 1.33x and the
        # 256 serves 2x screens.
        Profile(
            Kind.CREST, Family.MARK, "A crest", 5 * MB, max_pixels=4096 * 4096,
            formats=MARK_FORMATS, public=True, master_side=1024,
            frames=(("card", 256, 256), ("site", 128, 128)), typical_bytes=300 * 1024,
            icons=APP_ICON_SIDES,
        ),
        Profile(
            Kind.LOGO, Family.MARK, "A logo", 5 * MB, max_pixels=4096 * 4096,
            formats=MARK_FORMATS, public=True, master_side=1024,
            frames=(("card", 256, 256), ("site", 128, 128)), typical_bytes=300 * 1024,
        ),
        # About 40 x 15 mm on a card at 300 dpi.
        Profile(
            Kind.SIGNATURE, Family.MARK, "A signature", 5 * MB, max_pixels=4096 * 4096,
            formats=MARK_FORMATS, master_side=1200,
            frames=(("card", 600, 200),), typical_bytes=150 * 1024,
        ),
        # About 25 mm across on a card at 300 dpi.
        Profile(
            Kind.STAMP, Family.MARK, "A stamp", 5 * MB, max_pixels=4096 * 4096,
            formats=MARK_FORMATS, master_side=1024,
            frames=(("card", 300, 300),), typical_bytes=200 * 1024,
        ),
        # The hero is drawn full-bleed up to 1920 px; the gallery's lightbox
        # at most 1600. 480 and 828 are the phone widths (§4.2).
        Profile(
            Kind.HERO_IMAGE, Family.SITE_PHOTO, "A photo", 15 * MB,
            master_side=2400, widths=(480, 828, 1920), typical_bytes=1500 * 1024,
        ),
        Profile(
            Kind.GALLERY_IMAGE, Family.SITE_PHOTO, "A photo", 15 * MB,
            master_side=2400, widths=(480, 828, 1600), typical_bytes=1300 * 1024,
        ),
        # Drawn about 8 rem (128 CSS px) wide beside the principal's message, so
        # 320 and 640 serve 1x to 3x screens; a 1200 px master, as for any portrait.
        Profile(
            Kind.SITE_PORTRAIT, Family.SITE_PHOTO, "A photo", 15 * MB,
            master_side=1200, widths=(320, 640), typical_bytes=400 * 1024,
        ),
        Profile(
            Kind.HERO_VIDEO, Family.VIDEO, "A video", 50 * MB,
            formats=frozenset(), widths=(480, 828, 1920), typical_bytes=3 * MB,
        ),
        Profile(
            Kind.DOCUMENT, Family.DOCUMENT, "A document", 20 * MB,
            formats=frozenset(), typical_bytes=2 * MB,
        ),
        # The blog's own rules, as `blog.images` had them: a cover is cut to
        # 1200 x 630, the shape of a shared link's card; a picture in a post is
        # at most 1600 wide. Both WebP, and half as wide for a phone. The blog
        # is served by its own views, which check the post is published.
        Profile(
            Kind.BLOG_COVER, Family.BLOG, "A picture", 10 * MB, max_pixels=40_000_000,
            formats=MARK_FORMATS, frames=(("full", 1200, 630),), typical_bytes=300 * 1024,
        ),
        # A class's cards (`results.class_print`). `readers` is empty on
        # purpose: the generic `/files/` route sends a file to anybody whose
        # role is in `readers`, and this one goes only to the person who asked
        # for it, through the results route that asks again who they are.
        Profile(
            Kind.CLASS_CARDS, Family.MADE, "A class's report cards", 200 * MB,
            formats=frozenset(), readers=frozenset(), typical_bytes=3 * MB,
        ),
        Profile(
            Kind.CLASS_BROADSHEET, Family.MADE, "A class's broadsheet", 50 * MB,
            formats=frozenset(), readers=frozenset(), typical_bytes=1 * MB,
        ),
        # A class's ID cards (`idcards.printing`). `readers` is empty for the
        # report cards' reason: only the ID cards route sends it, to the person
        # who asked, after asking again who they are.
        Profile(
            Kind.ID_CARDS, Family.MADE, "A class's ID cards", 100 * MB,
            formats=frozenset(), readers=frozenset(), typical_bytes=2 * MB,
        ),
        # A question's picture. `readers` is empty for the class print's reason: only
        # `cbt.api`'s image route sends it, after asking whether this login may read
        # a bank or a test that names it. 960 px wide at most, WebP, about 60 KB:
        # the mockup's "keep it small, it downloads with the test".
        Profile(
            Kind.QUESTION_IMAGE, Family.QUESTION, "A picture", 5 * MB, max_pixels=40_000_000,
            formats=MARK_FORMATS, widths=(960,), readers=frozenset(), typical_bytes=80 * 1024,
        ),
        # An expense's receipt (`money.expenses`), at the limits photos and documents
        # already have. Wide enough to read a till roll's small print, and only
        # `money.api` sends it, so `readers` is empty.
        Profile(
            Kind.RECEIPT_PHOTO, Family.QUESTION, "A receipt photo", 15 * MB,
            widths=(1400,), readers=frozenset(), typical_bytes=250 * 1024,
        ),
        Profile(
            Kind.RECEIPT_PDF, Family.DOCUMENT, "A receipt", 20 * MB,
            formats=frozenset(), readers=frozenset(), typical_bytes=1 * MB,
        ),
        # A member of staff's rent document (`docs/payroll.md`): read, not printed.
        Profile(
            Kind.RENT_PHOTO, Family.QUESTION, "A photo of a document", 15 * MB,
            widths=(1600,), readers=frozenset(), typical_bytes=300 * 1024,
        ),
        Profile(
            Kind.RENT_PDF, Family.DOCUMENT, "A document", 20 * MB,
            formats=frozenset(), readers=frozenset(), typical_bytes=1 * MB,
        ),
        # An online applicant's papers (`docs/admissions.md`). `readers` is empty for the
        # class print's reason: the office sees them through the admissions route, which
        # lets in the vice principal (academic) too. A paper is kept wide enough to read.
        Profile(
            Kind.APPLICANT_PHOTO, Family.PORTRAIT, "A photo", 15 * MB,
            master_side=1200, frames=(("small", 140, 180),), readers=frozenset(), typical_bytes=200 * 1024,
        ),
        Profile(
            Kind.APPLICANT_PAPER, Family.BLOG, "A photo of a document", 15 * MB,
            widths=(1600,), readers=frozenset(), typical_bytes=400 * 1024,
        ),
        Profile(
            Kind.APPLICANT_PDF, Family.DOCUMENT, "A document", 20 * MB,
            formats=frozenset(), readers=frozenset(), typical_bytes=2 * MB,
        ),
        # What staff send to staff and parents (`fileshare`, docs/file-share.md).
        # `readers` is empty: only that app's route sends one, and only to somebody
        # on the share's list. `typical_bytes` is the most it can be, because an
        # Office file is kept at the size it was sent.
        Profile(
            Kind.SHARED_FILE, Family.SHARED, "A shared file", 20 * MB, formats=frozenset({"JPEG", "MPO", "PNG"}),
            master_side=2400, readers=frozenset(), typical_bytes=20 * MB,
        ),
        # A teacher's files on a note or an assignment: a share's types, sizes and allowance.
        Profile(
            Kind.LESSON_FILE, Family.SHARED, "A file", 20 * MB, formats=frozenset({"JPEG", "MPO", "PNG"}),
            master_side=2400, readers=frozenset(), typical_bytes=20 * MB,
        ),
        # A pupil's work (docs/assignments.md): photos or a PDF, in an allowance of its own.
        # The phone has made a photo 1600 px already; this is for one that could not.
        Profile(
            Kind.SUBMISSION_FILE, Family.SHARED, "Your work", 20 * MB, formats=frozenset({"JPEG", "MPO", "PNG"}),
            master_side=1600, readers=frozenset(), typical_bytes=20 * MB,
            types=frozenset({"pdf", "jpg", "png"}),
            not_allowed="Send a photo (JPG or PNG) or a PDF. That file is something else, whatever its name says.",
            pool=SUBMISSIONS_POOL,
        ),
        Profile(
            Kind.BLOG_IMAGE, Family.BLOG, "A picture", 10 * MB, max_pixels=40_000_000,
            formats=MARK_FORMATS, widths=(1600,), typical_bytes=300 * 1024,
        ),
    )
}

#: The video rules, separate because no other kind has a duration.
VIDEO_MAX_SECONDS = 10.5
VIDEO_MAX_OUTPUT_BYTES = 3 * MB
VIDEO_MAX_HEIGHT = 720
VIDEO_MAX_FPS = 30

#: The document rules.
PDF_MAX_PAGES = 200
#: A scheme of work for every class runs long, and what is shared is not printed here.
SHARED_PDF_MAX_PAGES = 1000
#: Images in a PDF above this many dots per inch are brought down to
#: `PDF_TARGET_DPI`. Measured against the page's width, so an image drawn
#: smaller than the page is reckoned *less* dense than it is, and is left
#: alone sooner, not later: the safe direction.
PDF_DOWNSAMPLE_ABOVE_DPI = 300
PDF_TARGET_DPI = 200

#: How long a made file (`Family.MADE`) is kept. The hourly check removes it
#: after this (`files.service.sweep`), and the route that sends it refuses it
#: from this moment on, so it is never sent late because the check runs hourly.
PRINT_KEPT_FOR_HOURS = 24


def kinds_in(pool: str) -> list:
    """The kinds whose bytes count in this allowance."""
    return [str(kind) for kind, profile in PROFILES.items() if profile.pool == pool]


def profile_for(kind) -> Profile:
    try:
        return PROFILES[str(kind)]
    except KeyError:
        raise ValueError(f"No such kind of upload: {kind!r}")


__all__ = [
    "APP_ICON_SIDES",
    "Family",
    "Kind",
    "MB",
    "OFFICE",
    "PDF_DOWNSAMPLE_ABOVE_DPI",
    "PDF_MAX_PAGES",
    "PDF_TARGET_DPI",
    "PRINT_KEPT_FOR_HOURS",
    "PROFILES",
    "Profile",
    "SCHOOL_POOL",
    "SHARED_PDF_MAX_PAGES",
    "SUBMISSIONS_POOL",
    "VIDEO_MAX_FPS",
    "VIDEO_MAX_HEIGHT",
    "VIDEO_MAX_OUTPUT_BYTES",
    "VIDEO_MAX_SECONDS",
    "kinds_in",
    "profile_for",
]
