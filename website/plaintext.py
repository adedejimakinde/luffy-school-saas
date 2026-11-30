"""A public page as plain text, for `/llms-full.txt` (`website.llms`).

The page is drawn by its own view, through the whole middleware stack as a visitor
would get it (a request made here, no network), and its main content (the `<main>` element, or a blog post's `<article>`)
is turned into Markdown-flavoured text: headings keep their level, list items
start with `- `, a link keeps its words and, when it goes somewhere, its full
address, and everything that is not reading (scripts, pictures, forms, icons) is
left out. So the file says what the pages say, and cannot drift from them.
"""

import html
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.conf import settings
from django.core.handlers.base import BaseHandler
from django.test import RequestFactory

from .crawlers import site_url

#: Elements whose whole content is left out.
_SKIP = {"script", "style", "svg", "template", "form", "select", "textarea", "button", "figure", "noscript"}

#: Elements that are set apart by a blank line: a paragraph, a heading, a list, a table.
_PARAGRAPH = {"p", "ul", "ol", "table", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}

#: Elements that start a new line.
_LINE = {"div", "section", "article", "li", "tr", "details", "summary", "header", "footer", "nav", "dl", "dt",
         "dd", "br", "hr"}


class _Text(HTMLParser):
    def __init__(self, base, shift=0):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.shift = shift
        self.out = []
        self.skip = 0
        self.links = []
        self.cell = False

    # -- helpers ---------------------------------------------------------
    def _end(self, blank):
        """End the line, and leave a blank one after a paragraph; never at the very start."""
        newlines = 0
        while self.out:
            last = self.out[-1]
            kept = last.rstrip(" \t\n")
            newlines += last[len(kept):].count("\n")
            if kept:
                self.out[-1] = kept
                break
            self.out.pop()
        if self.out:
            self.out.append("\n" * max(newlines, 2 if blank else 1))

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        attrs = dict(attrs)
        if tag in _PARAGRAPH:
            self._end(True)
        elif tag in _LINE:
            self._end(False)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.out.append("#" * min(6, int(tag[1]) + self.shift) + " ")
        elif tag == "li":
            self.out.append("- ")
        elif tag in ("td", "th"):
            self.out.append(" | " if self.cell else "")
            self.cell = True
        elif tag == "tr":
            self.cell = False
        elif tag == "a":
            href = attrs.get("href") or ""
            if href.startswith("/"):
                href = self.base + href
            self.links.append(href if href.startswith("http") else "")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "a" and self.links:
            href = self.links.pop()
            if href:
                self.out.append(f" ({href})")
        if tag in _PARAGRAPH:
            self._end(True)
        elif tag in _LINE:
            self._end(False)

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r"\s+", " ", data))

    def text(self):
        text = "".join(self.out)
        text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
        text = re.sub(r" {2,}", " ", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()


def _first(page, tag):
    """The inside of the first `<tag ...>` element of `page`, or `""` if it has none."""
    found = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", page, flags=re.S)
    return found.group(1) if found else ""


def to_text(fragment, base="", shift=0):
    """`fragment` as text. `shift` moves every heading down that many levels (the page's own title sits above)."""
    parser = _Text(base, shift)
    parser.feed(fragment)
    parser.close()
    return parser.text()


def page_text(url):
    """`(title, text)` of the public page at `url`, drawn as a visitor would get it.

    A page that does not answer 200 is `("", "")`: the file is never a place for an error page.
    """
    path = urlsplit(url).path or "/"
    request = RequestFactory().get(path, HTTP_HOST=settings.SITE_HOST, HTTP_X_FORWARDED_PROTO="https")
    handler = BaseHandler()
    handler.load_middleware()
    response = handler.get_response(request)
    if response.status_code != 200:
        return "", ""
    page = response.content.decode()
    title = html.unescape(_first(page, "title"))
    main = _first(page, "main")
    body = _first(main, "article") if '<article class="post">' in main else main
    return title, to_text(body, site_url(), shift=1)
