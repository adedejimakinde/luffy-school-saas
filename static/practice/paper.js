/**
 * The free CBT practice's sums (`docs/cbt-practice.md`): a paper's questions in order,
 * the score per subject and in total, the time used, and the result as text to copy.
 *
 * Pure: no page, no storage, no network. The paper is what `/tools/cbt-practice/paper/`
 * sent, `{ mode, sections: [{ subject, name, items: [{ id, stem, options, answer }] }], seconds }`,
 * and an attempt is what `app.js` keeps of it in the browser.
 */

import { formatLeft } from "../sit/clock.js";

/** Where the result says it was made, and where to practise again. */
export const SITE = "www.classnode.co/tools/cbt-practice/";

/** Every question of the paper, in order, each with its section's index and its number within it. */
export function itemsOf(paper) {
  const out = [];
  (paper.sections || []).forEach((section, s) => {
    section.items.forEach((item, i) => out.push({ ...item, section: s, number: i + 1, of: section.items.length }));
  });
  return out;
}

/** The first question of each section, as an index into `itemsOf()`. */
export function sectionStarts(paper) {
  const starts = [];
  let at = 0;
  for (const section of paper.sections || []) {
    starts.push(at);
    at += section.items.length;
  }
  return starts;
}

const chosenOf = (answers, item) => {
  const value = answers[String(item.id)];
  return value === undefined || value === null ? null : Number(value);
};

/**
 * The score: each subject out of 100 from the share it got right, rounded to a whole
 * number, and the total as the sum of the subjects (out of 400 for a full mock).
 */
export function score(paper, answers = {}) {
  const subjects = (paper.sections || []).map((section) => {
    const questions = section.items.length;
    const correct = section.items.filter((item) => chosenOf(answers, item) === Number(item.answer)).length;
    const answered = section.items.filter((item) => chosenOf(answers, item) !== null).length;
    return {
      subject: section.subject,
      name: section.name,
      questions,
      answered,
      correct,
      score: questions ? Math.round((correct * 100) / questions) : 0,
    };
  });
  return {
    subjects,
    total: subjects.reduce((sum, s) => sum + s.score, 0),
    outOf: subjects.length * 100,
    correct: subjects.reduce((sum, s) => sum + s.correct, 0),
    questions: subjects.reduce((sum, s) => sum + s.questions, 0),
  };
}

/** What happened to one question: "right", "wrong" or "blank". */
export function outcome(item, answers = {}) {
  const chosen = chosenOf(answers, item);
  if (chosen === null) return "blank";
  return chosen === Number(item.answer) ? "right" : "wrong";
}

/** Milliseconds used: from the start to the submit, never past the time allowed. */
export function usedMs(attempt) {
  const end = Math.min(attempt.finishedAt ?? attempt.deadline, attempt.deadline);
  return Math.max(0, end - attempt.startedAt);
}

/** "18:32 of 26:40". */
export function timeUsed(attempt) {
  return `${formatLeft(usedMs(attempt))} of ${formatLeft(attempt.paper.seconds * 1000)}`;
}

/** The result as plain text, to paste into a chat or a note. */
export function copyText(attempt, result = score(attempt.paper, attempt.answers)) {
  const lines = ["My JAMB-style CBT practice result on Classnode"];
  for (const s of result.subjects) lines.push(`${s.name}: ${s.score}/100 (${s.correct} of ${s.questions} correct)`);
  if (result.subjects.length > 1) lines.push(`Total: ${result.total}/${result.outOf}`);
  lines.push(`Time used: ${timeUsed(attempt)}`);
  lines.push(`Practise free at ${SITE}`);
  return lines.join("\n");
}
