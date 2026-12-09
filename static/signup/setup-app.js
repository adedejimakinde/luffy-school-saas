// The setup steps' one script. Everything it does the page also does without
// it: the forms post back, the arms buttons are submit buttons, and the link
// can be selected and copied by hand. No imports, no library.
//
// 1. Step 1 saves each change as it is made (`autosave=1`, answered with the
//    summary the server worked out), and says "Saved" in the top bar.
// 2. The arms buttons change the number in place instead of posting.
// 3. "Copy" buttons appear, and copy the text beside them.

const form = document.querySelector("form[data-autosave]");
const saved = document.querySelector("[data-saved]");
const MAX_ARMS = 8;

function csrf(f) {
  const input = f.querySelector("input[name=csrfmiddlewaretoken]");
  return input ? input.value : "";
}

let pending = null;
let inFlight = false;
let timer = 0;

function show(state) {
  if (!saved) return;
  saved.hidden = false;
  saved.lastChild.textContent = state === "saving" ? "Saving" : state === "failed" ? "Not saved yet" : "Saved";
}

async function save() {
  if (!form) return;
  const data = new FormData(form);
  data.set("autosave", "1");
  data.delete("adjust");
  show("saving");
  inFlight = true;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: data,
      headers: { "X-CSRFToken": csrf(form) },
      credentials: "same-origin",
    });
    if (!response.ok) throw new Error(String(response.status));
    const summary = await response.json();
    for (const [key, value] of Object.entries(summary)) {
      for (const el of form.querySelectorAll(`[data-sum="${key}"]`)) {
        const more = el.querySelector(".more");
        if (more) {
          el.firstChild.textContent = String(value);
        } else {
          el.textContent = String(value);
        }
      }
    }
    const label = form.querySelector("[data-term-label]");
    const session = form.querySelector("#session");
    const term = form.querySelector("#term");
    if (label && session && term) {
      label.textContent = `${session.value} session, ${term.options[term.selectedIndex].text}`;
    }
    show("saved");
  } catch {
    show("failed");
  } finally {
    inFlight = false;
  }
}

function soon() {
  clearTimeout(timer);
  timer = setTimeout(() => {
    pending = save();
  }, 400);
}

if (form) {
  form.addEventListener("change", (event) => {
    const box = event.target.closest(".section input[type=checkbox]");
    if (box) box.closest(".section").classList.toggle("on", box.checked);
    soon();
  });
  form.addEventListener("input", (event) => {
    if (event.target.matches("input[type=text], input:not([type])")) soon();
  });
  form.addEventListener("click", (event) => {
    const button = event.target.closest("button[name=adjust]");
    if (!button) return;
    event.preventDefault();
    const stepper = button.closest(".stepper");
    const hidden = stepper.querySelector("input[type=hidden]");
    const output = stepper.querySelector("output");
    const up = button.value.endsWith("-up");
    const n = Math.max(1, Math.min(MAX_ARMS, Number(hidden.value || 1) + (up ? 1 : -1)));
    hidden.value = String(n);
    output.textContent = String(n);
    soon();
  });
  form.addEventListener("submit", async (event) => {
    // Continue posts every answer itself, so a save not yet started is not needed.
    clearTimeout(timer);
    // A save still on its way finishes before Continue posts. The post is sent
    // again from a new task: a requestSubmit() made while the browser is still
    // firing this submit event is ignored (HTML, "firing submission events").
    if (inFlight && pending) {
      event.preventDefault();
      const submitter = event.submitter;
      await pending;
      setTimeout(() => form.requestSubmit(submitter), 0);
    }
  });
}

for (const button of document.querySelectorAll("[data-copy]")) {
  if (!navigator.clipboard) continue;
  const source = button.parentElement.parentElement.querySelector("[data-copy-source]");
  if (!source) continue;
  button.hidden = false;
  const label = button.querySelector("span");
  const was = label.textContent;
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(source.textContent.trim());
      label.textContent = "Copied";
    } catch {
      label.textContent = "Select it and copy";
    }
    setTimeout(() => {
      label.textContent = was;
    }, 2000);
  });
}
