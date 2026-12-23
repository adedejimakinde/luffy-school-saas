/**
 * The national CA upload page (`results/national_ca_api.py`), and the parts of
 * other pages it leans on: the NIN and NLIN on a child's record, a previous
 * school's CA, the NIN and NLIN list on the roll import, and the school's
 * national numbers on the page itself.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { firstTerm, mount } from "../../static/national-ca/app.js";
import { checkUrl } from "../../static/national-ca/api.js";
import * as states from "../../static/national-ca/states.js";
import { childAsked } from "../../static/roll/app.js";
import { nationalSection, priorSection } from "../../static/roll/states.js";
import * as importStates from "../../static/roll-import/states.js";
import { afterIds } from "../../static/roll-import/app.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const DOOR = {
  terms: [
    { term_id: 3, session: "2026/2027", name: "first", label: "First term", is_current: true },
    { term_id: 2, session: "2025/2026", name: "third", label: "Third term", is_current: false },
  ],
  classes: [{ class_group_id: 11, name: "JSS 1A" }],
  may_mark_uploaded: true,
  may_reopen: true,
};

const PROBLEMS = [
  { key: "nsin", title: "The school's NSIN is not recorded.", items: [], fix_label: "Fill it in under National numbers", fix_href: "#national" },
  {
    key: "no-nin", title: "1 child has no NIN recorded.",
    items: [{ text: "Ada Obi (JSS 1A)", href: "/roll/?child=1" }],
    fix_label: "Fill them in from a spreadsheet", fix_href: "/roll/import/#national-ids",
  },
];

const CHECK = {
  term: "2026/2027 First term",
  problems: PROBLEMS,
  classes: [{ class_group_id: 11, name: "JSS 1A", state: "approved", approved: true, children: 4, uploaded: null, reopened: null }],
};

const UPLOADED = {
  ...CHECK,
  problems: [],
  classes: [{ ...CHECK.classes[0], uploaded: { at: "2027-01-12", by: "Mrs Bello" } }],
};

function serve(routes, seen = []) {
  return async (url, options = {}) => {
    seen.push({ url, options });
    if (url === "/api/csrf/") return { status: 200, json: async () => ({ csrf_token: "t" }) };
    for (const [match, answer] of routes) {
      if (url.includes(match)) {
        const value = typeof answer === "function" ? answer(options, url) : answer;
        return {
          status: value.status,
          json: async () => value.body,
          blob: async () => value.blob,
          clone() {
            return this;
          },
          headers: { get: (name) => (value.headers || {})[name] || null },
        };
      }
    }
    throw new Error(`no stub for ${url}`);
  };
}

test("a visit starts on this term, else the first offered", () => {
  assert.equal(firstTerm(DOOR.terms), 3);
  assert.equal(firstTerm([{ term_id: 9, is_current: false }]), 9);
  assert.equal(firstTerm([]), null);
});

test("the check asks for one class or every class, never a NIN", () => {
  assert.equal(checkUrl({ termId: 3, classGroupId: "" }), "/api/results/national-ca/check/?term_id=3");
  assert.equal(checkUrl({ termId: 3, classGroupId: 11 }), "/api/results/national-ca/check/?term_id=3&class_group_id=11");
});

test("the readiness check comes first, in words, with a link to fix each", () => {
  const html = states.page({ door: DOOR, picked: { termId: 3 }, check: CHECK });

  assert.ok(html.indexOf("Readiness check") < html.indexOf("Download the file"));
  assert.match(html, /The school&#39;s NSIN is not recorded\./);
  assert.match(html, /href="#national"/);
  assert.match(html, /href="\/roll\/\?child=1"/);
  assert.match(html, /href="\/roll\/import\/#national-ids"/);
  assert.match(html, /2 things to fix/);
});

test("nothing in the way says so", () => {
  const html = states.readiness([]);

  assert.match(html, /data-readiness="clear"/);
  assert.match(html, /Nothing stands in the way/);
});

test("an approved class can be marked as uploaded, and then says when and by whom", () => {
  const before = states.page({ door: DOOR, picked: { termId: 3 }, check: CHECK });
  assert.match(before, /data-action="mark" data-class="11"/);

  const after = states.page({ door: DOOR, picked: { termId: 3 }, check: UPLOADED });
  assert.doesNotMatch(after, /data-action="mark"/);
  assert.match(after, /Uploaded on 12 Jan 2027 by Mrs Bello/);
  assert.match(after, /data-action="open-reopen" data-class="11"/);
});

test("without the authority there is no button to press", () => {
  const html = states.page({ door: { ...DOOR, may_mark_uploaded: false, may_reopen: false }, picked: {}, check: UPLOADED });

  assert.doesNotMatch(html, /data-action="mark"/);
  assert.doesNotMatch(html, /data-action="open-reopen"/);
});

test("a class not yet approved offers no file and no upload", () => {
  const draft = { ...CHECK, classes: [{ ...CHECK.classes[0], approved: false, state: "not yet submitted" }] };
  const html = states.page({ door: DOOR, picked: {}, check: draft });

  assert.match(html, /data-format="xlsx" disabled/);
  assert.doesNotMatch(html, /data-action="mark"/);
});

test("a reopened class says why", () => {
  const reopened = {
    ...UPLOADED,
    classes: [{ ...UPLOADED.classes[0], reopened: { at: "2027-01-20", by: "Mrs Bello", reason: "A mark was keyed wrong." } }],
  };
  const html = states.page({ door: DOOR, picked: {}, check: reopened });

  assert.match(html, /Reopened on 20 Jan 2027 by Mrs Bello: A mark was keyed wrong\./);
  assert.match(html, /data-action="mark"|Uploaded on/);
});

test("the page loads the door, then checks this term", async () => {
  forgetToken();
  const seen = [];
  const root = fakeRoot({});
  await mount(root, {
    fetchImpl: serve(
      [
        ["/check/", { status: 200, body: CHECK }],
        ["/api/results/national-ca/", { status: 200, body: DOOR }],
      ],
      seen,
    ),
  });

  assert.match(seen[1].url, /check\/\?term_id=3$/);
  assert.match(root.innerHTML, /Readiness check/);
});

test("a login with no part in it is told so", async () => {
  const root = fakeRoot({});
  await mount(root, {
    fetchImpl: serve([["/api/results/national-ca/", { status: 403, body: { detail: "Not for you." } }]]),
  });

  assert.match(root.innerHTML, /data-state="not-yours"/);
  assert.match(root.innerHTML, /Not for you\./);
});

test("the file comes from a POST and is offered under the server's name", async () => {
  forgetToken();
  const sent = [];
  const root = fakeRoot({});
  await mount(root, {
    fetchImpl: serve([
      ["/check/", { status: 200, body: CHECK }],
      ["/export/", (o) => {
        sent.push({ method: o.method, body: JSON.parse(o.body) });
        return {
          status: 200, blob: "BLOB",
          headers: { "Content-Disposition": 'attachment; filename="national-ca-jss-1a.csv"' },
        };
      }],
      ["/api/results/national-ca/", { status: 200, body: DOOR }],
    ]),
    makeUrl: () => "blob:1",
  });
  await root.click({ "data-action": "export", "data-format": "csv" });

  assert.deepEqual(sent, [{ method: "POST", body: { term_id: 3, class_group_id: null, format: "csv" } }]);
  assert.match(root.innerHTML, /href="blob:1" download="national-ca-jss-1a.csv"/);
});

test("mark as uploaded posts the class and draws the check again", async () => {
  forgetToken();
  let marked = false;
  const root = fakeRoot({});
  await mount(root, {
    fetchImpl: serve([
      ["/check/", () => ({ status: 200, body: marked ? UPLOADED : CHECK })],
      ["/uploaded/", (o) => {
        marked = true;
        assert.deepEqual(JSON.parse(o.body), { term_id: 3, class_group_id: 11 });
        return { status: 200, body: UPLOADED };
      }],
      ["/api/results/national-ca/", { status: 200, body: DOOR }],
    ]),
  });
  await root.click({ "data-action": "mark", "data-class": "11" });

  assert.match(root.innerHTML, /Uploaded on 12 Jan 2027 by Mrs Bello/);
});

test("a reopen with no reason is refused in words, beside the form", async () => {
  forgetToken();
  const root = fakeRoot({});
  await mount(root, {
    fetchImpl: serve([
      ["/check/", { status: 200, body: UPLOADED }],
      ["/reopen/", { status: 422, body: { detail: "Say why the CA is being reopened." } }],
      ["/api/results/national-ca/", { status: 200, body: DOOR }],
    ]),
  });
  await root.click({ "data-action": "open-reopen", "data-class": "11" });
  assert.match(root.innerHTML, /data-form="reopen" data-class="11"/);

  await root.submit({ reason: "  " }, { form: "reopen", class: "11" });

  assert.match(root.innerHTML, /Say why the CA is being reopened\./);
});

// -- a child's record ------------------------------------------------------------

test("the NIN field is drawn only when the server sent a NIN", () => {
  const office = nationalSection({ nlin: "NL-1", nin: "12345678901", may_edit: true });
  assert.match(office, /id="nin"[^>]*value="12345678901"/);

  const withoutNin = nationalSection({ nlin: "NL-1", may_edit: true });
  assert.doesNotMatch(withoutNin, /NIN \(11 digits/);
  assert.match(withoutNin, /value="NL-1"/);
});

test("a refused NIN goes back into its field, not into the note", () => {
  const html = nationalSection(
    { nlin: "", nin: "", may_edit: true },
    { kind: "rejected", form: "national", detail: "A NIN is 11 digits.", typed: { nin: "1234", nlin: "" } },
  );

  assert.match(html, /id="nin"[^>]*value="1234"/);
  assert.match(html, /A NIN is 11 digits\./);
  assert.equal((html.match(/1234/g) || []).length, 1);
});

test("a previous school's CA is history: listed, added to, and never an edit or a delete", () => {
  const html = priorSection({
    rows: [
      {
        prior_id: 1, session: "2026/2027", term: "First term", subject: "Mathematics", ca_total: 31, ca_maximum: 40,
        previous_school_name: "Hope College", previous_school_nsin: "NS-9", teacher_name: "Mr Ade",
        recorded_by: "Mrs Bello", recorded_on: "2027-01-05", replaced: false,
      },
    ],
    may_add: true,
    subjects: [{ subject_id: 4, name: "Mathematics" }],
  });

  assert.match(html, /Mathematics<\/strong>, First term 2026\/2027: 31 of 40\. Hope College \(NSIN NS-9\)/);
  assert.match(html, /data-form="prior-ca"/);
  assert.doesNotMatch(html, /data-action="(edit|delete|remove)/);
  assert.doesNotMatch(priorSection({ rows: [], may_add: false }), /data-form="prior-ca"/);
});

test("adding a previous school's CA asks which class they were in that year", () => {
  const html = priorSection({
    rows: [
      {
        prior_id: 1, session: "2024/2025", term: "First term", subject: "Mathematics", ca_total: 31, ca_maximum: 40,
        previous_school_name: "Hope College", previous_school_nsin: "", teacher_name: "", class_year: "JSS 1",
        recorded_by: "Mrs Bello", recorded_on: "2027-01-05", replaced: false,
      },
    ],
    may_add: true,
    subjects: [{ subject_id: 4, name: "Mathematics" }],
  });

  assert.match(html, /name="class_year"/);
  for (const [value, label] of [["jss1", "JSS 1"], ["ss3", "SS 3"]]) {
    assert.ok(html.includes(`<option value="${value}"`) && html.includes(label), label);
  }
  assert.match(html, /JSS 1/);
});

test("the readiness check's link opens that child's record", () => {
  assert.equal(childAsked("?child=12"), 12);
  assert.equal(childAsked("?child=x"), null);
  assert.equal(childAsked(""), null);
});

// -- the roll import's NIN and NLIN list -------------------------------------------

test("the roll import offers the NIN and NLIN list where the readiness check links", () => {
  const html = importStates.choose({ term: "2026/2027 First term", classes: [] });

  assert.match(html, /id="national-ids"/);
  assert.match(html, /href="\/api\/enrolment\/roll\/import\/ids\/template\/"/);
  assert.match(html, /data-form="ids-check"/);
});

test("a list with a problem row has no save button, and a clean one does", () => {
  const bad = importStates.idsPreview({
    ids: {
      rows: [{ line: 2, reference: "9", student: "", nin_given: true, nlin: "", outcome: "", fills: [], problems: [{ detail: "No child has admission number 9." }] }],
      problem_rows: 1, fillable: false,
    },
  });
  assert.doesNotMatch(bad, /data-action="ids-save"/);
  assert.match(bad, /No child has admission number 9\./);
  assert.match(bad, /NIN given/);

  const good = importStates.idsPreview({
    ids: {
      rows: [{ line: 2, reference: "1", student: "Ada Obi", nin_given: true, nlin: "NL-1", outcome: "updated", fills: ["NIN", "NLIN NL-1"], problems: [] }],
      problem_rows: 0, fillable: true,
    },
  });
  assert.match(good, /data-action="ids-save"/);
});

test("a saved list says how many and that nobody was added", () => {
  const state = afterIds(
    { term: "t", classes: [] },
    { ok: true, body: { rows: [], problem_rows: 0, fillable: true, updated: 2, skipped: 1, saved: true } },
    "ids.xlsx",
    { saving: true },
  );

  assert.equal(state.step, "ids-done");
  const html = importStates.idsDone(state);
  assert.match(html, /filled in for 2 children/);
  assert.match(html, /No child was added\./);
});

// -- the national numbers ----------------------------------------------------------

const NUMBERS = {
  nsin: "NS-1", waec_centre_number: "W1", neco_centre_number: "N1", emis_officer: 5,
  staff: [{ membership_id: 5, label: "Mr Okafor (Teacher)" }],
};

test("the principal keeps the school's national numbers and names the EMIS officer here", () => {
  const html = states.page({ door: { ...DOOR, numbers: NUMBERS, may_keep_numbers: true }, picked: { termId: 3 } });

  assert.match(html, /<h2 id="national">National numbers<\/h2>/);
  assert.match(html, /id="nsin"[^>]*value="NS-1"/);
  assert.match(html, /<option value="5" selected>Mr Okafor \(Teacher\)<\/option>/);
  assert.match(html, /data-form="national"/);
});

test("the EMIS officer reads the national numbers and cannot change them", () => {
  const numbers = { ...NUMBERS, nsin: "", staff: [] };
  const html = states.page({ door: { ...DOOR, numbers, may_keep_numbers: false }, picked: { termId: 3 } });

  assert.match(html, /id="national"/);
  assert.match(html, /<dd>Not set<\/dd>/);
  assert.match(html, /<dd>W1<\/dd>/);
  assert.doesNotMatch(html, /data-form="national"|<input id="nsin"/);
});

test("saving the numbers asks for the check again, so a new NSIN clears its line", async () => {
  forgetToken();
  const root = fakeRoot({});
  const seen = [];
  let checks = 0;
  await mount(root, {
    fetchImpl: serve(
      [
        ["/check/", () => {
          checks += 1;
          return { status: 200, body: { ...CHECK, problems: checks > 1 ? [] : PROBLEMS } };
        }],
        ["/api/academics/national/", (o) => {
          assert.equal(o.method, "PUT");
          assert.deepEqual(JSON.parse(o.body), { nsin: "NS-2", waec_centre_number: "W1", neco_centre_number: "N1", emis_officer: 5 });
          return { status: 200, body: { ...NUMBERS, nsin: "NS-2" } };
        }],
        ["/api/results/national-ca/", { status: 200, body: { ...DOOR, numbers: NUMBERS, may_keep_numbers: true } }],
      ],
      seen,
    ),
  });
  assert.match(root.innerHTML, /2 things to fix/);

  await root.submit(
    { nsin: "NS-2", waec_centre_number: "W1", neco_centre_number: "N1", emis_officer: "5" },
    { form: "national" },
  );

  assert.equal(checks, 2);
  assert.match(root.innerHTML, /id="nsin"[^>]*value="NS-2"/);
  assert.match(root.innerHTML, /The national numbers are saved\./);
  assert.doesNotMatch(root.innerHTML, /2 things to fix/);
});
