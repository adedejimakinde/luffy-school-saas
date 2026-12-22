"""The class position post's search title and description, as the owner wrote them.

The post is written on the portal and lives only in the database, so the words
are changed here. Only `seo_title`, `seo_description` and `updated_at` move:
the slug, the H1, the body and the address are left alone.

Safe to run twice: `updated_at` is moved only while it is older than this
change, and a database without the post (every test and every new install) is
left as it is.
"""

from datetime import datetime, timezone as tz

from django.db import migrations
from django.utils import timezone

SLUG = "calculate-class-positions-nigerian-report-card"
TITLE = "How to Calculate Class Position in Nigeria (Free Calculator)"
DESCRIPTION = (
    "Work out totals, averages and class positions step by step, including ties and missing papers. "
    "Or paste your scores into the free calculator."
)
#: The day this change was written. The page changed, so `dateModified` and the
#: sitemap's `<lastmod>` move to the day it is applied, once.
CHANGED = datetime(2026, 12, 22, tzinfo=tz.utc)


def retitle(apps, schema_editor):
    posts = apps.get_model("blog", "Post").objects.filter(slug=SLUG)
    posts.update(seo_title=TITLE, seo_description=DESCRIPTION)
    posts.filter(updated_at__lt=CHANGED).update(updated_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("blog", "0002_a_picture_lives_on_disk")]

    operations = [migrations.RunPython(retitle, migrations.RunPython.noop)]
