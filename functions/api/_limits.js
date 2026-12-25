/* The Functions' limiter constants and dispatch defaults, in ONE place
 * (audit H2, 2026-12-02).
 *
 * They used to be hand-typed in scan.js, close.js, heartbeat.js and
 * morning_plays.js -- four copies of the repo default and a close ceiling
 * nothing pinned beside the one batch gate. Each number below carries the
 * reason it has; the WHY for the heal numbers stays in heartbeat.js's header.
 *
 * Pinned elsewhere:
 *   CLOSE_BATCH_MAX and CLOSE_DAILY_CAP = config VIVEK_BOT_MAX_OPEN_TOTAL (the
 *   book cap: one full-book close-all is one batch and one day's allowance),
 *   tests/test_close_ceiling_parity.py.
 *
 * Helpers only: no request handler, so this file is never a routable endpoint.
 * Workers runtime: no imports, no Node builtins.
 */

// The one address the site is used at: config.SITE_URL's host, held to it by
// tests/test_close_password.py. Closing answers here and nowhere else (close.js:
// Cloudflare also keeps every past deploy at <hash>.<this>, for good).
export const SITE_HOST = "googy-boys-scanner.pages.dev";

// The repository every dispatching endpoint targets unless GH_REPO overrides it.
export const GH_REPO_DEFAULT = "FakeCurrency/googy-boys-scanner";
export const GH_REF_DEFAULT = "main";

/** The repo/ref a dispatch goes to: the env override, else the default. */
export function ghRepo(env) { return (env && env.GH_REPO) || GH_REPO_DEFAULT; }
export function ghRef(env) { return (env && env.GH_REF) || GH_REF_DEFAULT; }

// /api/scan: one dispatch per market per 5 minutes (a cooldown SHARED with the
// heartbeat's heals), and 40 manual scans a UTC day across all markets.
export const SCAN_COOLDOWN_SEC = 300;
export const SCAN_DAILY_CAP = 40;

// /api/close: a price a page sends must sit within 50% of the row's published
// last_mark (the close itself is booked at that mark); one batch a minute; at most 60 CLOSES a UTC day and 60 per batch (the book cap).
export const CLOSE_PRICE_BAND = 0.5;
export const CLOSE_COOLDOWN_SEC = 60;
export const CLOSE_BATCH_MAX = 60;
export const CLOSE_DAILY_CAP = 60;
// An identical batch (same market:symbol set) is refused for this long after
// it was dispatched (R13): a close run lands ~2 minutes after dispatch plus the
// Pages deploy, so a second Close-all of the same rows inside this window would
// only dispatch a run that fails red on "no open position matches".
export const CLOSE_REPEAT_SEC = 300;

// /api/heartbeat: per-market heal budget and the heal-only window (heartbeat.js
// explains both numbers at length).
export const HEAL_DAILY_CAP = 30;
export const HEAL_COOL_SEC = 1500;

// /api/morning_plays: one dispatch per slot per 5 minutes.
export const MORNING_PLAYS_COOLDOWN_SEC = 300;

// Every market a scan or a heal can name. "all" spans the other three.
export const SCAN_MARKETS = ["asx", "nasdaq", "crypto", "all"];

/* The cooldown keys a dispatch for `market` must find EMPTY (audit A3). The
 * keys are per market, so a manual SCAN of "all" and an ASX heal five minutes
 * later never saw each other and the ASX scan ran twice. A specific market now
 * also respects a pending "all"; "all" respects every market. What is
 * WRITTEN is cooldownWriteKeys below. */
export function cooldownKeys(prefix, market) {
  if (market === "all") return SCAN_MARKETS.map((m) => `${prefix}${m}`);
  return [`${prefix}${market}`, `${prefix}all`];
}

/* The cooldown keys a dispatch for `market` WRITES (audit A3, owner ruling
 * 2026-12-02). A specific market writes only its own key. "all" also TAKES
 * every market's key, so "all" and a single market see each other from both
 * sides: a reader that looks only at its own market's key still finds a
 * pending "all". */
export function cooldownWriteKeys(prefix, market) {
  if (market === "all") return SCAN_MARKETS.map((m) => `${prefix}${m}`);
  return [`${prefix}${market}`];
}

// The three markets the book holds (the per-market close counters' scopes).
export const BOOK_MARKETS = ["asx", "nasdaq", "crypto"];

/* PER-MARKET DAY COUNTERS (audit A2, owner ruling 2026-12-02). Workers KV has
 * no atomic increment, so every counter is a read-modify-write. ONE shared
 * blob per UTC day (then ratelimit:scan:day:<date>, ratelimit:close:day:<date>)
 * let two markets' requests read the same value and one increment was lost.
 * Each scope now counts in its OWN key and a cap that is global by design
 * (SCAN_DAILY_CAP across all markets, CLOSE_DAILY_CAP closes a day) is checked
 * against the SUM of the per-scope keys, so no market's write can overwrite
 * another market's count. Two requests for the SAME market can still race
 * (KV has no compare-and-set; a real lock is a Durable Object -- an owner
 * call), which the job-scoped `scan` mutex downstream already serialises.
 *
 * Migration: the old shared keys are not read; they expire on their 48 h TTL,
 * so on the deploy day each cap restarts its count from 0. */
export function dayKey(prefix, scope, isoDay) {
  return `${prefix}${scope}:${isoDay}`;
}

/* Every scope's counter for the day: { total, per: { scope: n } }. A KV error
 * THROWS -- the callers fail closed on it. */
export async function readDayCounts(kv, prefix, scopes, isoDay) {
  const per = {};
  let total = 0;
  for (const s of scopes) {
    const n = parseInt((await kv.get(dayKey(prefix, s, isoDay))) || "0", 10);
    per[s] = Number.isFinite(n) && n > 0 ? n : 0;
    total += per[s];
  }
  return { total, per };
}

/* A random nonce for the claim-then-confirm cooldown write (R13). Workers have
 * crypto.getRandomValues; the fallback only has to differ between two racing
 * requests, never to be secret. */
export function claimNonce() {
  try {
    const a = new Uint32Array(2);
    crypto.getRandomValues(a);
    return a[0].toString(36) + a[1].toString(36);
  } catch (_) {
    return String(Date.now()) + ":" + String(Math.random()).slice(2);
  }
}
