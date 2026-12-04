/* The pricing page's calculator: students in, what the school pays out.
   The price is read from the form (`data-price`, from the site's one setting), never written here.
   The table beside it is drawn by the server, so without this script the page is whole. */

export const MAX = 100000;
export const FIRST_SESSION_TERMS = 2;
export const FULL_SESSION_TERMS = 3;

/** A whole number of students from what was typed, 0 when it is not one, and never above MAX. */
export function students(text) {
  const n = Number.parseInt(String(text).replace(/[^\d]/g, ""), 10);
  return Number.isFinite(n) ? Math.min(n, MAX) : 0;
}

export function naira(amount) {
  return "₦" + String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** What a school of `count` pays at `price` per student: a term, its first session, every session after. */
export function cost(count, price) {
  const term = count * price;
  return { term, first: term * FIRST_SESSION_TERMS, later: term * FULL_SESSION_TERMS };
}

export function init(form) {
  const input = form.querySelector("input");
  const price = Number(form.dataset.price);
  const out = (key) => form.querySelector(`[data-out="${key}"]`);
  const draw = () => {
    const result = cost(students(input.value), price);
    for (const key of ["term", "first", "later"]) out(key).textContent = naira(result[key]);
  };
  input.addEventListener("input", draw);
  form.addEventListener("submit", (event) => event.preventDefault());
  form.hidden = false;
  draw();
}

if (typeof document !== "undefined") {
  const form = document.querySelector(".cost-calc");
  if (form) init(form);
}
