/* The class position and grade calculator's sums (static/website/tools/calc.js). */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { buildResults, copyText, describeScale, gradeFor, gradeForRatio, ordinal, parseScore, rankTotals, tableOf, UNIT } from "../../static/website/tools/calc.js";

const U = (n) => Math.round(n * UNIT);
const sheet = (rows, headers = ["Name", "CA", "Exam"]) => ({ headers, rows });
const run = (rows, options = {}, roles = ["name", "score", "score"], headers) =>
  buildResults(sheet(rows, headers), roles, { mode: "one", scale: "jss", ...options });

describe("ordinals", () => {
  test("1st 2nd 3rd 4th and the teens", () => {
    const want = { 1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 10: "10th", 11: "11th", 12: "12th", 13: "13th", 14: "14th", 21: "21st", 22: "22nd", 23: "23rd", 24: "24th", 101: "101st", 111: "111th", 112: "112th", 113: "113th", 121: "121st" };
    for (const [n, text] of Object.entries(want)) assert.equal(ordinal(+n), text, n);
  });
});

describe("positions", () => {
  test("three on 89 share 3rd and the next student is 6th", () => {
    const ranks = rankTotals([U(95), U(92), U(89), U(89), U(89), U(80)]);
    assert.deepEqual(ranks.map((r) => `${ordinal(r.rank)}${r.tied ? "=" : ""}`), ["1st", "2nd", "3rd=", "3rd=", "3rd=", "6th"]);
  });

  test("both rules, with the tie at the top, the middle and the bottom", () => {
    for (const [where, totals, skipped, followsOn] of [
      ["top", [88, 88, 61, 50], [1, 1, 3, 4], [1, 1, 2, 3]],
      ["middle", [88, 61, 61, 50], [1, 2, 2, 4], [1, 2, 2, 3]],
      ["bottom", [88, 61, 50, 50], [1, 2, 3, 3], [1, 2, 3, 3]],
      ["two ties", [88, 88, 61, 61, 50], [1, 1, 3, 3, 5], [1, 1, 2, 2, 3]],
    ]) {
      const ranks = (ties) => rankTotals(totals.map(U), ties).map((r) => r.rank);
      assert.deepEqual(ranks("skipped"), skipped, where);
      assert.deepEqual(ranks("follows_on"), followsOn, where);
      assert.deepEqual(ranks(undefined), skipped, `${where}: skipped unless chosen`);
    }
  });

  test("the choice reaches the results and the copied text", () => {
    const rows = [["A", "40", "48"], ["B", "30", "31"], ["C", "31", "30"], ["D", "20", "30"]];
    const position = (ties) => run(rows, ties ? { ties } : {}).students.map((s) => s.position);
    assert.deepEqual(position(), ["1st", "2nd=", "2nd=", "4th"]);
    assert.deepEqual(position("skipped"), ["1st", "2nd=", "2nd=", "4th"]);
    assert.deepEqual(position("follows_on"), ["1st", "2nd=", "2nd=", "3rd"]);
    assert.match(copyText(run(rows, { ties: "follows_on" })), /^3rd {2}D/m);
    assert.equal(run(rows, { ties: "follows_on" }).summary.sharedPositions, 1);
  });

  test("a student with no total has no position and does not push anyone down", () => {
    const ranks = rankTotals([U(50), null, U(70)]);
    assert.deepEqual(ranks, [{ rank: 2, tied: false }, null, { rank: 1, tied: false }]);
  });

  test("totals are compared exactly, not after rounding", () => {
    const ranks = rankTotals([U(89.4), U(89.45), U(89.4)]);
    assert.deepEqual(ranks.map((r) => [r.rank, r.tied]), [[2, true], [1, false], [2, true]]);
  });

  test("decimals add up exactly, so 0.1 + 0.2 ties with 0.3", () => {
    const { students } = run([["A", "0.1", "0.2"], ["B", "0.3", "0"]]);
    assert.deepEqual(students.map((s) => s.position), ["1st=", "1st="]);
  });

  test("results are listed best first, ties in the order given, incomplete last", () => {
    const { students } = run([["Low", "10", "10"], ["Gone", "ABS", "30"], ["Top", "40", "50"], ["Tie1", "20", "20"], ["Tie2", "25", "15"]]);
    assert.deepEqual(students.map((s) => [s.name, s.position]), [["Top", "1st"], ["Tie1", "2nd="], ["Tie2", "2nd="], ["Low", "4th"], ["Gone", ""]]);
  });

  test("twelve in a row use 11th, 12th and 13th", () => {
    const rows = Array.from({ length: 23 }, (_, i) => [`S${i}`, String(100 - i), "0"]);
    const labels = run(rows).students.map((s) => s.position);
    assert.deepEqual([labels[10], labels[11], labels[12], labels[20], labels[21], labels[22]], ["11th", "12th", "13th", "21st", "22nd", "23rd"]);
  });
});

describe("blanks and ABS are not zero", () => {
  test("each kind of missing score", () => {
    for (const cell of ["", "  ", "ABS", "abs", "Absent", "-", "–", "—", "N/A", "nil", undefined, null]) {
      assert.equal(parseScore(cell).kind, "missing", String(cell));
    }
    assert.equal(parseScore("0").kind, "number");
    assert.equal(parseScore("0").units, 0);
  });

  test("text that is not a number is not read as zero", () => {
    assert.equal(parseScore("seventeen").kind, "invalid");
    assert.equal(parseScore("17/20").kind, "invalid");
    assert.equal(parseScore("-5").kind, "invalid");
  });

  test("a student with a blank or ABS is Incomplete, with no position, total or grade, and listed last", () => {
    const { students, summary } = run([["Ada", "18", ""], ["Bayo", "ABS", "40"], ["Chi", "30", "40"]]);
    assert.deepEqual(students.map((s) => s.name), ["Chi", "Ada", "Bayo"]);
    for (const s of students.slice(1)) assert.deepEqual([s.incomplete, s.position, s.total, s.grade], [true, "", null, ""]);
    assert.equal(students[0].position, "1st");
    assert.equal(summary.incomplete, 2);
    assert.equal(summary.count, 3);
  });

  test("a real zero is a score", () => {
    const { students } = run([["Zed", "0", "0"]]);
    assert.deepEqual([students[0].incomplete, students[0].total, students[0].grade], [false, 0, "F"]);
  });

  test("empty rows are skipped and summary rows left out with a note", () => {
    const { students, notes } = run([["Ada", "10", "10"], ["", "", ""], ["Class average", "10", "10"], ["Total", "10", "10"]]);
    assert.equal(students.length, 1);
    assert.match(notes.join(" "), /2 summary rows/);
  });
});

describe("grades at every boundary", () => {
  const jss = [[100, "A"], [70, "A"], [69.99, "B"], [60, "B"], [59.99, "C"], [50, "C"], [49.99, "D"], [45, "D"], [44.99, "E"], [40, "E"], [39.99, "F"], [0, "F"]];
  const sss = [[100, "A1"], [75, "A1"], [74.99, "B2"], [70, "B2"], [69.99, "B3"], [65, "B3"], [64.99, "C4"], [60, "C4"], [59.99, "C5"], [55, "C5"], [54.99, "C6"], [50, "C6"], [49.99, "D7"], [45, "D7"], [44.99, "E8"], [40, "E8"], [39.99, "F9"], [0, "F9"]];
  test("JSS", () => jss.forEach(([score, grade]) => assert.equal(gradeFor(score, "jss"), grade, String(score))));
  test("SSS", () => sss.forEach(([score, grade]) => assert.equal(gradeFor(score, "sss"), grade, String(score))));
  test("no grades", () => assert.equal(gradeFor(80, "none"), ""));
  test("the same boundaries through the exact path", () => {
    for (const [score, grade] of jss) assert.equal(gradeForRatio(U(score), 1, "jss"), grade, String(score));
    for (const [score, grade] of sss) assert.equal(gradeForRatio(U(score), 1, "sss"), grade, String(score));
  });
  test("one subject grades the total", () => {
    const { students } = run([["A", "30", "40"], ["B", "30", "39"]]);
    assert.deepEqual(students.map((s) => s.grade), ["A", "B"]);
  });
  test("the scale is described the way the page says it", () => {
    assert.equal(describeScale("jss"), "A 70 and above, B 60, C 50, D 45, E 40, F below 40");
    assert.equal(describeScale("sss"), "A1 75 and above, B2 70, B3 65, C4 60, C5 55, C6 50, D7 45, E8 40, F9 below 40");
  });
});

describe("several subjects", () => {
  const roles = ["name", "score", "score", "score"];
  const headers = ["Name", "Maths", "English", "Biology"];
  const many = (rows, scale = "jss") => buildResults(sheet(rows, headers), roles, { mode: "many", scale });

  test("the average is the total over the subjects, and the grade is on the average", () => {
    const { students, many: isMany } = many([["Ada", "70", "70", "70"], ["Bayo", "70", "70", "69"], ["Chi", "100", "100", "10"]]);
    assert.ok(isMany);
    assert.deepEqual(students.map((s) => [s.name, s.total / UNIT, s.average / UNIT, s.grade]), [["Ada", 210, 70, "A"], ["Chi", 210, 70, "A"], ["Bayo", 209, 209 / 3, "B"]]);
    assert.deepEqual(students.map((s) => s.position), ["1st=", "1st=", "3rd"]);
  });

  test("an average just under a boundary is not rounded up to it", () => {
    const { students } = many([["Edge", "70", "70", "69.99"]], "jss");
    assert.equal(students[0].grade, "B");
  });

  test("SSS grades the average with the SSS scale", () => {
    assert.equal(many([["Ada", "75", "75", "75"]], "sss").students[0].grade, "A1");
    assert.equal(many([["Ada", "75", "75", "74"]], "sss").students[0].grade, "B2");
  });

  test("one missing subject makes the student Incomplete", () => {
    const { students } = many([["Ada", "70", "ABS", "70"]]);
    assert.equal(students[0].incomplete, true);
    assert.equal(students[0].average, null);
  });

  test("the summary reports the class average of the averages", () => {
    const { summary } = many([["A", "60", "60", "60"], ["B", "80", "80", "80"]]);
    assert.equal(summary.classAverage / UNIT, 70);
    assert.equal(summary.top / UNIT, 240);
  });

  test("an average without subject columns falls back to the total, with a note", () => {
    const result = buildResults(sheet([["A", "150"]], ["Name", "Total"]), ["name", "total"], { mode: "many", scale: "jss" });
    assert.equal(result.many, false);
    assert.equal(result.givenTotal, true);
    assert.match(result.notes.join(" "), /average needs/i);
  });
});

describe("totals, summary and the Total given column", () => {
  test("summary: count, top, average and shared positions", () => {
    const { summary } = run([["A", "30", "40"], ["B", "30", "40"], ["C", "20", "20"], ["D", "10", "10"]]);
    assert.deepEqual([summary.count, summary.top / UNIT, summary.classAverage / UNIT, summary.incomplete, summary.sharedPositions], [4, 70, 50, 0, 1]);
  });

  test("the Total given column is the total when there are no Score columns", () => {
    const { students, givenTotal } = buildResults(sheet([["A", "88"], ["B", "88"], ["C", ""]], ["Name", "Total"]), ["name", "total"], { scale: "jss" });
    assert.ok(givenTotal);
    assert.deepEqual(students.map((s) => [s.name, s.position, s.grade]), [["A", "1st=", "A"], ["B", "1st=", "A"], ["C", "", ""]]);
  });

  test("with Score columns the sheet's own total is not used", () => {
    const result = buildResults(sheet([["A", "10", "20", "999"]], ["Name", "CA", "Exam", "Total"]), ["name", "score", "score", "total"], { scale: "jss" });
    assert.equal(result.students[0].total / UNIT, 30);
    assert.match(result.notes.join(" "), /not used/);
  });
});

describe("copy and export text", () => {
  const results = run([["Damilola Ojo", "30", "64"], ["Tie A", "20", "20"], ["Tie B", "20", "20"], ["Gone", "ABS", "20"]]);

  test("one student per line: position, name, total, grade", () => {
    assert.equal(copyText(results), "1st  Damilola Ojo  94  A\n2nd=  Tie A  40  E\n2nd=  Tie B  40  E\nIncomplete  Gone");
  });

  test("with no grades the line ends at the total", () => {
    assert.equal(copyText(run([["Ada", "10", "20"]], { scale: "none" })), "1st  Ada  30");
  });

  test("several subjects name the average", () => {
    const many = buildResults(sheet([["Ada", "60", "70"]], ["Name", "Maths", "English"]), ["name", "score", "score"], { mode: "many", scale: "jss" });
    assert.equal(copyText(many), "1st  Ada  130 (average 65)  B");
  });

  test("the sheet has a heading row, numbers as numbers, and the same order", () => {
    const { head, rows, numeric } = tableOf(results);
    assert.deepEqual(head, ["Position", "Name", "CA", "Exam", "Total", "Grade"]);
    assert.deepEqual(rows[0].values, ["1st", "Damilola Ojo", 30, 64, 94, "A"]);
    assert.deepEqual(rows[3].cells.slice(0, 2), ["Incomplete", "Gone"]);
    assert.deepEqual(numeric, [false, false, true, true, true, false]);
  });
});
