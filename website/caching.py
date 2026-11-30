"""How long a browser or a search engine may keep a static file.

**Hashed files** (`/static/website/website.4f21c0.css`, fonts, screenshots) are
renamed whenever their bytes change (`CompressedManifestStaticFilesStorage`), so
WhiteNoise already sends them with a year's cache and `immutable`.

**The icons at the root** (`/favicon.ico`, `/icon-512.png`, ...) cannot be renamed:
a browser, a search engine and the share cards ask for them by a fixed name
(`WHITENOISE_ROOT`). WhiteNoise gives a file like that a minute, which makes every
page view on a phone ask again. They change once in a blue moon, so they get a
week (`ROOT_FILE_MAX_AGE`), set here for exactly those names and no other file.
"""

ROOT_FILE_MAX_AGE = 60 * 60 * 24 * 7

#: The files served at the root of every host (`website.crawlers.ICONS`, less the
#: manifest, which is a view and sets its own header).
ROOT_FILES = frozenset({
    "/favicon.ico", "/favicon.svg", "/apple-touch-icon.png", "/icon-192.png", "/icon-512.png",
})


def add_headers(headers, path, url):
    """WhiteNoise's `WHITENOISE_ADD_HEADERS_FUNCTION`: a week's cache for the root icons."""
    if url in ROOT_FILES:
        headers["Cache-Control"] = f"public, max-age={ROOT_FILE_MAX_AGE}"
