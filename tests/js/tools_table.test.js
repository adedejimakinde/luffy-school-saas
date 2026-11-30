/* Header detection, role guessing, and reading CSV and pasted text (static/website/tools/table.js, parse.js). */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { parseCsv, parsePaste } from "../../static/website/tools/parse.js";
import { findTable, guessMode, guessRoles, guessScale, previewKinds } from "../../static/website/tools/table.js";

describe("finding the header", () => {
  test("skips a title row and blank rows, and ignores S/N and Position", () => {
    const table = findTable([
      ["Crestfield College, JSS 2A Mathematics"],
      [],
      ["", "", ""],
      ["S/N", "Student Name", "CA 1", "CA 2", "Exam", "Position"],
      ["1", "Ada Obi", "18", "17", "52", ""],
      ["2", "Bayo Ade", "15", "14", "40", ""],
    ]);
    assert.deepEqual(table.headers, ["S/N", "Student Name", "CA 1", "CA 2", "Exam", "Position"]);
    assert.equal(table.rows.length, 2);
    assert.deepEqual(table.titles, ["Crestfield College, JSS 2A Mathematics"]);
    assert.deepEqual(guessRoles(table), ["ignore", "name", "score", "score", "score", "ignore"]);
  });

  test("a title with two cells is still a title", () => {
    const table = findTable([["School", "Crestfield"], ["Class", "JSS 2A"], ["Name", "Maths", "English"], ["Ada", "70", "80"]]);
    assert.deepEqual(table.headers, ["Name", "Maths", "English"]);
  });

  test("a sheet with no header at all gets plain column names and still finds the name", () => {
    const table = findTable([["Ada Obi", "18", "17"], ["Bayo Ade", "15", "14"]]);
    assert.equal(table.headed, false);
    assert.deepEqual(guessRoles(table), ["name", "score", "score"]);
  });

  test("the header repeated on a later page is not a student", () => {
    const table = findTable([["Name", "CA", "Exam"], ["Ada", "10", "50"], ["Name", "CA", "Exam"], ["Bayo", "12", "40"]]);
    assert.deepEqual(table.rows.map((r) => r[0]), ["Ada", "Bayo"]);
  });

  test("empty columns are dropped", () => {
    const table = findTable([["Name", "", "CA"], ["Ada", "", "10"]]);
    assert.deepEqual(table.headers, ["Name", "CA"]);
  });
});

describe("guessing each column's role", () => {
  test("name, admission number, scores, and a Total given that is only used alone", () => {
    const table = findTable([
      ["No.", "Admission No.", "Full Name", "Total", "Grade", "Remark"],
      ["1", "A/001", "Ada Obi", "89", "A", "Good"],
      ["2", "A/002", "Bayo Ade", "75", "A", "Good"],
    ]);
    assert.deepEqual(guessRoles(table), ["ignore", "admission", "name", "total", "ignore", "ignore"]);
  });

  test("a Total beside CA and exam columns is worked out again, so it is ignored", () => {
    const table = findTable([["Name", "CA1", "CA2", "Exam", "Total"], ["Ada", "10", "10", "60", "80"]]);
    assert.deepEqual(guessRoles(table), ["name", "score", "score", "score", "ignore"]);
  });

  test("Average, Position and Grade columns already on the sheet are ignored", () => {
    const table = findTable([["Name", "Maths", "English", "Average", "Position"], ["Ada", "60", "70", "65", "1st"]]);
    assert.deepEqual(guessRoles(table), ["name", "score", "score", "ignore", "ignore"]);
  });

  test("a column of words that is not called Name is the name when there is none", () => {
    const table = findTable([["Pupil", "CA", "Exam"], ["Ada Obi", "10", "50"]]);
    assert.deepEqual(guessRoles(table), ["name", "score", "score"]);
    const bare = findTable([["Learner", "CA", "Exam"], ["Ada Obi", "10", "50"], ["Bayo Ade", "12", "40"]]);
    assert.equal(guessRoles(bare)[0], "name");
  });

  test("only one column is the name and one the admission number", () => {
    const table = findTable([["Name", "Student Name", "CA"], ["Ada", "Ada Obi", "10"]]);
    assert.equal(guessRoles(table).filter((r) => r === "name").length, 1);
  });
});

describe("one subject or several", () => {
  const modeOf = (headers) => {
    const table = findTable([headers, headers.map((_, i) => (i ? "50" : "Ada"))]);
    return guessMode(table, guessRoles(table));
  };
  test("CA and exam columns are one subject", () => {
    assert.equal(modeOf(["Name", "CA 1", "CA 2", "Exam"]), "one");
    assert.equal(modeOf(["Name", "1st CA", "2nd CA", "Exam"]), "one");
    assert.equal(modeOf(["Name", "Test", "Assignment", "Exam"]), "one");
    assert.equal(modeOf(["Name", "Score"]), "one");
  });
  test("subject names are several subjects", () => {
    assert.equal(modeOf(["Name", "Mathematics", "English", "Biology"]), "many");
    assert.equal(modeOf(["Name", "Maths", "Civic Education"]), "many");
  });
  test("five or more columns with no CA words are several subjects", () => {
    assert.equal(modeOf(["Name", "A1", "A2", "A3", "A4", "A5"]), "many");
  });
});

describe("JSS or SSS", () => {
  test("SSS and SS 1, 2 and 3 are senior secondary", () => {
    for (const text of ["SSS 2 Physics", "sss1.xlsx", "SS 1A results", "SS2", "ss 3", "Class: SS3 Science", "SSS"]) assert.equal(guessScale(text), "sss", text);
  });
  test("JSS 2 is not SSS, whatever else is said", () => {
    for (const text of ["JSS 2", "JSS2A", "jss 3 maths.xlsx", "JSS 1", "Junior Secondary School 2", "SS1x"]) {
      assert.equal(guessScale(text), text === "SS1x" ? "sss" : "jss", text);
    }
    assert.equal(guessScale("JSS 2 results", "Class JSS 2B"), "jss");
  });
  test("nothing said means JSS, and a file name, header or title can say SSS", () => {
    assert.equal(guessScale("scores.xlsx", ["Name", "CA"]), "jss");
    assert.equal(guessScale("scores.xlsx", ["Name", "SS 2 Exam"]), "sss");
    assert.equal(guessScale("class-sss1.csv", "", undefined), "sss");
  });
});

describe("highlighting what is not a number", () => {
  test("text in a score column is flagged; blank, ABS and dashes are flagged as missing", () => {
    const table = findTable([["Name", "CA", "Exam"], ["Ada", "10", "fifty"], ["Bayo", "ABS", ""], ["Chi", "-", "40"]]);
    const kinds = previewKinds(table, guessRoles(table));
    assert.deepEqual(kinds, [["", "", "invalid"], ["", "missing", "missing"], ["", "missing", ""]]);
  });
  test("only the first eight rows", () => {
    const rows = [["Name", "CA"], ...Array.from({ length: 20 }, (_, i) => [`S${i}`, "5"])];
    assert.equal(previewKinds(findTable(rows), ["name", "score"]).length, 8);
  });
});

describe("CSV", () => {
  test("quotes, commas inside quotes, doubled quotes, and a blank line", () => {
    assert.deepEqual(parseCsv('Name,CA\n"Obi, Ada",18\n"Say ""hi""",5\n\nBayo,ABS\n'), [["Name", "CA"], ["Obi, Ada", "18"], ['Say "hi"', "5"], ["Bayo", "ABS"]]);
  });
  test("semicolons, Windows line ends and a byte order mark", () => {
    assert.deepEqual(parseCsv("﻿Name;CA;Exam\r\nAda;10;50\r\n"), [["Name", "CA", "Exam"], ["Ada", "10", "50"]]);
  });
  test("a newline inside quotes stays in the cell", () => {
    assert.deepEqual(parseCsv('Name,CA\n"Ada\nObi",10'), [["Name", "CA"], ["Ada\nObi", "10"]]);
  });
  test("a title line with a comma does not change the separator", () => {
    assert.deepEqual(parseCsv("Crestfield, Lagos\nName;CA;Exam\nAda;1;2\nBayo;3;4"), [["Crestfield, Lagos"], ["Name", "CA", "Exam"], ["Ada", "1", "2"], ["Bayo", "3", "4"]]);
  });
});

describe("paste", () => {
  test("tab separated, from Excel or Sheets", () => {
    assert.deepEqual(parsePaste("Name\tCA\tExam\nAda Obi\t18\t52\nBayo\t15\t40"), [["Name", "CA", "Exam"], ["Ada Obi", "18", "52"], ["Bayo", "15", "40"]]);
  });
  test("comma separated", () => {
    assert.deepEqual(parsePaste("Name,CA,Exam\nAda Obi,18,52"), [["Name", "CA", "Exam"], ["Ada Obi", "18", "52"]]);
  });
  test("lines of Name 18 17 52, with the trailing numbers as scores", () => {
    const rows = parsePaste("Ada Obi 18 17 52\nBayo Ade Olu 15 14 40\n3. Chi Eze 10 9 ABS");
    assert.deepEqual(rows, [["Name", "Score 1", "Score 2", "Score 3"], ["Ada Obi", "18", "17", "52"], ["Bayo Ade Olu", "15", "14", "40"], ["Chi Eze", "10", "9", "ABS"]]);
  });
  test("a short line is padded with blanks, not zeros", () => {
    const rows = parsePaste("Ada 18 17 52\nBayo 15 14");
    assert.deepEqual(rows[2], ["Bayo", "15", "14", ""]);
  });
  test("a heading line over WhatsApp style lines names the columns", () => {
    const rows = parsePaste("Name CA Exam\nAda Obi 18 52\nBayo 15 40");
    assert.deepEqual(rows[0], ["Name", "CA", "Exam"]);
    assert.equal(rows.length, 3);
  });
  test("a leading serial number is not part of the name, but a name with a number in it keeps it", () => {
    assert.equal(parsePaste("1 Ada Obi 18 17\n2) Bayo Ade 15 14")[1][0], "Ada Obi");
    assert.equal(parsePaste("1) Bayo Ade 15 14\nAda 2nd 10 10")[2][0], "Ada 2nd");
  });
  test("a name with a comma in it, typed in WhatsApp, is not split", () => {
    assert.deepEqual(parsePaste("Obi, Ada 18 17\nAde, Bayo 15 14").map((r) => r[0]).slice(1), ["Obi, Ada", "Ade, Bayo"]);
  });
  test("nothing pasted gives no rows", () => {
    assert.deepEqual(parsePaste("  \n\n"), []);
    assert.deepEqual(parsePaste("no scores here"), []);
  });
});
