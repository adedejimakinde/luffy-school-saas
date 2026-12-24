"""The structured data (JSON-LD) every public page gives search engines and AI tools.

One `<script type="application/ld+json">` per page, written once in
`website/base.html` from `graph()`: the same two nodes on every page, who
publishes the site (`organization`) and the site itself (`website`), then
whatever the page adds (`site_page(..., {"nodes": [...]})`).

- **Every page**: Organization (name, legal name, address in Lagos, email, phone,
  logo, and the LinkedIn page, the Google Business Profile and the YouTube channel
  as `sameAs`), WebSite, and SoftwareApplication with the offer: the first term
  free, then the price per student, per term (`software_application`).
- **The Ibadan and Oyo pages** (`website.local`): WebPage, BreadcrumbList and, on
  the three child pages, Service (`webpage`, `breadcrumbs`, `service`).
- **The questions** (`/faq/`, the homepage and each solution page): FAQPage, from
  the same list the page draws (`faq_page`).
- **A blog post**: Article, and BreadcrumbList (`article`, `breadcrumbs`). Tool
  pages would use the same `breadcrumbs`.

**Nothing about Classnode is rated or reviewed.** No Review, no AggregateRating,
no street address: there is no public office, and no review exists that we could
stand behind. `website/tests/test_schema.py` reads every page type and refuses
them.
"""

import json

from django.conf import settings
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe

from . import price
from .contact import contact
from .crawlers import site_url

#: The logo search engines are given, a 512 x 512 PNG of the header's mark at
#: a fixed address on the site (`WHITENOISE_ROOT` in settings.py), never a
#: hashed static name that moves when the file is collected again.
LOGO = "/icon-512.png"

#: The company's names. `name` is what people call it; `legalName` is the
#: registered company (RC 9926572).
NAME = "Classnode"
LEGAL_NAME = "Classnode Edtech Limited"
#: The company's registration number, as the Organization's `identifier`.
REGISTRATION = "RC 9926572"

#: Who is credited with a blog post's Article when it has no writer with a name:
#: the team, as an Organization. A post with a named writer credits that Person,
#: as its byline does.
ARTICLE_AUTHOR = "Classnode Team"

#: The language every page is written in, which `<html lang>` says too.
LANGUAGE = "en-NG"


def logo(site):
    """The Organization's `logo`, at `site`'s address."""
    return {"@type": "ImageObject", "url": site + LOGO, "width": 512, "height": 512}


def json_ld(data):
    """`data` as JSON safe to put inside a `<script>` element."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return mark_safe(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def organization_id(site):
    return f"{site}/#organization"


def organization(site):
    """Who publishes the site.

    The town and country, and no street: there is no public office to send
    anyone to. The phone line is named only when a deployment sets one
    (`settings.SITE_PHONE`), and the LinkedIn page and the Google Business Profile
    (`sameAs`) only when each is an `https://` address (`settings.SITE_LINKEDIN_URL`, `SITE_YOUTUBE_URL`,
    `SITE_SAASHUB_URL`, `SITE_GOOGLE_BUSINESS_URL`); nothing is made up.
    """
    details = contact()
    node = {
        "@type": "Organization",
        "@id": organization_id(site),
        "name": NAME,
        "legalName": LEGAL_NAME,
        "alternateName": ["Classnode Nigeria", "Classnode Edtech"],
        "identifier": REGISTRATION,
        "url": f"{site}/",
        "logo": logo(site),
        "email": price.CONTACT_EMAIL,
        "areaServed": {"@type": "Country", "name": "Nigeria"},
    }
    if details["location"]:
        node["address"] = {
            "@type": "PostalAddress",
            "addressLocality": details["location"].split(",")[0].strip(),
            "addressCountry": "NG",
        }
    if settings.SITE_PHONE:
        node["telephone"] = settings.SITE_PHONE
    profiles = [
        url for url in (details["linkedin"], details["google"], details["youtube"], details["saashub"]) if url
    ]
    if profiles:
        node["sameAs"] = profiles
    return node


def website(site):
    """The site itself. No SearchAction: the site has no search box."""
    return {
        "@type": "WebSite",
        "@id": f"{site}/#website",
        "name": NAME,
        "url": f"{site}/",
        "inLanguage": LANGUAGE,
        "publisher": {"@id": organization_id(site)},
    }


def software_application(site):
    """The product and its price: the first term free, then the price per student, per term."""
    return {
        "@type": "SoftwareApplication",
        "@id": software_id(site),
        "name": NAME,
        "url": f"{site}/",
        "applicationCategory": "EducationalApplication",
        "operatingSystem": "Web",
        "inLanguage": LANGUAGE,
        "description": "School management software for secondary schools across Nigeria: "
                       "results and report cards, fees and registers in one place. "
                       + price.sentences(),
        "publisher": {"@id": organization_id(site)},
        "areaServed": {"@type": "Country", "name": "Nigeria"},
        "offers": [
            {
                "@type": "Offer",
                "name": "First term",
                "price": "0",
                "priceCurrency": "NGN",
                "description": "The first term is free. No setup fee.",
            },
            *(
                {
                    "@type": "Offer",
                    "name": f"Every term after the first, {section['name'].lower()}",
                    "price": str(section["amount"]),
                    "priceCurrency": "NGN",
                    "description": f"{section['figure']} per {section['one']}, per term. No setup fee.",
                    "url": f"{site}/pricing/",
                    "availability": "https://schema.org/InStock",
                    "priceSpecification": {
                        "@type": "UnitPriceSpecification",
                        "price": str(section["amount"]),
                        "priceCurrency": "NGN",
                        "unitText": f"per {section['one']}, per term",
                        "referenceQuantity": {
                            "@type": "QuantitativeValue", "value": 1, "unitText": f"{section['one']} per term",
                        },
                    },
                }
                for section in price.sections()
            ),
        ],
    }


def faq_page(faq):
    """FAQPage for `faq`, a list of (question, answer in HTML)."""
    return {
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": question,
                "acceptedAnswer": {"@type": "Answer", "text": strip_tags(answer)},
            }
            for question, answer in faq
        ],
    }


def breadcrumbs(site, trail):
    """BreadcrumbList for `trail`, a list of (name, path) from the homepage down.

    Every step is a real address on the site; the last is the page itself.
    """
    return {
        "@type": "BreadcrumbList",
        "@id": f"{site}{trail[-1][1]}#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": position, "name": name, "item": site + path}
            for position, (name, path) in enumerate(trail, start=1)
        ],
    }


def article(site, *, post, canonical, image):
    """Article for a published blog post.

    `image` is the post's cover, or the site's default share image when it has
    none, so the Article always has one. The author is the writer, as a Person, the
    name the page's byline shows; a post with no writer's name is by the team
    (`ARTICLE_AUTHOR`, an Organization). The publisher is always Classnode.
    """
    writer = (getattr(post.author, "full_name", "") or "").strip() if post.author_id else ""
    author = (
        {"@type": "Person", "name": writer}
        if writer
        else {"@type": "Organization", "name": ARTICLE_AUTHOR, "url": f"{site}/about/"}
    )
    published = post.first_published_at or post.published_at
    return {
        "@type": "Article",
        "@id": f"{canonical}#article",
        "headline": post.title[:110],
        "description": post.page_description,
        "image": [image],
        "datePublished": published.isoformat(),
        "dateModified": max(post.updated_at, post.published_at).isoformat(),
        "inLanguage": LANGUAGE,
        "author": author,
        "publisher": {
            "@type": "Organization",
            "@id": organization_id(site),
            "name": NAME,
            "legalName": LEGAL_NAME,
            "logo": logo(site),
        },
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
        "keywords": ", ".join(post.tags),
    }


def software_id(site):
    return f"{site}/#software"


def webpage(site, *, path, name, description, published, modified, breadcrumb=None):
    """WebPage for one page: its address, words, dates, and what it is part of and about.

    `published` and `modified` are ISO dates (`2026-12-06`); `modified` is the date the
    page prints as "Last updated", so the two cannot differ. `about` is the product
    (`software_application`, which every page carries) and `isPartOf` the site.
    """
    url = site + path
    node = {
        "@type": "WebPage",
        "@id": f"{url}#webpage",
        "url": url,
        "name": name,
        "description": description,
        "inLanguage": LANGUAGE,
        "datePublished": published,
        "dateModified": modified,
        "isPartOf": {"@id": f"{site}/#website"},
        "about": {"@id": software_id(site)},
        "publisher": {"@id": organization_id(site)},
    }
    if breadcrumb:
        node["breadcrumb"] = {"@id": f"{url}#breadcrumb"}
    return node


def service(site, *, path, name, service_type, description, cities=(), regions=()):
    """Service for a page that offers one thing in named places, by Classnode Edtech Limited.

    `cities` are `City` names and `regions` `AdministrativeArea` names; Nigeria, the
    `Country`, is always last. No street address anywhere: there is no public office.
    """
    return {
        "@type": "Service",
        "@id": f"{site}{path}#service",
        "name": name,
        "serviceType": service_type,
        "description": description,
        "url": site + path,
        "provider": {
            "@type": "Organization",
            "@id": organization_id(site),
            "name": NAME,
            "legalName": LEGAL_NAME,
        },
        "areaServed": [
            *({"@type": "City", "name": city} for city in cities),
            *({"@type": "AdministrativeArea", "name": region} for region in regions),
            {"@type": "Country", "name": "Nigeria"},
        ],
        "offers": {
            "@type": "Offer",
            "price": str(settings.PRICE_PER_STUDENT_NAIRA),
            "priceCurrency": "NGN",
            "description": price.sentence(),
            "url": f"{site}/pricing/",
        },
    }


def graph(site=None, nodes=()):
    """The page's whole JSON-LD: Organization, WebSite and SoftwareApplication, then `nodes`, as safe text.

    The three are on every page, once each: who publishes the site, the site, and the
    product with its price, which a page's WebPage is `about`.
    """
    site = site or site_url()
    return json_ld({
        "@context": "https://schema.org",
        "@graph": [organization(site), website(site), software_application(site), *nodes],
    })


__all__ = [
    "ARTICLE_AUTHOR", "LANGUAGE", "LEGAL_NAME", "LOGO", "NAME",
    "article", "breadcrumbs", "faq_page", "graph", "json_ld", "logo", "organization",
    "organization_id", "service", "software_application", "software_id", "webpage", "website",
]
