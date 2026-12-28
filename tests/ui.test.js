"use strict";
const { test } = require("node:test");
const assert = require("node:assert");
const { pickStep, themeLabel } = require("../board/ui-core.js");

test("picker keyboard moves and wraps through options", () => {
  assert.deepStrictEqual(pickStep(3, -1, "ArrowDown"), { index: 0, activate: false });
  assert.deepStrictEqual(pickStep(3, 2, "ArrowDown"), { index: 0, activate: false });
  assert.deepStrictEqual(pickStep(3, 0, "ArrowUp"), { index: 2, activate: false });
  assert.deepStrictEqual(pickStep(3, -1, "ArrowUp"), { index: 2, activate: false });
  assert.deepStrictEqual(pickStep(3, 1, "Home"), { index: 0, activate: false });
  assert.deepStrictEqual(pickStep(3, 0, "End"), { index: 2, activate: false });
});

test("picker keyboard activates with Enter or Space on the current row", () => {
  assert.deepStrictEqual(pickStep(3, 1, "Enter"), { index: 1, activate: true });
  assert.deepStrictEqual(pickStep(3, 1, " "), { index: 1, activate: true });
  assert.deepStrictEqual(pickStep(3, -1, "Enter"), { index: 0, activate: true });
  assert.strictEqual(pickStep(0, -1, "ArrowDown"), null);
  assert.strictEqual(pickStep(3, 1, "Escape"), null);
});

test("theme labels cover system, light and dark", () => {
  assert.strictEqual(themeLabel(null), "System");
  assert.strictEqual(themeLabel("light"), "Light");
  assert.strictEqual(themeLabel("dark"), "Dark");
});
