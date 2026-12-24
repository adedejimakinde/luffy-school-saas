"""Report sheet comments a teacher can copy: `/tools/report-sheet-comments/`.

Plain text in plain lists, so the page is whole with no script; `static/website/comments-app.js` adds
a Copy button to each line. Every comment is written here, fits the line on a report card
(`LONGEST`), says nothing about a boy or a girl, and is one a parent could read aloud.
"""

from django.templatetags.static import static
from django.views.decorators.http import require_http_methods

from . import schema
from .crawlers import site_url

PATH = "/tools/report-sheet-comments/"
NAME = "Report Sheet Comments"
TITLE = "100 Report Sheet Comments for Teachers | Classnode"
DESCRIPTION = (
    "Report sheet comments for class teachers, principals and head teachers, from excellent to weak, with nursery and "
    "primary. Copy one, free. Classnode."
)

#: The page's one script.
MODULES = ("website/comments-app.js",)

#: A comment has to fit the line it is written on.
LONGEST = 60

#: (part's id, its heading, its groups), each group a heading and its comments.
PARTS = (
    ("class-teacher", "Class teacher's comments, by result", (
        ("Excellent result, 75% and above", (
            "An excellent result. Keep up the same effort.",
            "Works hard, finishes well and helps others.",
            "A careful and thoughtful student. Very well done.",
            "First class work in almost every subject.",
            "Reads widely, and it shows. Excellent.",
            "Sets a high standard for the class.",
            "Ready for harder work next term.",
            "Top marks, and still humble. Well done.",
        )),
        ("Very good result, 65% to 74%", (
            "A very good result. The top is within reach.",
            "Consistent in every subject. Well done.",
            "Very good work. Aim for one grade higher.",
            "Listens well and works steadily. A pleasure to teach.",
            "Strong in the sciences. Give English the same time.",
            "Very good. A little more revision will make it excellent.",
            "Hard-working and neat. Keep it up.",
            "Good answers in class, and better ones on paper.",
        )),
        ("Good result, 50% to 64%", (
            "A good result. Steady work will make it better.",
            "Good, with room to grow in Mathematics.",
            "Works well when settled. Read every evening.",
            "A sound effort that can become a strong one.",
            "Good in class. Practise more past questions.",
            "Has the ability. More reading at home will help.",
            "Good progress. Finish every assignment next term.",
            "Understands the work. Check your answers before submitting.",
        )),
        ("Fair result, 40% to 49%", (
            "A fair result. Extra lessons will help.",
            "Tries, and needs more practice in the core subjects.",
            "Can do better with daily reading.",
            "Passed, but below what this student can do.",
            "Ask questions when a topic is not clear.",
            "Take full notes and revise them each week.",
            "Improvement is possible with help at home.",
            "Fair. Concentrate on English and Mathematics first.",
        )),
        ("Weak result, below 40%", (
            "A difficult term. Please see the class teacher.",
            "Needs help in most subjects. Let us plan it together.",
            "Did not understand this term's work. Extra lessons advised.",
            "Missing school affected this result. Come every day.",
            "Not a true picture of this student. Start afresh next term.",
            "Go over the main topics during the holiday.",
            "Needs close attention at home and in school.",
            "Low scores, but willing to learn. We will help.",
        )),
        ("Better than last term", (
            "Much better than last term. Well done.",
            "Real progress. Do not slow down.",
            "The extra reading is showing. Keep going.",
            "Moved up in several subjects. Very pleasing.",
            "Growing in confidence, and in marks.",
            "The best result so far. Aim higher.",
        )),
        ("Lower than last term", (
            "Lower than last term. Find out why, and start early.",
            "This is not your usual standard. Come back stronger.",
            "Slipped in the exams. Revise sooner next term.",
            "Less play and more reading will bring it back.",
            "The ability is still there. The effort must return.",
            "A drop this term. Please call the school to discuss it.",
        )),
    )),
    ("conduct", "Comments on conduct", (
        ("Quiet or shy", (
            "Quiet and well behaved. Speak up more in class.",
            "Works well alone. Try working with others too.",
            "Polite and gentle. Ask when you are not sure.",
            "Knows the answers. Raise your hand more often.",
        )),
        ("Talks in class, or is easily distracted", (
            "Bright, but talks during lessons. Listen more.",
            "Full of energy. Give it to classwork first.",
            "Does very well when attentive.",
            "Choose a front seat, and friends who study.",
            "Finish one task before starting another.",
        )),
        ("Late, or often absent", (
            "Often late. Please help this child arrive before assembly.",
            "Missed many days this term, and the marks show it.",
            "Good work when present. Come every day.",
            "Regular attendance will raise these scores.",
        )),
        ("Kind, helpful or a leader", (
            "Kind to others, and trusted by teachers.",
            "Leads by example.",
            "Helps classmates without being asked.",
            "Honest and dependable. A credit to the school.",
            "Took a prefect's duty seriously. Well done.",
        )),
    )),
    ("principal", "Principal's and head teacher's comments", (
        ("A strong result", (
            "An excellent result. The school is proud of you.",
            "Outstanding. Keep the same discipline.",
            "A very good term. Aim for the top three.",
            "Well done. Keep your place, and help a friend.",
        )),
        ("A fair result", (
            "A good result. More can be done.",
            "Satisfactory. Work harder in the sciences.",
            "A fair term. Read daily and you will rise.",
            "Good effort. I expect a better position next term.",
        )),
        ("A weak result", (
            "This result must improve. Parents, please see me.",
            "Below the pass mark. Extra lessons are needed.",
            "Do not be discouraged. Work with your teachers.",
            "We will support you next term. Begin early.",
        )),
        ("Third term", (
            "Promoted to JSS 3. Congratulations.",
            "Promoted on trial. Work harder next session.",
            "Promoted. Start the new session early.",
            "Advised to repeat the class, for a stronger base.",
            "Promoted to SS 1. Choose your subjects with care.",
        )),
    )),
    ("primary", "Nursery and primary school comments", (
        ("Nursery", (
            "Settles quickly, and enjoys rhymes and songs.",
            "Knows letters and their sounds. Read together at night.",
            "Counts to fifty without help. Well done.",
            "Holds a pencil well. Practise writing the name.",
            "Plays kindly and shares toys.",
            "Learning to sit and listen. Be patient.",
        )),
        ("Primary", (
            "Reads aloud with confidence.",
            "Neat handwriting and tidy books.",
            "Knows the times tables up to 12.",
            "Needs help with spelling. Ten words a week will do it.",
            "Loves science and asks why. Answer every question.",
            "Homework is always done. Thank you to the parents.",
            "Read together for fifteen minutes each night.",
            "A happy and hard-working pupil.",
        )),
    )),
)

COMMENTS = [line for _, _, groups in PARTS for _, lines in groups for line in lines]

ADVICE = (
    "<b>Begin with something true and good.</b> Every child has done something well, even if it is only coming to school each day.",
    "<b>Name one thing to do next.</b> \u201cRead for twenty minutes each night\u201d helps a parent. \u201cWork harder\u201d does not.",
    "<b>Match the marks.</b> A comment that says excellent beside 48% makes a parent doubt both.",
    "<b>Write to the child you know.</b> Change one word of a comment and it stops sounding copied.",
    "<b>Leave out what a child would be ashamed to read.</b> The card is read aloud at home, and kept for years.",
)

#: A hard remark, and the same thing said so it can be used.
INSTEAD = (
    ("Lazy and unserious.", "Can do much better with steady work at home."),
    ("Very dull.", "Finds new topics hard. Extra lessons will help."),
    ("A noise maker.", "Full of energy. Give it to classwork first."),
    ("Always absent.", "Missed 14 days. Please help this child attend daily."),
    ("Poor result.", "A difficult term. Start with English and Mathematics."),
)

FAQ = [
    ("What is a good comment for a report sheet?",
     "One that says something the child did well and one thing to do next, in a line. For example: a good result, more "
     "practice in Mathematics will make it better."),
    ("What does a principal write on a report card?",
     "One short line about the whole term: praise, a clear target, or a request to see the parents. The class teacher's "
     "comment carries the detail."),
    ("How long should a report card comment be?",
     f"One line, or about ten words. Every comment on this page is under {LONGEST} characters, so it fits the space on most "
     "report sheets."),
    ("How do I comment on a weak result without hurting the child?",
     "Say what happened and what will help, not what the child is. Write that it was a difficult term and extra lessons "
     "are advised, and leave out words such as lazy or dull."),
    ("Can I use the same comment for several students?",
     "You can, but parents compare cards. Change one word, or name the subject, and each card reads as its own."),
]

TRAIL = [("Home", "/"), ("Free tools", "/tools/"), (NAME, PATH)]


@require_http_methods(["GET", "HEAD"])
def comments(request):
    """The page."""
    from django.utils.safestring import mark_safe

    from .views import LASTMOD, site_page, updated

    site = site_url()
    return site_page(
        request,
        "website/tools/comments.html",
        {
            "nav_tools": True,
            "stylesheets": ["website/landing.css", "website/sheets.css"],
            "app_script": static(MODULES[0]),
            "count": len(COMMENTS),
            "parts": PARTS,
            "advice": [mark_safe(line) for line in ADVICE],
            "instead": INSTEAD,
            "faq": FAQ,
            "updated": updated("site-tool-comments"),
            "modified": LASTMOD["site-tool-comments"],
            "nodes": [schema.faq_page(FAQ), schema.breadcrumbs(site, TRAIL)],
        },
    )
