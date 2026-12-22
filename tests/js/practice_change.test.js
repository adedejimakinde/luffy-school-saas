/**
 * A practice question's page in the admin (`static/practice-change/`): a chosen picture is
 * read into memory at once and the field is given that copy, so what Save sends is not read
 * from the device again.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { hold } from "../../static/practice-import/api.js";

class Copy {
  constructor(parts, name, options) {
    Object.assign(this, { parts, name, type: options.type, copy: true });
  }
}

class Transfer {
  constructor() {
    this.files = [];
    this.items = { add: (file) => this.files.push(file) };
  }
}

const chosen = (arrayBuffer) => ({ value: "cell.png", files: [{ name: "cell.png", type: "image/png", arrayBuffer }] });

test("the field is given an in-memory copy of the file chosen", async () => {
  const bytes = new Uint8Array([1, 2, 3]).buffer;
  const input = chosen(async () => bytes);
  assert.equal(await hold(input, { Transfer, Copy }), true);
  assert.equal(input.files[0].copy, true);
  assert.deepEqual([input.files[0].name, input.files[0].type, input.files[0].parts[0]], ["cell.png", "image/png", bytes]);
});

test("a file that cannot be read is let go, to be chosen again", async () => {
  const input = chosen(async () => { throw new Error("gone"); });
  assert.equal(await hold(input, { Transfer, Copy }), false);
  assert.equal(input.value, "");
});

test("a browser with no DataTransfer keeps the file as it was chosen", async () => {
  const input = chosen(async () => new ArrayBuffer(1));
  const before = input.files;
  assert.equal(await hold(input, { Transfer: undefined, Copy }), true);
  assert.equal(input.files, before);
});

test("no file chosen is nothing to do", async () => {
  assert.equal(await hold({ files: [] }), true);
});
