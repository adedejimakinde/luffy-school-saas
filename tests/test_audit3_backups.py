"""Audit part 3, checks 6 and 7: what the nightly media backup keeps.

`docs/audit/2026-12-part3-offline-limits-backups.md`. `deploy/media-backup.sh` backs
up every file under the media root except the patterns it names, and keeps
snapshots for twelve months. A file the server makes for one person
(`files.kinds.Family.MADE`) is kept on disk for a day (`files.service.KEEP_MADE_FOR`),
so a backup that took it would keep it for a year instead.

- Passing: the incoming uploads and the half-written files are excluded.
- `known_gap` (H-09): only a class's printed report cards are excluded among the
  made files. A class broadsheet (every child's marks) and a class's ID cards (every
  child's photo and name) go into the twelve-month backup if the night's run finds
  them on disk.
"""

import fnmatch
import re
from pathlib import Path

from django.test import SimpleTestCase

from idcards.printing import VARIANT as ID_CARDS_VARIANT
from results.broadsheet_files import VARIANTS as BROADSHEET_VARIANTS
from results.class_print import VARIANT as CLASS_CARDS_VARIANT
from tests.known_gaps import known_gap

SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "media-backup.sh"
#: A key as `files.models.new_key()` makes one, and a variant as `files.storage` names it.
KEY = "0123456789abcdef0123456789abcdef"


def _backup_excludes():
    """The `--exclude` patterns of the `backup()` function's `restic backup` call."""
    text = SCRIPT.read_text()
    body = text[text.index("backup() {"):text.index("test_one_file() {")]
    return [p.strip("'\"") for p in re.findall(r"--exclude\s+(\S+)", body)]


def _excluded(path):
    name = path.rsplit("/", 1)[-1]
    for pattern in _backup_excludes():
        pattern = pattern.replace("$FILES", "/srv/media")
        if "/" in pattern:
            if path == pattern or path.startswith(pattern.rstrip("/") + "/"):
                return True
        elif fnmatch.fnmatch(name, pattern):
            return True
    return False


class WhatTheMediaBackupLeavesOutTests(SimpleTestCase):
    def test_incoming_uploads_and_half_written_files_are_left_out(self):
        self.assertTrue(_excluded(f"/srv/media/.incoming/st_marys/{KEY}"))
        self.assertTrue(_excluded(f"/srv/media/st_marys/01/.part-abc123"))
        self.assertTrue(_excluded(f"/srv/media/st_marys/01/{KEY}-{CLASS_CARDS_VARIANT}"))

    def test_a_childs_photo_is_kept(self):
        self.assertFalse(_excluded(f"/srv/media/st_marys/01/{KEY}-828.webp"))

    @known_gap("H-09")
    def test_every_file_made_for_one_person_is_left_out(self):
        """H-09. Kept on disk for a day, so it must not be kept in B2 for a year."""
        made = [CLASS_CARDS_VARIANT, ID_CARDS_VARIANT, *BROADSHEET_VARIANTS.values()]
        kept = [v for v in made if not _excluded(f"/srv/media/st_marys/01/{KEY}-{v}")]
        self.assertEqual(kept, [])


__all__ = []
