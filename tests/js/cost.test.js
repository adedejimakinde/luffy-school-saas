/* The pricing page's calculator (static/website/cost-app.js). */

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { cost, MAX, naira, students } from "../../static/website/cost-app.js";

describe("the cost calculator", () => {
  test("300 students at 1,500: a term, the first session, every session after", () => {
    assert.deepEqual(cost(300, 1500), { term: 450000, first: 900000, later: 1350000 });
  });

  test("every row of the table", () => {
    const rows = { 100: [150000, 300000, 450000], 200: [300000, 600000, 900000], 500: [750000, 1500000, 2250000], 1000: [1500000, 3000000, 4500000] };
    for (const [count, [term, first, later]] of Object.entries(rows)) {
      assert.deepEqual(cost(Number(count), 1500), { term, first, later });
    }
  });

  test("it follows the price it is given", () => {
    assert.equal(cost(100, 1800).term, 180000);
  });

  test("naira has the sign and the commas", () => {
    assert.equal(naira(0), "₦0");
    assert.equal(naira(1350000), "₦1,350,000");
  });

  test("what is typed is read as whole students, and never more than the cap", () => {
    assert.equal(students("300"), 300);
    assert.equal(students("1,200"), 1200);
    assert.equal(students(""), 0);
    assert.equal(students("abc"), 0);
    assert.equal(students("-5"), 5);
    assert.equal(students("99999999"), MAX);
  });
});
