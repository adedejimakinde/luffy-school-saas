"""Links in the posts: the bare domain becomes `www.`, and the class position post names two buyer pages.

Posts live only in the database, so their words are changed here, in the
Markdown (`body`) and in what the page draws (`html`) alike:

- a link to a page of `classnode.co` becomes a path, and a link to the site's
  root becomes `https://www.classnode.co/`;
- the bare domain written as words reads `www.classnode.co` (not an email
  address, `app.` or a school's subdomain);
- the class position post links "result computation software" and "first term
  free" in its Classnode section.

`updated_at` moves (so `dateModified` and the sitemap's `<lastmod>` do) on every
post whose words change, and once on the posts whose page changed round them
(`blog.extras`). Slugs, titles and addresses are left alone. Safe to run twice,
and a database without the posts is left as it is.
"""

import re
from datetime import datetime, timezone as tz

from django.db import migrations
from django.utils import timezone

CALCULATE = "calculate-class-positions-nigerian-report-card"
#: Posts whose page gained something from the template.
TEMPLATE_CHANGED = (
    "sss-waec-grading-broadsheet-nigerian-secondary-schools",
    "ogun-state-ministry-report-card-template-secondary-schools",
    "best-school-management-software-nigeria",
)
CHANGED = datetime(2026, 12, 22, tzinfo=tz.utc)

#: A pasted address: `<https://...>` in Markdown, or one that is its link's words in the HTML.
_PASTED = re.compile(r"<https?://classnode\.co(?![\w-]|\.\w)", re.I)
_SHOWN = re.compile(r"(<a [^>]*>)https?://classnode\.co(?![\w-]|\.\w)", re.I)
_PAGE = re.compile(r"(?<!<)https?://classnode\.co(?=/[^\s\"'()<>\]])", re.I)
_ROOT = re.compile(r"https?://classnode\.co(?![\w-]|\.\w)/?", re.I)
_WORDS = re.compile(r"(?<![\w.@/-])classnode\.co(?![\w-]|\.\w|/)", re.I)

_FREE_TERM = re.compile(r"Your\s+first\s+term\s+is\s+completely\s+free\.")
_MARKDOWN = (
    "See how our [result computation software](/result-computation-software/) works, "
    "and get your [first term free](/pricing/)."
)
_HTML = (
    'See how our <a href="/result-computation-software/" rel="noopener noreferrer">result computation software</a> '
    'works, and get your <a href="/pricing/" rel="noopener noreferrer">first term free</a>.'
)


def fixed(text):
    text = _PASTED.sub("<https://www.classnode.co", text)
    text = _SHOWN.sub(r"\1www.classnode.co", text)
    text = _PAGE.sub("", text)
    text = _ROOT.sub("https://www.classnode.co/", text)
    return _WORDS.sub("www.classnode.co", text)


def relink(apps, schema_editor):
    Post = apps.get_model("blog", "Post")
    for post in Post.objects.all().iterator():
        body, html = fixed(post.body), fixed(post.html)
        if post.slug == CALCULATE:
            body, html = _FREE_TERM.sub(_MARKDOWN, body), _FREE_TERM.sub(_HTML, html)
        changed = (body, html) != (post.body, post.html)
        if changed or (post.slug in TEMPLATE_CHANGED and post.updated_at < CHANGED):
            Post.objects.filter(pk=post.pk).update(body=body, html=html, updated_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("blog", "0003_class_position_post_search_title")]

    operations = [migrations.RunPython(relink, migrations.RunPython.noop)]
