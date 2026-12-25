# Free tools on classnode.co

`/tools/` lists them: the **result sheets in Excel**, `/tools/school-result-sheet-template/`, and the
**report sheet comments**, `/tools/report-sheet-comments/` (both in "Two things to take away", at the
end), the **class position and grade calculator**,
`/tools/class-position-calculator/`, the **exam paper shuffler**,
`/tools/exam-paper-shuffler/` (its own section at the end), and the free JAMB-style
**CBT practice**, `/tools/cbt-practice/`, which `docs/cbt-practice.md` is about. Public, no sign in, on the site host only
(`website/tools.py`, `urls_site.py`). Each page's title and description are in
`website.views._PAGES`, so the sitemap and `/llms.txt` list them with the rest.
The calculator's title is the owner's own wording and is 75 characters, where the
other pages keep to 60: `website.tools.CALCULATOR_TITLE_MAX` and the tests that name it.

## Privacy: the promise, and what holds it

**The file and the scores never leave the browser.** They are never sent, never
logged and never stored, and no analytics reads the table (the site has none). The
page says so, above the tool and in the FAQ. What keeps it true:

- The server has two GET routes for these pages and takes no upload (`test_tools.py`:
  a POST is a 405). The page has no `<form>`, no `action` and no `ping`.
- No module of the tool names `fetch`, `XMLHttpRequest`, `sendBeacon`, `WebSocket`,
  `localStorage`, `sessionStorage`, `indexedDB`, `caches` or `document.cookie`
  (`NothingLeavesTheBrowserTests`).
- `tests/ui/class_position.test.js` runs pasted scores and each kind of file in a real
  browser and records every request: only GETs of this host's own page and files,
  no query, no body, no name or score in an address or header, and nothing in
  storage, cookies, databases or caches afterwards.
- **Start again** empties the fields and the tables and drops the rows held in memory.

## The code

`static/website/tools/`, plain ES modules with no build step and no package.

| module | what it is | loaded |
|---|---|---|
| `calc.js` | the sums: scores in millionths so totals are exact, ranking, grades, ordinals, results, the sheet and the text to copy | with the page |
| `parse.js` | CSV (quotes, comma or semicolon) and pasted text (tabs, commas, "Name 18 17 52") | with the page |
| `table.js` | the header row, each column's role, one subject or several, JSS or SSS | with the page |
| `app.js` | the three steps | with the page (an external module, so no inline script) |
| `open-file-app.js` | a small zip reader (`DecompressionStream('deflate-raw')`), the .xlsx reader (shared and inline strings, several sheets) and the .docx reader (largest table, else the lines) | when an .xlsx or .docx is chosen |
| `download-xlsx-app.js` | a real .xlsx, written as a stored zip | when Download Excel is pressed |
| `open-pdf-app.js` and `pdfjs/` | rows from text positions, using self-hosted pdf.js 6.5.438 (Apache 2.0) | when a PDF is chosen |
| `download-pdf-app.js` | an A4 PDF in the standard Helvetica fonts, header row repeated on each page | when Download PDF is pressed |

The last four are **entry points of their own**, fetched with `import()` from addresses
the template puts on `#cp-tool` (`data-*`), so they are not in the import map and the
page does not ask for them. That is the line the speed budget draws: the page with
everything it asks for before it can be used is under 170 KB
(`TheSpeedBudgetTests`); pdf.js is about 1.8 MB and is held to the same rule
(`test_pdf_js_is_big_and_that_is_why_it_must_not_count`). `tests/test_pages.py` lists
each as a page of its own and `NATIVE_SELECTS` keeps the portal's picker off this one.

**No inline script.** The page adds one external module, the import map and the
structured data (neither runs code). The site itself sends no Content-Security-Policy
on classnode.co and its base template has an inline module for the sticky header,
so this page needs nothing a stricter policy would refuse beyond that.

## What the sums do

- **Total** is the sum of the Score columns, or the Total given column when there are
  no Score columns. A Total column beside Score columns is ignored.
- **Blank, ABS, absent, a dash, N/A or nil is missing, never zero.** The student is
  *Incomplete*: no total, no position, no grade, listed last. Text that is not a
  number is treated the same and counted in the note. `0` is a score.
- **Positions** are ranked on exact totals, with `=` for a tie. "After a tie" chooses what
  follows 3rd=, 3rd=, 3rd=: 6th ("Next position is skipped", the default) or 4th ("Next
  position follows on", what Classnode itself starts a school with). The page, the print
  and the PDF say which rule was used. Ordinals: 1st, 2nd, 3rd,
  11th, 12th, 13th, 21st, 22nd.
- **Several subjects** adds an Average and grades on it, compared exactly (209 over
  3 is 69.67, a B). **One subject** grades the total.
- **Grades.** JSS: A 70 and above, B 60, C 50, D 45, E 40, F below 40. SSS (WAEC):
  A1 75, B2 70, B3 65, C4 60, C5 55, C6 50, D7 45, E8 40, F9 below 40. SSS is guessed
  only from "SSS" or "SS 1/2/3" (never inside "JSS") in the file name, sheet name,
  title rows or headers. The page tells teachers to check them against their school's scale.
- **Summary.** Students, top total, class average (the mean of the totals, or of the
  averages for several subjects), and the number incomplete, or the number of shared
  positions when none is.
- **Rows named Total, Average, Highest** and so on are left out, with a note.

## Download PDF

Written by hand in the browser (`download-pdf-app.js`), not by a library: Helvetica and
Helvetica-Bold from the PDF standard set, widths from their metrics. Those fonts have no
dot-below or tone-mark letters, so accents are dropped on the PDF only
(Ọlámidé Adéyẹmí is Olamide Adeyemi there). The Excel file, the copied text and the
screen keep the name exactly. A sheet of more than eight columns turns landscape.

## Tests

- `tests/js/tools_calc.test.js`, `tools_table.test.js`, `tools_files.test.js`
  (`npm test`): the sums, header and role guessing, CSV and paste, ties, blanks,
  JSS and SSS, every grade boundary, the average, the three fixtures
  (`tests/fixtures/tools/`, rebuilt by `make_fixtures.py`), and both downloads read back.
- `website/tests/test_tools.py`: the pages, head, structured data, sitemap, llms.txt,
  words, privacy, accessibility, and the budget.
- `tests/ui/class_position.test.js` (`npm run screens`): the whole flow at 320, 360 and
  390 wide and at 130% text, and that nothing is sent.

The blog post `/blog/calculate-class-positions-nigerian-report-card/` links here
through `blog.views.FREE_TOOLS`, because a post's words live in the database. The block is drawn after the
post's opening paragraph, with a short answer under it. The post's search title and description were set by
`blog/migrations/0003`.

## Exam paper shuffler

`/tools/exam-paper-shuffler/`: paste or upload objective questions (.docx or .txt), check them, and get 2 to 4
versions (Type A to D) as A4 papers with an answer key for each type and a combined marking sheet, as PDF, print
or Word. It shares the calculator's page layout, privacy wording, file reader and `tools.css`, and runs wholly in
the browser: the same rules and the same tests as above hold (`website/tests/test_shuffler.py`,
`NothingLeavesTheBrowserTests`). The calculator's own rules moved to `calculator.css` so this page does not carry
them; the shuffler's are in `shuffler.css`.

`static/website/tools/shuffler/`:

| module | what it is | loaded |
|---|---|---|
| `parse.js` | questions from text: numbers (`1.` `1)` `Q1`), options (`A.` `(a)` `a)` `A)`, on lines or in one line), answers (`Answer: B`, `Ans: B`, `*B. 60`), the problems checker, editing a question | with the page |
| `app.js` | steps 1 and 2: paste, upload, sample, the preview cards and the answer drop-down | with the page |
| `sample-app.js` | the ten JSS 2 Mathematics sample questions | when Try sample questions is pressed |
| `options-app.js` | the seeded shuffle and step 3's screen (fixed options, keep in place, paper code, previews, marking sheet) | when Continue is pressed |
| `output-app.js` | the A4 layout, the PDF writer and the print renderer | when a PDF or print is asked for |
| `docx-app.js` | a Word file, written as a stored zip with the calculator's zip writer | when Download as Word is pressed |

`open-file-app.js` reads .docx for both tools; `readDocxLines` gives the shuffler its lines, with Word's automatic
list numbers written out (from `numbering.xml` and the paragraph styles) and a private mark where a picture or an
equation sits. The on-demand modules are `import()`ed from `data-*` addresses on `#sp-tool` and are not in the page's
import map, so they do not count towards the 170 KB budget (`TheSpeedBudgetTests`); the page is about 168 KB with
everything it asks for.

**Rules the shuffle keeps.** The seed is the paper code, so the same questions, options and code give the same
papers (FNV-1a into mulberry32; best of 40 tries to keep questions from landing in the same place in every type).
"All of the above", "None of the above", "Both A and B", "A and C" and the like never move. An option that names
others by letter freezes the order of that question's options. "Keep in place" pins a question's number. The answer
key is computed from the original option text after the shuffle, never from a letter, and the tests check it on
many random papers. A missing answer is never guessed: the question is an error until the teacher picks one, and
Continue is blocked until none is left.

**Differences between the outputs.** The PDF uses the standard Helvetica fonts, so signs outside WinAnsi (for
example a square root or pi) are written in words and the page says so. The Word file has the page number in its
footer but no "Turn over", because Word cannot know where its own pages end. **Pictures are not copied.** The
preview and the page after the papers name the questions that had a picture, with the number each has in every
type, so the teacher can add them by hand.

**CBT export.** There is no "Download for Classnode CBT" button, because the CBT cannot import questions from a file
today (`docs/cbt.md`, "Left for later"). Add it when an import exists.

Tests: `tests/js/shuffler_parse.test.js`, `shuffler_shuffle.test.js`, `shuffler_files.test.js` (the two sample
.docx files, with and without a picture, made by `tests/fixtures/tools/make_fixtures.py`, and the PDF and Word
files read back), `website/tests/test_shuffler.py`, and `tests/ui/exam_paper_shuffler.test.js` (the whole flow at
320, 360 and 390 wide and at 130% text, and that no request carries a question).

## Two things to take away

Both are for the searches a teacher makes before a school looks for software ("school result sheet in Excel", "how
to calculate position in Excel", "report sheet comments"), and both are useful to somebody who never buys anything.

**The result sheets in Excel**, `/tools/school-result-sheet-template/` (`website/tool_sheet.py`): three files, for JSS,
SSS and primary, each with a class list, twelve subject sheets, a broadsheet and a report card that prints one child at
a time, for a class of up to 50. The page says how to use them and prints the formulas for somebody who would rather
build their own; every formula on it was worked out in a spreadsheet first.

- **The files are made, not drawn by hand**: `scripts/result_sheet.py` writes all three into
  `static/website/tools/templates/`. A file it has just written has no figures worked out in it, and a phone that only
  shows a file would show none: open and save each once in LibreOffice, or run it through a recalculation, before
  committing it. `website/tests/test_result_sheet.py` compares the committed files with the script, cell by cell.
- **The sums are Classnode's own rules**: a paper that is not marked is a blank and never nought, a child with a paper
  still to come has no average and no position, a subject a child does not offer is left out, ties share a place and the
  school chooses what follows. The JSS and SSS scales are the calculator's. A school types its own scale, of up to nine
  grades, and its own marks for each paper.
- **Nothing in them can surprise a school**: no macro, no password (the formulas are locked, and Review, Unprotect Sheet
  opens them), no link to another file, and only functions that Excel 2007, LibreOffice and Google Sheets share.
- `python scripts/result_sheet.py --demo sheet.xlsx` fills one in for a made-up class; `scripts/landing_shots.py` cuts the
  page's picture from its broadsheet.

**The report sheet comments**, `/tools/report-sheet-comments/` (`website/tool_comments.py`): a hundred short comments by
result, by conduct, for the principal and for nursery and primary, then how to write one. They are plain text in the page.
`static/website/comments-app.js` shows a Copy button beside each, and without it the page is whole. Each comment is under 60
characters, so it fits the line on a report card, says nothing about a boy or a girl, and uses none of the hard words the
page asks a teacher to leave out (`website/tests/test_report_comments.py`, `tests/js/report_comments.test.js`).
