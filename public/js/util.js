/* =========================================================================
   Shared frontend helpers (2026-12-02): ONE null-last comparator and ONE
   timed fetch for every page. They used to be copied into each page script
   (seven comparators, eleven timed fetches with three behaviours); a page
   now loads this file first and takes what it needs from the global VivekUtil.

   Also (2026-12-22) the one place that knows a login page answered a POST to
   /api/scan or /api/close instead of the endpoint, and the link to it.

   No DOM, no page state, no network (each page calls its own fetch).
   AbortSignal and AbortController are read at CALL time, so a browser without one of them degrades instead of throwing
   at load.
   ========================================================================= */
window.VivekUtil = (() => {
  "use strict";

  // CANONICAL NULL-LAST SORT (audit B17, 2026-12-02). A missing value (null,
  // undefined, NaN, "") sorts LAST in both directions; the direction is an
  // argument (1 ascending, -1 descending), never sort-then-reverse.
  const isMissingSortVal = (v) => v == null || v === "" || (typeof v === "number" && !Number.isFinite(v));
  function cmpNullLast(a, b, dir) {
    const ma = isMissingSortVal(a), mb = isMissingSortVal(b);
    if (ma || mb) return ma === mb ? 0 : ma ? 1 : -1;
    if (typeof a === "number" && typeof b === "number") return dir * (a - b);
    return dir * String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
  }

  // The deadline a request gets when its caller names none.
  const DEFAULT_TIMEOUT_MS = 15000;

  /* A signal that aborts after `ms`, AND when the caller's own `outer` signal
   * aborts (a market switch cancelling the previous market's request). The
   * caller's signal never replaces the deadline and the deadline never
   * replaces the caller's signal: both always apply.
   *   AbortSignal.timeout alone        when there is no outer signal;
   *   AbortSignal.any([outer, timed])  where the browser has it;
   *   an AbortController + timer       everywhere else (older Safari).
   * Aborting a settled request is a no-op, so the fallback timer needs no
   * clearing. Returns undefined only where nothing can abort a fetch at all. */
  function deadlineSignal(ms, outer) {
    const t = ms > 0 ? ms : DEFAULT_TIMEOUT_MS;
    const o = outer || null;
    let timed = null;
    if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function") {
      try { timed = AbortSignal.timeout(t); } catch (_) { timed = null; }
    }
    if (timed && !o) return timed;
    if (timed && o && typeof AbortSignal.any === "function") {
      try { return AbortSignal.any([o, timed]); } catch (_) { /* fall through to the controller */ }
    }
    if (typeof AbortController !== "function") return o || undefined;
    const c = new AbortController();
    const timer = setTimeout(() => {
      let why;
      try { why = new DOMException("signal timed out", "TimeoutError"); } catch (_) { why = undefined; }
      try { c.abort(why); } catch (_) { /* already settled */ }
    }, t);
    if (timer && typeof timer.unref === "function") timer.unref();   // never holds a test runner open
    if (o) {
      if (o.aborted) c.abort(o.reason);
      else if (typeof o.addEventListener === "function") {
        o.addEventListener("abort", () => c.abort(o.reason), { once: true });
      }
    }
    return c.signal;
  }

  // A plain deadline, for a request this file does not make (a POST a page
  // builds itself).
  const timeoutSignal = (ms) => deadlineSignal(ms, null);

  // The fetch options for a request with a deadline: the caller's `opts`,
  // copied, with `signal` set to the deadline composed with any signal the
  // caller passed. A page calls its own fetch with them --
  //   fetch(url, VivekUtil.timedInit(opts, ms))
  // -- so the deadline bounds the whole request, body included, and a hung
  // connection becomes a rejection (TimeoutError / AbortError) that every
  // caller treats as any other failed load.
  function timedInit(opts, ms) {
    const o = Object.assign({}, opts || {});
    const sig = deadlineSignal(ms, o.signal);
    if (sig) o.signal = sig;
    return o;
  }

  // The same cap on a promise the caller does not own (nav.js's shared book
  // read): it rejects with a `timeout` error.
  function withTimeout(p, ms) {
    const t = ms > 0 ? ms : DEFAULT_TIMEOUT_MS;
    let id;
    const cap = new Promise((_, rej) => {
      id = setTimeout(() => { const e = new Error("timed out"); e.timeout = true; rej(e); }, t);
    });
    return Promise.race([p, cap]).finally(() => clearTimeout(id));
  }

  /* THE LOGIN ON SCAN AND THE EMERGENCY CLOSE (2026-12-22). The owner can put
   * a login (Cloudflare Access) in front of these two addresses: OPERATIONS.md,
   * "Owner steps", step 2. A POST without the login is then answered by the
   * login page, never by our endpoint, in one of two ways:
   *   - a redirect to the login's own host. A fetch that follows it is blocked
   *     by the browser and reads as "couldn't reach the service", so the three
   *     callers ask with `redirect: "manual"` and get an answer whose type is
   *     "opaqueredirect" (our endpoints never redirect);
   *   - a 401, for a request that says it is a script's, which is what
   *     `loginHeader` says (our endpoints never answer 401 either, and every
   *     answer of theirs is JSON with an `ok` of true or false, so one of
   *     those is never taken for the login).
   * The three callers ask for both. The header is Cloudflare's own advice for a
   * page like this, and a 401 reads the same in every browser; another project
   * suspected its iPhone home-screen app of calling the redirect a network
   * failure. Our endpoints do not read the header.
   * Everything else, a real network failure included, is not the login's and
   * keeps its own words. `body` is the parsed JSON answer, or {} (or null)
   * when there was none. */
  const LOGIN_PATHS = ["/api/scan", "/api/close"];
  const loginHeader = { "X-Requested-With": "XMLHttpRequest" };
  function loginAnswered(path, res, body) {
    if (!res || !LOGIN_PATHS.includes(path)) return false;
    if (res.type === "opaqueredirect") return true;
    return res.status === 401 && !(body && typeof body.ok === "boolean");
  }

  // The way to the login: the same address, OPENED. Access shows its login to
  // a browser that opens the address and then lands it on that address, which
  // answers a GET with a small page and a link back (functions/api/
  // _login_page.js). Same window on purpose: a new tab of an installed app can
  // be a different browser, with its own logins.
  const loginLink = (path) => (LOGIN_PATHS.includes(path) ? `<a class="login-link" href="${path}">Log in</a>` : "");

  return { isMissingSortVal, cmpNullLast, DEFAULT_TIMEOUT_MS, deadlineSignal, timeoutSignal, timedInit, withTimeout,
           loginHeader, loginAnswered, loginLink };
})();
