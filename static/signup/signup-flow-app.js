// The sign-up's two touches of script (`signup.views`). Each page works without it.
//
// 1. A form marked `data-once` is sent once. On the first tap its button says
//    what is happening ("Checking your code...") and cannot be tapped again;
//    a second submit while the first is on its way is dropped. Coming back to
//    the page with the browser's Back button gives the button back.
// 3. The code page: six boxes that fill the real field, a paste or an
//    autofilled code spreads over them, and the sixth digit sends the form.
// 4. "Send a new code" counts down the seconds it must wait (`data-resend`).
// 5. The sign-up's Show / Hide button inside the password field. Without script
//    the button stays hidden and the field is a plain password field.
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

  function boxes(form) {
    var field = form.querySelector("#code");
    var wrap = field && field.closest(".field");
    if (!field || !wrap) return;
    var row = document.createElement("div");
    row.className = "otp";
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", "6-digit code");
    var cells = [];
    for (var i = 0; i < 6; i++) {
      var cell = document.createElement("input");
      cell.type = "text";
      cell.inputMode = "numeric";
      cell.pattern = "[0-9]*";
      cell.className = "otp-box";
      cell.setAttribute("aria-label", "Digit " + (i + 1) + " of 6");
      cell.autocomplete = i === 0 ? "one-time-code" : "off";
      if (field.getAttribute("aria-invalid")) cell.setAttribute("aria-invalid", "true");
      cells.push(cell);
      row.appendChild(cell);
    }
    field.parentNode.insertBefore(row, field);
    field.type = "hidden";
    field.required = false;
    field.removeAttribute("autofocus");
    var label = wrap.querySelector("label");
    if (label) label.removeAttribute("for");

    function value() { return cells.map(function (c) { return c.value; }).join(""); }
    function sync() {
      field.value = value();
      if (field.value.length === 6) {
        if (form.requestSubmit) form.requestSubmit(); else form.submit();
      }
    }
    function spread(from, text) {
      var digits = text.replace(/\D/g, "");
      if (!digits) return false;
      for (var k = 0; k < digits.length && from + k < 6; k++) cells[from + k].value = digits.charAt(k);
      cells[Math.min(from + digits.length, 5)].focus();
      sync();
      return true;
    }
    cells.forEach(function (cell, at) {
      cell.addEventListener("input", function () {
        var typed = cell.value;
        cell.value = "";
        if (!spread(at, typed)) sync();
      });
      cell.addEventListener("keydown", function (event) {
        if (event.key === "Backspace" && !cell.value && at > 0) {
          cells[at - 1].value = "";
          cells[at - 1].focus();
          event.preventDefault();
        } else if (event.key === "ArrowLeft" && at > 0) {
          cells[at - 1].focus();
        } else if (event.key === "ArrowRight" && at < 5) {
          cells[at + 1].focus();
        }
      });
      cell.addEventListener("paste", function (event) {
        var text = (event.clipboardData || window.clipboardData).getData("text");
        if (spread(at, text)) event.preventDefault();
      });
      cell.addEventListener("focus", function () { cell.select(); });
    });
    form.addEventListener("submit", function (event) {
      if (value().length < 6) {
        event.preventDefault();
        var empty = cells.filter(function (c) { return !c.value; })[0];
        if (empty) empty.focus();
      }
    }, true);
    cells[0].focus();
  }

  function countdown(form) {
    var left = parseInt(form.getAttribute("data-resend"), 10) || 0;
    var button = form.querySelector("button");
    if (!button || left <= 0) return;
    var label = button.textContent;
    function show() {
      var m = Math.floor(left / 60), s = left % 60;
      button.textContent = "send a new code in " + m + ":" + (s < 10 ? "0" : "") + s;
    }
    button.disabled = true;
    show();
    var timer = window.setInterval(function () {
      left -= 1;
      if (left <= 0) {
        window.clearInterval(timer);
        button.disabled = false;
        button.textContent = label;
      } else {
        show();
      }
    }, 1000);
  }

  function reveal(box) {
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
  }

  document.querySelectorAll("form[data-once]").forEach(once);
  document.querySelectorAll(".pw").forEach(reveal);
  document.querySelectorAll("form[data-otp]").forEach(boxes);
  document.querySelectorAll("form[data-resend]").forEach(countdown);
  var card = document.querySelector("[data-preparing]");
  if (card && window.fetch) poll(card);
})();
