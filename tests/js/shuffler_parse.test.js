/* The exam paper shuffler's reader (static/website/tools/shuffler/parse.js): every way a teacher writes a number,
   an option and the answer, what is flagged, and that an answer is never guessed. */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { EQUATION, PICTURE, editQuestion, parseQuestions, problemsOf, questionText } from "../../static/website/tools/shuffler/parse.js";
import { SAMPLE } from "../../static/website/tools/shuffler/sample-app.js";

const one = (text) => parseQuestions(text).questions;
const shape = (q) => ({ stem: q.stem, options: q.options.map((o) => o.text), answer: q.answer });
const LAGOS = { stem: "What is the capital of Lagos State?", options: ["Ikeja", "Abuja", "Ibadan", "Epe"], answer: 0 };

describe("question numbers", () => {
  for (const [name, first] of [["1.", "1."], ["1)", "1)"], ["(1)", "(1)"], ["Q1", "Q1"], ["Q1.", "Q1."], ["Q.1", "Q.1"], ["Question 1:", "Question 1:"], ["1 .", "1 ."], ["1.What", "1."]]) {
    test(`"${name}" starts a question`, () => {
      const text = name === "1.What" ? "1.What is the capital of Lagos State?\nA. Ikeja\nB. Abuja\nC. Ibadan\nD. Epe\nAnswer: A" : `${first} What is the capital of Lagos State?\nA. Ikeja\nB. Abuja\nC. Ibadan\nD. Epe\nAnswer: A`;
      const [q, ...rest] = one(text);
      assert.deepEqual(shape(q), LAGOS);
      assert.equal(rest.length, 0);
    });
  }

  test("a number is not taken from 1.5 or from a score in the stem, but is from '10. 5 + 5'", () => {
    const qs = one("9. A rod is\n1.5 m long. How many cm?\nA. 15\nB. 150\nAnswer: B\n10. 5 + 5 = ?\nA. 10\nB. 11\nAnswer: A");
    assert.equal(qs.length, 2);
    assert.equal(qs[0].stem, "A rod is 1.5 m long. How many cm?");
    assert.equal(qs[1].stem, "5 + 5 = ?");
  });

  test("questions with no numbers at all are split on blank lines", () => {
    const qs = one("What is 2 + 2?\nA. 3\nB. 4\nAnswer: B\n\nWhat is 3 + 3?\nA. 6\nB. 7\nAnswer: A");
    assert.deepEqual(qs.map(shape), [{ stem: "What is 2 + 2?", options: ["3", "4"], answer: 1 }, { stem: "What is 3 + 3?", options: ["6", "7"], answer: 0 }]);
  });

  test("an unnumbered Word paragraph run is split after each Answer line", () => {
    const qs = one("What is 2 + 2?\nA. 3\nB. 4\nAnswer: B\nWhat is 3 + 3?\nA. 6\nB. 7\nAnswer: A");
    assert.equal(qs.length, 2);
  });
});

describe("options", () => {
  for (const [name, a, b, c, d] of [["A.", "A.", "B.", "C.", "D."], ["A)", "A)", "B)", "C)", "D)"], ["(a)", "(a)", "(b)", "(c)", "(d)"], ["a)", "a)", "b)", "c)", "d)"], ["(A)", "(A)", "(B)", "(C)", "(D)"], ["a.", "a.", "b.", "c.", "d."]]) {
    test(`${name} on separate lines`, () => {
      assert.deepEqual(shape(one(`1. What is the capital of Lagos State?\n${a} Ikeja\n${b} Abuja\n${c} Ibadan\n${d} Epe\nAnswer: A`)[0]), LAGOS);
    });
    test(`${name} all on one line`, () => {
      assert.deepEqual(shape(one(`1. What is the capital of Lagos State?\n${a} Ikeja  ${b} Abuja  ${c} Ibadan  ${d} Epe\nAnswer: A`)[0]), LAGOS);
    });
  }

  test("options on the same line as the question", () => {
    assert.deepEqual(shape(one("1. What is the capital of Lagos State? A. Ikeja B. Abuja C. Ibadan D. Epe Answer: A")[0]), LAGOS);
  });

  test("two options on one line and two on the next", () => {
    assert.deepEqual(shape(one("1. What is the capital of Lagos State?\nA. Ikeja   B. Abuja\nC. Ibadan   D. Epe\nAnswer: A")[0]), LAGOS);
  });

  test("a long option wraps onto the next line, and a long stem onto several", () => {
    const [q] = one("1. A very long stem that\ncontinues here.\nA. First part of\nthe first option\nB. Second\nAnswer: A");
    assert.equal(q.stem, "A very long stem that continues here.");
    assert.deepEqual(q.options.map((o) => o.text), ["First part of the first option", "Second"]);
  });

  test("a word like 'A.M.' in a stem is not an option", () => {
    const [q] = one("1. At 6 A.M. the bell rings. When does it ring?\nA. Morning\nB. Evening\nAnswer: A");
    assert.equal(q.stem, "At 6 A.M. the bell rings. When does it ring?");
    assert.equal(q.options.length, 2);
  });

  test("a letter that is skipped (A, B, D) is still read and 'Answer: D' still means that option", () => {
    const [q] = one("1. Pick one\nA. one\nB. two\nD. four\nAnswer: D");
    assert.deepEqual(q.options.map((o) => o.text), ["one", "two", "four"]);
    assert.equal(q.answer, 2);
  });

  test("five options are read, six are flagged", () => {
    assert.equal(one("1. Pick\nA. a1\nB. b1\nC. c1\nD. d1\nE. e1\nAnswer: E")[0].options.length, 5);
    const six = one("1. Pick\nA. a1\nB. b1\nC. c1\nD. d1\nE. e1\nF. f1\nAnswer: F")[0];
    assert.ok(problemsOf(six).includes("many-options"));
  });
});

describe("the correct answer", () => {
  const body = "1. What is 2 + 2?\nA. 3\nB. 4\nC. 5\nD. 6\n";
  for (const [name, text, answer] of [
    ["Answer: B", `${body}Answer: B`, 1], ["Ans: B", `${body}Ans: B`, 1], ["ans: b", `${body}ans: b`, 1], ["Answer - C", `${body}Answer - C`, 2],
    ["Answer: (d)", `${body}Answer: (d)`, 3], ["Correct Answer: B", `${body}Correct Answer: B`, 1], ["Ans B. 4", `${body}Ans B. 4`, 1],
    ["*B. 60", "1. What is 2 + 2?\nA. 3\n*B. 4\nC. 5\nD. 6", 1], ["* B)", "1. What is 2 + 2?\nA) 3\nB) 4\n* C) 5\nD) 6", 2], ["*(d)", "1. What is 2 + 2?\n(a) 3\n(b) 4\n(c) 5\n*(d) 6", 3],
    ["one-line star", "1. What is 2 + 2?\nA. 3  B. 4  *C. 5  D. 6", 2], ["Answer at the end of the options line", "1. What is 2 + 2?\nA. 3  B. 4  C. 5  D. 6  Ans: D", 3],
  ]) {
    test(name, () => {
      const [q] = one(text);
      assert.equal(q.answer, answer);
      assert.deepEqual(problemsOf(q), []);
    });
  }

  test("the star is not left in the option text", () => {
    assert.deepEqual(one("1. Q?\nA. 3\n*B. 60")[0].options.map((o) => o.text), ["3", "60"]);
  });

  test("no answer is marked: none is chosen, and it is flagged", () => {
    const q = one(body)[0];
    assert.equal(q.answer, null);
    assert.deepEqual(problemsOf(q), ["no-answer"]);
  });

  test("two different answers: none is chosen", () => {
    const q = one(`${body}Answer: B\n`.replace("B. 4", "*B. 4").replace("C. 5", "*C. 5"))[0];
    assert.equal(q.answer, null);
    assert.deepEqual(problemsOf(q), ["two-answers"]);
    const clash = one("1. Q?\nA. a\n*B. b\nC. c\nAnswer: C")[0];
    assert.equal(clash.answer, null);
    assert.ok(problemsOf(clash).includes("two-answers"));
  });

  test("a star and an Answer line that agree are one answer", () => {
    assert.equal(one("1. Q?\nA. a\n*B. b\nAnswer: B")[0].answer, 1);
  });

  test("an answer that is not a letter, or not one of the options, is not guessed", () => {
    const words = one("1. What is 2 + 2?\nA. 3\nB. 4\nAnswer: 4")[0];
    assert.equal(words.answer, null);
    assert.deepEqual(problemsOf(words), ["bad-answer"]);
    const far = one("1. Q?\nA. 3\nB. 4\nAnswer: E")[0];
    assert.equal(far.answer, null);
    assert.deepEqual(problemsOf(far), ["bad-answer"]);
  });

  test("'Answer all questions' is not an answer line", () => {
    const [q] = one("1. Q?\nA. 3\nB. 4\nAnswer: B\n\nAnswer all questions in section B.");
    assert.equal(q.answer, 1);
  });
});

describe("what is flagged", () => {
  test("fewer than 2 options", () => {
    assert.ok(problemsOf(one("1. Only one?\nA. yes\nAnswer: A")[0]).includes("few-options"));
    assert.ok(problemsOf(one("1. Just a stem with no options at all")[0]).includes("few-options"));
  });
  test("text that could not be read: an empty stem or option, or replacement characters", () => {
    assert.ok(problemsOf(one("1.\nA. a\nB. b\nAnswer: A")[0]).includes("unreadable"));
    assert.ok(problemsOf(one("1. Fine?\nA. a\nB. \nAnswer: A")[0]).includes("unreadable"));
    assert.ok(problemsOf(one("1. Caf�?\nA. a\nB. b\nAnswer: A")[0]).includes("unreadable"));
  });
  test("a picture and an equation are warnings, not errors", () => {
    const [q] = one(`1. Look at the figure.${PICTURE} Find x ${EQUATION}\nA. a\nB. b\nAnswer: A`);
    assert.deepEqual(problemsOf(q), ["picture", "equation"]);
  });
  test("a picture on a line of its own goes to the question it sits in, or the next when a question just ended", () => {
    const qs = one(`1. Stem\n${PICTURE}\nA. a\nB. b\nAnswer: A\n${PICTURE}\n2. Next\nA. a\nB. b\nAnswer: B`);
    assert.deepEqual(qs.map((q) => q.picture), [true, true]);
    const alone = one(`1. Stem\nA. a\nB. b\nAnswer: A\n\n${PICTURE}\n2. Next\nA. a\nB. b\nAnswer: B`);
    assert.deepEqual(alone.map((q) => q.picture), [false, true]);
  });
  test("lines before the first question, and words after the last, are left out and listed, never glued on", () => {
    const { questions, skipped } = parseQuestions("JSS 2 MATHEMATICS\nFirst Term\n\n1. Q?\nA. a\nB. b\nAnswer: A\n\nEND OF PAPER");
    assert.deepEqual(skipped, ["JSS 2 MATHEMATICS", "First Term", "END OF PAPER"]);
    assert.deepEqual(questions[0].options.map((o) => o.text), ["a", "b"]);
  });
  test("more than 200 questions are cut and said to be", () => {
    const many = Array.from({ length: 205 }, (_, i) => `${i + 1}. Q${i}?\nA. a\nB. b\nAnswer: A`).join("\n");
    const { questions, truncated } = parseQuestions(many);
    assert.equal(questions.length, 200);
    assert.equal(truncated, true);
  });
});

describe("editing one question", () => {
  test("the text of a question, read back, keeps its answer while the chosen option's words are there", () => {
    const [q] = one("1. What is 2 + 2?\nA. 3\nB. 4\nC. 5\nAnswer: B");
    const next = editQuestion(q, "What is two plus two?\nA. 5\nB. 4\nC. 3");
    assert.equal(next.stem, "What is two plus two?");
    assert.equal(next.answer, 1);
    assert.equal(editQuestion(q, "What is two plus two?\nA. 5\nB. 44\nC. 3").answer, null);
  });
  test("questionText and editQuestion round-trip", () => {
    const [q] = one("1. Simplify 3x + 5x.\nA. 15x\nB. 8x\nC. 8x²\nAnswer: B");
    assert.deepEqual(shape(editQuestion(q, questionText(q))), shape(q));
  });
  test("a new option can be added by typing a line", () => {
    const [q] = one("1. Q?\nA. a\nB. b\nAnswer: B");
    const next = editQuestion(q, "Q?\nA. a\nB. b\nC. c");
    assert.equal(next.options.length, 3);
    assert.equal(next.answer, 1);
  });
});

describe("the sample", () => {
  test("is 10 questions in mixed formats, each with its answer and none flagged", () => {
    const qs = one(SAMPLE);
    assert.equal(qs.length, 10);
    assert.deepEqual(qs.map((q) => q.answer), [1, 0, 1, 2, 2, 1, 2, 2, 3, 1]);
    for (const q of qs) assert.deepEqual(problemsOf(q), []);
    assert.deepEqual(qs.map((q) => q.label), ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]);
  });
});
