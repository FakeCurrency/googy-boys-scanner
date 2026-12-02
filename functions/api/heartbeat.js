/* Cloudflare Pages Function — GET /api/heartbeat[?market=asx|nasdaq|crypto|all][&stale_min=N]
 *
 * THE SELF-HEAL LEG (2026-08-04, owner-approved). Pinged on a timer by an
 * EXTERNAL scheduler. Reads how stale the market's published data is; if a
 * scan is overdue it dispatches one itself. Fresh -> does nothing.
 *
 * WHO CALLS IT (updated 2026-10-14). The primary caller is cron-job.org, one
 * job per market in that market's own timezone (2026-10-06: ASX hourly :10
 * 11-16 Sydney + the 16:40 close + the 17:20 close probe, NASDAQ 10:40 + hourly
 * :10 11-16 New York, crypto :22 hourly UTC), each with its own stale_min --
 * because GitHub's own crons ran only 5 of 35 ASX scans that week, this is the
 * real scheduler now. An UptimeRobot monitor on market=all (the original
 * 2026-08-04 caller) is optional. Jobs are listed/edited with ops.yml
 * cronjob-*.
 *
 * WHY THIS EXISTS — the incident, not a hypothetical
 * --------------------------------------------------
 * 2026-08-04: GitHub's cron scheduler dropped fires across THREE workflows at
 * once. crypto_bot.yml (48/day) went 09:53 -> 13:53 with eight consecutive
 * fires missed; scan.yml's three real ASX crons never ran; stop_watcher.yml
 * (five-minute cron) was running at ~5% of its declared cadence. The session opened at
 * 10:00 and the first scan of the day landed at 13:39 — 3h39m of a live
 * session, during a pre-registered cycle, with nothing evaluated.
 *
 * The reason no backstop caught it is the whole argument for this file:
 * scan.yml's :47 ASX backstop, crypto_bot's :52 freshness fire and the
 * watchdog in kill_switch.yml are ALL crons. The mechanism that exists to
 * rescue a dropped cron is dropped by the same outage. The correlation is
 * total, and no amount of adding crons fixes a correlated failure — it only
 * adds more things to drop. The only thing that saw the outage was
 * /api/health, built (2026-07-21) precisely to be GitHub-independent.
 *
 * So this endpoint is the second half of that idea: /api/health is the ALARM,
 * this is the HEALER, and neither runs on GitHub's clock.
 *
 * IT RETURNS 200 WHEN IT HEALS, AND THAT IS THE DESIGN
 * ----------------------------------------------------
 * Stale is the condition this exists to FIX, not a fault to report. Return
 * red on "stale -> dispatched" and the monitor pages the owner every time the
 * system successfully repairs itself — an alarm that fires on success, which
 * is the fastest way to teach someone to ignore it (the stop_watcher 503
 * lesson, learned here at the cost of a five-minutely failure email).
 *
 * It returns 503 for exactly one class of thing: THE HEALER ITSELF CANNOT
 * HEAL — no dispatch token, GitHub rejected the dispatch, the asset is
 * unreadable. That state is invisible to every other channel (a silent
 * scheduler plus a silent healer looks identical to a healthy system until
 * /api/health trips four hours later), so it is the one thing worth waking
 * someone for. Same split as tick.js: "never switched on / now broken" are
 * two different questions and must not share an icon. (An unknown ?market= is
 * a 400: a caller's typo, not the healer failing.)
 *
 * UNAUTHENTICATED BY CONSTRUCTION, and that is safe here
 * -----------------------------------------------------
 * A secret in a monitor URL is a secret in a query string, in a third party's
 * database, in every one of its logs. Not worth it, because the endpoint is
 * self-limiting by shape: it only ever acts when a scan is ALREADY overdue,
 * it shares /api/scan's KV cooldown, and it carries its own daily cap. The
 * most an abuser achieves is a scan the pipeline already needed. The token
 * never leaves the server and the upstream GitHub body is never echoed.
 *
 * "Overdue" is partly the caller's to say (stale_min), so that argument holds
 * only with a FLOOR per market (REFINE200 #159, 2026-10-14): below it a caller
 * could declare an hourly-refreshed market overdue every few minutes and force
 * ~30 scans a day on a healthy pipeline, spending the heal budget a real
 * outage needs. The floors are the smallest values the real jobs use
 * (STALE_FLOOR_MIN below), and the 25-minute heal window per market
 * (HEAL_COOL_SEC) caps any caller at about 2-3 heals an hour per market. Every
 * dispatched heal is access-logged, so a forced one leaves a trace.
 *
 * Setup: needs GH_DISPATCH_TOKEN in Cloudflare (the same one /api/scan uses)
 * and the JOURNAL_KV binding. Point the per-market cron-job.org jobs here and
 * leave /api/health alone — it stays the alarm.
 */

import { logAccess } from "./_access_log.js";
import { dispatchWorkflow } from "./_dispatch.js";
import { cleanSecret } from "./_secrets.js";
import { HEAL_DAILY_CAP, HEAL_COOL_SEC, SCAN_COOLDOWN_SEC, cooldownKeys, cooldownWriteKeys,
         ghRepo, ghRef } from "./_limits.js";

// Default staleness before a heal fires. Deliberately BETWEEN the two numbers
// either side of it and not settable without checking both: a healthy full
// cycle is ~40-80 min (so anything under ~90 would fight a working schedule
// and dispatch duplicates), and /api/health alarms at 4h (so anything over
// ~180 would let the owner get paged before the healer ever tried). 90 min
// means the pipeline has missed at least one whole cycle before this acts.
const DEFAULT_STALE_MIN = 90;

// The smallest stale_min a caller may set, per market (REFINE200 #159). A lower
// value is raised to the floor, never obeyed. asx/nasdaq keep 15 because the
// 16:40 Sydney closing-scan job uses it (an hourly in-session cadence needs the
// close caught within minutes); crypto refreshes hourly and its job uses 45;
// market=all reads the combined book, which crypto keeps fresh, and only ever
// had the default. Raise a floor only after checking the jobs (ops.yml
// cronjob-list): a job asking for less than its floor silently heals later.
const STALE_FLOOR_MIN = { asx: 15, nasdaq: 15, crypto: 45, all: 90 };
const STALE_MAX_MIN = 720;
const MARKETS = Object.keys(STALE_FLOOR_MIN);

// Separate from /api/scan's cap ON PURPOSE. They share the 5-minute cooldown
// below — that is correctness, it stops a manual SCAN and a heal dispatching
// the same run twice — but a shared DAILY budget would let an automated healer
// silently eat the owner's manual SCAN button on a bad scheduler day, which is
// the one control he reaches for when he notices something is wrong.
//
// PER MARKET since 2026-10-06. cron-job.org now pings this endpoint hourly per
// market (?market=asx|nasdaq|crypto) as the real scheduler, because GitHub's
// own crons ran only 5 of 35 ASX, 8 of 35 NASDAQ and 41 of ~168 crypto scans
// in the week to 5 Oct. One shared 24/day budget would be spent by crypto
// alone by midnight; each market (and market=all) gets its own 30 a UTC day.
// HEAL_DAILY_CAP lives in _limits.js (audit H2).

// HEAL-ONLY COOLDOWN (2026-08-28) — the budget-burn fix, measured live.
// A dispatched scan takes ~13-18 min to become a fresh asset (10-15 min run
// + commit + Pages deploy), but the shared cooldown above is 5 min because
// that is what the SCAN button needs. So on a stale episode, the monitor's
// probes at +0/+5/+10 min EACH dispatched a heal before the first one's data
// could possibly land — 3 heals spent per episode. On 2026-08-28 GitHub's
// scheduler was near-dead all day, the healer carried ~75% of the pipeline
// (funnel_history trigger stamps: 32 of 41 scans), and 8-ish episodes x 3
// burned the whole 24/day cap by 18:52 UTC — so the NEXT ordinary episode
// paged the owner with heal_cap_reached while every heal had succeeded.
// This window covers the dispatch->fresh-asset latency with slack, so one
// episode now costs one heal and the cap means 30 EPISODES per market (24 in
// one shared budget until 2026-10-06). It is also the per-market minimum
// interval between heals that bounds an anonymous caller (#159). Deliberately a
// SECOND key, not a longer shared TTL: stretching the shared key would lock
// the owner's SCAN button for 25 min after every heal. Worst case of too
// long: a silently-lost heal delays the retry by this window — /api/health
// still alarms independently at 4h, so nothing is masked. HEAL_COOL_SEC lives
// in _limits.js (audit H2).

const BOOK = "/data/vivek_bot_book.json";

// Per-market freshness sidecars — same fix as health.js shipped 2026-07-28 for
// the identical bug class: crypto's hourly commits keep the COMBINED book's
// updated_at perpetually fresh, so a healer that only ever reads BOOK can
// never see an ASX- or NASDAQ-only staleness gap. market="all" still reads
// the combined book, unchanged; a specific market reads its own sidecar.
const marketPath = (mkt) => `/data/${mkt}_prices.json`;

const json = (status, body) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });

export async function onRequestGet(context) {
  const { env, request } = context;
  const params = new URL(request.url).searchParams;

  // A MISSING market means the whole pipeline ("all"), as it always has. A
  // PRESENT but unknown one is a 400 (REFINE200 #170): it used to fall back to
  // "all", whose combined book crypto keeps fresh, so a typo'd per-market job
  // answered 200 "none" for ever and its market was never healed. health.js
  // has refused a typo'd market the same way since 2026-07-28.
  const market = String(params.get("market") || "all").trim().toLowerCase();
  if (!MARKETS.includes(market)) {
    return json(400, { ok: false, error: `unknown market '${market.slice(0, 32)}' (use ${MARKETS.join("|")})` });
  }

  let staleMin = parseFloat(params.get("stale_min"));
  if (!Number.isFinite(staleMin) || staleMin > STALE_MAX_MIN) staleMin = DEFAULT_STALE_MIN;
  staleMin = Math.max(staleMin, STALE_FLOOR_MIN[market]);

  // ---- how stale is the relevant freshness source? --------------------------
  // "all" -> combined book (updated_at), unchanged. A specific market -> its
  // own /data/<market>_prices.json sidecar (generated_at), so the healer can
  // actually detect a market-scoped gap instead of always answering for
  // whichever market last committed to the combined book. `market` is already
  // constrained to the MARKETS allowlist above, so marketPath() is never called
  // with untrusted input.
  const assetPath = market === "all" ? BOOK : marketPath(market);
  const stampKey = market === "all" ? "updated_at" : "generated_at";

  let ageMin, stamp;
  try {
    const assetURL = new URL(assetPath, request.url);
    const res = await env.ASSETS.fetch(new Request(assetURL));
    if (!res.ok) return json(503, { ok: false, error: `asset ${assetPath} HTTP ${res.status}` });
    const doc = await res.json();
    stamp = doc[stampKey] || "";
    const updated = Date.parse(stamp);
    // FAIL LOUD, NOT OPEN. An unreadable stamp must not be treated as "stale,
    // heal it" — that would dispatch a scan every probe, for ever, off a
    // corrupt file. It also must not read as fresh. It is the healer being
    // unable to answer its own question, which is the 503 class.
    if (!Number.isFinite(updated)) {
      return json(503, { ok: false, error: `${assetPath} has no parseable ${stampKey}` });
    }
    ageMin = (Date.now() - updated) / 6e4;
  } catch (e) {
    return json(503, { ok: false, error: String((e && e.message) || e) });
  }

  const base = {
    age_min: Math.round(ageMin * 10) / 10,
    stale_min: staleMin,
    updated_at: stamp,
  };

  if (ageMin <= staleMin) {
    return json(200, { ok: true, healthy: true, action: "none", ...base });
  }

  // ---- overdue: heal ------------------------------------------------------
  const token = cleanSecret(env.GH_DISPATCH_TOKEN);
  if (!token) {
    // The healer is installed and disarmed. Nothing else in the system can see
    // that, so it is worth the alert rather than a quiet 200.
    return json(503, {
      ok: false, configured: false, action: "cannot_heal", ...base,
      error: "GH_DISPATCH_TOKEN is not set in Cloudflare — the heartbeat cannot dispatch a scan.",
    });
  }

  // Cooldown SHARED with /api/scan (same key), daily cap NOT shared. See the
  // constants above for why the two differ. Written BEFORE the GitHub call to
  // close the double-fire race, refunded if the dispatch fails — the pattern
  // scan.js arrived at on 2026-07-29, where a sticky cooldown after a failed
  // dispatch meant five minutes of "already running" about a run that never
  // existed.
  //
  // Both windows are read ACROSS markets (audit A3, _limits.js cooldownKeys): a
  // pending "all" scan or heal holds a specific market and vice versa, so a
  // manual SCAN of "all" no longer leaves the next ASX heal free to dispatch
  // the same ASX scan again. A specific market writes its own keys; a heal of
  // "all" TAKES every market's keys as well (_limits.js cooldownWriteKeys,
  // owner ruling 2026-12-02). The day counter was already per market.
  //
  // A PARTIAL WRITE IS REFUNDED (audit A4). The keys go in one at a time, and a
  // KV error on a later put used to leave the earlier ones set with no refund
  // armed -- so a dispatch that then failed left five minutes of
  // "cooling_down" (and 25 of "heal_in_flight") about a heal that never ran.
  // The refund is armed before the first write and undoes exactly what was
  // written, on every path that refunds.
  let refund = null;
  if (env.JOURNAL_KV) {
    const healKeys = cooldownWriteKeys("ratelimit:heal:cool:", market);
    const cdKeys = cooldownWriteKeys("ratelimit:scan:", market);
    const dayKey = `ratelimit:heal:day:${market}:${new Date().toISOString().slice(0, 10)}`;
    const wrote = { keys: [], day: false };
    let used = 0;
    refund = async () => {
      try {
        for (const k of wrote.keys) await env.JOURNAL_KV.delete(k);
        if (wrote.day) await env.JOURNAL_KV.put(dayKey, String(used), { expirationTtl: 172800 });
      } catch (_) { /* best effort */ }
    };
    try {
      // Heal-only window first (see HEAL_COOL_SEC): a heal was dispatched
      // within the last 25 min and its data cannot have landed yet. Green —
      // the system already did the right thing; probing harder cannot help,
      // and before this window existed each extra probe here spent another
      // unit of the daily cap on the SAME episode.
      for (const k of cooldownKeys("ratelimit:heal:cool:", market)) {
        if (await env.JOURNAL_KV.get(k)) {
          return json(200, { ok: true, healthy: false, action: "heal_in_flight", ...base });
        }
      }
      for (const k of cooldownKeys("ratelimit:scan:", market)) {
        if (await env.JOURNAL_KV.get(k)) {
          // A heal (or a manual SCAN) is already in flight. Not an error — the
          // system is doing the right thing, so the monitor stays green.
          return json(200, { ok: true, healthy: false, action: "cooling_down", ...base });
        }
      }
      used = parseInt((await env.JOURNAL_KV.get(dayKey)) || "0", 10);
      if (used >= HEAL_DAILY_CAP) {
        // Healing this often means something is wrong that healing cannot fix
        // (a scan failing on arrival, say). Stop pouring runs into it and say
        // so — a runaway healer is worse than a stopped one.
        return json(503, {
          ok: false, action: "heal_cap_reached", heals_today: used, ...base,
          error: `Heal cap (${HEAL_DAILY_CAP}/day) reached while still stale — scans are being dispatched and not landing.`,
        });
      }
      for (const k of cdKeys) {
        await env.JOURNAL_KV.put(k, "1", { expirationTtl: SCAN_COOLDOWN_SEC });
        wrote.keys.push(k);
      }
      for (const k of healKeys) {
        await env.JOURNAL_KV.put(k, "1", { expirationTtl: HEAL_COOL_SEC });
        wrote.keys.push(k);
      }
      await env.JOURNAL_KV.put(dayKey, String(used + 1), { expirationTtl: 172800 });
      wrote.day = true;
    } catch (_) {
      /* KV hiccup -> let the heal through; being stale is worse. This FAIL-OPEN
       * is the owner-intended asymmetry (audit A11 ruling, 2026-12-02): the
       * healer only acts when a market is ALREADY overdue, its staleness test
       * bounds it, and a missed heal costs a session of unevaluated stops.
       * /api/scan, /api/close and /api/morning_plays, which a caller can fire
       * at will, fail CLOSED instead. */
    }
  }

  const repo = ghRepo(env);
  const workflow = env.GH_WORKFLOW || "scan.yml";
  const ref = ghRef(env);
  // Transport + the cooldown refund rule live in _dispatch.js. `reason` marks
  // the row this dispatch produces as a HEAL in funnel_history (scan.yml
  // declares the input; default "manual"). It also tells scan.yml's gate
  // (scripts/scan_gate.py) to narrow a heal to crypto plus any stock market
  // that is open or owes its closing scan, so market=all never rescans a shut
  // market (2026-10-05).
  const r = await dispatchWorkflow({
    token, repo, workflow, ref,
    inputs: { market, reason: "heartbeat" },
    refund,
    kv: env.JOURNAL_KV,   // notes the token's expiry off GitHub's answer (NEXT100 #12)
  });

  if (r.ok) {
    // Logged ONLY when a heal goes out (at most HEAL_DAILY_CAP per market per
    // day): an ordinary probe is a poll and must never cost a KV write.
    const logged = logAccess(env, request, "/api/heartbeat", 200);
    if (typeof context.waitUntil === "function") context.waitUntil(logged);
    else await logged;
    return json(200, { ok: true, healthy: false, action: "dispatched", market, ...base });
  }

  if (r.status) {
    // Never echo the upstream body — it can carry token/repo details.
    const friendly = {
      401: "Dispatch token invalid or expired — regenerate GH_DISPATCH_TOKEN in Cloudflare.",
      403: "Dispatch token lacks permission (needs Actions: Read and write), or GitHub is rate-limiting.",
      404: `Workflow "${workflow}" or repo not found — check GH_WORKFLOW / GH_REPO.`,
      422: `GitHub could not dispatch on ref "${ref}" — check the branch and that the workflow has workflow_dispatch.`,
      429: "GitHub is rate-limiting dispatches.",
    }[r.status] || `GitHub rejected the dispatch (${r.status}).`;

    return json(503, { ok: false, action: "dispatch_failed", status: r.status, error: friendly, ...base });
  }

  return json(503, {
    ok: false,
    action: r.aborted ? "dispatch_timeout" : "dispatch_error",
    error: r.aborted
      ? "GitHub took too long to respond — the scan may still have started."
      : "Network error reaching GitHub.",
    ...base,
  });
}

/* HEAD must answer, not 404 — found live 2026-08-07.
 *
 * Cloudflare Pages routes a method with no matching handler onward to the
 * STATIC assets, and there is no file at /api/heartbeat, so an unhandled HEAD
 * returns 404 — the handler above never executes at all. UptimeRobot's current
 * dashboard defaults NEW http monitors to HEAD (the older /api/health monitor
 * predates that default and sends GET, which is why one worked and one did
 * not). So the first armed heartbeat monitor spent its entire life reporting
 * DOWN against a perfectly healthy endpoint while the healer ran zero times:
 * a self-heal loop that looked armed on both dashboards and was not connected
 * at either end. A monitor is worth exactly what its probe reaches.
 *
 * Same handler, same status code, same side effects — the runtime drops the
 * body for HEAD, which is all a prober reads anyway. Deliberately NOT
 * `onRequest`: this endpoint dispatches a workflow, and POST/PUT/DELETE have
 * no business doing that.
 */
export const onRequestHead = onRequestGet;
