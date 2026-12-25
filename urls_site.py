"""What the **public site host** serves (`settings.SITE_HOST`, `www.` and the domain).

Classnode's own pages for a school that is not a customer yet, its solution
pages (`website.landing`), its Ibadan and Oyo State pages (`website.local`), its free tools and CBT practice (`practice`), its about and security page, its questions and answers, its facts page, privacy notice and terms, its blog, the sitemap that lists them,
`/llms.txt` and `/llms-full.txt` for AI search tools, IndexNow's key file, and nothing else: no API, no admin, no sign-in. The doors are linked from here and stay on
the portal, for the reason `urls_public.py` gives. Chosen by
`schools.middleware.PlatformTenantMiddleware`, which is the only thing that
routes a request here.

The blog is published posts only (`blog.views`); writing and reviewing them
happens on the portal's `/write/`, which is not routed here at all.
"""

from django.urls import path, re_path

from blog import views as blog
from practice import views as practice
from practice.subjects import SUBJECTS as PRACTICE_SUBJECTS
from schools.pwa import site_manifest
from website import indexnow
from website.llms import llms, llms_full
from website.tool_comments import comments
from website.tool_sheet import result_sheet
from website.tools import class_position_calculator, exam_paper_shuffler, tools
from website.views import about, cbt_centre_setup, faq, facts, homepage, landing, local_page, privacy, sitemap, sitemap_part, terms

urlpatterns = [
    path("", homepage, name="site-home"),
    path("pricing/", landing, name="site-pricing"),
    path("faq/", faq, name="site-faq"),
    path("about/", about, name="site-about"),
    path("facts/", facts, name="site-facts"),
    path("privacy/", privacy, name="site-privacy"),
    path("terms/", terms, name="site-terms"),
    path("blog/", blog.index, name="site-blog"),
    # The free tools (`website.tools`): a list, and the class position and grade calculator.
    path("tools/", tools, name="site-tools"),
    path("tools/class-position-calculator/", class_position_calculator, name="site-tool-class-position"),
    path("tools/exam-paper-shuffler/", exam_paper_shuffler, name="site-tool-exam-paper-shuffler"),
    path("tools/school-result-sheet-template/", result_sheet, name="site-tool-result-sheet"),
    path("tools/report-sheet-comments/", comments, name="site-tool-comments"),
    # The free JAMB-style CBT practice (`practice`, `docs/cbt-practice.md`): the choice, the
    # full mock, a page per subject, and the two routes the test calls.
    path("tools/cbt-practice/", practice.home, name="site-cbt-practice"),
    path("tools/cbt-practice/mock/", practice.mock, name="site-cbt-practice-mock"),
    path("tools/cbt-practice/paper/", practice.paper, name="site-cbt-practice-paper"),
    path("tools/cbt-practice/count/", practice.count, name="site-cbt-practice-count"),
    re_path(r"^tools/cbt-practice/pictures/(?P<key>[0-9a-f]{32})\.webp$", practice.picture, name="site-cbt-practice-picture"),
    re_path(
        r"^tools/cbt-practice/pictures/(?P<key>[0-9a-f]{32})-small\.webp$", practice.picture_small,
        name="site-cbt-practice-picture-small",
    ),
    *(path(s.path.lstrip("/"), practice.subject_page, name=s.route) for s in PRACTICE_SUBJECTS),
    # The solution pages (`website.landing`): one view and one template, a
    # page for each thing a school searches for. The pricing page above is one.
    path("result-computation-software/", landing, name="site-result-computation"),
    path("cbt-software-for-schools/", landing, name="site-cbt"),
    path("school-result-checker/", landing, name="site-school-result-checker"),
    path("school-fees-management-software/", landing, name="site-fees"),
    path("school-website-design/", landing, name="site-school-website"),
    path("school-management-software-lagos/", landing, name="site-lagos"),
    path("excel-vs-school-software/", landing, name="site-excel-vs-software"),
    # The school office's (`website.landing_office`) and the whole school's (`website.landing_school`).
    path("school-accounting-software/", landing, name="site-accounting"),
    path("school-admission-software/", landing, name="site-admissions"),
    path("school-timetable-software/", landing, name="site-timetable"),
    path("school-attendance-software/", landing, name="site-attendance"),
    path("student-id-card-maker/", landing, name="site-id-cards"),
    path("school-management-app/", landing, name="site-app"),
    path("nursery-primary-school-management-software/", landing, name="site-nursery-primary"),
    path("best-school-management-software-nigeria/", landing, name="site-best-software"),
    # CBT centre setup (`website.cbt_centre`): the page and its quote form.
    path("cbt-centre-setup/", cbt_centre_setup, name="site-cbt-centre"),
    # The Ibadan and Oyo State pages (`website.local`): a hub and three under it,
    # one view and one template.
    path("ibadan/", local_page, name="site-ibadan"),
    path("ibadan/cbt-software-for-schools/", local_page, name="site-ibadan-cbt"),
    path("ibadan/result-computation-software/", local_page, name="site-ibadan-results"),
    path("ibadan/school-website-design/", local_page, name="site-ibadan-website"),
    path("blog/page/<int:page>/", blog.index, name="blog-page"),
    re_path(r"^blog/images/(?P<key>[0-9a-f]{32})\.webp$", blog.image, name="blog-image"),
    re_path(r"^blog/images/(?P<key>[0-9a-f]{32})-small\.webp$", blog.image_small, name="blog-image-small"),
    path("blog/<slug:slug>/", blog.post, name="blog-post"),
    # Classnode's manifest, which the shared head names on every host (`schools.pwa`).
    path("site.webmanifest", site_manifest, name="site-manifest"),
    # `/robots.txt` points here; `website.crawlers` answers it on every host.
    path("sitemap.xml", sitemap, name="site-sitemap"),
    # The three files it lists: the pages, the blog and the free tools.
    path("sitemap-pages.xml", sitemap_part, {"group": "pages"}, name="site-sitemap-pages"),
    path("sitemap-blog.xml", sitemap_part, {"group": "blog"}, name="site-sitemap-blog"),
    path("sitemap-tools.xml", sitemap_part, {"group": "tools"}, name="site-sitemap-tools"),
    # For AI search tools: a plain Markdown summary of the site (`website.llms`).
    path("llms.txt", llms, name="site-llms"),
    path("llms-full.txt", llms_full, name="site-llms-full"),
    # IndexNow's key file, at the key's own name (`website.indexnow`).
    path(indexnow.key_path().lstrip("/"), indexnow.key_file, name="site-indexnow-key"),
]

#: The site's own 404, with the links a lost reader wants (`website.views.not_found`).
handler404 = "website.views.not_found"
