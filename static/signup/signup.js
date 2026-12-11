/* Sign-up: the Show / Hide button inside the password field. Without script
 * the button stays hidden and the field is a plain password field. */
(function () {
  "use strict";
  document.querySelectorAll(".pw").forEach(function (box) {
    var input = box.querySelector("input");
    var button = box.querySelector(".pw-toggle");
    if (!input || !button) return;
    button.hidden = false;
    button.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.textContent = show ? "Hide" : "Show";
      button.setAttribute("aria-pressed", show ? "true" : "false");
      input.focus();
    });
  });
})();
