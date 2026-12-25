/* The report sheet comments' Copy buttons. They are in the page from the start, hidden, and only a
   browser that can copy shows them: without this script the comments are still there to read. */

const SHOWN = 1600;

/** Put `text` on the clipboard, by the older way where a page may not use the newer one. */
export async function copy(text, page) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const box = page.createElement("textarea");
    box.value = text;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.opacity = "0";
    page.body.append(box);
    box.select();
    const done = page.execCommand("copy");
    box.remove();
    return done;
  }
}

export function init(root) {
  const said = root.querySelector("#copied");
  for (const button of root.querySelectorAll(".remarks-copy")) button.hidden = false;
  root.addEventListener("click", async (event) => {
    const button = event.target.closest(".remarks-copy");
    if (!button) return;
    const line = button.previousElementSibling.textContent;
    const done = await copy(line, root.ownerDocument);
    button.focus();
    button.textContent = done ? "Copied" : "Select it";
    button.classList.toggle("is-done", done);
    said.textContent = done ? `Copied: ${line}` : "";
    clearTimeout(button.timer);
    button.timer = setTimeout(() => {
      button.textContent = "Copy";
      button.classList.remove("is-done");
    }, SHOWN);
  });
}

if (typeof document !== "undefined") {
  const root = document.getElementById("remarks");
  if (root) init(root);
}
