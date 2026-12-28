/* ui-core.js: small browser/Node helpers shared by the page and its tests (no DOM, no dependency). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.UIPick = factory();
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // Keyboard decision for a picker popover: returns { index, activate } or null.
  // Enter/Space activate the current item; arrows and Home/End move (wrapping on arrows).
  function pickStep(count, current, key) {
    if (!count) return null;
    var cur = current == null || current < 0 || current >= count ? -1 : current;
    if (key === "ArrowDown") return { index: cur < 0 ? 0 : (cur + 1) % count, activate: false };
    if (key === "ArrowUp") return { index: cur < 0 ? count - 1 : (cur + count - 1) % count, activate: false };
    if (key === "Home") return { index: 0, activate: false };
    if (key === "End") return { index: count - 1, activate: false };
    if (key === "Enter" || key === " ") return { index: cur < 0 ? 0 : cur, activate: true };
    return null;
  }

  // Next theme preference in the order used by the picker, for tests and keyboard cycling.
  function themeLabel(pref) { return pref === "light" ? "Light" : pref === "dark" ? "Dark" : "System"; }

  return { pickStep: pickStep, themeLabel: themeLabel };
});
