/*
 * The crest, asked for once before the first print (`onboarding.crest_ask`).
 *
 * The server draws the dialog only when it is due. This opens it on the first
 * press of "Print report cards" or "Release to parents", before the page's own
 * handler sees the press. "Print without a crest" is remembered on the server,
 * then the press goes through as if nothing had stopped it. "Upload crest" is
 * a plain link to the setup page.
 *
 * Imports nothing, so it is its own entry point (`tests/test_pages.py`).
 */
const dialog = document.getElementById("crest-ask");
const ASKS = '[data-action="ask-print-cards"], [data-action="ask-release"]';

if (dialog && typeof dialog.showModal === "function") {
  let waiting = null;

  const stop = (event) => {
    const button = event.target.closest && event.target.closest(ASKS);
    if (!button || !document.contains(dialog)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    waiting = button;
    dialog.showModal();
  };
  document.addEventListener("click", stop, true);

  const form = dialog.querySelector("form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const send = form.querySelector('button[type="submit"]');
    send.disabled = true;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      });
      if (!response.ok) throw new Error(String(response.status));
    } catch {
      // Not remembered: the plain post tries again and comes back here.
      form.submit();
      return;
    }
    document.removeEventListener("click", stop, true);
    dialog.close();
    dialog.remove();
    const pressed = waiting;
    waiting = null;
    if (pressed && document.contains(pressed)) pressed.click();
  });

  dialog.addEventListener("close", () => {
    waiting = null;
  });
}
