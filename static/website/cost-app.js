/* The pricing page's calculator: how many children in, what the school pays out.
   Secondary and nursery and primary are priced apart, so each has its own field, and each field
   carries its own price (`data-price`, from the site's two settings), never written here.
   The tables beside it are drawn by the server, so without this script the page is whole. */

export const MAX = 100000;
export const FIRST_SESSION_TERMS = 2;
export const FULL_SESSION_TERMS = 3;

/** A whole number of children from what was typed, 0 when it is not one, and never above MAX. */
export function children(text) {
  const n = Number.parseInt(String(text).replace(/[^\d]/g, ""), 10);
  return Number.isFinite(n) ? Math.min(n, MAX) : 0;
}

/** 1350000 as "1,350,000". */
export function commas(amount) {
  return String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

export function naira(amount) {
  return "₦" + commas(amount);
}

/** What a school pays for `sections`, each { count, price }: a term, its first session, every session after. */
export function cost(sections) {
  const term = sections.reduce((sum, { count, price }) => sum + count * price, 0);
  return { term, first: term * FIRST_SESSION_TERMS, later: term * FULL_SESSION_TERMS };
}

/** The sum in words, for the sections with anybody in them: "300 students at ₦1,500, 200 pupils at ₦400". */
export function working(sections) {
  return sections
    .filter(({ count }) => count > 0)
    .map(({ count, price, one, many }) => `${commas(count)} ${count === 1 ? one : many} at ${naira(price)}`)
    .join(", ");
}

export function init(form) {
  const fields = [...form.querySelectorAll(".cost-field")].map((field) => ({
    input: field.querySelector('input[type="number"]'),
    slide: field.querySelector(".cost-slide"),
    price: Number(field.dataset.price),
    one: field.dataset.one,
    many: field.dataset.many,
  }));
  const out = (key) => form.querySelector(`[data-out="${key}"]`);
  const draw = () => {
    const sections = fields.map(({ input, price, one, many }) => ({ count: children(input.value), price, one, many }));
    const result = cost(sections);
    for (const key of ["term", "first", "later"]) out(key).textContent = naira(result[key]);
    out("working").textContent = working(sections);
  };
  for (const { input, slide } of fields) {
    input.addEventListener("input", () => {
      slide.value = children(input.value);
      draw();
    });
    slide.addEventListener("input", () => {
      input.value = slide.value;
      draw();
    });
  }
  form.addEventListener("submit", (event) => event.preventDefault());
  form.hidden = false;
  draw();
}

if (typeof document !== "undefined") {
  const form = document.querySelector(".cost-calc");
  if (form) init(form);
}
