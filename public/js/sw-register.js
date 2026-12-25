/* js/sw-register.js?v=7 */
/* Registers the PWA service worker (sw.js) — one line per page keeps the
   registration identical everywhere. Silently skipped where unsupported.

   Update flow (v3, 2026-07-22 — owner: "the times haven't even updated"):
   long-lived tabs used to discover a deploy only on navigation, then wait
   for a manual toast tap. Now:
     • the page re-checks for a new worker every 30 minutes, and
     • when a new worker takes control: a BACKGROUND tab reloads itself
       silently; a foreground tab shows the one-tap toast (never yank the
       page out from under an active user on a trading dashboard). */
if ("serviceWorker" in navigator) {
  let refreshing = false;
  // v4 (Lane A, 2026-08-16) — THE FIRST-VISIT TOAST. The guard below used to
  // read `navigator.serviceWorker.controller` at the moment the new worker
  // activated, on the reasoning that a first-ever install has no controller.
  // sw.js calls `clients.claim()`, which TAKES CONTROL of this page during
  // activation — so by the time `statechange` fires, `controller` is already
  // set even on a first visit, and every new visitor was told "⬆ Update ready"
  // about a page they had just opened for the first time. It also covered the
  // paper-book strip at 390px, and it is burned into the pre-v17 screenshot
  // baselines, which is how it survived so long.
  //
  // Captured BEFORE register() — the only moment that can still tell a first
  // visit from a real deploy, because register() is what starts the race.
  const wasControlled = !!navigator.serviceWorker.controller;
  const applyUpdate = () => {
    if (refreshing) return;
    refreshing = true;
    location.reload();
  };

  addEventListener("load", () => {
    navigator.serviceWorker.register("sw.js").then((reg) => {
      // Long-open tabs (the overnight dashboard) re-check for deploys.
      setInterval(() => { reg.update().catch(() => {}); }, 30 * 60 * 1000);
      reg.addEventListener("updatefound", () => {
        const sw = reg.installing;
        if (!sw) return;
        sw.addEventListener("statechange", () => {
          // Only when an OLD worker was controlling THIS page BEFORE we
          // registered — a first-ever install is silent (see wasControlled).
          if (sw.state === "activated" && wasControlled) {
            if (document.hidden) applyUpdate();   // background tab: self-heal silently
            else showUpdateToast();
          }
        });
      });
    }).catch(() => {});

    // If an update activates while this tab is hidden (e.g. overnight),
    // refresh the moment it happens rather than serving stale assets.
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      // Same gate: clients.claim() fires this on a FIRST visit too, and a
      // hidden first-visit tab would silently reload itself for no reason.
      if (wasControlled && document.hidden) applyUpdate();
    });
    // When the user RETURNS to a tab, ask for a new worker straight away
    // rather than waiting out the 30-minute interval (audit D2, 2026-12-02:
    // the old branch waited for `reg.waiting`, which sw.js's skipWaiting()
    // means never happens, and its guard ran only as the tab was HIDDEN —
    // the opposite of its own comment). A worker it finds activates and
    // takes the statechange path above: toast in front, reload if hidden.
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) return;
      navigator.serviceWorker.getRegistration().then((reg) => {
        if (reg) return reg.update();
      }).catch(() => {});
    });
  });

  function showUpdateToast() {
    // B20: one prompt per deploy — telemetry.js's nudge is the page's one
    // update prompt when it is loaded (every page loads it first).
    if (typeof window.__gbsUpdateNudge === "function") { window.__gbsUpdateNudge(); return; }
    if (document.getElementById("sw-toast") || document.getElementById("gbs-update-nudge")) return;
    const el = document.createElement("button");
    el.id = "sw-toast";
    el.type = "button";
    el.textContent = "⬆ Update ready — tap to refresh";
    el.style.cssText =
      "position:fixed;left:50%;transform:translateX(-50%);z-index:9999;" +
      "bottom:calc(72px + env(safe-area-inset-bottom, 0px));cursor:pointer;" +
      "font:700 13px/1 -apple-system,'Inter',sans-serif;color:#fff;" +
      "background:#0a84ff;border:none;border-radius:999px;padding:11px 18px;" +
      "box-shadow:0 6px 24px rgba(0,0,0,.45)";
    el.addEventListener("click", applyUpdate);
    document.body.appendChild(el);
    setTimeout(() => { if (el.isConnected) el.remove(); }, 60000);   // don't nag forever
  }
}
