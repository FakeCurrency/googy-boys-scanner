/* Vivek 5.0 — client telemetry (#99). Loaded FIRST in <head> so it catches
 * errors from every later script.
 *
 *   1. window.onerror + unhandledrejection beacon — uncaught errors are logged
 *      (tagged) and kept in a small sessionStorage ring buffer + window.__gbsErrors()
 *      so a glitch is inspectable after the fact instead of vanishing.
 *   2. version.json deploy stamp + skew detection — reads the stamp at load,
 *      re-checks on focus; if it changed, a new deploy landed while the tab sat
 *      open and we offer a refresh (a stale bundle talking to a fresh API is a
 *      classic source of phantom errors). A new service worker taking control
 *      is the same signal and also nudges. No endpoint required; zero network
 *      beyond the tiny version.json poll.
 */
(function () {
  "use strict";

  // ---- 1. uncaught-error beacon ----------------------------------------------
  var RING = [];
  function record(kind, msg, at) {
    var e = { t: new Date().toISOString(), kind: kind, msg: String(msg == null ? "" : msg).slice(0, 500) };
    if (at) e.at = String(at).slice(0, 300);
    RING.push(e); if (RING.length > 20) RING.shift();
    try { sessionStorage.setItem("gbs:errors", JSON.stringify(RING)); } catch (_) {}
    try { console.error("[gbs:" + kind + "]", msg, at || ""); } catch (_) {}
  }
  window.addEventListener("error", function (ev) {
    // resource load errors (img/script) have no message — skip those, keep JS errors.
    if (ev && ev.message) record("error", ev.message, (ev.filename || "") + ":" + (ev.lineno || 0));
  });
  window.addEventListener("unhandledrejection", function (ev) {
    var r = ev && ev.reason;
    record("promise", (r && (r.message || r)) || "unhandledrejection");
  });
  // inspect from the console: window.__gbsErrors()
  window.__gbsErrors = function () { return RING.slice(); };

  // ---- 2. deploy stamp + skew detection --------------------------------------
  var loaded = null;
  var hadController = !!(navigator.serviceWorker && navigator.serviceWorker.controller);

  // A hung stamp read settles as "no stamp" after 15s (2026-12-02 audit
  // pass) — raced rather than aborted, so the pinned literal fetch call stays
  // exactly as test_version_stamp.py reads it.
  var VERSION_TIMEOUT_MS = 15000;
  function fetchVersion() {
    var read = fetch("version.json", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
    var late = new Promise(function (res) { setTimeout(function () { res(null); }, VERSION_TIMEOUT_MS); });
    return Promise.race([read, late]);
  }
  // ONE update prompt per deploy (audit B20, 2026-12-02). sw-register.js
  // used to raise its own "Update ready" button for the same deploy, 4px
  // from this one. It now calls window.__gbsUpdateNudge, and both ids count
  // as "already showing" so whichever fires first is the only one.
  function nudge() {
    if (document.getElementById("gbs-update-nudge") || document.getElementById("sw-toast") || !document.body) return;
    var el = document.createElement("div");
    el.id = "gbs-update-nudge";
    el.setAttribute("role", "status");
    el.style.cssText = "position:fixed;bottom:14px;left:50%;transform:translateX(-50%);" +
      "z-index:9999;background:#3B82F6;color:#fff;padding:9px 15px;border-radius:10px;" +
      "font:600 12.5px system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.4);cursor:pointer";
    el.textContent = "A new version is available — tap to refresh";
    el.addEventListener("click", function () { location.reload(); });
    document.body.appendChild(el);
  }

  fetchVersion().then(function (v) {
    loaded = (v && v.version) || null;
    if (!loaded) return;
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) return;
      fetchVersion().then(function (v2) {
        if (v2 && v2.version && v2.version !== loaded) nudge();
      });
    });
  });

  window.__gbsUpdateNudge = nudge;

  // A NEW service worker taking control == a new deploy is live. Only nudge if
  // the page was already controlled at load (skip the first-install swap).
  if (navigator.serviceWorker) {
    navigator.serviceWorker.addEventListener("controllerchange", function () {
      if (hadController) nudge();
    });
  }
})();
