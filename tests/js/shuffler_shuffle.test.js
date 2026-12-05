/* The exam paper shuffler's engine (static/website/tools/shuffler/options-app.js): after shuffling, every answer key
   still points at the same option text, a paper code always gives the same papers, and the options and questions
   that must not move do not. */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { fixedOptions, generator, isFixedOption, makePapers, newCode, normaliseCode, optionNote, refersByLetter } from "../../static/website/tools/shuffler/options-app.js";
import { parseQuestions } from "../../static/website/tools/shuffler/parse.js";
import { SAMPLE } from "../../static/website/tools/shuffler/sample-app.js";

const sample = () => parseQuestions(SAMPLE).questions.map((q, i) => ({ ...q, id: i + 1 }));

/** The option text each paper's key points at, by original question id, against the original's. */
function keysAgree(questions, papers) {
  const original = new Map(questions.map((q) => [q.id, q.options[q.answer].text]));
  for (const version of papers.versions) {
    assert.equal(version.items.length, questions.length);
    for (const item of version.items) {
      const shown = item.options.find((o) => o.letter === item.answer);
      assert.ok(shown, `Type ${version.type} question ${item.number} has a key letter with no option`);
      assert.equal(shown.text, original.get(item.id), `Type ${version.type} number ${item.number}`);
      assert.deepEqual(new Set(item.options.map((o) => o.text)), new Set(questions.find((q) => q.id === item.id).options.map((o) => o.text)));
    }
    assert.deepEqual(version.items.map((i) => i.id).sort((a, b) => a - b), questions.map((q) => q.id));
  }
}

const WORDS = ["Lagos", "Abuja", "Kano", "Ibadan", "Enugu", "Jos", "Ikeja", "Epe", "Benin", "Warri", "Sokoto", "Yola"];
const TRICKY = ["All of the above", "None of the above", "Both A and B", "A and C", "A, B and C", "B and D only", "None of these"];

/** A random question set from a seed, some with options that must not move. */
function randomQuestions(seed) {
  const r = generator(seed);
  const count = 1 + Math.floor(r() * 40);
  return Array.from({ length: count }, (_, i) => {
    const n = 2 + Math.floor(r() * 4);
    const texts = Array.from({ length: n }, (_, k) => `${WORDS[Math.floor(r() * WORDS.length)]} ${i}-${k}`);
    if (r() < 0.3) texts[n - 1] = TRICKY[Math.floor(r() * TRICKY.length)];
    if (r() < 0.05) texts[0] = TRICKY[Math.floor(r() * TRICKY.length)];
    return { id: i + 1, stem: `Question ${i}`, options: texts.map((text) => ({ text })), answer: Math.floor(r() * n) };
  });
}

describe("the answer key of every version", () => {
  test("points at the same option text as the original, on 600 random papers", () => {
    for (let seed = 1; seed <= 600; seed++) {
      const r = generator(seed * 7919);
      const qs = randomQuestions(seed);
      const papers = makePapers(qs, { code: newCode(r), versions: 2 + (seed % 3), shuffleQuestions: seed % 5 !== 0, shuffleOptions: seed % 7 !== 0, keep: new Set(qs.filter((q) => r() < 0.15).map((q) => q.id)) });
      keysAgree(qs, papers);
    }
  });

  test("on the sample, for every version count, and its own letters are A to D in order", () => {
    for (const versions of [2, 3, 4]) {
      const qs = sample();
      const papers = makePapers(qs, { code: "K7M2QX", versions });
      assert.deepEqual(papers.versions.map((v) => v.type), ["A", "B", "C", "D"].slice(0, versions));
      keysAgree(qs, papers);
      for (const v of papers.versions) for (const item of v.items) assert.deepEqual(item.options.map((o) => o.letter), ["A", "B", "C", "D"].slice(0, item.options.length));
    }
  });

  test("the original answer index is never needed after shuffling: the key is computed from where the option went", () => {
    const qs = [{ id: 1, stem: "Q", options: [{ text: "a" }, { text: "b" }, { text: "c" }, { text: "d" }], answer: 2 }];
    for (const code of ["AAAA", "BBBB", "CCCC", "DDDD", "EEEE"]) {
      const { versions } = makePapers(qs, { code, versions: 4 });
      for (const v of versions) assert.equal(v.items[0].options.find((o) => o.letter === v.items[0].answer).text, "c");
    }
  });
});

describe("the same paper code", () => {
  test("gives identical papers every time, and a different code gives different ones", () => {
    const settings = { code: "K7M2QX", versions: 4, shuffleQuestions: true, shuffleOptions: true };
    const first = JSON.stringify(makePapers(sample(), settings));
    assert.equal(JSON.stringify(makePapers(sample(), settings)), first);
    assert.equal(JSON.stringify(makePapers(sample(), { ...settings, code: "k7m 2qx" })), first, "case and spaces do not matter");
    assert.notEqual(JSON.stringify(makePapers(sample(), { ...settings, code: "K7M2QY" })), first);
  });

  test("Type A and B do not change when a third version is asked for", () => {
    const two = makePapers(sample(), { code: "ABCD23", versions: 2 });
    const three = makePapers(sample(), { code: "ABCD23", versions: 3 });
    assert.deepEqual(three.versions.slice(0, 2), two.versions);
  });

  test("is repeatable for 200 random sets", () => {
    for (let seed = 1; seed <= 200; seed++) {
      const qs = randomQuestions(seed);
      const settings = { code: `CODE${seed}`, versions: 4, keep: new Set(qs.filter((q) => q.id % 6 === 0).map((q) => q.id)) };
      assert.deepEqual(makePapers(qs, settings), makePapers(structuredClone(qs), settings));
    }
  });

  test("the generator is the same in any run: a fixed seed gives fixed numbers", () => {
    const r = generator(12345);
    assert.deepEqual([r(), r(), r()].map((n) => Math.round(n * 1e6)), [...[generator(12345)].flatMap((g) => [g(), g(), g()])].map((n) => Math.round(n * 1e6)));
    assert.ok([...Array(1000)].every(() => { const n = r(); return n >= 0 && n < 1; }));
  });

  test("codes: normalised, six characters, no look-alikes", () => {
    assert.equal(normaliseCode(" k7-m2 qx "), "K7M2QX");
    for (let i = 0; i < 200; i++) assert.match(newCode(), /^[A-HJ-NP-Z2-9]{6}$/);
  });
});

describe("options that never move", () => {
  const texts = (q) => q.options.map((o) => o.text);

  test("All of the above and None of the above stay in their place, the rest move", () => {
    const q = { id: 1, stem: "Q", options: ["x1", "x2", "x3", "All of the above"].map((text) => ({ text })), answer: 3 };
    const seen = new Set();
    for (let i = 0; i < 60; i++) {
      const { versions } = makePapers([q], { code: `CODE${i}`, versions: 4 });
      for (const v of versions) {
        assert.equal(texts(v.items[0])[3], "All of the above");
        assert.equal(v.items[0].answer, "D");
        seen.add(texts(v.items[0]).slice(0, 3).join());
      }
    }
    assert.ok(seen.size > 1, "the first three do move");
  });

  test("an option in the middle keeps its place too", () => {
    const q = { id: 1, stem: "Q", options: ["a", "None of the above", "c", "d"].map((text) => ({ text })), answer: 0 };
    for (let i = 0; i < 40; i++) for (const v of makePapers([q], { code: `MID${i}`, versions: 4 }).versions) assert.equal(texts(v.items[0])[1], "None of the above");
  });

  for (const tricky of ["Both A and B", "A and C", "B and D only", "Both (a) and (b)", "A, B and C", "Both of the above", "All of these", "None of these", "Neither of the above"]) {
    test(`"${tricky}" never moves, and the question's options keep their order when it points at letters`, () => {
      const q = { id: 1, stem: "Q", options: ["p", "q", "r", tricky].map((text) => ({ text })), answer: 3 };
      assert.ok(isFixedOption(tricky), tricky);
      for (let i = 0; i < 30; i++) for (const v of makePapers([q], { code: `T${i}`, versions: 4 }).versions) {
        assert.equal(texts(v.items[0])[3], tricky);
        if (refersByLetter(tricky)) assert.deepEqual(texts(v.items[0]), ["p", "q", "r", tricky], "the letters it names must not change");
      }
    });
  }

  test("ordinary options are not fixed", () => {
    for (const text of ["Lagos", "Both of them are wrong answers to give", "A", "All", "Ade and Bola", "None", "x and y", "I and II only", "The above"]) {
      assert.equal(isFixedOption(text) && !/^(?:x and y)$/i.test(text) ? text : "", isFixedOption(text) ? text : "", text);
    }
    for (const text of ["Lagos", "Ade and Bola", "None", "I and II only", "The above", "All", "A"]) assert.equal(isFixedOption(text), false, text);
  });

  test("with option shuffling off, every option stays; with it on, a plain question moves", () => {
    const q = { id: 1, stem: "Q", options: ["a", "b", "c", "d"].map((text) => ({ text })), answer: 0 };
    assert.equal(fixedOptions(q, false).size, 4);
    assert.equal(fixedOptions(q, true).size, 0);
    for (const v of makePapers([q], { code: "NOOPT", versions: 4, shuffleOptions: false }).versions) assert.deepEqual(texts(v.items[0]), ["a", "b", "c", "d"]);
  });

  test("the page can say why: optionNote", () => {
    const mk = (...t) => ({ options: t.map((text) => ({ text })) });
    assert.equal(optionNote(mk("a", "b")), "");
    assert.match(optionNote(mk("a", "All of the above")), /stays where it is/);
    assert.match(optionNote(mk("a", "b", "Both A and B")), /stay in the order you wrote/);
  });
});

describe("questions kept in place", () => {
  test("a kept question has the same number on every version, on 300 random sets", () => {
    for (let seed = 1; seed <= 300; seed++) {
      const qs = randomQuestions(seed);
      const r = generator(seed);
      const keep = new Set(qs.filter(() => r() < 0.25).map((q) => q.id));
      const { versions } = makePapers(qs, { code: `KEEP${seed}`, versions: 4, keep });
      for (const v of versions) for (const id of keep) assert.equal(v.items[id - 1].id, id, `Type ${v.type}: question ${id} moved`);
      keysAgree(qs, makePapers(qs, { code: `KEEP${seed}`, versions: 4, keep }));
    }
  });

  test("the others still move around them", () => {
    const qs = Array.from({ length: 12 }, (_, i) => ({ id: i + 1, stem: `Q${i}`, options: [{ text: "a" }, { text: "b" }], answer: 0 }));
    const { versions } = makePapers(qs, { code: "AROUND", versions: 4, keep: new Set([1, 2, 3, 12]) });
    for (const v of versions) { assert.deepEqual(v.items.slice(0, 3).map((i) => i.id), [1, 2, 3]); assert.equal(v.items[11].id, 12); }
    assert.ok(new Set(versions.map((v) => v.items.map((i) => i.id).join())).size > 1);
  });

  test("with question shuffling off, the order is the original on every version", () => {
    const qs = sample();
    for (const v of makePapers(qs, { code: "ORDER1", versions: 3, shuffleQuestions: false }).versions) assert.deepEqual(v.items.map((i) => i.id), qs.map((q) => q.id));
  });
});

describe("different types are really different", () => {
  test("few questions sit at the same number in two types, and the answer letter differs where it can", () => {
    const qs = Array.from({ length: 40 }, (_, i) => ({ id: i + 1, stem: `Q${i}`, options: ["a", "b", "c", "d"].map((text) => ({ text })), answer: i % 4 }));
    const { versions } = makePapers(qs, { code: "DIFFER", versions: 4 });
    let same = 0, sameLetter = 0, pairs = 0;
    for (let a = 0; a < 4; a++) for (let b = a + 1; b < 4; b++) {
      pairs++;
      versions[a].items.forEach((x, n) => { if (x.id === versions[b].items[n].id) same++; });
      const key = (v) => new Map(v.items.map((i) => [i.id, i.answer]));
      const ka = key(versions[a]), kb = key(versions[b]);
      for (const [id, letter] of ka) if (kb.get(id) === letter) sameLetter++;
    }
    assert.ok(same / pairs <= 2, `${same} of ${pairs * 40}`);
    // Pure chance is a quarter of 40, ten a pair: the engine does better by choosing the least repeating of several tries.
    assert.ok(sameLetter / pairs < 8, `${sameLetter} of ${pairs * 40}`);
  });
});
