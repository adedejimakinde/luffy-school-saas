/* The pricing page's calculator (static/website/cost-app.js). */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { children, cost, MAX, naira, working } from "../../static/website/cost-app.js";

const secondary = (count, price = 1500) => ({ count, price, one: "student", many: "students" });
const primary = (count, price = 400) => ({ count, price, one: "pupil", many: "pupils" });

describe("the cost calculator", () => {
  test("300 students at 1,500: a term, the first session, every session after", () => {
    assert.deepEqual(cost([secondary(300), primary(0)]), { term: 450000, first: 900000, later: 1350000 });
  });

  test("200 pupils at 400, with no secondary at all", () => {
    assert.deepEqual(cost([secondary(0), primary(200)]), { term: 80000, first: 160000, later: 240000 });
  });

  test("a school with both pays each child at their own section's price", () => {
    assert.deepEqual(cost([secondary(300), primary(200)]), { term: 530000, first: 1060000, later: 1590000 });
  });

  test("every row of both tables", () => {
    const tables = [
      [secondary, { 100: [150000, 300000, 450000], 200: [300000, 600000, 900000], 500: [750000, 1500000, 2250000], 1000: [1500000, 3000000, 4500000] }],
      [primary, { 100: [40000, 80000, 120000], 200: [80000, 160000, 240000], 300: [120000, 240000, 360000], 500: [200000, 400000, 600000] }],
    ];
    for (const [section, rows] of tables) {
      for (const [count, [term, first, later]] of Object.entries(rows)) {
        assert.deepEqual(cost([section(Number(count))]), { term, first, later });
      }
    }
  });

  test("it follows the prices it is given", () => {
    assert.equal(cost([secondary(100, 1800), primary(100, 450)]).term, 225000);
  });

  test("the sum in words names only the sections with anybody in them", () => {
    assert.equal(working([secondary(300), primary(0)]), "300 students at ₦1,500");
    assert.equal(working([secondary(0), primary(1)]), "1 pupil at ₦400");
    assert.equal(working([secondary(1200), primary(200)]), "1,200 students at ₦1,500, 200 pupils at ₦400");
    assert.equal(working([secondary(0), primary(0)]), "");
  });

  test("naira has the sign and the commas", () => {
    assert.equal(naira(0), "₦0");
    assert.equal(naira(1350000), "₦1,350,000");
  });

  test("what is typed is read as whole children, and never more than the cap", () => {
    assert.equal(children("300"), 300);
    assert.equal(children("1,200"), 1200);
    assert.equal(children(""), 0);
    assert.equal(children("abc"), 0);
    assert.equal(children("-5"), 5);
    assert.equal(children("99999999"), MAX);
  });
});
