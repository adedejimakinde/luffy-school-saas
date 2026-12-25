/* The report sheet comments' Copy buttons (static/website/comments-app.js). */

import assert from "node:assert/strict";
import { afterEach, describe, test } from "node:test";

import { copy, init } from "../../static/website/comments-app.js";

const real = Object.getOwnPropertyDescriptor(globalThis, "navigator");
const clipboard = (writeText) =>
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { clipboard: { writeText } } });

afterEach(() => Object.defineProperty(globalThis, "navigator", real));

/** A comment and its button, with only what the script asks of them. */
function line(words) {
  const classes = new Set();
  const button = {
    hidden: true,
    textContent: "Copy",
    focused: 0,
    previousElementSibling: { textContent: words },
    classList: { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)), remove: (name) => classes.delete(name) },
    classes,
    focus() { this.focused += 1; },
  };
  button.closest = (wanted) => (wanted === ".remarks-copy" ? button : null);
  return button;
}

function page(...lines) {
  const said = { textContent: "" };
  const heard = {};
  return {
    said,
    querySelector: () => said,
    querySelectorAll: () => lines,
    addEventListener: (name, run) => { heard[name] = run; },
    press: (target) => heard.click({ target }),
  };
}

describe("copying a comment", () => {
  test("the buttons are shown once there is something to press them for", () => {
    const [one, two] = [line("Keep it up."), line("Well done.")];
    init(page(one, two));
    assert.deepEqual([one.hidden, two.hidden], [false, false]);
  });

  test("one press copies that comment, says so, and leaves the reader on the button", async () => {
    const copied = [];
    clipboard(async (text) => { copied.push(text); });
    const [one, two] = [line("Keep it up."), line("Well done.")];
    const root = page(one, two);
    init(root);
    await root.press(two);
    clearTimeout(two.timer);
    assert.deepEqual(copied, ["Well done."]);
    assert.equal(two.textContent, "Copied");
    assert.equal(one.textContent, "Copy");
    assert.ok(two.classes.has("is-done"));
    assert.equal(two.focused, 1);
    assert.equal(root.said.textContent, "Copied: Well done.");
  });

  test("a press anywhere else does nothing", async () => {
    clipboard(async () => assert.fail("nothing was asked for"));
    const root = page(line("Keep it up."));
    init(root);
    await root.press({ closest: () => null });
    assert.equal(root.said.textContent, "");
  });

  test("a browser that refuses the clipboard is asked the older way", async () => {
    clipboard(async () => { throw new Error("not allowed"); });
    const box = { style: {}, setAttribute() {}, select() { this.selected = true; }, remove() { this.gone = true; } };
    const older = (works) => ({ createElement: () => box, body: { append() {} }, execCommand: () => works });
    assert.equal(await copy("Well done.", older(true)), true);
    assert.equal(box.value, "Well done.");
    assert.ok(box.selected && box.gone);
    assert.equal(await copy("Well done.", older(false)), false);
  });
});
