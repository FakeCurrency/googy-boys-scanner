/* js/telemetry.js?v=4 */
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
 *   3. a script or stylesheet from the wrong side of a deploy is noticed, asked
 *      for again, and the page loads again by itself.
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
      "z-index:9999;background:#0a84ff;color:#fff;padding:9px 15px;border-radius:10px;" +
      "font:600 12.5px system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.4);cursor:pointer";
    el.textContent = "A new version is available — tap to refresh";
    el.addEventListener("click", function () { location.reload(true); });   // true: Firefox alone reads it, see 3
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

  // ---- 3. a ?v= file that is not the one this page asked for ------------------
  // For about half a minute after a deploy Cloudflare answers each request from the
  // old site or the new one (30 seconds, measured 25 Dec 2026), and it ignores the
  // ?v= when it looks a file up. So a NEW page can be handed an OLD script, and the
  // browser keeps that under the NEW address for the year _headers gives it: every
  // later visit runs it, and the reload button does not ask again (seen that day,
  // journal.js).
  //
  // So every ?v= file opens with the address its pages use for it,
  // "/* js/journal.js?v=123 */" (held together by test/changeover.test.js). When
  // the page has loaded, read that line in the copies it was given: only-if-cached
  // is what the browser or sw.js already holds, so the look never asks the site. A
  // file that names another version, or that never came (a new one, which the old
  // site does not have), is asked for past every cache until the right one is
  // there, and then the page loads again by itself. That load can be unlucky too, so
  // there are three tries and no more: at once, then 5 and 30 seconds after the
  // first, when the deploy has landed. Never under somebody already using the page,
  // who gets the prompt above instead.
  var LOOK = { cache: "only-if-cached", mode: "same-origin" }, ASK = { cache: "reload" };
  var ASK_AGAIN_MS = 1000, ASK_AGAIN_MAX_MS = 32000;   // waits of 1, 2, 4 .. 32s: a minute in all
  var RELOADS_MS = [0, 5000, 30000], RELOADS_FORGET_MS = 300000;   // a tab open for days starts afresh
  var touched = false, neverCame = [];
  ["pointerdown", "keydown", "wheel", "click"].forEach(function (ev) {
    window.addEventListener(ev, function () { touched = true; }, { capture: true, passive: true, once: true });
  });
  function ours(url) { return url.indexOf(location.origin + "/") === 0 && /\/(js|css)\/[\w.-]+\?v=\d+$/.test(url); }
  window.addEventListener("error", function (ev) {
    var el = ev.target, url = String((el && (el.src || el.href)) || "");
    if (ours(url)) neverCame.push(url);
  }, true);

  function wanted(url) { return +url.split("?v=")[1]; }
  // The version the file at `url` says it is (0 = it does not say).
  function versionOf(url, how) {
    return fetch(url, how)
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.blob(); })
      .then(function (b) { return new Response(b.slice(0, 120)).text(); })
      .then(function (t) { return +(/^\/\* \S+\?v=(\d+) \*\//.exec(t) || [0, 0])[1]; });
  }
  // Resolves true once the site itself hands out what was asked for. A file NEWER
  // than that means the PAGE is the old half, and loading it again is the cure.
  function askAgain(urls, wait) {
    return Promise.all(urls.map(function (u) {
      return versionOf(u, ASK).then(function (v) { return v < wanted(u); }, function () { return true; });
    })).then(function (stillOld) {
      var left = urls.filter(function (_, i) { return stillOld[i]; });
      if (!left.length || wait > ASK_AGAIN_MAX_MS) return !left.length;
      return new Promise(function (go) { setTimeout(go, wait); }).then(function () { return askAgain(left, wait * 2); });
    });
  }
  function loadAgain(urls) {
    var past;
    try {
      past = JSON.parse(sessionStorage.getItem("gbs:reloads") || "[]").filter(function (t) { return Date.now() - t < RELOADS_FORGET_MS; });
    } catch (_) { return nudge(); }                    // nothing to count them with
    if (past.length) nudge();                          // once was not enough: they need not wait for the next
    if (past.length >= RELOADS_MS.length) return;
    setTimeout(function () {
      if (touched) return nudge();
      try { sessionStorage.setItem("gbs:reloads", JSON.stringify(past.concat(Date.now()))); } catch (_) { return nudge(); }
      // Firefox keeps a stylesheet in memory over a plain reload. Only it reads this.
      location.reload(urls.some(function (u) { return /\.css\?/.test(u); }));
    }, past.length ? Math.max(0, past[0] + RELOADS_MS[past.length] - Date.now()) : 0);
  }

  window.addEventListener("load", function () {
    // From the browser's own list of what it loaded, not the page's tags: a page
    // that redraws itself can drop a script's tag after it ran (chart.html).
    var urls = performance.getEntriesByType("resource").map(function (e) { return e.name; }).concat(neverCame)
      .filter(function (u, i, all) { return ours(u) && all.indexOf(u) === i; });
    Promise.all(urls.map(function (u) {
      return neverCame.indexOf(u) >= 0 || versionOf(u, LOOK).then(function (v) { return v !== wanted(u); }, function () { return false; });
    })).then(function (isWrong) {
      var wrong = urls.filter(function (_, i) { return isWrong[i]; });
      if (!wrong.length) return;
      record("wrong-file", "not the version this page asked for: " + wrong.join(" "));
      askAgain(wrong, ASK_AGAIN_MS).then(function (right) { if (right) loadAgain(wrong); });
    });
  });
})();
