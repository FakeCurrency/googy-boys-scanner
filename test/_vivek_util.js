/* Loads the SHIPPED public/js/util.js for the suites (not a suite itself).
 *
 * The page scripts take their comparator and timed fetch from
 * window.VivekUtil; a harness that runs a sliced page function hands it the
 * real thing from here instead of a stand-in.
 *
 *   loadUtil()                      -> VivekUtil on Node's own globals
 *   loadUtil({ fetch, AbortSignal, AbortController, setTimeout })
 *                                   -> the same code against stubs
 * `fetch` defaults to a late-bound globalThis.fetch, so a test that swaps
 * global.fetch after loading still sees its stub called.
 */
"use strict";
const fs = require("fs");
const path = require("path");

const UTIL_PATH = path.join(__dirname, "..", "public", "js", "util.js");
const UTIL_SRC = fs.readFileSync(UTIL_PATH, "utf8");

function loadUtil(g) {
  const o = g || {};
  const has = (k) => Object.prototype.hasOwnProperty.call(o, k);
  const win = {};
  new Function("window", "fetch", "AbortSignal", "AbortController", "setTimeout", "clearTimeout", "DOMException", UTIL_SRC)(
    win,
    has("fetch") ? o.fetch : (...a) => globalThis.fetch(...a),
    has("AbortSignal") ? o.AbortSignal : globalThis.AbortSignal,
    has("AbortController") ? o.AbortController : globalThis.AbortController,
    has("setTimeout") ? o.setTimeout : globalThis.setTimeout,
    has("clearTimeout") ? o.clearTimeout : globalThis.clearTimeout,
    globalThis.DOMException);
  return win.VivekUtil;
}

module.exports = { loadUtil, UTIL_SRC, UTIL_PATH };
