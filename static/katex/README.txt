KaTeX 0.19.1 with its mhchem extension, MIT License (LICENSE). From the npm package `katex`.

katex.min.mjs and mhchem.min.mjs are its dist/katex.min.js and dist/contrib/mhchem.min.js,
unchanged but for the name. katex.min.css is dist/katex-swap.min.css with the woff and ttf
fallbacks taken out, and fonts/ holds the woff2 files it names. Nothing else is edited.

Loaded only when a page draws a formula (web/maths.js, docs/maths.md).
