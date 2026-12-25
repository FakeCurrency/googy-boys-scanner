/* js/clocks.js?v=3 */
/* The header's city clocks: Melbourne, Tokyo, London, New York.
 *
 * One file for every page (owner, 2026-12-16: "i want the 4 different clocks
 * to be there regardless of which page I'm clicking"). Until then the block
 * below lived in app.js and only the deck had the clock box. Each page
 * carries the box in its own header markup, so nothing moves when this runs,
 * and loads this file straight after the header, so the times are painted
 * before the first frame. The deck's "next re-read" tooltip line reads
 * window.VivekRefreshAt, which only app.js sets.
 */
(function () {
  "use strict";
  // City clocks: Melbourne, Tokyo, London, New York, one line each, in the
  // order the trading sessions run through the day. UI100 #3/#4 (2026-10-20):
  // China and London went, and so did the seconds — HH:MM, painted once a
  // minute on the minute; the weekday and date ride the tooltip. London came
  // back on the owner's ask (2026-12-15), then Tokyo for the Asia session
  // (the same day; China, an hour behind it, did not). This table is the one
  // list: each entry paints span #clk-<id>-time and one tooltip line, in
  // this order, and Melbourne leads (the refresh line reads it).
  const _clockFmt = (tz) => new Intl.DateTimeFormat("en-GB", { timeZone: tz, weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false });
  const _dateFmt  = (tz) => new Intl.DateTimeFormat("en-GB", { timeZone: tz, day: "2-digit", month: "short", year: "numeric" });
  const CLOCKS = [
    { id: "mel", label: "MELBOURNE", name: "Melbourne", tz: "Australia/Melbourne" },
    { id: "tyo", label: "TOKYO",     name: "Tokyo",     tz: "Asia/Tokyo" },
    { id: "ldn", label: "LONDON",    name: "London",    tz: "Europe/London" },
    { id: "ny",  label: "NEW YORK",  name: "New York",  tz: "America/New_York" },
  ].map((c) => ({ ...c, fmt: null, date: null }));   // built on the first paint
  // The screens styles.css hides the clock box on (.microclock, below 960px).
  // The eight formatters cost a page load about 19 ms, so a phone builds none.
  const _boxHidden = typeof matchMedia === "function" ? matchMedia("(max-width: 959px)") : null;

  // → [weekday, "HH:MM", date]
  function _fmtClock(fmt, dateFmt, now) {
    const parts = fmt.formatToParts(now);
    const get = (t) => (parts.find((p) => p.type === t) || {}).value || "";
    return [get("weekday"), `${get("hour")}:${get("minute")}`, dateFmt.format(now)];
  }

  function updateClocks() {
    // TOP100 #80 — an unguarded repeating timer. The bot-activity, freshness
    // and status intervals return early on a hidden tab; this one used to run
    // its Intl.DateTimeFormat passes and DOM writes regardless, painting text
    // nobody can see in a backgrounded tab left open overnight. (Browsers
    // throttle background timers, so it was wasteful rather than ruinous —
    // but the work is strictly pointless, and the clock has to be repainted
    // on return anyway.)
    if (document.hidden) return;
    if (_boxHidden && _boxHidden.matches) return;
    const now = new Date();
    const lines = [];
    for (const c of CLOCKS) {
      if (!c.fmt) { c.fmt = _clockFmt(c.tz); c.date = _dateFmt(c.tz); }
      const p = _fmtClock(c.fmt, c.date, now);
      const el = document.getElementById(`clk-${c.id}-time`);
      if (el) el.textContent = `${c.label} ${p[1]}`;
      lines.push(`${c.name} ${p[0]} ${p[1]} · ${p[2]}`);
    }
    const box = document.getElementById("microclock");
    if (box) {
      // Only the deck re-reads on a timer; it leaves the time on window.
      const _refreshAt = +window.VivekRefreshAt || 0;
      const next = _refreshAt > now.getTime()
        ? `\nPage re-reads the scan at ${_fmtClock(CLOCKS[0].fmt, CLOCKS[0].date, new Date(_refreshAt))[1]} (Melbourne)` : "";
      box.title = lines.join("\n") + next;
    }
  }

  // On the minute: each tick re-aims at the next :00 (+50ms, so the paint
  // lands just after the minute turns), so the clock never drifts off it.
  function tickClocks() {
    updateClocks();
    setTimeout(tickClocks, 60000 - (Date.now() % 60000) + 50);
  }
  tickClocks();
  // Repaint the instant the tab comes back rather than waiting out the next
  // tick. Without this the guard above would be a visible regression: return to
  // the tab and the first thing you see is a clock showing when you LEFT, which
  // on a page whose whole job is telling you which market is open is the one
  // stale number that actually misleads.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) updateClocks(); });
  // The same when the window widens (or a tablet turns) and the box appears.
  if (_boxHidden && _boxHidden.addEventListener) _boxHidden.addEventListener("change", updateClocks);
})();
