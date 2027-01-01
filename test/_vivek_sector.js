/* Loads the SHIPPED public/js/sector-label.js for the suites (not a suite itself).
 *
 *   loadSector()            VivekSector with the browser fixture's words already kept on the device
 *   loadSector({ kept, fetch, document, localStorage, lazy })
 *                           the same file against stubs: `kept` = the stored copy as text (null = a first
 *                           visit), `fetch` = the request (never answers unless given), `wait` = setTimeout
 */
"use strict";
const fs = require("fs");
const path = require("path");
const { loadUtil } = require("./_vivek_util");

const SRC = fs.readFileSync(path.join(__dirname, "..", "public", "js", "sector-label.js"), "utf8");
const FIXTURE = fs.readFileSync(path.join(__dirname, "e2e", "fixtures", "data", "sector_labels.json"), "utf8");

function loadSector(o) {
  const g = o || {};
  const win = {};
  const store = g.localStorage || { getItem: () => (g.kept === undefined ? FIXTURE : g.kept), setItem() {} };
  const doc = Object.assign({ currentScript: { hasAttribute: (a) => !!g.lazy && a === "data-lazy" }, querySelectorAll: () => [] }, g.document || {});
  new Function("window", "document", "localStorage", "fetch", "VivekUtil", "setTimeout", SRC)(
    win, doc, store, g.fetch || (() => new Promise(() => {})), loadUtil(), g.wait || setTimeout);
  return win.VivekSector;
}

module.exports = { loadSector, SRC, FIXTURE };
