/* The exam paper shuffler's reader: pasted or uploaded text in, questions out (docs/website-tools.md).
   Pure functions, no page and no network: the text of a paper never leaves the browser.

   What it understands, in the way teachers really type it:
   - numbers: "1." "1)" "(1)" "Q1" "Q1." "Question 1";
   - options: "A." "A)" "(a)" "a)" on separate lines or all on one line, with a * before the right one;
   - the answer: "Answer: B" or "Ans: B" on its own line, or at the end of the last option's line.
   It never guesses an answer: a question with none marked, or two that disagree, has none until a person chooses. */

export const PICTURE = "\uE000";
export const EQUATION = "\uE001";

export const MAX_QUESTIONS = 200;
export const MIN_OPTIONS = 2;
export const MAX_OPTIONS = 5;
export const LETTERS = "ABCDEFGH";

const FLAGS = /[\uE000\uE001]/g;
const NUMBER = /^\s*(?:(?:question|q)\s*\.?\s*(\d{1,3})(?:\s*[.):\-]|(?=\s))|\(?(\d{1,3})\s*[.)\]:\-]\s?(?!\d))\s*/i;
const ANSWER = /^\s*(?:the\s+)?(?:correct\s+)?(?:answer|ans)\b\s*(?:is\b)?\s*([:.=\-]?)\s*(.*?)\s*$/i;
const TAIL_ANSWER = /\s+(?:answer|ans)\s*[:=]\s*\(?([A-Ha-h])\)?\s*$/i;
const MARKER = /(\*+\s*)?(?:\(([A-Ha-h])\)|([A-Ha-h])(?:\)|[.:](?=\s)))/g;
const START = /^\s*(\*+\s*)?(?:\(([A-Ha-h])\)|([A-Ha-h])(?:\)|[.:](?=\s)))\s*/;

const clean = (s) => s.replace(/[ \t]+/g, " ").replace(/\s+/g, " ").trim();
const letterIndex = (l) => LETTERS.indexOf(l.toUpperCase());

/** Every option's letter in a line, bar one that runs on from a letter or a figure. The character before is
    looked at here and not in the pattern: an iPhone before iOS 16.4 cannot read a pattern that looks behind,
    and one it cannot read stops the whole tool. */
function* markers(line) {
  MARKER.lastIndex = 0;
  for (let m; (m = MARKER.exec(line));) {
    if (m.index && /[A-Za-z0-9]/.test(line[m.index - 1])) MARKER.lastIndex = m.index + 1;
    else yield m;
  }
}

function splitOptions(line, from) {
  const found = [];
  let next = from;
  for (const m of markers(line)) {
    const label = m[2] || m[3];
    if (letterIndex(label) !== next) continue;
    found.push({ at: m.index, end: m.index + m[0].length, label: label.toUpperCase(), star: !!m[1] });
    next++;
  }
  if (!found.length) return null;
  const before = clean(line.slice(0, found[0].at));
  if (from > 0 && before) return null;
  if (from === 0 && before && found.length < 2) return null;
  const options = found.map((f, i) => ({ label: f.label, star: f.star, text: clean(line.slice(f.end, i + 1 < found.length ? found[i + 1].at : undefined)) }));
  return { before, options };
}

function blank(label = "") {
  return { label, stem: "", options: [], answer: null, answerLabel: "", answerNote: "", starred: [], conflict: false, picture: false, equation: false };
}

export function parseQuestions(text) {
  const lines = String(text ?? "").replace(/\r\n?/g, "\n").replace(/[\u2028\u2029]/g, "\n").split("\n");
  const visible = lines.map((l) => l.replace(FLAGS, " "));
  const numbered = visible.some((l) => NUMBER.test(l) && !ANSWER.test(l));
  const questions = [];
  const skipped = [];
  let q = null, inOptions = false, gap = true, answered = false, carry = { picture: false, equation: false };

  const open = (label) => {
    q = blank(label);
    questions.push(q);
    inOptions = false;
    answered = false;
    Object.assign(q, carry);
    carry = { picture: false, equation: false };
  };
  const append = (s) => {
    if (!s) return;
    if (!inOptions) q.stem = clean(`${q.stem} ${s}`);
    else { const o = q.options[q.options.length - 1]; o.text = clean(`${o.text} ${s}`); }
  };
  const take = (split) => {
    append(split.before);
    for (const o of split.options) {
      q.options.push({ label: o.label, text: o.text });
      if (o.star) q.starred.push(q.options.length - 1);
    }
    inOptions = true;
  };
  const startsNext = (i) => {
    for (let k = i + 1; k < visible.length; k++) if (clean(visible[k])) return numbered ? NUMBER.test(visible[k]) : false;
    return false;
  };

  for (let i = 0; i < lines.length; i++) {
    const picture = lines[i].includes(PICTURE), equation = lines[i].includes(EQUATION);
    let line = visible[i];
    const empty = !clean(line);
    if (picture || equation) {
      const forNext = !q || ((q.options.length >= 2 || q.answer !== null) && empty && startsNext(i));
      const target = forNext ? carry : q;
      if (picture) target.picture = true;
      if (equation) target.equation = true;
    }
    if (empty) { gap = true; continue; }

    const answer = q && q.options.length ? ANSWER.exec(line) : null;
    if (answer) {
      const [, mark, rest] = answer;
      const letter = /^\(?([A-Ha-h])\)?(?![A-Za-z0-9])/.exec(rest);
      if (letter) { q.answerLabel = letter[1].toUpperCase(); gap = false; answered = true; continue; }
      if (mark === ":" || mark === "=") { q.answerNote = rest || "nothing"; gap = false; answered = true; continue; }
    }

    const number = NUMBER.exec(line);
    if (numbered) {
      if (number) { open(number[1] || number[2]); line = line.slice(number[0].length); }
      else if (!q) { skipped.push(clean(line)); continue; }
    } else if (!q || ((gap || answered) && q.options.length)) open("");

    if (!number && gap && q.options.length >= 2 && !START.test(line) && !splitOptions(line, q.options.length)) { skipped.push(clean(line)); continue; }
    gap = false;

    const split = splitOptions(line, q.options.length);
    if (split) { take(split); continue; }
    const skip = q.options.length ? START.exec(line) : null;
    if (skip && letterIndex(skip[2] || skip[3]) > q.options.length) {
      q.options.push({ label: (skip[2] || skip[3]).toUpperCase(), text: "" });
      if (skip[1]) q.starred.push(q.options.length - 1);
      inOptions = true;
      append(clean(line.slice(skip[0].length)));
      continue;
    }
    append(clean(line));
  }

  questions.forEach(finish);
  return { questions: questions.slice(0, MAX_QUESTIONS), skipped, truncated: questions.length > MAX_QUESTIONS };
}

function finish(q) {
  if (q.options.length) {
    const last = q.options[q.options.length - 1];
    const tail = TAIL_ANSWER.exec(last.text);
    if (tail) { last.text = clean(last.text.slice(0, tail.index)); q.answerLabel = tail[1].toUpperCase(); }
  }
  const marked = new Set(q.starred);
  if (q.answerLabel) {
    const at = q.options.findIndex((o) => o.label === q.answerLabel);
    if (at >= 0) marked.add(at);
    else q.answerNote = q.answerNote || q.answerLabel;
  }
  q.answer = marked.size === 1 ? [...marked][0] : null;
  q.conflict = marked.size > 1;
  q.options = q.options.map((o, i) => ({ label: LETTERS[i], text: o.text }));
  delete q.starred;
  delete q.answerLabel;
}

export function questionText(q) {
  return [q.stem, ...q.options.map((o, i) => `${LETTERS[i]}. ${o.text}`)].join("\n");
}

export function editQuestion(q, text) {
  const { questions } = parseQuestions(`1. ${text}`);
  const next = questions[0] || blank();
  const kept = q.answer !== null && q.options[q.answer] ? q.options[q.answer].text : null;
  let answer = next.answer;
  if (answer === null && !next.conflict && kept !== null) { const at = next.options.findIndex((o) => o.text === kept); if (at >= 0) answer = at; }
  return { ...q, stem: next.stem, options: next.options, answer, answerNote: next.answerNote, conflict: next.conflict };
}

export const PROBLEMS = {
  "few-options": ["error", "Has fewer than 2 options."],
  "no-answer": ["error", "No correct answer is marked. Choose it from the list."],
  "two-answers": ["error", "Two different answers are marked. Choose the right one from the list."],
  "bad-answer": ["error", "The answer given is not one of the options. Choose it from the list."],
  unreadable: ["error", "Some of the text could not be read. Fix it in the box below."],
  "many-options": ["warn", "Has more than 5 options. Check that the text was split in the right places."],
  picture: ["warn", "Had a picture in the Word file. Pictures are not copied: add it by hand."],
  equation: ["warn", "Had an equation in the Word file, read here as plain text. Check it reads right."],
};

const readable = (s) => /[\p{L}\p{N}]/u.test(s) && !s.includes("�");

export function problemsOf(q) {
  const found = [];
  if (q.options.length < MIN_OPTIONS) found.push("few-options");
  if (q.answer === null || q.answer >= q.options.length) found.push(q.conflict ? "two-answers" : q.answerNote ? "bad-answer" : "no-answer");
  if (!readable(q.stem) || q.options.some((o) => !readable(o.text))) found.push("unreadable");
  if (q.options.length > MAX_OPTIONS) found.push("many-options");
  if (q.picture) found.push("picture");
  if (q.equation) found.push("equation");
  return found.sort((a, b) => (PROBLEMS[a][0] === "error" ? 0 : 1) - (PROBLEMS[b][0] === "error" ? 0 : 1));
}

export const isError = (code) => PROBLEMS[code][0] === "error";
