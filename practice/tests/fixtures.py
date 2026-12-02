"""Questions for the practice's tests: live ones in a subject, and the site's set-up."""

from datetime import date

from practice.models import PracticeQuestion
from website.tests.test_homepage import PORTAL, SITE  # noqa: F401  (re-exported for the tests)
from website.tests.test_seo import SCHOOL, SchoolSetUp  # noqa: F401


def question(subject="biology", status=PracticeQuestion.Status.LIVE, n=1, **more):
    fields = {
        "subject": subject,
        "topic": "Cells",
        "stem": f"{subject} question {n}",
        "option_a": f"{subject} {n} first",
        "option_b": f"{subject} {n} second",
        "option_c": f"{subject} {n} third",
        "option_d": f"{subject} {n} fourth",
        "answer": "C",
        "explanation": f"Because of {n}.",
        "status": status,
    }
    if status == PracticeQuestion.Status.LIVE:
        fields.update(reviewer="Mrs Adeyemi", reviewed_on=date(2026, 11, 30))
    fields.update(more)
    return PracticeQuestion.objects.create(**fields)


def bank(subject="biology", live=50, draft=0, retired=0, start=1):
    """`live` live questions in `subject`, and as many drafts and retired ones as asked."""
    made = {"live": [], "draft": [], "retired": []}
    n = start
    for status, how_many in (("live", live), ("draft", draft), ("retired", retired)):
        for _ in range(how_many):
            made[status].append(question(subject, status=status, n=n))
            n += 1
    return made
