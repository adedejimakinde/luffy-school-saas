// The sign-up's two touches of script (`signup.views`). Each page works without it.
//
// 1. A form marked `data-once` is sent once. On the first tap its button says
//    what is happening ("Checking your code...") and cannot be tapped again;
//    a second submit while the first is on its way is dropped. Coming back to
//    the page with the browser's Back button gives the button back.
// 2. "Preparing your school" (`data-preparing`) asks the status URL every two
//    seconds and, once the school is there, opens the page again, which takes
//    the person onto their school. No reload while waiting.

(function () {
  "use strict";

  function once(form) {
    var button = form.querySelector("button[type=submit]");
    var label = button ? button.textContent : "";
    var sent = false;
    form.addEventListener("submit", function (event) {
      if (sent) {
        event.preventDefault();
        return;
      }
      sent = true;
      if (button) {
        button.textContent = button.getAttribute("data-busy") || label;
        button.setAttribute("aria-disabled", "true");
        button.classList.add("busy");
        // The button carries no name, so disabling it takes nothing from the post.
        button.disabled = true;
      }
    });
    window.addEventListener("pageshow", function (event) {
      if (!event.persisted) return;
      sent = false;
      if (button) {
        button.textContent = label;
        button.removeAttribute("aria-disabled");
        button.classList.remove("busy");
        button.disabled = false;
      }
    });
  }

  function poll(card) {
    var status = card.getAttribute("data-status");
    var next = card.getAttribute("data-next");
    function ask() {
      fetch(status, { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } })
        .then(function (response) { return response.ok ? response.json() : {}; })
        .then(function (answer) {
          if (answer.ready || answer.lost) {
            window.location.replace(next);
          } else {
            window.setTimeout(ask, 2000);
          }
        })
        .catch(function () { window.setTimeout(ask, 4000); });
    }
    window.setTimeout(ask, 1500);
  }

  document.querySelectorAll("form[data-once]").forEach(once);
  var card = document.querySelector("[data-preparing]");
  if (card && window.fetch) poll(card);
})();
