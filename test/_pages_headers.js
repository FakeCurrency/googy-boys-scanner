/* How Cloudflare Pages reads public/_headers (not a suite itself): every rule
 * whose path matches applies, in file order; "! Name" drops an inherited header
 * before that rule's own values go on; a header two rules both set is JOINED with
 * a comma. Used by site_headers.test.js and e2e/changeover.e2e.js.
 */
"use strict";
const assert = require("assert").strict;

/* Parse into [{path, re, set: [[name, value]], unset: [name]}], file order. */
function parse(text) {
  const rules = [];
  for (const raw of text.split("\n")) {
    if (!raw.trim() || raw.trim().startsWith("#")) continue;
    if (!/^\s/.test(raw)) {
      const p = raw.trim();
      const re = new RegExp("^" + p.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*") + "$");
      rules.push({ path: p, re, set: [], unset: [] });
      continue;
    }
    const line = raw.trim();
    assert.ok(rules.length, "a header line before any path: " + line);
    const rule = rules[rules.length - 1];
    if (line.startsWith("!")) { rule.unset.push(line.slice(1).trim().toLowerCase()); continue; }
    const i = line.indexOf(":");
    assert.ok(i > 0, "not a header line: " + line);
    rule.set.push([line.slice(0, i).trim().toLowerCase(), line.slice(i + 1).trim()]);
  }
  return rules;
}

/* The headers Pages sends for `pathname`, by the documented combination rules. */
function combine(rules, pathname) {
  const out = new Map();
  for (const r of rules.filter((x) => x.re.test(pathname))) {
    for (const name of r.unset) out.delete(name);
    for (const [name, value] of r.set) out.set(name, out.has(name) ? out.get(name) + ", " + value : value);
  }
  return out;
}

module.exports = { parse, combine };
