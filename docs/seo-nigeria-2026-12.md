# Technical SEO for two Nigerian phrases, 11 December 2026

Goal: `www.classnode.co` ranks for **school management software in Nigeria** (the
homepage) and **CBT software for secondary schools in Nigeria**
(`/cbt-software-for-schools/`). The rules held throughout: only live features are
claimed, no en or em dash in anything written, and every address is on
`https://www.classnode.co`.

The first step was to read what `main` already had and add only what was missing. The
live site could not be reached from the sandbox (the network allows package registries
only), so nothing here was fetched from `classnode.co`; the checks to run after the
deploy are at the end.

## 1. What main already had (not rebuilt)

| Area | Already there |
|---|---|
| Landing pages | Eight solution pages from one template (`website/landing.py`, `website/templates/website/landing.html`), among them the CBT page |
| JSON-LD | Organization, WebSite and SoftwareApplication on every page in one `@graph` (`website/schema.py`); FAQPage on the pages with questions, Article on posts, BreadcrumbList on posts, tools, CBT practice and the Ibadan pages |
| Crawling | `robots.txt` naming the AI crawlers, `/llms.txt`, `/llms-full.txt`, `/facts/`, IndexNow (`website/indexnow.py`, `manage.py indexnow` run by `deploy/deploy.sh`) |
| Noindex | Every host but the site's `noindex, nofollow` in a header and in the markup; `website/tests/test_indexing.py` fails if a public page gains noindex |
| About page | `/about/` already named Classnode Edtech Limited, RC 9926572, the founder, Lagos and `hello@classnode.co`, with a phone number only when `SITE_PHONE` is set |
| Speed | Self-hosted Hanken Grotesk (the 400 weight preloaded), WebP with sizes, a year-long immutable cache on hashed static files, budgets in `website/tests/test_speed.py` and per page |

## 2. What changed

### Indexing

- `/sitemap.xml` is now an **index** of three files: `/sitemap-pages.xml`,
  `/sitemap-blog.xml` and `/sitemap-tools.xml` (`website.views.sitemap_group`). Each
  address keeps the date from `LASTMOD` (a post's date is its last save by the Lagos
  clock), and `robots.txt` names the index and the three files.
- IndexNow is unchanged: it pings the pages whose `LASTMOD` moved, and the dates of
  every page whose words changed here were moved to 2026-12-11, so the next deploy
  sends them.
- New tests (`website/tests/test_nigeria_seo.py`): every address in every sitemap file
  is open to search engines (no header, no meta tag), with a control that a noindex page
  would fail; every public page is reachable within three clicks of the homepage and none
  is an orphan, with a control; a weight budget for every public page.
- Existing tests that read `/sitemap.xml` as one list now read the three files through
  `website/tests/sitemaps.py`.

### Homepage

- Title "School Management Software in Nigeria | Classnode".
- H1 "School management software in Nigeria".
- The first paragraph is a 45 word answer: what Classnode is, for whom and the price.
- Words, headings and markup only. The look is untouched, apart from two small
  rules in `static/website/website.css`: the H1 may use the full width on a phone so the
  longer headline does not push the first screen down, and the "Last updated" line.
- A "Last updated" month and year under the questions, from `LASTMOD`, the same date as
  the page's `dateModified`.

### /cbt-software-for-schools/

- Title "CBT Software for Secondary Schools in Nigeria | Classnode"; the H1 holds the phrase.
- About 2,150 words (the test holds 1,500 to 2,500) in ten sections: why a school runs its
  own CBT, answers saved when the network drops, exam slips and PINs, question banks the
  administrator cannot open, the test screen, scores sent into CA, what a computer room
  needs, how to run a school CBT in ten steps, a facts-only table "Classnode CBT vs
  standalone offline CBT software" (no competitor names) and what it costs.
- Three new screenshots of the Crestfield College (Demo) school, a demo school, in WebP,
  lazy below the fold, with width, height and alt text: exam slips, the question bank
  and the results sent into CA.
- Eight questions, each in the structured data word for word.
- Links to it, with the anchor "CBT software for secondary schools", from the homepage,
  the footer, the free CBT practice, the exam paper shuffler, the blog index and every post.

### Structured data

- Organization gains `identifier` "RC 9926572". `sameAs` takes the LinkedIn, YouTube,
  Google Business and SaaSHub addresses from settings and skips an empty one
  (`SITE_LINKEDIN_URL`, `SITE_YOUTUBE_URL`, `SITE_GOOGLE_BUSINESS_URL`, new
  `SITE_SAASHUB_URL`).
- BreadcrumbList on every inner page that is indexable (Home, then the page), added by
  `site_page()` when a page has none of its own.
- WebPage with `dateModified` on the homepage and the solution pages.
- SoftwareApplication was already on every page, with the offer of 1500 NGN per student
  per term and the first term free. No AggregateRating or Review anywhere, held by a test.

### Trust and freshness

- "Last updated" with the month and year on the homepage questions, the CBT page, pricing
  and the other solution pages, and on each blog post, from the same date as
  `dateModified`.
- `/llms.txt` and `/facts/` say both phrases in plain sentences
  ("Classnode is school management software in Nigeria", "Classnode CBT is CBT software
  for secondary schools in Nigeria").

## 3. Decisions and things not done

- **WAEC-style and UTME-style modes are not live in a school's CBT.** `docs/cbt.md` step 6
  is design only, so the CBT page does not claim them. One of its eight questions asks
  "Is there a UTME-style or a WAEC-style mode?" and answers "Not as a separate setting";
  `/facts/` lists it under what is not available. The free JAMB-style practice is live and is
  described as such. Say the word when the modes ship and the page can claim them.
- **No SaaSHub address was given**, so `SITE_SAASHUB_URL` is empty and nothing is
  written. Set it in `deploy/production.env` (a commented line is there) and it joins
  `sameAs` and `/llms.txt`.
- The Organization `url` is `https://www.classnode.co/` (with the trailing slash), the
  form every other address on the site takes.
- The homepage's page budget moved from 401 KB to 402 KB for the new answer, the Last
  updated line and the page's own structured data.

## 4. Lighthouse, mobile

Local run on `main` and on this branch: gunicorn with `DEBUG` off, plain HTTP, mobile
profile, the median of three runs. Best practices reads 74 on both because the run is not
over HTTPS; the live site is.

| Page | | Performance | Accessibility | Best practices | SEO | LCP | FCP | CLS | TBT | Weight |
|---|---|---|---|---|---|---|---|---|---|---|
| Homepage | before | 99 | 100 | 74 | 100 | 1.88 s | 1.21 s | 0 | 0 ms | 285 KB |
| Homepage | after | 100 | 100 | 74 | 100 | 1.20 s | 1.20 s | 0 | 0 ms | 286 KB |
| CBT page | before | 100 | 100 | 74 | 100 | 1.05 s | 1.05 s | 0 | 0 ms | 120 KB |
| CBT page | after | 100 | 100 | 74 | 100 | 1.05 s | 1.05 s | 0 | 0 ms | 151 KB |

The homepage's LCP fell from 1.88 s to 1.20 s. The headline and the answer paragraph
changed, so the largest paint is probably a different element; that was not isolated, and
the page is no lighter (285 KB and 286 KB). The CBT page is 31 KB heavier for its three
new pictures, which are lazy, and its score did not move.

## 5. Checks to run on the live site after the deploy

```bash
curl -s https://www.classnode.co/sitemap.xml | grep -c '<sitemap>'              # 3
curl -s https://www.classnode.co/robots.txt | grep -i '^Sitemap'                # four lines
curl -sI https://www.classnode.co/cbt-software-for-schools/ | grep -i x-robots  # nothing
curl -s https://www.classnode.co/ | grep -o '<title>[^<]*'
curl -s https://www.classnode.co/llms.txt | grep -i 'school management software in Nigeria'
```

Then fetch `/cbt-software-for-schools/` and `/` in Google's Rich Results Test and the
Search Console URL inspection, and ask for indexing of both.
