/* The exam paper shuffler's third step: the shuffle and the screen with the papers (docs/website-tools.md).
   Loaded when a teacher continues from the check, so the page itself is only steps 1 and 2.
   Random but repeatable: a paper code seeds every choice, so the same questions, options and code always give the
   same papers, in any browser. It imports only the page's escaping (web/html.js). Nothing here sends or keeps anything. */

import { esc } from "../../../web/html.js";

const ABOVE = /^(?:all|none|both|neither|either)\s+(?:of\s+)?(?:the\s+|these\s+|those\s+)?(?:above|these|those|them|options?|answers?|choices?)\b|^(?:all|none|both|neither)\s+(?:is|are)\s+(?:correct|true|right|false|wrong|incorrect)\b/i;
const BY_LETTER = /^(?:(?:both|all|either|neither)\s+)?(?:of\s+)?\(?[A-H]\)?(?:\s*(?:,|and|&|or|nor)\s*\(?[A-H]\)?)+(?:\s+(?:only|above))?$/i;
const plain = (text) => String(text).replace(/\s+/g, " ").trim().replace(/[.;,]+$/, "");

export function isFixedOption(text) {
  const t = plain(text);
  return ABOVE.test(t) || BY_LETTER.test(t);
}

export function refersByLetter(text) {
  return BY_LETTER.test(plain(text));
}

/* The exam paper shuffler's engine: questions in, Type A, B, C and D out (docs/website-tools.md).
   Random but repeatable: a paper code seeds every choice, so the same questions, options and code always give
   the same papers, in any browser. Nothing here touches the page, the network or storage. */


const LETTERS = "ABCDEFGH";
export const TYPES = ["A", "B", "C", "D"];
export const CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
export const CODE_LENGTH = 6;
const TRIES = 40;

export const normaliseCode = (code) => String(code ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");

export function newCode(random = () => crypto.getRandomValues(new Uint32Array(1))[0] / 2 ** 32) {
  return Array.from({ length: CODE_LENGTH }, () => CODE_ALPHABET[Math.floor(random() * CODE_ALPHABET.length)]).join("");
}

function seedOf(text) {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h >>> 0;
}

export function generator(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function permute(count, fixed, random) {
  const order = Array.from({ length: count }, (_, i) => i);
  const free = order.filter((i) => !fixed.has(i));
  const moved = free.slice();
  for (let i = moved.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [moved[i], moved[j]] = [moved[j], moved[i]];
  }
  free.forEach((slot, k) => { order[slot] = moved[k]; });
  return order;
}

export function fixedOptions(question, shuffleOptions) {
  const texts = question.options.map((o) => o.text);
  if (!shuffleOptions || texts.some(refersByLetter)) return new Set(texts.map((_, i) => i));
  return new Set(texts.flatMap((t, i) => (isFixedOption(t) ? [i] : [])));
}

export function optionNote(question) {
  const texts = question.options.map((o) => o.text);
  if (texts.some(refersByLetter)) return "An option names other options by letter, so this question's options stay in the order you wrote them.";
  if (texts.some(isFixedOption)) return "An option such as All of the above stays where it is. The others move.";
  return "";
}

function candidate(questions, { shuffleQuestions, shuffleOptions, keep }, random) {
  const pinned = new Set(shuffleQuestions ? questions.flatMap((q, i) => (keep.has(q.id) ? [i] : [])) : questions.map((_, i) => i));
  const order = permute(questions.length, pinned, random);
  const options = questions.map((q) => permute(q.options.length, fixedOptions(q, shuffleOptions), random));
  return { order, options };
}

function clashes(version, earlier, questions) {
  let n = 0;
  for (const other of earlier) {
    version.order.forEach((q, at) => {
      if (other.order[at] === q) n++;
      if (questions[q].options.length > 2 && version.options[q].indexOf(questions[q].answer) === other.options[q].indexOf(questions[q].answer)) n++;
    });
  }
  return n;
}

export function makePapers(questions, settings) {
  const code = normaliseCode(settings.code);
  const count = Math.max(1, Math.min(TYPES.length, settings.versions | 0));
  const keep = settings.keep || new Set();
  const choice = { shuffleQuestions: settings.shuffleQuestions !== false, shuffleOptions: settings.shuffleOptions !== false, keep };
  const made = [];
  for (let v = 0; v < count; v++) {
    const random = generator(seedOf(`${code}/${TYPES[v]}/${questions.length}`));
    let best = null, cost = Infinity;
    for (let t = 0; t < (v ? TRIES : 1) && cost > 0; t++) {
      const next = candidate(questions, choice, random);
      const c = clashes(next, made, questions);
      if (c < cost) { best = next; cost = c; }
    }
    made.push(best);
  }
  const versions = made.map((m, v) => ({
    type: TYPES[v],
    items: m.order.map((source, at) => {
      const q = questions[source];
      const options = m.options[source].map((from, i) => ({ letter: LETTERS[i], text: q.options[from].text, from }));
      return { number: at + 1, id: q.id, source, stem: q.stem, options, answer: LETTERS[m.options[source].indexOf(q.answer)] };
    }),
  }));
  return { code, versions };
}


/* ---- The screen ---- */

const $ = (id) => document.getElementById(`sp-${id}`);
let wired = false;

/** Shows the options and the papers for `ctx.state.qs`: {state, root, say, show, at}. Wires its controls the first time. */
export function start(ctx) {
  const { state, root, say, show, at } = ctx;
  const pictures = () => state.qs.filter((q) => q.picture);
  const byId = (id) => state.qs.find((q) => q.id === +id);
  const header = () => Object.fromEntries([["school", "school"], ["subject", "subject"], ["className", "class"], ["term", "term"], ["session", "session"], ["time", "time"], ["instructions", "instructions"]].map(([k, id]) => [k, $(id).value.trim()]));
  const model = () => ({ header: header(), code: state.papers.code, papers: state.papers.versions });

  function make() {
    const out = $("output"), code = $("code").value;
    state.papers = null;
    out.hidden = normaliseCode(code).length < 4;
    say(out.hidden ? "The paper code needs at least 4 letters or numbers. Type one, or press New code." : "");
    if (out.hidden) return;
    const shuffleQuestions = $("shuffle-questions").checked, shuffleOptions = $("shuffle-options").checked;
    const { versions } = (state.papers = makePapers(state.qs, { code, shuffleQuestions, shuffleOptions, versions: +document.querySelector('input[name="sp-versions"]:checked').value, keep: new Set(state.qs.filter((q) => q.keep).map((q) => q.id)) }));
    const head = header(), lines = [head.school, [head.subject, head.className, head.term, head.session].filter(Boolean).join(", "), head.time && `Time allowed: ${head.time}`, head.instructions].filter(Boolean);
    $("flat-note").hidden = shuffleQuestions || shuffleOptions;
    $("code-shown").textContent = state.papers.code;
    $("papers").innerHTML = versions.map((v, i) => `<details class="sp-type"${i ? "" : " open"}><summary><b>Type ${v.type}</b> question paper and answer key</summary>
      <div class="sp-paper" tabindex="0" role="region" aria-label="Type ${v.type} question paper"><p class="sp-big">TYPE ${v.type}</p>${lines.map((l) => `<p class="sp-meta">${esc(l)}</p>`).join("")}
      <ol class="sp-paper-q">${v.items.map((it) => `<li><p>${esc(it.stem)}</p><ol class="sp-paper-o" type="A">${it.options.map((o) => `<li>${esc(o.text)}</li>`).join("")}</ol></li>`).join("")}</ol></div>
      <h4>Answer key, Type ${v.type}</h4><ul class="sp-key">${v.items.map((it) => `<li><span>${it.number}</span> <b>${it.answer}</b></li>`).join("")}</ul></details>`).join("");
    $("sheet-head").innerHTML = `<tr><th scope="col">No.</th>${versions.map((v) => `<th scope="col">Type ${v.type}</th>`).join("")}</tr>`;
    $("sheet-body").innerHTML = versions[0].items.map((_, n) => `<tr><th scope="row">${n + 1}</th>${versions.map((v) => `<td>${v.items[n].answer}</td>`).join("")}</tr>`).join("");
    const pics = pictures(), note = $("picture-note");
    note.hidden = !pics.length;
    note.textContent = `Pictures are not copied. These questions had a picture in your Word file: ${pics.map((q) => `question ${at(q)} (${versions.map((v) => `number ${v.items.findIndex((it) => it.id === q.id) + 1} on Type ${v.type}`).join(", ")})`).join("; ")}. Add them by hand.`;
  }

  function save(bytes, extension, type) {
    const h = header(), slug = [h.subject, h.className, state.papers.code].join(" ").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
    const url = URL.createObjectURL(new Blob([bytes], { type }));
    const link = Object.assign(document.createElement("a"), { href: url, download: `exam-papers-${slug}.${extension}` });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  /** Runs `work` with the button showing `doing`, so a slow download cannot be pressed twice. */
  async function working(id, doing, work) {
    const button = $(id), label = button.textContent;
    button.disabled = true;
    button.textContent = doing;
    try { await work(); } finally { button.disabled = false; button.textContent = label; }
  }

  const attempt = async (work) => { say(""); try { await work(); } catch (error) { say("Something went wrong making that file. Try again, or use Print."); console.error(error); } };

  $("keep-list").innerHTML = state.qs.map((q) => `<li><label class="cp-choice"><input type="checkbox" data-keep="${q.id}"${q.keep ? " checked" : ""}> <span>Question ${at(q)}: ${esc(q.stem.slice(0, 70))}</span></label></li>`).join("");
  const notes = state.qs.flatMap((q) => (optionNote(q) ? [`<li>Question ${at(q)}: ${optionNote(q)}</li>`] : []));
  $("option-notes").innerHTML = notes.join("");
  $("option-notes-box").hidden = !notes.length;
  if (!$("code").value.trim()) $("code").value = newCode();
  make();
  show("options");
  if (wired) return;
  wired = true;
  $("new-code").addEventListener("click", () => { $("code").value = newCode(); make(); });
  for (const el of document.querySelectorAll('input[name="sp-versions"], #sp-shuffle-questions, #sp-shuffle-options')) el.addEventListener("change", make);
  $("code").addEventListener("input", make);
  for (const id of ["school", "subject", "class", "term", "session", "time", "instructions"]) $(id).addEventListener("input", () => { if (state.papers) make(); });
  $("keep-list").addEventListener("change", ({ target }) => { if (target.dataset.keep) { byId(target.dataset.keep).keep = target.checked; make(); } });
  $("pdf").addEventListener("click", () => attempt(() => working("pdf", "Making the PDF...", async () => {
    const { layout, buildPdf } = await import(root.dataset.output);
    const { pages, lost } = layout(model());
    save(buildPdf(pages, "Exam papers"), "pdf", "application/pdf");
    if (lost.length) say(`The PDF fonts have no sign for ${lost.map((c) => `"${c}"`).join(", ")}, so the PDF writes it in words or as "?". Download as Word, or Print, to keep it exactly.`, "info");
  })));
  $("word").addEventListener("click", () => attempt(() => working("word", "Making the Word file...", async () => {
    const [{ buildDocx }, { zip }] = await Promise.all([import(root.dataset.docx), import(root.dataset.zip)]);
    save(buildDocx(model(), zip), "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
  })));
  $("print").addEventListener("click", () => attempt(async () => {
    const { layout, draw } = await import(root.dataset.output);
    const area = $("print-area");
    draw(layout(model()).pages, area);
    const clear = () => { area.textContent = ""; window.removeEventListener("afterprint", clear); };
    window.addEventListener("afterprint", clear);
    window.print();
  }));
}
