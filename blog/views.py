"""The blog on classnode.co: the list, each post, and their pictures.

Server-drawn pages of the public site (`website.views.site_page`), so each is
indexable and carries its own title, description and canonical address, and
each post its own share card (the cover) and Article structured data. **Only
published posts exist here.** A draft or a post in review is a 404 at its
address, its pictures are 404s, and none of it is in the sitemap; there is no
switch on this host that shows anything else.

No script but the site's own (the phone menu). The editor's module is served
on the portal's `/write/` and is never named by a page here.
"""

from django.core.paginator import EmptyPage, Paginator
from django.http import Http404, HttpResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from website import price, schema
from website.crawlers import site_url
from website.related import landing_for
from website.views import site_page

from . import extras
from .models import BlogImage, Post

PER_PAGE = 12

#: The blog's own stylesheet, after website.css (`website/base.html`).
STYLESHEETS = ("blog/blog.css",)

#: Posts that are about something one of the free tools does, by slug: the tool
#: is offered under the post. The post's words live in the database and are
#: written on the portal, so the link is drawn here rather than typed into each
#: post (`website.tools`, `docs/website-tools.md`). The tool is offered after the
#: opening paragraph, with a short answer to the post's question under it. `also` is a
#: second tool for the same reader, as (the words before the link, its address, its words).
FREE_TOOLS = {
    "calculate-class-positions-nigerian-report-card": {
        "href": "/tools/class-position-calculator/",
        "name": "Class position and grade calculator",
        "line": "Free. Upload or paste your scores and get totals, grades and positions. "
                "It runs in your browser, so your scores stay private.",
        "button": "Open the free calculator",
        "also": ("If you keep results in Excel, start from our", "/tools/school-result-sheet-template/",
                 "free result sheet template"),
        "answer": "To calculate class position, add each student's subject scores, divide by the number "
                  "of subjects to get the average, then rank the class from the highest average to the "
                  "lowest. Students with the same average share a position.",
    },
}

#: The columns a list or a card needs. A post's body, its HTML and its
#: pictures' bytes stay in the database.
_CARD = ("cover__data", "cover__small", "body", "html")


def split_after_opening(html):
    """A post's HTML as (the opening, the rest): cut after its first paragraph.

    A post that starts with a heading, or has no paragraph before its first
    heading, is cut at that heading, so what goes between is always above it.
    """
    heading = html.find("<h2")
    heading = len(html) if heading < 0 else heading
    end = html.find("</p>", 0, heading)
    cut = heading if end < 0 else end + len("</p>")
    return html[:cut], html[cut:]


def published():
    return (
        Post.objects.published()
        .select_related("cover", "author")
        .defer(*_CARD)
        .order_by("-published_at", "-id")
    )


@require_http_methods(["GET", "HEAD"])
def index(request, page=1):
    """Every published post, newest first, twelve to a page; or "First posts coming soon"."""
    if page == 1 and request.resolver_match.url_name != "site-blog":
        # /blog/page/1/ is /blog/.
        raise Http404("Page 1 is /blog/.")
    paginator = Paginator(published(), PER_PAGE)
    try:
        current = paginator.page(page)
    except EmptyPage:
        if page != 1:
            raise Http404("No such page.")
        current = paginator.page(1)
    posts = list(current.object_list)
    context = {
        "posts": posts,
        "page": current,
        "paginator": paginator,
        "nav_blog": True,
        "stylesheets": STYLESHEETS,
    }
    if page > 1:
        context.update(
            title=f"Blog, page {page}: Classnode",
            description=f"Page {page} of Classnode's blog for Nigerian secondary schools.",
            canonical=site_url() + request.path,
        )
    if posts:
        context["lead_image"] = posts[0].cover
    return site_page(request, "blog/index.html", context)


@require_http_methods(["GET", "HEAD"])
def post(request, slug):
    """One published post. Anything else at this address is a 404."""
    found = (
        Post.objects.published()
        .select_related("cover", "author")
        .defer("cover__data", "cover__small")
        .filter(slug=slug)
        .first()
    )
    if found is None:
        raise Http404("No such post.")
    site = site_url()
    canonical = site + reverse("blog-post", args=[found.slug])
    image_url = site + reverse("blog-image", args=[found.cover.key]) if found.cover_id else ""
    # A post with no cover is shared and described with the site's own card.
    article_image = image_url or site + static("website/share.png")
    more = list(published().exclude(pk=found.pk)[:3])
    tool = FREE_TOOLS.get(found.slug)
    opening, rest = split_after_opening(found.html) if tool else (found.html, "")
    faq = extras.faq(found.slug, price.both())
    return site_page(
        request,
        "blog/post.html",
        {
            "post": found,
            # The month and year the post says it was last updated, and its Article's `dateModified`.
            "modified": max(found.updated_at, found.published_at),
            "free_tool": tool,
            "opening": opening,
            "rest": rest,
            "more": more,
            "proprietor": found.slug in extras.PROPRIETOR,
            "shots": extras.shots(found.slug),
            "faq": faq,
            "title": found.page_title,
            "description": found.page_description,
            "canonical": canonical,
            "og_type": "article",
            "og_image": image_url,
            "og_image_alt": found.cover_alt,
            "nodes": [
                schema.article(site, post=found, canonical=canonical, image=article_image),
                schema.breadcrumbs(site, [("Home", "/"), ("Blog", "/blog/"), (found.title, f"/blog/{found.slug}/")]),
                *([schema.faq_page(faq)] if faq else []),
            ],
            "landing": landing_for(found),
            "nav_blog": True,
            "stylesheets": ("website/landing.css", *STYLESHEETS),
        },
    )


def serve_image(image, small: bool):
    if image.file_id is not None:
        from files.views import send

        # Caddy sends it in production; the caller sets the cache rule.
        return send(image.file, "small.webp" if small else "full.webp", cache_control="private, no-store")
    data = image.small if small else image.data
    if not data:
        raise Http404("No such picture.")
    response = HttpResponse(bytes(data), content_type="image/webp")
    response["Content-Length"] = str(len(data))
    return response


@require_http_methods(["GET", "HEAD"])
def image(request, key, small=False):
    """A published post's picture. A draft's, or one that does not exist, is a 404."""
    found = BlogImage.objects.select_related("file").filter(key=key, post__status="published").first()
    if found is None:
        raise Http404("No such picture.")
    response = serve_image(found, small)
    # An hour: a picture whose post is unpublished stops being served here at
    # once, and a reader's copy goes stale within the hour.
    response["Cache-Control"] = "public, max-age=3600"
    return response


@require_http_methods(["GET", "HEAD"])
def image_small(request, key):
    return image(request, key, small=True)


__all__ = ["index", "post", "image", "image_small"]
