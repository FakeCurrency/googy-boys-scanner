/* Vivek 5.0 theme switch: Daylight (the default) / Graphite (dark) (2026-12-03).
 *
 * Loaded NON-deferred in <head>, before the stylesheets, so the saved theme is
 * on <html data-theme="..."> before the first paint (no dark flash on a
 * Daylight reload). The palettes themselves live in css/styles.css: :root is
 * Graphite, :root[data-theme="daylight"] re-values the same tokens, and a
 * :root[data-theme="graphite"] block holds the dark-only list rules. Nothing
 * here knows a colour except THEME_COLOR, the browser-chrome tint, which
 * test/contrast.test.js holds equal to each theme's --bg-app.
 *
 * On a switch it fires `vivek:theme` on document; chart.js re-reads its
 * CHART_TOKENS and re-applies them to LightweightCharts on that event.
 * The choice is one localStorage key (`vivek_theme`); a second tab follows
 * through the `storage` event. Storage refused (private mode) = the switch
 * still works for the page, it just is not remembered.
 */
(function () {
  "use strict";
  var KEY = "vivek_theme";
  var THEME_COLOR = { graphite: "#131722", daylight: "#F0F3FA" };
  var LABEL = { graphite: "Graphite", daylight: "Daylight" };
  var ICON = {
    // shown while Graphite is on: a sun (tap for Daylight)
    graphite: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    // shown while Daylight is on: a moon (tap for Graphite)
    daylight: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11z"/></svg>',
  };

  // Daylight is the DEFAULT (owner, 2026-12-03): nothing saved, or anything
  // unrecognised, is Daylight; Graphite is one tap away on the header toggle.
  function norm(v) { return v === "graphite" ? "graphite" : "daylight"; }
  function saved() {
    try { return norm(localStorage.getItem(KEY)); } catch (_) { return "daylight"; }
  }
  function current() { return norm(document.documentElement.getAttribute("data-theme")); }
  function other(t) { return t === "daylight" ? "graphite" : "daylight"; }

  function paintButton(btn, t) {
    var next = LABEL[other(t)];
    btn.innerHTML = ICON[t];
    btn.title = "Theme: " + LABEL[t] + " (tap for " + next + ")";
    btn.setAttribute("aria-label", "Theme: " + LABEL[t] + ". Switch to " + next);
    btn.setAttribute("aria-pressed", t === "daylight" ? "true" : "false");
  }

  function apply(t, announce) {
    t = norm(t);
    var was = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", t);
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", THEME_COLOR[t]);
    var btn = document.getElementById("theme-toggle");
    if (btn) paintButton(btn, t);
    if (announce && was !== t) {
      try { document.dispatchEvent(new CustomEvent("vivek:theme", { detail: { theme: t } })); } catch (_) {}
    }
    return t;
  }

  function set(t) {
    t = norm(t);
    try { localStorage.setItem(KEY, t); } catch (_) {}
    return apply(t, true);
  }
  function toggle() { return set(other(current())); }

  // Before first paint: <html> exists, <body> does not.
  apply(saved(), false);

  function mount() {
    apply(current(), false);          // the theme-color meta may sit below this script
    if (document.getElementById("theme-toggle")) return;
    var btn = document.createElement("button");
    btn.id = "theme-toggle";
    btn.type = "button";
    btn.className = "theme-toggle";
    paintButton(btn, current());
    btn.addEventListener("click", toggle);
    var right = document.querySelector("header .deck-top-right");
    var host = right || document.querySelector("header.topbar") || document.querySelector(".chart-top .ct-extra");
    if (!host) return;
    if (!right) btn.classList.add("theme-toggle-solo");
    var scan = right && right.querySelector("#reload-btn");
    if (scan) right.insertBefore(btn, scan); else host.appendChild(btn);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();

  // another tab switched: follow it
  window.addEventListener("storage", function (e) {
    if (e && e.key === KEY) apply(norm(e.newValue), true);
  });

  window.VivekTheme = { KEY: KEY, THEME_COLOR: THEME_COLOR, get: current, set: set, toggle: toggle };
})();
