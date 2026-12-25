# The public site: www.classnode.co

Classnode's own homepage, for a school that is not a customer yet. It lives on
`www.` under the platform domain (`SITE_HOST`, which is `www.` plus
`PLATFORM_DOMAIN` unless set), and the bare domain and plain HTTP are sent to
`https://www.` and the same path and query in one hop (Caddy, and
`website/crawlers.py` for any that reach the app). `/privacy/`, `/terms/`,
`/faq/`, `/facts/`, `/about/`, `/pricing/` and the solution pages, the blog
(`/blog/`, its posts and their pictures: `docs/blog.md`), `/sitemap.xml`,
`/llms.txt`, `/llms-full.txt` and IndexNow's key file are on it too, and nothing
else is. The November 2026 audit and what it changed: `docs/seo-audit-2026-11.md`.

Every absolute address the site writes (canonical links, `og:url`, JSON-LD `url` and
`@id`, the sitemap's `<loc>`s, robots.txt's `Sitemap:` line, `/llms.txt`) is built from
one setting, `CANONICAL_ORIGIN` (`https://` plus `SITE_HOST`, so `https://www.classnode.co`),
through `website.crawlers.site_url()`; never from the request's Host header. The site's
host is answered before any `Domain` lookup (`schools/middleware.py`), so a `Domain` row
left on the bare domain cannot make `www.` serve the portal. Held by
`website/tests/test_canonical_origin.py`, under the production hostnames.

Running it locally under `PLATFORM_DOMAIN=classnode.test` (the demo, the screens job,
the screenshot scripts) the site's host is `www.classnode.test` and `http://classnode.test`
redirects to it, which no browser test can follow over plain HTTP. Set
`SITE_HOST=classnode.test` as well to open it at the bare test domain; the screens job
does (`.github/workflows/tests.yml`).

## Where it answers, and where it does not

- **Not a `Domain` row and not a school.** A row for the site's domain would make
  it the portal, with the admin and both sign-in doors on it.
  `schools.middleware.PlatformTenantMiddleware` (django-tenants' own middleware,
  plus this one host) sends it to `urls_site.py`, which routes the homepage and
  nothing else. Every other host is resolved exactly as before, and an unknown
  one is still a 404.
- **The doors stay on the portal.** "Staff sign in" and "Parent sign in" link to
  `//app.<domain>/staff-sign-in/` and `/sign-in/` (`schools.hosts.portal_host()`).
- `/healthz/` answers here as on every host: it is answered before any of this.
- **Deploying it needs nothing new.** The apex A record and the certificate
  already cover the bare domain (`docs/demo-server.md`) and `www.` falls under
  the wildcard certificate (`www` is a name no school can take); `migrate_schemas`
  adds the one table. django-tenants takes `www.` off a host before it looks it
  up, so `PlatformTenantMiddleware` compares the site's host the same way, and
  the bare domain never gets that far: `website/crawlers.py` has already sent it
  to `www.`.

## The privacy notice and the terms

`website/templates/website/privacy.html` and `terms.html`, both drawn inside
`legal.html`: the homepage's header and footer, one reading column, and a
contents list at the top that matches the sections in order.

- **Plain words for a parent**: short sentences (a test refuses one past 30
  words), and the same writing rules as the homepage.
- **The school is the controller and Classnode is the processor**, said in
  those words near the top of the privacy notice. Classnode is the controller
  only for demo bookings and its own security records.
- **The NDPA basics, one section each**: what is collected, why, the legal
  basis, where it is stored, who it is shared with (the school, the email
  provider, Termii, Paystack, and the hosts), how long it is kept, children's
  data and consent through the school, rights, complaints, contact.
- **Every legal claim carries a visible `TODO: lawyer`**, and every fact still
  to be filled in (RC number, registered address, server location, email provider,
  periods, dates, invoicing) a `TODO` of its own. Nothing here is legal advice
  until the lawyer has been through it.
- The facts stated are the system's own: the VPS host (any Ubuntu 24.04 VPS, Contabo or similar), Backblaze B2 backups kept up
  to 12 months, Sentry (EU) with personal data removed, Termii for SMS,
  Paystack, payments that are reversed and never edited, one schema per school.

## The demo request form

`website.DemoRequest`, in the public schema (the school has no schema yet).
A plain form post, CSRF-checked, that works with no script.

- **Saved first, then emailed** to the demo inbox, `DEMO_REQUEST_INBOX`
  (`hello@` the platform's domain unless set: hello@classnode.co in production), and to every active platform staff login
  with an email address (`website/notify.py`), after the row commits. A send that fails
  is logged and the row stays: the admin (on the portal) lists every request,
  read only.
- **Honeypot**: a field named `website`, off screen and out of the tab order. A
  post that fills it is answered exactly like a real one and nothing is saved
  or sent.
- **Rate limit**: `DEMO_REQUESTS_PER_HOUR` (5) per network address, counted
  from the saved rows, so it holds across worker processes. The address is
  `accounts.throttling.client_address()`'s. Over the limit is a 429.
- The two refusals (a field missing or wrong, too many requests) each show one
  plain sentence above the form (`.refused`). Neither makes a claim.

## The page

Eight sections in order: the hero, four benefits (the first of them the
report sheet), how it works, the price beside the demo form, the solutions
(eight cards, for the first eight solution pages below), six questions, a final call
to action, and the footer.

- **Only the hero has an eyebrow** (its small blue line over the headline); no
  other section has one. **Headlines are not all centred**: the benefits'
  headline, "How it works" and the questions start at the left
  (`.section-head-start`), the questions' headline beside the list on a desk;
  each benefit's heading sits beside its picture; the price and the final band
  stay centred. **No word sits alone on a line**: every heading, question and
  short line (the notes under the hero and the sheet, the price's line, the
  final band's) is balanced, longer copy wraps "pretty", and no heading has a
  `<br>`. Tests hold all three (`loneWords` measures it at every width).
- **Sizes** (the owner's rules, fintech sizes rather than a template's, held
  by `the homepage's sizes` in the browser at 360 x 800, 375 x 812 and 1280 x
  800; the viewport is `width=device-width, initial-scale=1`): section
  headlines at most 24px at 360px, 24 to 28px on a phone and 32 to 40px on a
  desk (`h2` is `clamp(24px, 14.4px + 2.4vw, 40px)`), other headings at most
  28px and 40px (`h3` 20px at 360px); the hero headline at most 30px at 360px,
  30 to 36px on a phone and 48 to 56px on a desk (`clamp(30px, 18px + 3.33vw,
  56px)`), line height 1.1; body copy 15 to 16px
  on a phone and 16 to 17px on a desk (`--copy-lg`, the lead and the larger
  copy, is 16px and 17px from 768px; `--copy-note`, the notes under the hero,
  the slider and the sheet and the form's labels, 15px and 16px); small
  labels 13 to 14px (`--label-sm`, 13px); buttons 44 to 48px tall with 15 to
  16px words and 8 to 10px corners, the hero's two 44px tall and side by side
  on a phone from 360px, stacked below it; sections 56px top and bottom on a
  phone and 104px from 768px, the benefit rows 64px and 88px; cards 20px in on
  a phone and 24px from 640px (`--card-pad`) and 14px round, the benefit
  rows' icon tiles 36px on a phone and 56px from 640px, each step's number
  28px on its title's line on a phone; photos 16px round; content at most 1160px
  wide; two font weights (400 and 700) in every section and no long centred
  paragraph. On a 375 x 812 phone the first screen holds the headline, its
  subline, the main buttons and the top of the screens; the hero
  is tighter below 640px to make the room. Not held to them: the price figure
  (64px, a figure rather than a heading), the slider's own controls and its
  address bar (the slider is kept as it is), the drawings' own paddings (the
  report sheet, the roles, the register phone and the floating cards are
  pictures of the product) and the footer (its text is 13 to 14px, its own spec).
  Measured at 360px before this pass: the hero 33px, section headlines 28px,
  body 16px, buttons 48px and full width, cards and steps 24px in, the step
  number 44px above its title, benefit tiles 56px.
- **The slider's register screen gives the slider no height** on a desk
  (`contain: size` on `.slide-phone`): it takes the height of the other
  screens. Before, its picture had none until it loaded, a second after the
  page, and the slider stood twice as tall until then, pushing the desk's
  headline below the fold and then snapping back. Its phone is exactly as tall
  as the screens (one grid row, `minmax(0, 1fr)`): it was sized by its image's
  `sizes` and ran past the slider, over the caption at 768px.
- **From 768px the hero is two columns**, the words at the left and the
  picture at the right, even columns to 1024px and 5 to 7 from there. From
  640px the screens start below the principal's shoulders, so no frame covers
  her face; no frame covers a word of the page (the headline, the lead, the
  buttons, the price line or the slider's controls); and the
  "Fees collected" card shows on every screen at every width, clear of her
  face, the screen and every word. `heroEverywhere` holds it on every screen
  at 320, 360, 375, 414, 640, 768, 900, 1024, 1280 and 1920px.
- **On a phone (below 640px) every screen is a phone screen in the register's
  phone frame**, one size (`min(250px, 72%)` wide, the shape of a 390 x 844
  phone), at the left, and no screen has the browser frame; from 640px the
  desk keeps its frames. The screens start 38% of the column down, below the
  principal's shoulders, so her face is never under the phone, and the
  "Fees collected" card shows on every screen, to the left of her and above
  the phone, clear of her face and of every word on the screen. `heroOnAPhone` in `tests/ui/screens.test.js` holds all
  of it on every screen at 320, 375 and 414px.

- **The words say what the product does and promise no outcome we cannot
  show.** Kept as the owner gave them: the price (the first term free, then ₦1,500 per student, per term,
  no setup fee; changed from ₦2,500 on 26 October 2026; the page is for secondary schools and gives their
  price alone, and nursery and primary's is on the pricing page), the call-back time (**two working days**) and the contact
  address (hello@classnode.co). The footer is calm, and the same on every page: the logo
  with one line under it (School management for secondary schools across Nigeria.),
  five groups of links (Product; every solution page in the three groups of
  `website.landing.FOOTER`; Sign in), a thin rule, and one bottom line: the legal line, the only
  place the company is named (© 2026 Classnode Edtech Limited · RC 9926572),
  and beside it the FAQ, Privacy, Terms and the contacts in small text. No
  address; the registered address waits for the lawyer. On a phone it stacks at the left:
  a group's links run inline and wrap, each 44px tall, and the whole is 874px tall at 360
  (`tests/ui/screens.test.js` holds it to that). From 1000px the groups stand beside the logo,
  a link to a line, in columns as wide as their longest link, and the bottom line is a single line.
  `website/tests/test_homepage.py` holds the page to that copy and to the
  writing rules: no en or em dash, no exclamation mark, no sentence starting
  "Imagine", none of the banned words, and **no question mark outside the six
  questions** (native `<details>`, each one ending in its question mark).
- **No invented proof.** No testimonial, school logo or customer count. A
  `<section class="proof" hidden>` is kept for real quotes and logos, each with
  the school's written permission, and is empty until then.
- **TODO notes** on the privacy notice and the terms are drawn only when `SHOW_LEGAL_TODOS` is on (off by
  default; on with `DJANGO_DEBUG=1` and in the legal tests). Every open one is listed in `docs/handover.md`.
  The two pages are public like the rest: search engines may index them, and neither says to a reader that
  it is waiting for a lawyer (the owner's decisions, 25 December 2026). `website.views.LEGAL_IN_DRAFT` hides
  both again if that is ever wanted. Each prints the date it was last changed. **The privacy notice names
  what the product records**: a feature that keeps something new about a person adds its line there in the
  same change. `website/tests/test_legal.py` holds all of it, and that no page the site serves has "TODO"
  in it.
- **The header is sticky.** It stays at the top while the page scrolls and
  takes its own 72px in the flow (`--head`), in the top band's colour, so the
  band runs on under it and it never covers the page: the hero's and a legal
  title's padding stop below it, and `scroll-padding-top` keeps a link to a
  section (`/#features`, a legal contents list) and the pinned report sheet
  clear of it. Once the page has scrolled the bar turns white and gains a hairline and a soft shadow
  (`is-scrolled`, set by the one inline script, outside the block a page
  overrides). On a phone the bar is the logo and the menu button, as ever;
  "Book a demo" is in the menu, the same small card at the right that opens
  from the button (a popover, no animation), now hung from the sticky bar. On a phone on its side
  its links stand three across, so all nine are on the screen at once, and on a screen shorter
  still it scrolls inside itself: "Book a demo", the last of them, can always be reached.
  From 1024px the nav carries the button. The bar's background is solid, the
  band's colour, so nothing shows through it. `tests/ui/screens.test.js` (`siteHeader`)
  holds all of it at every width.
- **One Blue, with more of it** (`docs/design.md`): the top band (the header
  and the hero, or a legal page's title) is light, the 5% wash of One Blue
  (the owner's choice of three, 12 October 2026), with ink headings, One Blue
  for the headline's last words ("all in one place."), the eyebrow, the
  buttons and the product's frames, and a faint One Blue glow behind the
  screens, under the photo so it is never a halo. The photo sits in a frame:
  20px round, a 1px white edge, a soft blue shadow and the faintest blue on the
  whiteboard along its top edge, gone before her hair begins; nothing touches
  her face or skin;
  the four benefit rows alternate white and a 5% wash of blue; "How it works"
  sits on One Blue with white step cards; the price is white on a blue band;
  the final band is One Blue again and the footer the deepest blue. Words on
  every blue are 4.5:1 or better, worked out from the tokens by a test. Icon
  tiles are One Blue, teal, amber or coral, white icons on each (5:1 or
  better), and those three accents are used for nothing else.
- **The hero's and the tour's screens are real screens of a demo school**: the showcase,
  `manage.py load_demo --showcase` (`schools/showcase.py`), Crestfield Demo
  College, 612 students, ₦48.6m of ₦71.2m collected, seven classes checked and
  waiting on the principal, about 94% in each day, on the Ogun State template.
  Four screens, each at a desk's shape and a phone's: the principal's home, the
  strong student's Ogun State report sheet, the register on a teacher's phone
  (in a phone frame, not the browser frame), and the bursar's fee collection.
  `scripts/site_shots.mjs` takes them **on a weekday** (a weekend home says
  there are no registers on a weekend) and `scripts/site_shots.py` cuts them
  into `static/website/shots/`. Each screen's description names the school as
  a demo (the line under the slider that said so was taken out by the owner,
  12 October 2026). They were taken with the
  clock at Thursday 15 October 2026 (`SHOTS_NOW` in the script's header says
  how), so every screen names the day one way, "Thu 15 Oct", the register's
  date included (`dayText` in `static/register/states.js`, no longer ISO). The
  showcase's logins are a title and a surname ("Mr Oyelaran"), so each
  avatar's letters are the greeted name's: MO beside "Good morning, Mr
  Oyelaran", where "Mr Segun Oyelaran" drew MS. The desk's home still prints
  the day in full in its own header ("Thursday 15 October"). The school has one
  code, CFC: admission numbers `CFC/001` and the learner ID `CFC-2013-0001`.
  The term declares its 61 school days (`set_school_days`), so the report
  sheet's "Times school opened" is a number, never a dash. The home's
  attendance tile prints no change line when the day matches the week before
  it to a tenth of a point ("0 pts" read as a figure).
- **The floating cards carry the screens' own figures** (₦48.6m, 93.8% today,
  a ₦120,700 payment), never rounder ones; a test counts them. A card's figure
  counts up from 0 only once some of it is on screen; until then it shows its
  real figure, so none ever sits at 0.0%.
  Retaking the screens is a reason to check them: 93.8% was a Thursday's.
- **The report sheet** is the first benefit, in place of the small report
  card it replaced: a large Ogun State sheet beside "Report cards that add up
  by themselves", in HTML (a real table, read by its caption). It is Sunrise
  Demo Academy's (`seed_demo`, the development demo, not the showcase): Tolu
  Adeyemi, SUN/019, JSS 1B, first term 2026/2027, the school's three subjects
  and the class teacher's and principal's remarks every JSS 1B card carries.
  The line under its words says Sunrise is a demo school. **The marks are
  made-up demo figures** on the Ogun split (CA 30, exam 70), not Sunrise's
  database (Sunrise prints the Standard card). Each row adds up and the
  summary is the rows' sum (221 of 300, 73.67%); a test holds the sums. **No
  grade**: the Ogun sheet Classnode prints (`static/card/ogun.js`) has no
  grade column, so the drawing has none either. Its summary does print the
  class position when the school prints positions ("4th of 45"), so the
  drawing's summary carries one, "2nd of 10", stamped in. The words beside it
  say the sheet is the one the Ministry asks for: the printed sheet carries the
  ministry's name, and what OGSERA asks a school for is its own spreadsheet
  (`results/ogsera.py`), so the homepage no longer names OGSERA for the sheet.
- **The photos** are three the owner supplied, cut to their spaces as WebP
  under 60 KB each, with their sizes set: a principal at her desk (the hero), a
  bursar at a laptop (fees) and a teacher with a phone (the register). No photo
  shows a child's face. Their sources and licences are recorded below.
- **Drawings** are inline SVG: the Classnode mark grown into a network of
  nodes and lines behind the hero's picture (under 5 KB, inside the picture's
  column above its foot, so never behind a word), a still copy
  of it either side of the final band on a desk, and the product parts the
  benefit rows draw in CSS (the report sheet, the register, the roles), each
  read by its description.
- **Motion**, all of it inside `prefers-reduced-motion: no-preference`:
  - the hero's screen is one still picture of the dashboard and does not move;
  - the tour, below the hero (`#tour`): five phone screens (Results, Fees,
    Registers, CBT, School website), one named tab each, in an iPhone frame
    (the frame is in the picture, `static/website/shots/tour-*.webp`) with a
    headline and a line of words beside it, or below it on a phone. A gold line
    (3px) fills under the current tab over 3 seconds and the tour moves on,
    looping. A tab, an arrow key (roving tabindex, `tablist`/`tab`/`tabpanel`)
    or a swipe (native scroll-snap) stops it for the visit, hover or a touch
    holds it, and it waits while the section is off screen or the tab is
    hidden. There are no dots and no play button. Only the first picture loads
    with the page. The line is the script's, not CSS: under reduced motion the
    script does not run it, the tour stays on the first screen, and tabs still
    work. Without the script the tabs are hidden and the five screens are a row
    to swipe;
  - the network: lines draw in once, then the nodes breathe;
  - the floating cards drift 5px up and down, each on its own 4.4 to 5.8
    second loop; the dot grids drift one tile, slowly;
  - sections fade and rise as they scroll in (CSS scroll-driven animation,
    staggered across a row; a browser without it shows them finished);
  - the report sheet fills in on its own scroll timeline: per subject the CA
    and the exam are written in, then the weighted average counts up to their
    sum on a lit pad, larger and in One Blue (a registered `--n`, drawn by a
    counter over the figure in the markup): the longest step, the moment the
    section is for; then the marks obtained, the percentage, the class
    position stamped in, and the two remarks. On a desk at least 900px wide and 920px tall (the sheet, with its Affective and
    Psychomotor block, is about 830px) the sheet is
    pinned while the page scrolls 160vh past it; elsewhere it fills as it rises
    up the screen. Every step ends on the still sheet (the stamp at -4deg), so
    under reduced motion, or in a browser without scroll timelines
    (`@supports (animation-timeline: view())`), it is drawn complete and not
    pinned;
  - the Affective and Psychomotor block under the marks is drawn complete and
    not scroll-written: the Ogun sheet's six lines for each, ticked in the
    column of a made-up 1 to 5 rating, with the sheet's key;
  - the cards' figures count up once as they come into view.
- **One script, inline**: closing the phone menu on every page (and opening it on an iPhone too
  old for popovers), plus the
  tour (under 3 KB) and the counting figures (under 1 KB) on the homepage.
  No library and nothing from another host.
- **Weight**: a phone fetches about 360 KB uncompressed with every image
  counted at 2x, the deferred screens and the lazy photos too (under the
  401 KB budget a test holds), and less over the wire.

## The marketing pages: their look and their drawings

Every public page but the homepage: the solution pages, Ibadan, the CBT centre, the tools
and the practice tests, the questions, the facts, About, the blog, the legal pages and the
404 (December 2026). The homepage keeps its own look, above, and its own sheet.

- **Which sheet is where.** `website.css` is what every public page stands on: the sizes,
  the header, the buttons, the questions, the last band, the footer. `home.css` is the
  homepage's alone. Every other page has the class `mk` on its `<body>`
  (`website/base.html`, block `body_class`) and loads `marketing.css` (the look) and
  `art.css` (the drawings); its view adds the sheets of its kind through `stylesheets`:
  `landing.css` (the solution and Ibadan pages, About, a blog post), `reader.css` (the pages
  that are mostly read), `cost.css` (pricing), `local.css` (Ibadan), `tools.css` and a tool's
  own, `sheets.css` (the result sheet and the comments), `blog/blog.css`, `practice/practice.css`.
  The CBT centre is drawn by `centre.css` alone.
- **The footer**, on the homepage too, lists every solution page in three groups, "Results and
  tests", "School office" and "Your school" (`website.landing.FOOTER`), with pricing under Product.
  The homepage had only the eight its cards name until 24 December 2026, when the founder asked for
  all of them. Its cards are still the first eight.
- **The look.** Light blue (`--sky`) and white, One Blue for the words' links and the main
  buttons, and `--bright`, the same blue brighter, for the line that runs through the
  drawings, the numbered steps, the ticks and the arrows. No navy ground, no gold, one font at
  two weights, five sizes. Words start at the left. No label sits over a heading, a tag is a
  word and not a pill, and only a sequence is numbered. A section's heading and its words
  share the row, or its words stand beside a drawing or a screen.
- **The drawings** (`website/templates/website/parts/art/`, one inline SVG each, classes and
  no colours) are drawn by `scripts/site_art.py`: change a shape there and run
  `python scripts/site_art.py`. A solution page opens on Classnode's own mark, very large and
  pale, with three things from a school standing on its points and the bright line between
  them, each doing its job when the line reaches it. The Lagos, Ibadan and About pages open
  on the place instead, and every page ends on a school compound. A figure in a drawing is
  made up and adds up: averages and positions are worked out in the script by the product's
  own rules, never typed. The outline of Oyo State is from `@svg-maps/nigeria` (CC BY 4.0;
  the credit is in the file).
- **The words.** The look takes no words from a page. The phrase a page is searched for ("For
  Nigerian secondary schools", "Ibadan and Oyo State", "Free tool for teachers") used to stand
  as a small label over the heading; it is now in a line under the words or the buttons (a solution
  page's is its `audience`, since some are for a primary school too), and
  every product picture that a drawing took the place of is further down the page. The words
  inside a drawing are for looking at: `data-nosnippet` on it keeps them out of what Google
  shows under a page's title. Changing the look again means comparing titles, headings, words,
  links, pictures and structured data before and after, page by page.
- **Motion.** A drawing rests finished: under reduced motion, with no script, on paper. The
  first screen's starts with the page (`play`, from the server); the one script on the page
  empties each of the others while it is off screen and plays it when it comes on, three times
  at most, and then leaves it finished. The steps' line reaches a step as it is read, a
  desk screen moves across a phone so all of it is read, and the numbered screens on the
  Ibadan pages move to the part being read. A section does not fade up because it was
  scrolled to. All of it is inside `prefers-reduced-motion: no-preference`.
- **Every phone, either way up.** From a folding phone's outer screen (280px) to the largest iPhone
  on its side (956px) and the tablets, no page is wider than the screen, no word is cut, a field's
  words are 16px (an iPhone zooms in on a smaller one and stays there), and what a thumb presses is
  44px tall. `tests/ui/site_phones.test.js` opens every public page at 20 of those sizes. What runs
  to the edge of the screen stops there (`max(0px, …)` in `landing.css`): `overflow-x` on the body
  hides what sticks out, but a phone still zooms the whole page out to make room for it.
- **Older phones.** An iPhone before iOS 16.2 (a 7 or an SE never gets there) and a Chrome before
  111 cannot mix a colour, so a drawing filled with one is black. The page's script gives them
  `old-phones.css`, each mix worked out, and `website/tests/test_phones.py` says what to write there
  when a mix changes. An iPhone before iOS 17 (an 8 or an X never gets there) has no popovers, so
  the script opens the menu itself. No script the public pages load has a pattern that looks
  behind (`(?<!`), which an iPhone before iOS 16.4 cannot read: it would not run the script at all.
- **Safari** can stop an animation a hair before its end, so a mark that appears all at once is a
  keyframe at 98% and not `steps(1)`, which would leave it out for good (`art.css`, `art-type`).
- **Speed.** On the solution, Ibadan and About pages a section further down is not laid out until
  the reader is near it (`content-visibility`, in `landing.css`), so what is drawn below costs
  the first screen nothing. Such a section draws nothing outside itself: a shadow at its foot
  needs its room inside (`.lp-part` in `local.css`). It is off for a reader who asked for less
  motion and on paper, so a page is whole in a print and in the browser suites' pictures: a
  suite opens its pages with `reducedMotion: "reduce"`.
- **Held by** `website/tests/test_look.py`: the homepage's sheet on the homepage alone, one
  drawing playing from the server on each page, no id twice on a page, every drawing equal to
  what the script draws, described, inline and in the design's colours, nothing moving for a
  reader who asked for less, and words on white and on the sky at 4.5:1 or better.

## The solution pages

Sixteen pages, one for each thing a school searches for, each with its main
search phrase in its title (first, 60 characters or fewer), its one h1 and its
first lines. No two pages are for the same search, so none competes with another:

| address | main search phrase |
| --- | --- |
| `/result-computation-software/` | school result management software |
| `/cbt-software-for-schools/` | CBT software for secondary schools in Nigeria |
| `/school-result-checker/` | school result checker |
| `/pricing/` | school management software price in Nigeria |
| `/school-fees-management-software/` | school fees management system |
| `/school-website-design/` | school website design in Nigeria |
| `/school-management-software-lagos/` | school management software in Lagos |
| `/excel-vs-school-software/` | Excel result template vs school software |
| `/school-accounting-software/` | school accounting software |
| `/school-admission-software/` | school admission software |
| `/school-timetable-software/` | school timetable software |
| `/school-attendance-software/` | school attendance software |
| `/student-id-card-maker/` | student ID card maker |
| `/school-management-app/` | school management app |
| `/nursery-primary-school-management-software/` | nursery and primary school management software |
| `/best-school-management-software-nigeria/` | best school management software in Nigeria |

"School management software in Nigeria" itself is the homepage's. The phrases are
what people in Nigeria type (Google's own suggestions, 24 December 2026), matched
to a page that already had some standing in Search Console where there was one: an
address never changes, only its words. The free tools take the searches a teacher
makes before a school buys: result sheets in Excel, positions, report sheet
comments (`docs/website-tools.md`).

- **One template, one list.** A page is its words (`website/solution.py` says what
  a page and a section are): title, description, h1, lead, sections, questions and
  related pages. The first eight are written in `website/landing.py`, the school
  office's in `website/landing_office.py`, and the app, nursery and primary and the
  buyer's guide in `website/landing_school.py`; `website.landing.LANDINGS` is all of
  them. `website/templates/website/landing.html` draws them, and
  `website.views.landing` is the one view. `/pricing/` is one of them, with the
  price card and the feature groups (`website.features`) drawn before its
  sections. A page added to the list is added to `urls_site.py`,
  `website.views.LASTMOD`, `website.landing.SOLUTIONS` and `FOOTER` too, and to
  `website/related.py` so the blog's posts can link it.
- **The buyer's guide names other companies**, so it is held to more than the rest
  (`website/landing_school.py`, and `TheGuideTests`). Its first words say that we
  make Classnode, it ranks nobody, it says that ours is not the cheapest and what we
  do not have, and all it says of another product is its published price, whether
  that plan lists CBT, and what it gives free, in `SURVEY`. Each price was read on
  the company's own website on the day in `CHECKED`, which the page prints. **To
  bring it up to date** (each term, or when a company writes to us): open every
  address in `SURVEY`, change what has changed, move `CHECKED` and the page's
  `LASTMOD`, run `python scripts/site_art.py` (the drawing is of the same prices),
  and read the two sentences that give the range, here and on `/pricing/`; a test
  fails if they disagree with the table. A company that takes its price down comes
  out of the table. Nothing is linked to them, and nothing is quoted from them.
- **What it does not do is on the page.** Each of the newer pages has a short part
  that says so (no payroll, no fingerprint machine, no exam timetable, no nursery
  report card). A school that finds out before the demo costs nobody a term, and a
  buyer who reads it believes the rest.
- **The pricing page's two prices, tables and calculator.** The price card sets the two side by
  side: ₦1,500 per student in secondary, ₦400 per pupil in nursery and primary. "What Classnode
  costs for your school" sits between it and "Everything in the price", with a table for each (100,
  200, 300, 500 and, in secondary, 1,000): the cost per term, for the first session (the first
  term is free, so 2 paid terms) and for every session after (3 terms). The rows
  are computed in `website.price.sections()` from the two settings, never
  typed, and the FAQ answers for 300 students and 200 pupils and the SoftwareApplication offers
  (price, `NGN`, per student or per pupil per term) read the same settings. The calculator before
  the tables (`static/website/cost-app.js`, tested in `tests/js/cost.test.js`) has a field for each, a number
  typed or slid, each carrying its own price, and adds the two for a school that runs both. It
  is `hidden` until the script runs, so without JavaScript the tables are the
  page. Its styles are `static/website/cost.css`, loaded on this page alone. Under 640px each
  row is three short lines.
- **"Everything in the price"** is the whole feature list, in its groups. From 700px it is two
  to a line on one grid, so the hairlines run straight across, and in a group with an odd number the
  first takes a line to itself. From 1000px each group's name stands beside its features and stays in
  sight; under that a row of links at the top goes to each group, because on a phone the list is long.
  Each tick draws itself as its own line comes up the screen (a scroll timeline; without one, or
  under reduced motion, it is simply there).

## Ibadan and Oyo State

Four pages for schools in Ibadan and the rest of Oyo State, under one hub:

| address | main search phrase | its national page |
| --- | --- | --- |
| `/ibadan/` | school management software in Ibadan | (the hub) |
| `/ibadan/cbt-software-for-schools/` | CBT software for schools in Ibadan | `/cbt-software-for-schools/` |
| `/ibadan/result-computation-software/` | result computation software in Ibadan | `/result-computation-software/` |
| `/ibadan/school-website-design/` | school website design in Ibadan | `/school-website-design/` |

- **One list, one template, one view.** `website/local.py` holds every page's words
  (`PAGES`): title, description, h1, the two or three sentence answer under the h1,
  the parts (cards, steps, a screenshot with numbered callouts, a two column
  comparison table), the line in the quote band and the questions.
  `website/templates/website/local.html` draws them, `website.views.local_page` is
  the view, and the styles are `static/website/local.css`, loaded on these pages
  alone. Only what Classnode does today is described: the steps and callouts name
  screens that exist.
- **Links.** The hub links its three pages and `/pricing/`; each page links its
  national page, the hub and one sibling, all with words that say where they go. The
  footer's last group of solution pages has "Ibadan and Oyo", on every page.
- **Pictures.** The first screen is Ibadan itself, drawn (`page.art`), with the page's own
  thing standing in the city: no picture to wait for. Every picture is a Crestfield (demo
  school) screenshot below it, lazy, with its width and height. The school website pictures are cut from the demo's
  own site by `scripts/local_shots.py`, from parts with no photos and no address.
  Each page has its own 1200 by 630 share card in `static/website/share/`, drawn by
  `scripts/local_share.mjs`.
- **Search.** Each page carries WebPage, BreadcrumbList (Home, Ibadan, the page) and
  FAQPage, the FAQ word for word the visible questions; the three pages under the hub
  add a Service (provider Classnode Edtech Limited; areaServed Ibadan, Oyo State and
  Nigeria). There is no LocalBusiness and no address in Ibadan. "Last updated" on a
  page is its `modified` (`local.MODIFIED` until it gives its own), the same day as
  `dateModified` and the sitemap's lastmod: change it when the words change.
- **The Oyo State report sheet** (`local.OYO_SHEET`) has a section on the hub and the
  results page. Its blog link is drawn only while that post is published.
- **The case study** is off (`IBADAN_CASE_STUDY` in `settings.py`). Off, or with no
  quote, the page has no trace of it. To show one, fill in the quote, name, role,
  school and photos there and set `IBADAN_CASE_STUDY_ENABLED=1`, only with the
  school's written permission.
- **On a phone** a bar at the foot of the screen offers WhatsApp (the support phone)
  and "Start your free first term".
- `/facts/` lists the areas served and links the four pages; `/llms.txt` has an
  "Ibadan and Oyo State" section. Tests: `website/tests/test_local.py`.

## CBT centre setup

`/cbt-centre-setup/`: Classnode sets up a complete CBT and ICT centre in a secondary school
(computers, solar power and backup, a wired network and exam server, Classnode CBT, staff
training, a yearly maintenance plan). One page, twelve sections in order: the hero with an
isometric drawing of a CBT room, why schools are building them, the six parts, the requirements
(an exploded drawing of the room with a numbered pin for each line), the three tiers, what the
cost depends on, how installation works, the yearly plan, where we work (with an outline map),
the questions, the quote form and a closing band.

- **One file holds the words**: `website/cbt_centre.py`. `TIERS` is the one dict to edit (Basic up to
  20 seats, Standard 21 to 50, Premium 51 and above; `FEATURED_TIER` gets the blue border); every
  tier says "Priced for your school" and **no price is written anywhere**. `AREAS` is the
  one list of states and towns (the quote form's first states, the Service and LocalBusiness
  `areaServed` and the map follow it); a town is linked only when `TOWN_PAGES` names its page.
  `MODIFIED` is the requirements' "Last updated", the WebPage `dateModified` and the sitemap's
  lastmod: change it when the words change.
- **No invented proof.** The service has no installs yet: no testimonial, school, count or photo.
  The requirements are Classnode's own standard, said so on the page, and link WAEC's, NECO's and
  JAMB's own sites (`OFFICIAL_SOURCES`) for their current rules; the why section points to WAEC's
  site for CBT updates and states no policy or date. The JAMB answer says JAMB alone accredits a
  centre and promises nothing. To cite a particular announcement, open it, read it, and add it.
- **The quote form** saves a `website.QuoteRequest` (public schema; the admin lists them read only,
  on the portal) and emails the demo inbox (`DEMO_REQUEST_INBOX`, hello@classnode.co) and every
  platform staff login with an address (`website.notify.quote_requested`), after the row commits.
  Same rules as the demo form: CSRF; server side validation (`website.forms.QuoteRequestForm`);
  the off screen `website` honeypot, answered like a success with nothing saved or sent; an hourly
  limit per address (`QUOTE_REQUESTS_PER_HOUR`, 5), counted from the saved rows, answered with a
  429. A saved request sends the reader back to the same page (`?sent=1#quote`) with the thank you
  drawn in place of the form, so a reload never posts twice. The form asks for a phone or WhatsApp
  number and no email, so the notice has no reply-to. The state list starts with the six states of
  `AREAS` (Lagos and Ogun first), then the rest.
- **WhatsApp** is a button only when `WHATSAPP_NUMBER` is set (digits, a leading + is fine); empty
  hides it. The number is only the link: no page prints it.
- **Search**: title and description under their limits, canonical, a share card of its own
  (`static/website/share/site-cbt-centre.png`, the hero drawing and the h1, drawn by
  `scripts/centre_share.mjs`), WebPage, BreadcrumbList, FAQPage, Service (`serviceType` "CBT centre
  setup", its alternate names, Nigeria and the six states; no `offers` price) and LocalBusiness
  (service area only: no street address and no phone, as there is no public office). Linked from
  the footer's last group of solution pages ("CBT centre setup in Nigeria"), from `/cbt-software-for-schools/`
  ("CBT centre setup") and from the sitemap.
- **Drawings**: inline SVG, classes only. The hero room and the exploded room are generated by
  `scripts/centre_art.py` into `website/templates/website/parts/centre_hero.svg.html` and
  `centre_room.svg.html`; the map by `scripts/centre_map.py` (from the npm package
  `@svg-maps/nigeria`, based on MapSVG's map of Nigeria, CC BY 4.0, credited in the part) into
  `centre_map.svg.html`. Run the script again after changing a shape; the small drawings are in the
  template itself.
- **Design**: `static/website/centre.css`, loaded on this page alone, over the site's own. One Blue
  and its tints toward white, a 12-column grid from 1024px, the site's font, no pills, no label
  tiles, no faded text. All motion (power along its lines, data to the desks, screens waking, the
  exploded plates parting, seats filling, the steps' line drawing with the scroll, the states
  lighting in turn, fade and rise) is inside `prefers-reduced-motion: no-preference` and under
  `.cc-motion`, which the page's script adds to `<html>`; without it every section shows and every
  drawing is finished. On a phone a sticky "Request a quote" bar rests at the foot of `<main>` and
  steps aside while the hero's buttons or the form are on screen. The page fits the 200 KB budget
  of `website.tests.test_nigeria_seo` with little to spare: keep new drawings small.
- **Tests**: `website/tests/test_cbt_centre.py`; the page is also in `tests/ui/screens.test.js`
  (every site width, and the thank you state) and `tests/ui/phone_width.test.js` (320px at 100%
  and 130%).
- **To confirm with the owner**: the tiers' contents beyond their seat ranges, what the yearly plan
  covers, the requirements as Classnode's standard (no exam body page could be read when it was
  written), the towns named for each state, the answers on installation time (given as "in your
  written quote", no number) and on internet on exam day (taken from what Classnode CBT does today).
- **No survey.** The page promises no site visit and never uses the word: a school sends the form
  and gets a written quote (`test_the_page_never_says_survey`).

## Checking the one address by hand

Caddy answers these in production (`deploy/caddy/Caddyfile`); run them against the
live site after a deploy. Each of the first four must show one `301` and the
`location` below it, and the last two must show no `location` to `www.`:

```
for u in http://classnode.co/ https://classnode.co/ https://classnode.co/pricing/ \
         https://classnode.co/faq/ "http://classnode.co/pricing/?utm=x"; do
  curl -sI "$u" | grep -iE '^(HTTP|location)'; done
curl -sI https://www.classnode.co/pricing/ | grep -i '^HTTP'      # 200
curl -sI https://app.classnode.co/sign-in/  | grep -iE '^(HTTP|location)'  # unchanged
```
- **The homepage's look.** The light top band with the hero's type (words and
  buttons only, so the first screen has no picture to wait for), rows of words
  beside a screen on alternating grounds, the questions as native `<details>`,
  a short "Read next" list and the final band.
- **Calls to action**: "Start your free first term" (to the demo form,
  `/#demo`: a school starts by being set up, and there is no sign-up of its
  own) and "WhatsApp us" (`https://wa.me/` and `SITE_PHONE`, left out when it
  is empty), in the top band and the final band, with `hello@classnode.co`.
  The final band says support is by WhatsApp and email, Monday to Friday, and
  where Classnode is based (`SITE_LOCATION`).
- **Questions**: four to six a page (ten on the CBT page, seven on the pricing page), drawn and given as that page's FAQPage
  structured data from one list, word for word. No ratings and no reviews.
- **Links**: each page links two or three related pages and the homepage
  ("Read next"); the footer of every page, the homepage's too, lists all of them, and
  the homepage has a Solutions section of eight cards (between the price and
  the questions). The
  pricing page's list links each feature to the page that says more (`Feature.page`).
- **Only what is built.** Each feature a page describes is in the feature list
  or is a detail of the code today: the approval chain (class teacher, vice
  principal, principal; send back with a reason; locked at release), dense
  positions and "-" for an unmarked paper (`docs/positions.md`), the master
  broadsheet on screen, as PDF and Excel (`docs/broadsheet.md`), CBT steps 0 to
  5 (`docs/cbt.md`), the result checker and its slips (`docs/messaging.md`
  D11), the fee ledger, receipts, reminders and the daily summary
  (`docs/fees.md`, `docs/messaging.md`), withholding for fees
  (`docs/withholding.md`), the website editor and who publishes
  (`schoolsite/access.py`), the roll import (`docs/roll-import.md`), income,
  expenses and debtors (`docs/money-reports.md`), admissions
  (`docs/admissions.md`), the timetable and its generator (`docs/timetable.md`),
  registers and the absence list (`docs/attendance.md`), ID cards and their QR
  page (`docs/id-cards.md`), the installed app (`docs/pwa.md`), the four sections
  (`docs/sections.md`) and the file share (`docs/file-share.md`).
  The owner's service terms, not code (confirmed 23 November 2026): a Lagos
  school is set up within 48 hours of receiving its student list and its
  staff are trained in person at the school; support for every school is by
  WhatsApp (`SITE_PHONE`) and email, Monday to Friday. No page promises a
  visit or "local support". Staff and parent logins are not charged, and CBT,
  the result checker and the school website (on the school's classnode.co
  address) are in the price.
- **The screens** are the two Crestfield demo schools': the showcase
  (Crestfield Demo College) for the broadsheet, the results page, the fee book,
  the roll import and the result checker; the sales demo for CBT and the
  website, renamed "Crestfield College (Demo)" in the local copy the pictures
  were taken from, and the website cut to sections with no address, since the
  public site names no town but Lagos. `scripts/landing_shots.mjs` takes them,
  `scripts/landing_shots.py` cuts them into `static/website/shots/landing-*`
  (WebP, each under 60 KB, 1x and 2x), and three of the homepage's old slider screens are
  reused. All are `loading="lazy"` and described as a demo school's.
- **Held by** `website/tests/test_landing.py`: the addresses, 200 on the site
  and nothing on a school's host or the portal, one h1 with the phrase, titles
  and descriptions, canonical, share card, sitemap, 700 to 1,200 words (1,500 to 2,500 on the CBT page, up to
  1,700 on the pricing page, which carries both prices' tables and the whole list of features), one search
  phrase to one page, the
  writing rules (no en or em dash anywhere in the page), no paragraph shared by
  two pages, the questions and their structured data, the actions, the links,
  the screens, the buyer's guide against its survey, both prices on every page any school may
  read, and the homepage's
  SoftwareApplication price (₦1,500, `1500` NGN, per student per term). `tests/ui/screens.test.js` photographs each at
  320, 360, 390, 768 and 1280.
- **Measured** with Lighthouse mobile against a local server with `DEBUG` off
  (the pull request that added them has the figures).

## About and security, and the contact settings

- **`/about/`** (`website/templates/website/about.html`) is in the header, the
  phone menu, the footer's Product group, the sitemap and `/llms.txt`. It says
  who runs Classnode (Classnode Edtech Limited, RC 9926572, based in Lagos, Nigeria; the founder, Adedeji Makinde, named **in text only, no photo**), the
  four security facts (nightly off-site backups, each school's data kept
  separate, staff see only their part by role, parents only their own
  children) and how to reach us. The backups sentence is the feature list's
  own (`website.features`), so it cannot say more than the product does.
- **The footer's separators.** Each row of links (Product, Sign in, the bottom
  line) wraps on a phone. A "·" is drawn in the 16px gap before every item but
  the first, outside the item's box, and the row clips everything left of its
  own edge, so the dot of an item that starts a line is never drawn, and no dot
  follows an item, so none ends a line. Links have no side padding, so every
  line starts at the same left edge. `tests/ui/screens.test.js` ("the footer's
  separators", 320, 390 and 1280) measures it. Its phone height caps are the
  smallest that pass there (962px at 320, 918px at 360, 874px at 390, 809px at 414); a phone sets
  the words a little tighter and is a line shorter at 360 and 390.
- **The RC number** is in the footer's legal line on every page
  (`website/base.html`), and a test holds it there.
- **Contacts come from one place**, `settings.py`, read through
  `website/contact.py` by the footer (support phone and LinkedIn only; the Google Business Profile
  is on `/about/` and in the structured data, not in the footer), `/about/`,
  `/faq/`, `/llms.txt` and the structured data: `SITE_PHONE` (the business line, `+2348119677219`, the same
  number as on Trustpilot and Google),
  `SITE_LINKEDIN_URL` and `SITE_GOOGLE_BUSINESS_URL`. A value set to empty is
  left out everywhere; a profile that is not `https://` is never linked. The
  phone is shown grouped (`+234 811 967 7219`) and linked as `tel:`.
- **Where Classnode is based, and who it is for.** `SITE_LOCATION` (default
  `Lagos, Nigeria`) is the one setting the About page, `/llms.txt` and the
  structured data read for the business location. The market is "school
  management software for secondary schools across Nigeria": no page or
  `/llms.txt` names Abeokuta or Ogun State as the market or the base
  (`website/tests/test_location.py` holds it). The Ogun State report sheet is
  one listed report card option, never a headline.
- **The registered office is a separate setting**, `SITE_REGISTERED_ADDRESS`
  (empty until the owner gives it). It appears in three places only, each a
  `TODO` note until it is set: the privacy notice's "who we are" paragraph,
  the privacy notice's contact section and the terms' contact section.
- There is no separate contact page: the "Talk to us" section of `/about/`
  and the FAQ's "Something else?" are where the contacts sit.

## One list of features, two prices

**The features** are written once, in `website/features.py` (`GROUPS`): a name,
one plain line, where there is more to say a detail, and the solution page that
says the rest (`page`). The homepage's price card, the pricing page (`/pricing/`,
in the file's groups), the FAQ's feature answers, `/facts/` and `/llms.txt` all
read it, so none can say what another does not. Two short lists leave most of it out:
the homepage's card keeps to the features marked `home`, so its length does not change,
and the FAQ's "What does Classnode do?" to those marked `main`, so it is one paragraph.
**The pricing page has every one**, 36 on 25 December 2026, because it is where a school
looks to see whether what it needs is in the price. The list says at its head that all of
it is in both prices and none of it is an extra.

**Live means a school can use it from a page of its own**, not that the code can do it.
`WHERE` in `website/tests/test_claims.py` names the page for each, and a feature with none
is not added. Checked against `main` on 25 December 2026 and left out for that reason:

- holding a released report card while fees are owed (`results/withholding.py`): no page
  switches it on, and none holds a card;
- fee reminders, and "Tell families" that results are out (`NoticeSettings.fee_reminders`
  and `result_notices`): the pages that send them are there, and no page switches either on;
- a corrected copy of a released card (`results/revision.py`): no page issues one;
- a bank account number for each child: Paystack is in test mode (`fees/paystack.py`
  refuses a live key);
- the OGSERA file (`/ogsera/`), which has not been tried on a real one.

Give any of them its page, or its live key, and it joins the list in the same change.

There is no "coming soon" label and no setting for
one (the `COMING_SOON_*` settings and the premium add-on are gone). Not built,
so never mentioned on a public page as a feature: news posts, custom
domains and school email. A feature is added to the
list the day it ships. The one exception is a line on the pricing page, the
owner's (23 November 2026): "Custom domains and school email are offered as
optional paid add-ons." (`website.landing.ADD_ONS`), outside the price and on
no other page.

**The price** is two settings in `settings.py`: `PRICE_PER_STUDENT_NAIRA` (1500), for a
student in secondary, and `PRICE_PER_PUPIL_NAIRA` (400), for a pupil in nursery or primary
(the founder's figure, 24 December 2026). Both are per term, after a free first term, with no
setup fee. They are read through `website/price.py` on every request by the homepage, the
pricing page, the FAQ, `/terms/` (`#price`), `/llms.txt`, every page's meta and
share description and the structured data. **Which page says which**: the homepage and the
pages for secondary schools give secondary's (`price.sentence()`, `{figure}`); a page any
school may read gives both, in one phrase (`price.both()`, `{both}`); the nursery and primary
page gives its own (`price.pupil_sentence()`). A page's own line is `Landing.price`. In words,
secondary has students and nursery and primary have pupils. A test fails if any public page
shows a naira amount other than the settings', or if a page for every school gives
secondary's alone. The exceptions are named: the showcase
school's own figures in the homepage's screens, and other companies' published
prices, in the guide's table and as a range on the pricing page
(`website.landing_school.SURVEY`).

## Search engines and shared links

The site is the only thing on the platform a search engine is asked to index.

- **Noindex everywhere else, by default.** `website/crawlers.py` adds
  `X-Robots-Tag: noindex, nofollow` to every response on every host but
  `SITE_HOST`: the portal (`app.`), its sign-in pages, `/platform/`, every
  school's host, demo schools and test schools alike, and a host nobody owns.
  `templates/design/head.html` writes the same meta tag unless the view sets
  `indexable`, which only `website.views.site_page` does, and an indexable page
  says so in the open (`<meta name="robots" content="index, follow">`); the 403 page carries
  it itself. `/healthz/` answers above all of this and marks itself. A school's
  own website (`docs/school-sites.md`) will be the one exception: on a school's
  host the header is left off only a response its view marks, on one of the
  website's paths (`schools.paths.PUBLIC_SITE`), and never on the portal. No
  view marks one yet.
- **robots.txt** is answered on every host by the same middleware: on the site
  it names the search and AI crawlers it welcomes (Googlebot, Bingbot,
  Google-Extended, GPTBot, OAI-SearchBot, ChatGPT-User, ClaudeBot,
  Claude-SearchBot, Claude-User, PerplexityBot, Perplexity-User, Applebot and
  Applebot-Extended: `website.crawlers.AI_CRAWLERS`, one group, because
  a crawler obeys the group that names it and no other), closes the private
  paths to them and to everyone else (`PRIVATE_PATHS`: every portal path a
  school's host routes, plus `/admin/`, `/platform/`, `/write/`, `/dev/` and
  `/healthz/`, none of which the site's host routes anyway; the `Disallow` lines
  come before `Allow: /`, so a crawler that takes the first match and one that
  takes the longest agree), and names `/sitemap.xml` and its three files; on the portal it disallows
  everything but the icons below; on every other host it says the same, and
  first names each path a school's host never lets in (`schools.paths.NEVER_INDEXED`:
  `/sit/`, `/check/`, the sign-in pages and every portal page).
- **The icon beside a search result** (Google showed a grey globe before, 18
  October 2026) is the header's mark, white nodes on a One Blue rounded
  square, drawn by `scripts/favicons.py` into `webroot/`: `/favicon.ico` (16,
  32 and 48 inside), `/favicon.svg`, `/apple-touch-icon.png` (180, square to
  the edge for iOS to round), and `/icon-192.png` and `/icon-512.png` named in
  Classnode's manifest. (`/site.webmanifest` itself is no longer a file: it is a view
  in each host's own name, `docs/pwa.md`.) WhiteNoise serves that directory at the root of every
  host (`WHITENOISE_ROOT`), above the tenant middleware, so each is a 200 with
  its image type on the site, the portal and every school, never a redirect;
  the addresses are fixed, not hashed. `templates/design/head.html` names them
  on every page.
- **Each page's own title and description** are `website.views.PAGES` (a blog
  post's are its own SEO title and description): titles 60 characters or
  fewer, so a result shows them whole, descriptions under 155. The homepage's
  is "School Management Software in Nigeria | Classnode", the phrase first (the
  owner's, 11 December 2026: `docs/seo-nigeria-2026-12.md`). The
  sitemap, `/sitemap.xml`, is an index of three files (`/sitemap-pages.xml`,
  `/sitemap-blog.xml`, `/sitemap-tools.xml`, `website.views.sitemap_group`) that list the same pages with the date each last changed
  (`website.views.LASTMOD`: change a page's date in the commit that changes what it
  says; a post's is when it was last saved or published, by the Lagos clock; the
  blog's is its newest post's), and each names its own canonical address,
  `https://www.` and the domain with no query. A blog post's editor holds its SEO
  title to 59 characters and its description to 154 (`blog.models.SEO_TITLE_LIMIT`),
  so every public title is under 60 and every description under 155.
- **The price is written "The first term is free, then ₦1,500 per student, per
  term. No setup fee."**, with its comma, in the homepage's description, the share card's
  words and on every page for secondary schools (`website.price`). A page any school may read, the
  structured data and `/llms.txt` say "₦1,500 per student in secondary and ₦400 per pupil in nursery
  and primary, per term". The structured data's `price` fields stay bare numbers (`0` for the first
  term, then an offer for each, `1500` and `400`): schema.org asks for that, and a comma would read as a
  decimal point. Classnode's price is on the homepage (hero line and price
  card), the pricing page, the terms (`#price`), every page's meta and share
  descriptions that carry it, the structured data, and the tests that hold
  them (`website/tests/test_pricing.py`). It is not any school's fee.
- **Structured data, on every page** (`website/schema.py`, one JSON-LD `@graph`
  written once in `website/base.html`). Every page: Organization (name Classnode,
  legalName Classnode Edtech Limited, its logo `https://www.classnode.co/icon-512.png`,
  `hello@classnode.co`, and an address that is the town of `SITE_LOCATION` and
  Nigeria with no street, since there is no public office; `areaServed` is
  Nigeria) and WebSite. The Organization also carries `telephone` and `sameAs`
  (the LinkedIn page, the Google Business Profile and the YouTube channel,
  `SITE_YOUTUBE_URL`, `@Classnode` by default) from the contact settings
  below (a `sameAs` address that is not `https://` is dropped, and one set to
  empty is left out). Every page also carries SoftwareApplication, the same node
  everywhere (`#software`: EducationalApplication, operatingSystem Web, areaServed
  Nigeria, a free first term then ₦1,500 per student per term).
  `/faq/`, the homepage and every solution page add FAQPage, drawn from the same
  list as the visible questions (`website.views.FAQ`, `faq_page`, `website.landing`).
  A blog post adds Article (headline, datePublished, dateModified, the writer as a
  Person, as the byline shows, or "Classnode Team" as an Organization when the post
  has no writer's name; Classnode as the publisher; and its cover, or the site's share
  image when it has none) and BreadcrumbList (Home, Blog, the post). The tool pages add
  BreadcrumbList too (Home, Free tools, the calculator) and the calculator its
  WebApplication and FAQPage. No ratings and no reviews: there are none to stand behind.
  `website/tests/test_schema.py` reads every page type.
- **`/facts/`, "Classnode at a glance"** (`website/facts.py`) is short factual
  statements an AI answer can quote: what Classnode is and who it is for, what is
  live (the feature list's own words), the price, where it works, data protection and
  backups, the company, the contact details, and a "Not available yet" list
  (custom domains, third-term cumulative average, the SSS electives
  switch). The list is `facts.NOT_AVAILABLE`, and a feature
  leaves it the day it joins `website.features`.
- **`/faq/`** answers, in plain words and all open on the page, what a school
  asks first: the best software for a Nigerian secondary school, what Classnode
  does, the Ogun State report card, the price, the free first term, weak
  networks and cheap phones, parents checking results, data, how fast to start,
  CBT, and the school's own website and app. It is linked from the footer and listed in the sitemap. Its
  feature answers are the feature list's own words (`website.features`).
- **`/llms.txt`** (`website/llms.py`) is a short Markdown summary for ChatGPT,
  Gemini, Perplexity, Claude and the like: what Classnode is and who it is for,
  the price (`website.price`), the key pages (`/facts/` first, then pricing, the
  FAQ, about, the blog and the homepage) and the solution pages with the
  descriptions they give search engines, the newest 10 published blog posts
  (never a draft), a link to `/llms-full.txt`, and how to reach us (email,
  support phone, LinkedIn, Google Business Profile, from the contact settings).
  It is served as `text/markdown`, public and cached for an hour. Nothing in it is
  typed twice, so it follows the pricing page. The privacy notice and the terms
  are listed last. It is the
  site host's alone (the portal and every school host answer it with their usual
  noindex 404).
- **`/llms-full.txt`** is the plain text of every public page and the newest 50
  posts, in the sitemap's order, each under its address and date. Each page is drawn by
  its own view and its `<main>` turned into text (`website/plaintext.py`), so it
  cannot drift from the page. Kept five minutes.
- **IndexNow** (`website/indexnow.py`): the key file is `/<key>.txt`
  (`settings.INDEXNOW_KEY`); a blog post published, saved, given a cover or
  unpublished is sent to IndexNow after its transaction commits (a Celery task, never
  failing the save), and `manage.py indexnow` sends the public pages whose date is today or
  yesterday (`--days`), or on or after a given day (`--since YYYY-MM-DD`).
  `deploy/deploy.sh` runs it after a healthy deploy with `--since` the commit date of
  the release it replaced, so every page dated since the last deploy is sent however
  long ago that was (`--days 1` when there was no earlier release). Only the site's
  public addresses are ever sent. Off unless `INDEXNOW_ENABLED=1`
  (`deploy/production.env`).
- **Internal links** (`website/related.py`): every post links to the solution page it
  is most about ("Related on Classnode"), every solution page lists up to three posts
  about it ("From the blog"), and the footer links the facts page, pricing, the FAQ
  and the blog (and, since the calculator, the free tools).
- **The 404** (`website.views.not_found`, `urls_site.handler404`) is the site's own
  page with links to the main pages; the portal and schools keep `accounts`' page.
- **Caching and compression.** Hashed static files keep a year and `immutable`; the
  root icons get a week (`website/caching.py`); Caddy compresses with zstd and gzip.
- **The share card.** Open Graph and a large Twitter card on every page, with
  `static/website/share.png` (1200 x 630, One Blue, the logo and the
  headline), drawn by `scripts/share_image.html`.
- **Measured** with Lighthouse 12.8 mobile, 3 runs each against a local server
  with `DEBUG` off (12 October 2026): performance 99 on the homepage and 100 on
  the privacy notice and the terms, SEO 100 on all three. Core Web Vitals on a
  phone profile again on 30 November 2026: `docs/seo-audit-2026-11.md`.

### Photo sources and licences

**All the stock photos on classnode.co are from Pexels**, under the
[Pexels licence](https://www.pexels.com/license/): free for commercial use, and
**no attribution is required**. Nothing is credited on the page.

| file (`static/website/photos/`) | where | Pexels page | photographer |
| --- | --- | --- | --- |
| `principal-300.webp`, `principal-600.webp` | hero | TODO: owner to fill in | TODO |
| `bursar-440.webp`, `bursar-880.webp` | fees row | TODO: owner to fill in | TODO |
| `teacher-440.webp`, `teacher-880.webp` | register row | TODO: owner to fill in | TODO |

The three photos were supplied by the owner on 11 October 2026 and cut to their
spaces (two sizes each). The files carry no metadata, and their names do not
say where they came from, so the Pexels page and the photographer of each are
**still to be filled in by the owner** (open the photo on Pexels, copy its page
address and the photographer's name into the row). The licence above is
recorded; these two columns are only for traceability.

**Rules we follow with them:**

- **People shown are never presented as customers, or as endorsing Classnode.**
  No quote, testimonial, rating or "what schools say" sits beside a stock face.
  The homepage's "What schools say" section (`.proof`) is hidden until real
  quotes and school logos exist; when it is filled, it uses the school's own
  name and words with its written permission, and never one of these faces.
- **Not used in a negative light:** no photo is used for a problem, a failure,
  a complaint or anything the person shown could be embarrassed by.
- **Not redistributed as stock:** the photos are used on the page and are not
  offered for download, sold or put in a pack. The blog does not reuse them as
  free images.
- No photo shows a child's face; all three are of adults.

They are also the photos of the Crestfield demo school's website
(`schools/crestfield/site.py`), **for the demo only** (`docs/demo-school.md`),
under the same rules.

## What holds it

- `website/tests/test_legal.py`: the two pages answer on the site host only,
  contents match sections, the NDPA topics and the controller and processor
  are there, the TODOs are there, the writing rules and sentence length hold.
- `website/tests/test_homepage.py`: the hosts, the copy and the writing rules
  (question marks in the FAQ only), the one eyebrow and the left-aligned
  headlines, the headings with no forced breaks, the Ministry's line, the
  hidden proof section, the floating figures, the report sheet's sums, its
  stamped class position and no grade, its description and its scroll
  timeline, the form and its inbox, the phone's 400 KB budget, photos under
  60 KB, images sized, described and lazy below the hero, the one inline
  script and its sizes, motion only inside `no-preference`, and the contrast
  of every word on every blue.
- `website/tests/test_look.py`: the marketing pages' look and their drawings (above).
- `website/tests/test_result_sheet.py` and `test_report_comments.py`: the two free tools a
  teacher takes away (`docs/website-tools.md`).
- `website/tests/test_ai_search.py`: robots.txt names the eight AI crawlers on
  the site and lets none into the portal or a school, `/llms.txt` (shape, every
  feature, the price, links that answer, the price from the setting, cache headers,
  drafts left out), the structured data against schema.org's shapes (address,
  optional phone and `sameAs`, offers, both FAQPages), `/faq/` (the eleven
  questions in order, answers matching the data, footer link, sitemap, writing
  rules), its budget, and a title and description audit of every sitemap address.
- `website/tests/test_claims.py`: no public page, description, template or feature line
  says a live feature is "coming soon" or "not yet" (a sentence naming a live feature
  with either phrase fails), the FAQPage data is the visible FAQ word for word on `/faq/`
  and the homepage, and the school website's page count is the model's.
- `website/tests/test_indexing.py` (the public list stays open and the private list stays
  shut, with controls), `test_sitemap.py`, `test_redirects.py` (one-hop redirects, the
  Caddyfile, the 404), `test_schema.py` (JSON-LD on every page type), `test_head.py`
  (titles, descriptions, headings, canonical, share tags, `en-NG`), `test_facts.py`,
  `test_related.py`, `test_links.py` (no broken internal link), `test_speed.py` (WebP,
  sizes, lazy, cache headers), `test_indexnow.py` and `test_llms_full.py`.
- `website/tests/test_seo.py`: noindex in the header and the page on a school's
  host and the portal and not on the site, robots.txt on each, the sitemap,
  canonical addresses and the one-hop redirects, titles and descriptions, the
  price's comma, the icons on every host and in every page's head, the
  share card and its image, the structured data against the visible FAQ, one
  h1 with no skipped heading, every image described and every public page
  linked from every other.
- `schools/tests/test_seed_demo.py` `ShowcaseTests`: the showcase's figures,
  the ones the homepage prints.
- `tests/ui/screens.test.js`: the homepage, the privacy notice and the terms at 320, 360, 375, 390, 414, 768, 1024, 1280
  and 1920, photographed finished and held to the layout above; the sizes
  above (`the homepage's sizes`); and its motion
  (`the homepage's motion`) on a fake clock: the 5 seconds, the 600ms fade, the
  hover, keyboard, touch and Pause holds, nothing moving under reduced motion,
  only the floating cards, the network's dots and the dot grids looping,
  every figure counting to the screens' own, and the report sheet empty as it
  arrives, part filled halfway and complete at the end (desk and phone), and
  complete and unpinned under reduced motion.
