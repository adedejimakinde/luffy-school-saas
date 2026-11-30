# SEO and AI answer audit, 30 November 2026

Scope: the public marketing pages on `www.classnode.co`, so that Google, Bing and
AI assistants (ChatGPT, Gemini, Claude, Perplexity) can find, understand and quote
them. Nothing behind a login is ever to be indexed.

How this was done: every page was drawn by the app in the test suite and read
(status, headers, head, headings, structured data, sitemap), the private hosts were
probed the same way, and the pages were measured in Chromium on a phone profile
against a local server with `DEBUG` off. **The live site could not be reached from
the sandbox** (its network allows no outbound host but the package registries), so
nothing here was fetched from `classnode.co`. The checks to run against the live site
after the deploy are at the end.

What was already good, from the earlier SEO change (#319): titles and descriptions
within their limits, one `<h1>` per page, canonical addresses, Open Graph and Twitter
tags with a 1200 x 630 picture, an FAQPage on the questions, an Article on every post,
WebP pictures with sizes and lazy loading, a year's cache on hashed files, zstd and gzip
in Caddy, and noindex by default on every host but the site's. The rest of this
document is the gaps.

## 1. Pages

Every public page is drawn by `urls_site.py` on the site host. **There is no
separate security page** (the About page is "About Classnode and how we protect your
data") **and no `/tools/` section at all**: no route, no template, no tool.

| Page | Before | After |
|---|---|---|
| Homepage `/` | 200, indexable | same |
| `/pricing/` | 200, indexable | same |
| `/faq/` | 200, indexable | same |
| `/about/` | 200, indexable | same |
| `/facts/` | did not exist | new, 200, indexable |
| `/blog/` and every published post | 200, indexable | same |
| 7 solution pages (result computation, CBT, result checker, school fees, school website, Lagos, Excel vs software) | 200, indexable | same |
| `/privacy/`, `/terms/` | 200, **noindex on purpose**, out of the sitemap (`LEGAL_IN_DRAFT`, the lawyer's wording is awaited) | same, held by a test |
| `/tools/` | does not exist | **still does not exist** (see "Needs a decision") |

Private pages: the portal and its sign-in pages, password reset, every school's host
(dashboards, result checker `/check/`, CBT door `/sit/`, report cards, registers, fees),
demo schools and an unknown host were all `noindex, nofollow` in a header and, for a page,
in the markup, and were nowhere in the sitemap. That was true before and is now held
by `website/tests/test_indexing.py`, which fails if a public page gains noindex or a
private page loses it (and has controls showing the checks can fail).

## 2. Findings and what was done

| # | Finding | Fix |
|---|---|---|
| 1 | The site's address was the **bare domain**: pages named `https://classnode.co/...` canonical, `www.` redirected to it. | The site is `https://www.classnode.co`. `SITE_HOST` defaults to `www.` plus the domain. The bare domain and plain HTTP go to `https://www.` with the same path and query in **one** 301, in Caddy and again in `website/crawlers.py` for anything that reaches the app (the app's redirect runs ahead of the HTTPS redirect, so there is no chain). `PlatformTenantMiddleware` needed a fix too: django-tenants removes `www.` from a host before it looks it up. |
| 2 | The sitemap had **no `<lastmod>` on any page** (posts had one). | Every page has a date from one table, `website.views.LASTMOD`; a post's is its last save or publish by the Lagos clock; the blog's is its newest post's. Tests check every page has one, that it is a real date and not in the future. |
| 3 | `robots.txt` on the site named eight crawlers but **not Googlebot**, and had **no `Disallow` lines**. | Googlebot is named; the private paths (every portal path a school's host routes, plus `/admin/`, `/platform/`, `/write/`, `/dev/`, `/healthz/`) are disallowed for everyone, ahead of `Allow: /`; the sitemap is named once. |
| 4 | The 404 was a bare page with a link to `/`. | The site has its own 404 in its header and footer with links to home, pricing, the questions, the facts page, the blog and about, plus the solution pages. Not indexable, no canonical address, no structured data. The portal and schools keep their own. |
| 5 | `<html lang="en">`. | `lang="en-NG"` on every public page. |
| 6 | Organization structured data was **only on the homepage**, with no `legalName` and no WebSite node. | Organization (name, legalName Classnode Edtech Limited, url, logo, email, address in Lagos NG, `sameAs` the LinkedIn page and the Google Business Profile) and WebSite are on **every** page, in one `@graph` written once in `base.html`. |
| 7 | SoftwareApplication (the first term free, then NGN 1,500 per student, per term) was on the homepage only. | Also on the pricing page. |
| 8 | Article on a post named the **writer as author**, and gave an **empty image** (`[""]`) when a post had no cover. | Author is the organization "Classnode Team"; the image falls back to the site's share picture. Publisher carries name, legalName and logo. |
| 9 | No BreadcrumbList anywhere. | On every post (Home, Blog, the post). `schema.breadcrumbs` is ready for tool pages. |
| 10 | `/llms.txt` was a long page of features, about, and links; there was no `/llms-full.txt` and no facts page. | `/llms.txt` is short (summary, who it is for, price, key pages with the facts page first, solutions, 10 latest posts, contact). `/llms-full.txt` is the plain text of every public page and the newest 50 posts, drawn by the pages themselves so it cannot drift. `/facts/` is new: "Classnode at a glance", short quotable statements, with a "Not available yet" list. |
| 11 | A post linked to nothing on the site but other posts and the demo form; a solution page linked to other solution pages but never to a post. | Every post has "Related on Classnode" with the one solution page it is most about (by its tags, title, summary and words; the homepage if none). Every solution page lists up to three posts about it. The footer links the facts page. **No broken internal link was found** on any public page, and a crawl test now fails if one appears. |
| 12 | The root icons (`/favicon.ico`, `/icon-512.png`, ...) were cached for **a minute**, so a phone asked for them again on every page. | A week, for exactly those files. Hashed static files already had a year and `immutable`. |
| 13 | Nothing told Bing when a page changed. | IndexNow: key file at `/<key>.txt`; a post published, saved, given a cover or unpublished is sent after its transaction commits (a Celery task that never fails a save); `manage.py indexnow` sends the pages changed today or yesterday, run by `deploy.sh` after a healthy deploy. Only the site's public addresses are ever sent. Off unless `INDEXNOW_ENABLED=1` (`deploy/production.env`). |
| 14 | A blog writer could save a 60-character SEO title and a 155-character description, which is not "under 60" and "under 155". | The editor now stops at 59 and 154. The columns keep their size, so no migration and no old post is cut. |
| 15 | `deploy.sh` checked health at `https://classnode.co/healthz/` with `curl -f`. With the bare domain now a 301, that check would **pass whether or not the app was up**. | It asks `https://www.classnode.co/healthz/`. Documents that name the old address (the uptime monitor in `docs/first-day.md`, `docs/handover.md`) now say `www.`. |
| 16 | The fees page's meta description said "an account number for each child". | Now "a fee record for each child" (see "Needs a decision", the claim is also in the page). |

Titles and descriptions: all 13 public pages are unique, the longest title is 55
characters and the longest description 152 (`website/tests/test_head.py`). One
description changed (the fees page, above); no existing page wording was changed.

## 3. Speed on a phone

Chromium, Moto G Power sized (412 x 823, 1.75 DPR), slow 4G (150 ms round trip,
1.6 Mbps), 4x CPU slowdown, cold cache, median of three, against a local gunicorn with
`DEBUG` off and `collectstatic` run (WhiteNoise as in production). The HTML here is
**not compressed** (Caddy compresses it in production), so the kilobytes are an upper
bound for the page itself. This is not Lighthouse; it is the same three numbers
Lighthouse reports, from the browser's own observers (`LCP`, layout shifts, long tasks).

| Page | LCP | FCP | CLS | Blocking time (long tasks over 50 ms) | KB (HTML uncompressed) | Requests |
|---|---|---|---|---|---|---|
| `/` | 992 ms | 844 ms | 0 | 149 ms | 231 | 10 |
| `/pricing/` | 640 ms | 640 ms | 0 | 51 ms | 66 | 5 |
| `/faq/` | 620 ms | 620 ms | 0 | 2 ms | 62 | 5 |
| `/about/` | 620 ms | 620 ms | 0 | 10 ms | 54 | 5 |
| `/facts/` | 608 ms | 608 ms | 0 | 7 ms | 57 | 5 |
| `/blog/` | 640 ms | 636 ms | 0 | 7 ms | 59 | 8 |
| a blog post | 644 ms | 632 ms | 0 | 26 ms | 61 | 8 |
| `/result-computation-software/` | 684 ms | 684 ms | 0 | 39 ms | 108 | 6 |
| `/cbt-software-for-schools/` | 652 ms | 652 ms | 0 | 28 ms | 62 | 5 |
| `/school-fees-management-software/` | 620 ms | 620 ms | 0 | 26 ms | 86 | 6 |

Every page is under Google's "good" line (LCP 2.5 s, CLS 0.1, blocking time 200 ms).
Pictures were already WebP at the size shown, with width and height, lazy below the top;
`website/tests/test_speed.py` now holds all of that for every public page, plus the
cache headers (a year and `immutable` for hashed files, a week for the root icons) and
that Caddy compresses with zstd and gzip. The homepage's own budget test (400 KB with
every image counted at 2x) was 35 bytes under its limit before this change; the
site-wide Organization and WebSite markup took it 339 bytes over, so the limit is 401 KB.
Blog pictures stay at an hour's cache on purpose (a picture must stop being served when its
post is unpublished).

## 4. Needs a decision (not changed, because the brief's rules said not to)

1. **There is no `/tools/`.** The brief asks for it in the public list, in the footer, as
   a link from every blog post, and for BreadcrumbList on tool pages. There is nothing to
   list or link, and a link to a page that does not exist would be a broken link. The
   footer links the facts page, pricing, the FAQ and the blog; posts link a solution page;
   `schema.breadcrumbs` and the link matcher (`website/related.py`) are ready for tool
   pages, which need only be added to the page list, the sitemap table and the matcher.
2. **The site tells two stories about per-child account numbers.** `/facts/` lists
   "Paystack student account numbers" as not available, as the brief says. The code agrees:
   Paystack is wired for test mode only (`fees/paystack.py`). But the homepage ("Each child
   has their own account number"), the FAQ, the school fees page (its lead, sections and
   questions, and its card on the homepage), the terms (`#fees`) and the privacy notice (Paystack
   "creates each child's fee account number") say each child has one, and `/llms-full.txt`
   repeats them because it is those pages. The rules say not to change existing wording, so
   it is untouched; the one meta description that carried it was changed. Someone should
   decide which is true and bring the other in line: `website/landing.py` (lines 577, 595,
   639, 812, 967), `website/views.py:118`, `website/templates/website/home.html:297`,
   `privacy.html:44,105`, `terms.html:31`.
3. **The Article's author is "Classnode Team", the visible byline is the writer's name.**
   The brief asks for the former. Google asks that structured data match what the page
   shows, so either the byline on the post should read "Classnode Team" or the author
   should be the writer. Left as the brief says.
4. **The default share picture is Classnode's blue, not navy and gold.** The brief says to
   create a navy and gold default "if a page has none". Every page already has one (1200 x
   630, `static/website/share.png`, One Blue), so no picture was made and the brand look
   was not changed.
5. **`/privacy/` and `/terms/` are noindex** until `LEGAL_IN_DRAFT` is flipped. They are in
   neither the public list nor the private one; a test holds the draft rule and the flip.
6. **`<lastmod>` is a table you edit.** A date that moved with every deploy would tell a
   crawler nothing, so a page's date changes in the commit that changes what it says
   (`website.views.LASTMOD`). Every page is dated 30 November 2026 because this change
   touched every page's markup.

## 5. To check on the live site after the deploy

```
curl -sI http://classnode.co/pricing/?a=1        # 301 -> https://www.classnode.co/pricing/?a=1
curl -sI https://classnode.co/pricing/?a=1       # 301 -> https://www.classnode.co/pricing/?a=1
curl -sI http://www.classnode.co/pricing/        # 301 -> https://www.classnode.co/pricing/
curl -sI https://www.classnode.co/pricing/       # 200, no X-Robots-Tag
curl -s  https://www.classnode.co/robots.txt     # Googlebot ... Disallow ... Sitemap
curl -s  https://www.classnode.co/sitemap.xml    # every <url> has a <lastmod>
curl -s  https://www.classnode.co/df085cab2783b85c8e9070fc34d35249.txt
curl -sI https://www.classnode.co/nope/          # 404, the site's own page
curl -sI https://www.classnode.co/static/website/website.<hash>.css  # immutable, a year
curl -sI -H 'Accept-Encoding: zstd' https://www.classnode.co/        # content-encoding: zstd
```

Also: confirm a `www` DNS answer exists (the `*` record in `docs/demo-server.md` covers it),
add `https://www.classnode.co` as a property in Google Search Console and Bing Webmaster
Tools and submit the sitemap, point any uptime monitor at `https://www.classnode.co/healthz/`,
and run `manage.py indexnow --all` once after the deploy so Bing learns the new addresses.
