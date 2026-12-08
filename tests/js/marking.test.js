/**
 * The marking screen: save on blur, one mark per request.
 *
 * Every state is a pure function of an API body, so the flow is walked here
 * without a browser. What it walks is `gradebook/api.py`'s actual answer set:
 * a 200 carrying the new version and total, a 409 carrying somebody else's
 * value, a 423, a 422, and a 401 that is two states.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { applySave, dismiss, fromSheet, fromWhere, htmlFor, mount } from "../../static/marking/app.js";
import { REFUSAL, SAVE, refusalFor } from "../../static/marking/api.js";
import * as states from "../../static/marking/states.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const WHERE = {
  user_id: 5,
  term_id: 7,
  term: "2025/2026 First term",
  assessments: [{ id: 3, name: "First CA", subject: "Mathematics", max_score: 20 }],
  classes: [{ id: 11, name: "JSS 1A", level: 1 }],
};

const SHEET = {
  assessment_id: 3,
  assessment: "First CA",
  subject: "Mathematics",
  term: "2025/2026 First term",
  class_group_id: 11,
  class_group: "JSS 1A",
  max_score: 20,
  locked: false,
  locked_reason: null,
  rows: [
    { student_membership_id: 1, student: "Ada Obi", value: null, version: null, max_score: 20, total: { scored: 0, available: 0, marked: 0 } },
    { student_membership_id: 2, student: "Emeka Nwosu", value: 12, version: 4, max_score: 20, total: { scored: 12, available: 20, marked: 1 } },
  ],
};

function serve(routes) {
  return async (url, options = {}) => {
    if (url === "/api/csrf/") return { status: 200, json: async () => ({ csrf_token: "t" }) };
    for (const [match, answer] of routes) {
      if (url.includes(match)) {
        const value = typeof answer === "function" ? answer(options) : answer;
        return { status: value.status, json: async () => value.body };
      }
    }
    throw new Error(`no stub for ${url}`);
  };
}

const state = () => fromSheet({ ok: true, body: SHEET });

// -- the refusals are not one refusal ---------------------------------------

test("403 and 404 are different answers with different remedies", () => {
  assert.equal(refusalFor(403, {}), REFUSAL.NOT_A_MARKER);
  assert.equal(refusalFor(404, {}), REFUSAL.WRONG_HOST);
});

test("the refusal a bursar reads does not offer her the staff door", () => {
  const html = states.notAMarker({ detail: "Marking is done by a teacher." });

  assert.doesNotMatch(html, /staff-sign-in/);
  assert.match(html, /school office/i);
});

// -- nought is a mark --------------------------------------------------------

test("a mark of 0 is drawn, and an unmarked cell is not", () => {
  // Truthiness cannot tell these apart, and a cell rendered `value || ""`
  // would print nothing for a child who scored nought.
  const html = states.sheet({
    ...SHEET,
    rows: [
      { student_membership_id: 1, student: "Ada Obi", value: 0, version: 2, max_score: 20, total: { scored: 0, available: 20, marked: 1 } },
      { student_membership_id: 2, student: "Emeka Nwosu", value: null, version: null, max_score: 20, total: { scored: 0, available: 0, marked: 0 } },
    ],
  });

  assert.match(html, /id="mark-1"[^>]*value="0"/);
  assert.match(html, /id="mark-2"[^>]*value=""/);
});

test("an unmarked cell carries no version, so the next save is an insert", () => {
  // Empty, not `0`: null is what tells `set_score()` this must be an insert,
  // and `0` would be a version claim about a row that does not exist.
  const html = states.sheet(SHEET);

  assert.match(html, /id="mark-1"[^>]*data-version=""/);
  assert.match(html, /id="mark-2"[^>]*data-version="4"/);
});

// -- the locked sheet --------------------------------------------------------

test("a locked sheet disables every cell before anybody types", () => {
  // The whole reason the flag is on the payload. Without it a teacher types a
  // mark into a cell that cannot accept it and learns from the 423 after.
  const html = states.sheet({
    ...SHEET,
    locked: true,
    locked_reason: "JSS 1A — 2025/2026 First term is submitted by teacher.",
  });

  assert.match(html, /id="mark-1"[^>]*disabled/);
  assert.match(html, /id="mark-2"[^>]*disabled/);
  assert.match(html, /submitted by teacher/);
});

test("a 423 from a save locks the whole sheet, not the one cell", () => {
  // Nothing the page can reload reopens a term, so retrying one cell is a loop
  // that never terminates.
  const after = applySave(state(), 1, {
    ok: false,
    outcome: SAVE.LOCKED,
    body: { detail: "JSS 1A — First term has been released to parents." },
  });

  assert.equal(after.locked, true);
  assert.match(htmlFor(after), /released to parents/);
});

// -- the conflict ------------------------------------------------------------

test("a conflict names the other person's value, not merely that it moved", () => {
  // "Somebody changed this" is not useful to a teacher; "saved as 17" is.
  const after = applySave(state(), 2, {
    ok: false,
    outcome: SAVE.CONFLICT,
    body: {
      detail: "That mark changed while you were typing.",
      current: { student_membership_id: 2, value: 17, version: 5, max_score: 20, total: { scored: 17, available: 20, marked: 1 } },
    },
  });

  const html = htmlFor(after);
  assert.match(html, /Saved as 17 by somebody else/);
  // Redrawn to *their* version, so the teacher's next save is a deliberate
  // overwrite rather than a second conflict.
  assert.match(html, /id="mark-2"[^>]*value="17"/);
  assert.match(html, /id="mark-2"[^>]*data-version="5"/);
});

test("a conflict whose current is null says cleared, not a new number", () => {
  // A real outcome and a different one: the mark was taken back while this one
  // was being typed.
  const after = applySave(state(), 2, {
    ok: false,
    outcome: SAVE.CONFLICT,
    body: { detail: "That mark changed.", current: null },
  });

  const html = htmlFor(after);
  assert.match(html, /cleared this mark/i);
  assert.match(html, /id="mark-2"[^>]*value=""/);
  assert.match(html, /id="mark-2"[^>]*data-version=""/);
});

test("a rejected number is kept so it can be corrected", () => {
  // Clearing it would throw away the only copy of what the teacher typed. This
  // test used to assert only the sentence, and the box was in fact redrawn with
  // the server's value — the claim in its name was not what it checked.
  const after = applySave(state(), 1, {
    ok: false,
    outcome: SAVE.INVALID,
    body: { detail: "A mark cannot be more than 20." },
  }, 25);

  const html = htmlFor(after);
  assert.match(html, /cannot be more than 20/);
  assert.match(html, /id="mark-1"[^>]*value="25"/);
  assert.equal(after.locked, false, "an invalid number closed the sheet");
});

// -- no refused value is lost (docs/offline.md, requirement 8; slice S2) -----

const CURRENT = { student_membership_id: 2, value: 17, version: 5, max_score: 20, total: { scored: 17, available: 20, marked: 1 } };

test("a conflict keeps the teacher's number in the note, and the box is theirs", () => {
  const after = applySave(state(), 2, {
    ok: false,
    outcome: SAVE.CONFLICT,
    body: { detail: "moved", current: CURRENT },
  }, 19);

  const html = htmlFor(after);
  // The box is the other person's mark and version, so overwriting is deliberate.
  assert.match(html, /id="mark-2"[^>]*value="17"[^>]*data-version="5"/);
  assert.match(html, /Saved as 17 by somebody else\. You entered 19\./);
  // Two answers, both named: the school's stays, or the teacher's goes over it.
  assert.match(html, /data-action="keep-theirs" data-child="2">Keep the school&#39;s|data-action="keep-theirs" data-child="2">Keep the school's/);
  assert.match(html, /data-action="use-mine" data-child="2">Use mine/);
});

test("a locked sheet keeps the number that did not land", () => {
  const after = applySave(state(), 2, {
    ok: false,
    outcome: SAVE.LOCKED,
    body: { detail: "JSS 1A's results are submitted." },
  }, 19);

  const html = htmlFor(after);
  assert.equal(after.locked, true);
  assert.match(html, /Not saved\. You entered 19\./);
  assert.match(html, /data-action="dismiss" data-child="2"/);
  assert.doesNotMatch(html, /data-action="retry"/, "a locked sheet offers no retry");
});

test("a refusal of authority keeps the sheet and the number, and closes the boxes", () => {
  // It used to replace the whole sheet with "you cannot enter marks here".
  const after = applySave(state(), 2, {
    ok: false,
    refusal: REFUSAL.NOT_A_MARKER,
    body: { detail: "Kemi Bello cannot enter marks at St Mary's." },
  }, 19);

  const html = htmlFor(after);
  assert.equal(after.step, "sheet");
  assert.match(html, /cannot enter marks at St Mary/);
  assert.match(html, /Not saved\. You entered 19\./);
  assert.match(html, /id="mark-1"[^>]* disabled/);
});

test("a failed connection keeps the number in the box, with Try again", () => {
  const after = applySave(state(), 2, {
    ok: false,
    refusal: REFUSAL.BROKEN,
    body: { detail: "TypeError: Failed to fetch" },
  }, 19);

  const html = htmlFor(after);
  assert.equal(after.step, "sheet", "the sheet was replaced and the mark went with it");
  assert.match(html, /id="mark-2"[^>]*value="19"/);
  assert.match(html, /the connection failed/);
  assert.match(html, /data-action="retry" data-child="2"/);
});

test("a lapsed session keeps the sheet, says how to get back, and keeps the number", () => {
  const after = applySave(state(), 2, {
    ok: false,
    refusal: REFUSAL.EXPIRED,
    body: { code: "session_expired" },
  }, 19);

  const html = htmlFor(after, { portal: "portal.example.test" });
  assert.equal(after.step, "sheet");
  assert.match(html, /Your session has ended\./);
  // A new tab, so this one — and the marks in it — is still here afterwards.
  assert.match(html, /href="\/\/portal\.example\.test\/staff-sign-in\/" target="_blank"/);
  assert.match(html, /id="mark-2"[^>]*value="19"/);
  assert.match(html, /data-action="retry" data-child="2"/);
});

test("dismissing is the only thing that forgets a kept number", () => {
  const held = applySave(state(), 1, {
    ok: false,
    outcome: SAVE.INVALID,
    body: { detail: "A mark cannot be more than 20." },
  }, 25);

  const after = dismiss(held, 1);
  const html = htmlFor(after);
  assert.doesNotMatch(html, /value="25"/);
  assert.doesNotMatch(html, /cannot be more than 20/);
  assert.doesNotMatch(html, /data-action="dismiss"/);
});

test("Try again sends the kept number with the version the cell was drawn with", async () => {
  forgetToken();
  const sent = [];
  let connected = false;
  const root = fakeRoot({ portal: "portal.example.test" });
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: async (url, options = {}) => {
      if (options.method === "PUT") {
        if (!connected) throw new TypeError("Failed to fetch");
        sent.push(JSON.parse(options.body));
        return { status: 200, json: async () => ({ ...SHEET.rows[1], value: 19, version: 5 }) };
      }
      return serve([
        ["/api/gradebook/where/", { status: 200, body: WHERE }],
        ["/sheet/", { status: 200, body: SHEET }],
      ])(url, options);
    },
  });
  await root.click({ "data-action": "pick-assessment", "data-assessment": "3" });
  await root.click({ "data-action": "pick-class", "data-class": "11" });

  await root.blur({ "data-child": "2", "data-version": "4" }, "19");
  assert.match(root.innerHTML, /id="mark-2"[^>]*value="19"/, "the failed mark left the box");
  assert.match(root.innerHTML, /the connection failed/);

  connected = true;
  await root.click({ "data-action": "retry", "data-child": "2" });

  // The same key as the attempt that failed: if that one had landed after all,
  // this is answered from its receipt rather than judged again (D3).
  assert.deepEqual(sent, [{ value: 19, expected_version: 4, key: "key-1" }]);
  assert.doesNotMatch(root.innerHTML, /the connection failed/);
  assert.doesNotMatch(root.innerHTML, /data-action="retry"/);
});

test("a save that worked clears the note it is replacing", () => {
  const conflicted = applySave(state(), 2, {
    ok: false,
    outcome: SAVE.CONFLICT,
    body: { detail: "moved", current: { student_membership_id: 2, value: 17, version: 5, max_score: 20, total: { scored: 17, available: 20, marked: 1 } } },
  });

  const fixed = applySave(conflicted, 2, {
    ok: true,
    cell: { student_membership_id: 2, value: 19, version: 6, max_score: 20, total: { scored: 19, available: 20, marked: 1 } },
  });

  assert.doesNotMatch(htmlFor(fixed), /somebody else/);
  assert.match(htmlFor(fixed), /id="mark-2"[^>]*value="19"/);
});

// -- the blur is the save ----------------------------------------------------

test("blurring a cell saves it, with the version it was drawn with", async () => {
  forgetToken();
  const sent = [];
  const root = fakeRoot({ portal: "portal.example.test" });
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: serve([
      ["/api/gradebook/where/", { status: 200, body: WHERE }],
      ["/sheet/", { status: 200, body: SHEET }],
      [
        "/scores/",
        (options) => {
          sent.push(JSON.parse(options.body));
          return {
            status: 200,
            body: { student_membership_id: 2, value: 15, version: 5, max_score: 20, total: { scored: 15, available: 20, marked: 1 } },
          };
        },
      ],
    ]),
  });

  await root.click({ "data-action": "pick-assessment", "data-assessment": "3" });
  await root.click({ "data-action": "pick-class", "data-class": "11" });
  await root.blur({ "data-child": "2", "data-version": "4" }, "15");

  assert.deepEqual(sent, [{ value: 15, expected_version: 4, key: "key-1" }]);
  // Redrawn from the response, not from a local guess: the total is the
  // server's sum and a page that recomputed it would be a second implementation
  // free to disagree.
  assert.match(root.innerHTML, /id="mark-2"[^>]*value="15"/);
  assert.match(root.innerHTML, /id="mark-2"[^>]*data-version="5"/);
});

test("an unmarked cell sends a null version, which the server reads as an insert", async () => {
  forgetToken();
  const sent = [];
  const root = fakeRoot({});
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: serve([
      ["/api/gradebook/where/", { status: 200, body: WHERE }],
      ["/sheet/", { status: 200, body: SHEET }],
      ["/scores/", (options) => {
        sent.push(JSON.parse(options.body));
        return { status: 200, body: { student_membership_id: 1, value: 8, version: 1, max_score: 20, total: { scored: 8, available: 20, marked: 1 } } };
      }],
    ]),
  });

  await root.click({ "data-action": "pick-assessment", "data-assessment": "3" });
  await root.click({ "data-action": "pick-class", "data-class": "11" });
  await root.blur({ "data-child": "1", "data-version": "" }, "8");

  assert.deepEqual(sent, [{ value: 8, expected_version: null, key: "key-1" }]);
});

test("blurring an emptied cell saves nothing", async () => {
  // An emptied cell is not a mark of nought, and unmarking is a different
  // route. Sending 0 here would record a score nobody gave.
  forgetToken();
  const sent = [];
  const root = fakeRoot({});
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: serve([
      ["/api/gradebook/where/", { status: 200, body: WHERE }],
      ["/sheet/", { status: 200, body: SHEET }],
      ["/scores/", (options) => { sent.push(JSON.parse(options.body)); return { status: 200, body: {} }; }],
    ]),
  });

  await root.click({ "data-action": "pick-assessment", "data-assessment": "3" });
  await root.click({ "data-action": "pick-class", "data-class": "11" });
  await root.blur({ "data-child": "1", "data-version": "" }, "   ");

  assert.deepEqual(sent, [], "an empty cell was sent as a mark");
});

test("emptying a box that holds a mark takes the mark back, and does not write a zero", async () => {
  // Ada has none and Emeka has 12 at version 4. Emptying Emeka's box is a DELETE naming the version
  // it was drawn with, and the cell is redrawn from the answer: empty, no version, no total.
  forgetToken();
  const calls = [];
  const root = fakeRoot({});
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: async (url, options = {}) => {
      if (url.includes("/scores/")) {
        calls.push([options.method, url, options.body]);
        return {
          status: 200,
          json: async () => ({ student_membership_id: 2, value: null, version: null, max_score: 20, total: { scored: 0, available: 0, marked: 0 } }),
        };
      }
      return serve([
        ["/api/gradebook/where/", { status: 200, body: WHERE }],
        ["/sheet/", { status: 200, body: SHEET }],
      ])(url, options);
    },
  });

  await root.click({ "data-action": "pick-assessment", "data-assessment": "3" });
  await root.click({ "data-action": "pick-class", "data-class": "11" });
  await root.blur({ "data-child": "2", "data-version": "4" }, "");

  assert.deepEqual(calls, [["DELETE", "/api/gradebook/assessments/3/scores/2/?expected_version=4", undefined]]);
  assert.match(root.innerHTML, /id="mark-2"[^>]*value=""[^>]*data-version=""/);
  assert.doesNotMatch(root.innerHTML, /id="mark-2"[^>]*value="0"/);
});

test("emptying a box over a mark somebody else changed is a conflict, said as a clear", async () => {
  forgetToken();
  const root = fakeRoot({});
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: serve([
      ["/api/gradebook/where/", { status: 200, body: WHERE }],
      ["/sheet/", { status: 200, body: SHEET }],
      ["/scores/", {
        status: 409,
        body: { detail: "moved", current: { student_membership_id: 2, value: 17, version: 5, max_score: 20, total: { scored: 17, available: 20, marked: 1 } } },
      }],
    ]),
  });

  await root.click({ "data-action": "pick-assessment", "data-assessment": "3" });
  await root.click({ "data-action": "pick-class", "data-class": "11" });
  await root.blur({ "data-child": "2", "data-version": "4" }, "");

  assert.match(root.innerHTML, /Saved as 17 by somebody else\. You cleared it\./);
  assert.doesNotMatch(root.innerHTML, /You entered \./);
  assert.match(root.innerHTML, /id="mark-2"[^>]*value="17"/, "the box shows the mark that is there now");
});

test("blurring a cell on a locked sheet sends nothing", async () => {
  forgetToken();
  const sent = [];
  const root = fakeRoot({});
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: serve([
      ["/api/gradebook/where/", { status: 200, body: WHERE }],
      ["/sheet/", { status: 200, body: { ...SHEET, locked: true, locked_reason: "submitted" } }],
      ["/scores/", (options) => { sent.push(JSON.parse(options.body)); return { status: 200, body: {} }; }],
    ]),
  });

  await root.click({ "data-action": "pick-assessment", "data-assessment": "3" });
  await root.click({ "data-action": "pick-class", "data-class": "11" });
  await root.blur({ "data-child": "1", "data-version": "" }, "8");

  assert.deepEqual(sent, [], "a locked sheet accepted a write");
});

// -- no current term, and the hosts -----------------------------------------

test("no current term is its own screen, not a refusal and not a guess", () => {
  const s = fromWhere({ ok: true, body: { term_id: null, term: null, assessments: [], classes: [] } });

  assert.equal(s.step, "no-term");
  assert.match(htmlFor(s), /No term is open/);
});

test("on the portal the page says where the work is", async () => {
  const root = fakeRoot({ portal: "portal.example.test" });
  await mount(root, {
    mint: () => "key-1",
    schedule: () => {},
    fetchImpl: serve([["/api/gradebook/where/", { status: 404, body: { detail: "No gradebook on this host." } }]]),
  });

  assert.match(root.innerHTML, /school's own web address/i);
  assert.doesNotMatch(root.innerHTML, /data-action="sign-out"/, "a 404 proved a session it cannot prove");
});

test("an expired session and no session are different sentences", () => {
  const expired = htmlFor({ step: REFUSAL.EXPIRED }, { portal: "portal.example.test" });
  const never = htmlFor({ step: REFUSAL.SIGNED_OUT }, { portal: "portal.example.test" });

  assert.match(expired, /session has ended/i);
  assert.match(never, /Please sign in/i);
  for (const html of [expired, never]) {
    assert.match(html, /\/\/portal\.example\.test\/staff-sign-in\//);
  }
});

test("with no portal domain there is a sentence and no link", () => {
  const html = htmlFor({ step: REFUSAL.SIGNED_OUT }, { portal: "" });

  assert.doesNotMatch(html, /<a /);
  assert.match(html, /go back to the sign-in page/i);
});

test("a school name typed into the admin cannot execute in a teacher's browser", () => {
  const html = states.sheet({ ...SHEET, class_group: '<img src=x onerror="alert(1)">' });

  assert.doesNotMatch(html, /<img/);
  assert.match(html, /&lt;img/);
});

// -- once the term has subject assignments -----------------------------------

const NARROWED = {
  ...WHERE,
  narrowed: true,
  classes: [],
  pairs: [{ subject_id: 1, class_group_id: 11 }, { subject_id: 2, class_group_id: 12 }],
  assessments: [
    { id: 3, name: "First CA", subject: "Mathematics", max_score: 20, class_group_id: 11, class_group: "JSS 1A" },
    { id: 4, name: "First CA", subject: "English", max_score: 20, class_group_id: 12, class_group: "JSS 1B" },
  ],
};

test("a narrowed teacher is offered each paper with its class, and no class to mix it with", () => {
  const html = states.choose(NARROWED);

  assert.match(html, /data-assessment="3" data-class="11">Mathematics &middot; First CA, JSS\u00a01A /);
  assert.match(html, /data-assessment="4" data-class="12">English &middot; First CA, JSS\u00a01B /);
  assert.doesNotMatch(html, /pick-class|Which class/);
});

test("a narrowed teacher given nothing is told to ask the principal", () => {
  const html = states.choose({ ...NARROWED, assessments: [], pairs: [], may_set_up: true });

  assert.match(html, /No subjects for you yet/);
  assert.match(html, /Ask the principal to give you your subjects and classes\./);
  assert.doesNotMatch(html, /No classes yet|Add your classes|school office/);
});

test("a narrowed teacher with subjects and no papers yet is told the papers come later", () => {
  const html = states.choose({ ...NARROWED, assessments: [], pairs: [{ subject_id: 1, class_group_id: 11 }] });

  assert.match(html, /No papers to mark yet/);
  assert.match(html, /Once this term&#39;s papers are added|Once this term's papers are added/);
  assert.doesNotMatch(html, /No classes yet|Ask the principal/);
});

test("until the term has assignments the page is the two lists it always was", () => {
  const html = states.choose(WHERE);

  assert.match(html, /data-action="pick-assessment" data-assessment="3">Mathematics &middot; First CA </);
  assert.match(html, /Which class\?.*data-action="pick-class"/s);
});

test("one tap on a narrowed teacher's paper opens that class's sheet", async () => {
  forgetToken();
  const asked = [];
  const root = fakeRoot({ portal: "portal.example.test" });
  await mount(root, {
    schedule: () => {},
    fetchImpl: async (url, options = {}) => {
      if (url.includes("/sheet/")) asked.push(url);
      return serve([
        ["/api/gradebook/where/", { status: 200, body: NARROWED }],
        ["/sheet/", { status: 200, body: SHEET }],
      ])(url, options);
    },
  });

  await root.click({ "data-action": "pick-assessment", "data-assessment": "3", "data-class": "11" });

  assert.deepEqual(asked, ["/api/gradebook/assessments/3/sheet/?class_group_id=11"]);
  assert.match(root.innerHTML, /data-state="sheet"/);
});
