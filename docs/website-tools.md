# Free tools on classnode.co

`/tools/` lists them: the **class position and grade calculator**,
`/tools/class-position-calculator/`, which this file is about, and the free JAMB-style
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
- **Positions** are competition ranking on exact totals, with `=` for a tie:
  89, 89, 89 is 3rd=, 3rd=, 3rd=, and the next is 6th. Ordinals: 1st, 2nd, 3rd,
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
through `blog.views.FREE_TOOLS`, because a post's words live in the database.
