/** One school's timetable as `timetable/api.py` sends it, and a server that answers with it. */

export const DAYS = [[1, "Monday"], [2, "Tuesday"], [3, "Wednesday"], [4, "Thursday"], [5, "Friday"]]
  .map(([weekday, day]) => ({ weekday, day }));

export const lesson = (more = {}) => ({
  lesson_id: 91, subject_id: 21, subject: "Mathematics", code: "MTH", teacher_id: 31, teacher: "Mr Ade",
  class_ids: [3], classes: ["JSS 1A"], room_id: null, room: "", first_period: 1, double: false, split: false,
  by_fill: false, warnings: [], ...more,
});

const cells = (lessons) => DAYS.map((d) => ({
  weekday: d.weekday, open: true, label: "", time: "", lessons: lessons[d.weekday] || [],
}));

export const week = (lessons = { 1: [lesson()] }, more = {}) => ({
  title: "JSS 1A", term: "2026/2027 First term", days: DAYS, warnings: [], elective_note: "", assigned: [],
  rows: [
    { period: 1, label: "Period 1", time: "08:00 to 08:40", across: false, cells: cells(lessons) },
    { period: null, label: "Short break", time: "08:40 to 09:00", across: true, cells: cells({}) },
    { period: 2, label: "Period 2", time: "09:00 to 09:40", across: false, cells: cells({}) },
  ],
  ...more,
});

export const INDEX = {
  terms: [{ term_id: 8, term: "2026/2027 Second term", is_current: false }, { term_id: 7, term: "2026/2027 First term", is_current: true }],
  term_id: 7, days: DAYS, may_edit: false,
  published: { number: 2, at: "2027-01-04T09:00:00Z", by: "Mrs Bello", staff_only: false, lessons: 40 },
  classes: [{ id: 3, name: "JSS 1A" }, { id: 4, name: "JSS 1B" }], teachers: [{ id: 31, name: "Mr Ade" }], rooms: ["Laboratory"],
  subjects: [], revision: 0, has_bell: true, has_targets: false, has_changes: false, last_fill: null, can_copy_from: "",
  daily_maximum: 6, all_rooms: [],
};

export const EDITOR = {
  ...INDEX, may_edit: true, revision: 12, has_targets: true, has_changes: true,
  subjects: [{ id: 21, name: "Mathematics", code: "MTH" }, { id: 22, name: "Biology", code: "BIO" }],
  teachers: [{ id: 31, name: "Mr Ade" }, { id: 32, name: "Mrs Eze" }],
  all_rooms: [{ id: 5, name: "Laboratory", is_active: true }],
};

/** `routes` maps "METHOD path-start" to a body, `[status, body]`, or a function of the call. */
export function server(routes) {
  const calls = [];
  const fetchImpl = async (address, options = {}) => {
    const method = options.method || "GET";
    if (address.includes("csrf")) return reply(200, { csrf_token: "t", token: "t" });
    const call = { method, address, body: options.body ? JSON.parse(options.body) : null };
    calls.push(call);
    const key = Object.keys(routes).filter((k) => `${method} ${address}`.startsWith(k)).sort((a, b) => b.length - a.length)[0];
    if (!key) return reply(404, { detail: "Not found" });
    const found = typeof routes[key] === "function" ? routes[key](call, calls) : routes[key];
    return Array.isArray(found) && typeof found[0] === "number" ? reply(...found) : reply(200, found);
  };
  return { fetchImpl, calls, sent: (method) => calls.filter((c) => c.method === method) };
}

function reply(status, body) {
  return { status, ok: status < 300, headers: { get: () => "application/json" }, json: async () => body, text: async () => JSON.stringify(body) };
}
