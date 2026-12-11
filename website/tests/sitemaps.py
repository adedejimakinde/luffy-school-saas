"""Read the sitemap the way a crawler does: the index, then every file it names.

`/sitemap.xml` is an index of three files (pages, blog, tools). A test that wants every listed
address asks for them here, so it holds for whatever the files are called.
"""

import re

INDEX_OPEN = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'


def sitemap_xml(fetch):
    """One `urlset` document holding every `<url>` of every file the index names.

    `fetch(path)` returns a response, e.g. `self.site` or `self.get`.
    """
    index = fetch("/sitemap.xml")
    assert index.status_code == 200, index.status_code
    urls = []
    for loc in re.findall(r"<sitemap><loc>https?://[^/]+(/[^<]*)</loc>", index.content.decode()):
        part = fetch(loc)
        assert part.status_code == 200, (loc, part.status_code)
        urls += re.findall(r"<url>.*?</url>", part.content.decode())
    return INDEX_OPEN + "".join(f"  {url}\n" for url in urls) + "</urlset>\n"
