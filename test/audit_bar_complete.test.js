/* Audit 2026-12-02 B1/PR-5 -- the deck's honest "candle complete?" label on a
 * 1W / 3D headline plan, sliced out of the SHIPPED app.js.
 *   bar_complete true  -> "Confirmed close"
 *   bar_complete false -> "Forming candle" in the warn ink
 *   1D / 4H / absent   -> nothing
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

const APP = fs.readFileSync(path.join(__dirname, "..", "public/js/app.js"), "utf8");

function fnSrc(src, name) {
  const at = src.search(new RegExp(`\\bfunction\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `no declaration of function ${name}()`);
  for (let i = src.indexOf("}", at); i > 0 && i - at < 20000; i = src.indexOf("}", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(`return (${cand});`); return cand; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice ${name}()`);
}

const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const chip = new Function("esc", fnSrc(APP, "barCompleteChip") + "return barCompleteChip;")(esc);

let passed = 0;
const test = (n, f) => {
  try { f(); passed++; console.log("PASS  " + n); }
  catch (e) { console.error("FAIL  " + n + "\n      " + e.message); process.exitCode = 1; }
};

test("a complete 1W / 3D trigger candle reads Confirmed close", () => {
  for (const tf of ["1W", "3D"]) {
    const h = chip({ headline_tf: tf, plans: { [tf]: { bar_complete: true } } });
    assert.ok(/>Confirmed close</.test(h), h);
    assert.ok(!/warn-ink/.test(h));
  }
});

test("a forming one reads Forming candle in the warn ink", () => {
  for (const tf of ["1W", "3D"]) {
    const h = chip({ headline_tf: tf, plans: { [tf]: { bar_complete: false } } });
    assert.ok(/>Forming candle</.test(h), h);
    assert.ok(/var\(--warn-ink\)/.test(h));
    assert.ok(/class="vk-tf-chip"/.test(h), "an existing chip class, no new layout");
  }
});

test("1D, 4H, an absent flag or no plans print nothing", () => {
  assert.equal(chip({ headline_tf: "1D", plans: { "1D": { bar_complete: false } } }), "");
  assert.equal(chip({ headline_tf: "4H", plans: { "4H": { bar_complete: false } } }), "");
  assert.equal(chip({ headline_tf: "1W", plans: { "1W": {} } }), "");
  assert.equal(chip({ headline_tf: "3D" }), "");
  assert.equal(chip(null), "");
});

test("the hero renders it beside the PLAN chip", () => {
  assert.ok(/PLAN<\/span>` : ""}\s*\$\{barCompleteChip\(r\)\}/.test(APP));
});

console.log(process.exitCode ? "\nSOME audit_bar_complete TESTS FAILED" : `\nALL ${passed} audit_bar_complete tests passed`);
