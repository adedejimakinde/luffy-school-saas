# Maths, science formulas and units in questions

CBT questions show maths, chemistry and units as a textbook prints them, drawn with
[KaTeX](https://katex.org) and its chemistry extension, `mhchem`. The question is stored
as it was typed; only the page draws it.

## Writing it

| to show | type |
|---|---|
| maths in a line | `\(x^2 + y^2\)` |
| maths on its own line | `\[s = ut + \tfrac{1}{2}at^2\]` |
| a fraction | `\(\frac{3}{4}\)` |
| powers and subscripts | `\(10^{-3}\)`, `\(v_0\)` |
| roots | `\(\sqrt{2}\)`, `\(\sqrt[3]{27}\)` |
| chemistry | `\(\ce{2H2 + O2 -> 2H2O}\)`, `\(\ce{SO4^2-}\)` |
| units | `\(9.8\,\mathrm{m\,s^{-2}}\)` |

**`$` is never a delimiter**, so a price or an amount in naira or dollars is left as it is.

## Where it is drawn

Stems, options, explanations: the free practice (`/tools/cbt-practice/`), the school's exam
page (`/sit/`), the test, results, scores and choose-questions pages, the question bank,
and the admin's import preview and question page. Picture descriptions are text for a
screen reader and are not drawn.

## How

- `static/web/maths.js` is on the page and small. `mathsHtml()` gives text with no formula
  back escaped; at the first formula it fetches KaTeX and `static/web/maths-draw.mjs`,
  which splits the text at the delimiters, escapes everything outside them, and hands what
  is inside to KaTeX with `trust: false` (no links, pictures, classes, ids or HTML from
  question text).
- **A formula that cannot be drawn is shown as it was typed**, never blank and never in
  red, and said in the browser's console. A command KaTeX will not trust counts.
- **Accessible**: KaTeX's MathML is kept in the page for screen readers.
- **On a narrow screen** a long formula scrolls sideways inside its own box; the page does
  not (`static/web/maths.css`).
- **Loaded only when needed.** A page that shows questions names the files in a `<meta
  name="maths-assets">` (`templates/design/maths.html`); the first formula drawn fetches
  them. A page with no maths fetches nothing more, and no page's weight changes.
- **Offline.** The practice and `/sit/` fetch KaTeX and the fonts the paper's formulas use
  before the first question shows, and `/sit/`'s service worker keeps them all for a reload
  with no network.

## The files

`static/katex/` holds KaTeX 0.19.1 from its npm package, served by the site itself, with no
CDN: `katex.min.mjs` and `mhchem.min.mjs` (the package's `dist/katex.min.js` and
`dist/contrib/mhchem.min.js`, renamed), `katex.min.css` (`dist/katex-swap.min.css` with the
WOFF and TTF fallbacks taken out), the WOFF2 fonts and the licence. To update, replace
them from a newer package the same way (`static/katex/README.txt`).

## The admin's check

The import preview draws every row. A formula that will not draw, or a delimiter with no
partner, is listed as a problem by row and column, and Import (or Update) stays off. The
check is made in the browser, by the same KaTeX the candidate's page uses; the import is
not offered until it has run.

## Tests

`tests/js/maths.test.js` (`npm test`) draws with the KaTeX the site serves.
`practice/tests/test_update_questions.py` covers the update and the export.
`tests/ui/cbt_practice.test.js` (`npm run screens`) shows a paper with maths at 320px with
text at 130%.
