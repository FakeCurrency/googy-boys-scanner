/* Cloudflare Pages Function — POST /api/close
 *
 * Receives a bot-book close request from the site and dispatches the GitHub
 * Actions "close_position" workflow to record it in the book, commit, and let
 * Cloudflare Pages redeploy.
 *
 * Requires the same GH_DISPATCH_TOKEN used by /api/scan (Actions: read+write).
 *
 * Request: POST, Content-Type application/json, same-origin (_same_origin.js,
 * REFINE200 #52), body
 *   { journal_type: "bot", password, closes: [{symbol, market, direction, price}, ...] }
 *
 * THE PASSWORD (owner, 2026-12-25: "I like this option: you keep the button,
 * with a login on"). The site is public and so was this button. The word is the
 * Cloudflare secret CLOSE_PASSWORD and nothing else: it is his, and it is never
 * written in this repository (which anybody can read), a log or a message. It is
 * checked before what to close is looked at: only the other-site check, the
 * address check and reading the JSON come first. So a wrong one touches no
 * limiter, sends nothing, and writes nothing but the access log's one marker an
 * hour for each caller. No secret set = 503, never an open button.
 *   A wrong or missing password is a 403 and never a 401, which the page may take
 *   for Cloudflare's own login (js/util.js loginAnswered).
 *   There is no count of wrong tries: a counter would let a stranger spend the KV
 *   writes the limiters live on.
 *
 * THE OLD COPIES OF THE SITE. Cloudflare keeps every past deploy, for good, at an
 * address of its own (<hash>.googy-boys-scanner.pages.dev), running the code and
 * the settings of its day. Three things keep them out:
 *   - the copies from before the password never ask for it, so close_position.yml
 *     closes nothing unless its `confirm` list says CLOSE, which only this version
 *     sends (tests/test_close_password.py);
 *   - the copies made from now on would go on taking the word of their day after
 *     he has changed it, so this answers at the site's own address alone;
 *   - they all share this KV, so the limiter's keys here are its own
 *     (ratelimit:pwclose:*). A stranger at an old copy's button would otherwise
 *     take the owner's minute and use up his day.
 *
 * ONE SHAPE (REFINE200 #172, 2026-10-14). This is the BATCH shape (2026-08-13):
 * N bot-book closes in ONE workflow run -- nine closes as nine serial runs was
 * ~half an hour behind the scan mutex; as one batch it is one dispatch, one
 * commit, one deploy, ~2 minutes for the lot. A single close is a one-entry
 * batch. The old single-close shape ({symbol, price, market, journal_type}) is
 * GONE: its only callers were the manual journal's close modal and the
 * swing/scalp pages, removed 2026-09-21, and both remaining callers (the
 * journal's close-all and the stalled strip) post this shape. It still routed
 * to the legacy swing/scalp journals, i.e. an open write route nothing used.
 * close_position.yml keeps its swing/scalp path for a manual workflow_dispatch.
 *
 * THE PRICE IS THE BOOK'S, NOT THE PAGE'S (2026-12-25). Every entry goes on at its
 * position's last_mark in the PUBLISHED book at this moment, and the run books the
 * mark the row carries by then (vivek_run.close_bot_batch: it can wait 15 minutes
 * behind a scan). A page sends the one it was painted with, and a page can be old: the quiet trades' strip was painted
 * once, when the journal opened, so in a tab left open its buttons booked the
 * prices of that hour, for good (in a test: 14.93 for a share marked at 11.94).
 * What the page sent is now a check (REFINE200 #53): more than CLOSE_PRICE_BAND
 * from the mark and nothing is closed, because whoever pressed was reading
 * another number. When the published book cannot be read the close goes at the
 * price sent and the gap is logged: refusing a real close because a static asset
 * hiccuped would be the worse failure.
 *
 * Access-logged (2026-08-20): every dispatch's envelope goes to KV via
 * _access_log.js — best-effort, never blocks the close. See that file.
 *
 * GET (2026-12-22): one constant page saying what this address is, with the way
 * back (_login_page.js). It takes no argument and closes nothing.
 */
import { withAccessLog } from "./_access_log.js";
import { dispatchWorkflow } from "./_dispatch.js";
import { crossSiteRefusal } from "./_same_origin.js";
import { cleanSecret, secretEquals } from "./_secrets.js";
import { loginPage } from "./_login_page.js";
import { SITE_HOST, CLOSE_PRICE_BAND, CLOSE_DAILY_CAP, CLOSE_BATCH_MAX, CLOSE_COOLDOWN_SEC,
         CLOSE_REPEAT_SEC, BOOK_MARKETS, dayKey, readDayCounts, claimNonce,
         ghRepo, ghRef } from "./_limits.js";

// The limiter numbers live in _limits.js (audit H2): CLOSE_PRICE_BAND (a price
// sent more than 50% away from the row's last mark is refused; both callers send
// the mark they were painted with, so it only tolerates the book moving on
// between that and the press), CLOSE_DAILY_CAP (CLOSES, not
// requests, per UTC day, REFINE200 #53: one full-book close-all is 60, the book
// cap), CLOSE_BATCH_MAX (the batch gate below) and CLOSE_COOLDOWN_SEC.
const BOOK = "/data/vivek_bot_book.json";
const DAY = "ratelimit:pwclose:day:";   // the limiter's own keys: see THE OLD COPIES above

const json = (status, body) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

export const onRequestGet = () => loginPage("/api/close");

/* Null when the password is right, else the answer that refuses the request (see
 * the header). Ends are trimmed on both sides, as every secret's are; only a
 * string is a password. `wrong_password` puts the page's cursor back in its box.
 * The word typed is never echoed, logged or sent on: the dispatch below is built
 * from the validated closes alone.
 * The last message is for a page that sent no word: a tab left open since before
 * there was one (reload), or a browser that kept an old script under the new
 * page's name (a private window is the way round that). */
function passwordRefusal(env, typed) {
  const password = cleanSecret(env.CLOSE_PASSWORD);
  if (!password) {
    return json(503, { ok: false,
      message: "No password has been set for closing trades, so nothing was closed. Ask Claude to set one, " +
        "or close them on GitHub: Actions, Close position (manual)." });
  }
  const said = typeof typed === "string" ? cleanSecret(typed) : "";
  if (secretEquals(said, password)) return null;
  return json(403, { ok: false, wrong_password: true,
    message: said ? "That is not the password, so nothing was closed. Type it again, or ask Claude for a new one if it is forgotten."
      : "Closing trades needs the password, so nothing was closed. Reload this page and type it in the box beside the button. " +
        "If it still says this, open the page in a private window." });
}

export const onRequestPost = withAccessLog("/api/close", async ({ request, env }) => {
  const refused = crossSiteRefusal(request);
  if (refused) return json(refused.status, { ok: false, message: refused.message });

  // Cloudflare sends a request to a copy by its host name, so this cannot be
  // talked round: no request that reaches an old copy names the main address.
  if (new URL(request.url).host !== SITE_HOST) {
    return json(403, { ok: false,
      message: `This is an old copy of the site, so nothing was closed. Open https://${SITE_HOST}/journal instead.` });
  }

  let body;
  try {
    body = await request.json();
  } catch {
    return json(400, { ok: false, message: "Invalid JSON body." });
  }

  const locked = passwordRefusal(env, body?.password);
  if (locked) return locked;

  if (!cleanSecret(env.GH_DISPATCH_TOKEN)) {
    return json(503, {
      ok: false,
      message: "GH_DISPATCH_TOKEN not configured — add it to Cloudflare Pages env vars.",
    });
  }

  // Validated entry-by-entry and then RE-SERIALISED from the validated fields
  // only — the raw client JSON never reaches the workflow input, so nothing
  // unvalidated can ride along in it.
  if (!Array.isArray(body?.closes)) {
    return json(400, { ok: false, message: 'Send {"journal_type": "bot", "password": "...", "closes": [...]}; a single close is a one-entry batch.' });
  }
  if (body.journal_type !== "bot") {
    return json(400, { ok: false, message: "Batch close is bot-book only." });
  }
  // Ceiling = the book cap (config VIVEK_BOT_MAX_OPEN_TOTAL, 60 since the
  // owner's 2026-09-27 resize; was 30), so a FULL book closes in ONE run.
  // Mirrored by journal.js CLOSE_ALL_MAX and vivek_run CLOSE_BATCH_MAX;
  // tests/test_close_ceiling_parity.py pins all three to config (and
  // _limits.js CLOSE_BATCH_MAX / CLOSE_DAILY_CAP beside them), because a
  // split ceiling accepts a close here that the workflow then refuses.
  if (body.closes.length < 1 || body.closes.length > CLOSE_BATCH_MAX) {
    return json(400, { ok: false, message: `Batch must contain 1-${CLOSE_BATCH_MAX} closes.` });
  }
  const entries = [];
  const seen = new Set();
  for (const c of body.closes) {
    const sym = String(c?.symbol || "").trim().toUpperCase();
    const mkt = String(c?.market || "").trim().toLowerCase();
    const px  = strictPrice(c?.price);
    if (!/^[A-Z0-9.\-]{1,15}$/.test(sym) || px == null) {
      return json(400, { ok: false, message: `Batch entry ${sym || "?"}: symbol and a positive price are required.` });
    }
    if (!["asx", "nasdaq", "crypto"].includes(mkt)) {
      return json(400, { ok: false, message: `Batch entry ${sym}: market must be asx|nasdaq|crypto.` });
    }
    const key = mkt + ":" + sym;
    if (seen.has(key)) {
      return json(400, { ok: false, message: `Batch lists ${sym} twice.` });
    }
    seen.add(key);
    entries.push({
      symbol: sym,
      market: mkt,
      direction: c?.direction === "short" ? "short" : "long",
      price: String(px),
    });
  }

  const offBand = await priceFromBook(env, request, entries);
  if (offBand) return json(400, { ok: false, message: offBand });

  return dispatchClose(env, {
    // The single-close inputs are required by the workflow and display-only
    // here: the roster makes the Actions list legible at a glance.
    symbol: entries[0].symbol + (entries.length > 1 ? `+${entries.length - 1}` : ""),
    direction: "long",
    market: entries[0].market,
    price: entries[0].price,
    exit_date: "",
    journal_type: "bot",
    batch: JSON.stringify(entries),
    confirm: "CLOSE",   // the password was right (the header: what the older copies cannot say)
  }, entries.length, batchFingerprint(entries), perMarketCount(entries));
});

/* The exit price, strictly (audit A12): a finite positive JSON number, or a
 * string that is a plain decimal ("12.3", "0.000041", ".5"). parseFloat used
 * to read "12.3abc" as 12.3, ["12","99"] as 12 and "1e2" as 100. Anything else
 * is null and the batch is refused. A JSON number in exponent form (a tiny
 * crypto mark the browser serialised as 4.1e-7) is still a number, so it
 * passes as before. */
function strictPrice(v) {
  let px = null;
  if (typeof v === "number") px = v;
  else if (typeof v === "string" && /^(?:\d+(?:\.\d*)?|\.\d+)$/.test(v.trim())) px = Number(v.trim());
  return Number.isFinite(px) && px > 0 ? px : null;
}

/* How many of the batch's closes fall in each market (audit A2): each market's
 * day counter is incremented by its own share. */
function perMarketCount(entries) {
  const n = {};
  for (const e of entries) n[e.market] = (n[e.market] || 0) + 1;
  return n;
}

/* The batch's identity for the repeat guard (R13): its sorted market:symbol
 * set. Prices are left out on purpose -- the same rows closed again a minute
 * later at a re-marked price are still the same close. */
function batchFingerprint(entries) {
  return entries.map((e) => e.market + ":" + e.symbol).sort().join(",");
}

/* Gives each entry the price it closes at: its last_mark in the published book as
 * this request finds it (the header). Returns null, or the message that refuses
 * the batch when a price SENT is further than CLOSE_PRICE_BAND from that mark.
 * An entry the published book cannot vouch for (not open there, or no usable
 * mark) goes at the price sent, logged -- the workflow's own --close refuses a
 * position that is not open, and blocking on a stale deploy would refuse a real
 * close. So does every entry if the book is unreadable. */
async function priceFromBook(env, request, entries) {
  let book;
  try {
    if (!env.ASSETS) throw new Error("no ASSETS binding");
    const res = await env.ASSETS.fetch(new Request(new URL(BOOK, request.url)));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    book = await res.json();
  } catch (e) {
    console.log(`[close] prices NOT taken from the book, as sent: ${BOOK} unreadable (${(e && e.message) || e})`);
    return null;
  }
  const marks = new Map();
  for (const p of Array.isArray(book && book.open) ? book.open : []) {
    const v = p && p.last_mark;
    if (typeof v === "number" && isFinite(v) && v > 0) {
      marks.set(String(p.market || "").toLowerCase() + ":" + String(p.symbol || "").toUpperCase(), v);
    }
  }
  for (const e of entries) {
    const mark = marks.get(e.market + ":" + e.symbol);
    if (mark == null) {
      console.log(`[close] price NOT taken from the book for ${e.market}:${e.symbol}, as sent: no open row with a usable last_mark in the published book`);
      continue;
    }
    const px = Number(e.price);
    if (px < mark * (1 - CLOSE_PRICE_BAND) || px > mark * (1 + CLOSE_PRICE_BAND)) {
      return `${e.symbol}: exit price ${px} is more than ${Math.round(CLOSE_PRICE_BAND * 100)}% away from its last mark ${mark}, so nothing was closed. ` +
        "Reload the page and close again, or use close_position.yml for a deliberate off-mark price.";
    }
    e.price = String(mark);
  }
  return null;
}

// Guard rules unchanged from the 2026-07-09/07-29 design: cooldown written
// BEFORE the dispatch (closes the double-click race), refunded if the dispatch
// fails, kept on a timeout (the dispatch MAY have landed, and a duplicate
// close-run costs more than a one-minute wait). The daily cap counts CLOSES
// (#53), and like /api/scan the limiter FAILS CLOSED on a KV error (#158): a
// spent write quota used to switch both guards off for the rest of the day.
//
// THE RACE, AS FAR AS KV ALLOWS (audit R13, 2026-12-02). Workers KV has no
// compare-and-set: get-then-put is not atomic, so two requests (two tabs, or a
// double click that beats the page's own lock) can both read an empty
// cooldown. Two narrowings, neither a lock:
//   1. CLAIM-THEN-CONFIRM. The cooldown is written with a random nonce and read
//      back; a request that reads someone else's nonce lost the race and gets
//      the 429 (a null read-back is KV lag, not a rival: it proceeds). Within one Cloudflare location a put is visible to the next
//      get, so this closes the same-PoP race; two locations can still both win
//      inside KV's ~60 s propagation window. A true lock needs a Durable Object
//      (audit A2, an owner call).
//   2. THE REPEAT GUARD. The page re-enables Close-all on the 202, while the
//      book still lists the rows until the run lands (~2 min + deploy). An
//      identical batch (same market:symbol set) is refused for
//      CLOSE_REPEAT_SEC after it was dispatched, so a second Close-all of the
//      same rows no longer dispatches a run that fails red on "no open
//      position matches". Refunded with the cooldown on a definite failure.
//
// PER-MARKET DAY COUNTERS (audit A2, owner ruling 2026-12-02). The 60-closes
// cap stays GLOBAL (one full-book close-all is one day's allowance), but it is
// now the SUM of three per-market counters (ratelimit:pwclose:day:<market>:<date>,
// _limits.js dayKey/readDayCounts): a batch adds each market's share to that
// market's own key, so no market's write overwrites another's count. The batch
// cooldown and the repeat guard stay ONE key each on purpose: they are claims
// (set, never incremented), "one batch a minute" is a book-wide rule, and a
// batch can span markets, so a per-market cooldown would let a mixed batch and
// a single-market batch dispatch two close runs into the same book mutex.
async function dispatchClose(env, inputs, nCloses, fingerprint = "", byMarket = {}) {
  const token = cleanSecret(env.GH_DISPATCH_TOKEN);
  const repo  = ghRepo(env);
  const ref   = ghRef(env);

  let refundGuard = null;
  if (env.JOURNAL_KV) {
    const cdKey = "ratelimit:pwclose:batch";
    const repeatKey = "ratelimit:pwclose:last";
    const today = new Date().toISOString().slice(0, 10);
    const markets = Object.keys(byMarket).filter((m) => BOOK_MARKETS.includes(m));
    let per = {};
    const wroteDay = [];
    let wroteCooldown = false;
    let wroteRepeat = false;
    try {
      if (await env.JOURNAL_KV.get(cdKey)) {
        return json(429, { ok: false,
          message: "A close was just requested — give it a minute to process." });
      }
      if (fingerprint && (await env.JOURNAL_KV.get(repeatKey)) === fingerprint) {
        return json(429, { ok: false,
          message: "These exact closes were requested in the last few minutes and that run is still landing — " +
            "the book updates when it does. Nothing new was sent." });
      }
      const counts = await readDayCounts(env.JOURNAL_KV, DAY, BOOK_MARKETS, today);
      per = counts.per;
      const used = counts.total;
      if (used + nCloses > CLOSE_DAILY_CAP) {
        return json(429, { ok: false,
          message: `Daily close limit: ${used} of ${CLOSE_DAILY_CAP} closes already requested today (UTC), ` +
            `so these ${nCloses} would pass it. close_position.yml still works by hand.` });
      }
      const nonce = claimNonce();
      await env.JOURNAL_KV.put(cdKey, nonce, { expirationTtl: CLOSE_COOLDOWN_SEC });
      wroteCooldown = true;
      const back = await env.JOURNAL_KV.get(cdKey);
      if (back != null && back !== nonce) {
        // Another request claimed the cooldown between our read and our write
        // and it holds it now: it dispatches, we do not. Its claim stays.
        // Only a NON-NULL foreign value is a lost claim: KV's read-your-write
        // is only "usually" immediate, and this request's own get above just
        // cached a negative answer, so a lagging null read-back is not a
        // rival and must not refuse an uncontended close.
        return json(429, { ok: false,
          message: "A close was just requested — give it a minute to process." });
      }
      if (fingerprint) {
        await env.JOURNAL_KV.put(repeatKey, fingerprint, { expirationTtl: CLOSE_REPEAT_SEC });
        wroteRepeat = true;
      }
      for (const m of markets) {
        await env.JOURNAL_KV.put(dayKey(DAY, m, today),
          String(per[m] + byMarket[m]), { expirationTtl: 172800 });
        wroteDay.push(m);
      }
    } catch (_) {
      if (wroteCooldown) {
        try { await env.JOURNAL_KV.delete(cdKey); } catch (_) { /* best-effort */ }
      }
      if (wroteRepeat) {
        try { await env.JOURNAL_KV.delete(repeatKey); } catch (_) { /* best-effort */ }
      }
      for (const m of wroteDay) {
        try {
          await env.JOURNAL_KV.put(dayKey(DAY, m, today), String(per[m]), { expirationTtl: 172800 });
        } catch (_) { /* best-effort */ }
      }
      return json(503, { ok: false, kv_ok: false,
        message: "The close rate limiter is unavailable (Cloudflare KV refused a read or write), so nothing was closed. " +
          "Try again later, or close via close_position.yml (journal_type=bot)." });
    }
    refundGuard = async () => {
      try {
        await env.JOURNAL_KV.delete(cdKey);
        if (wroteRepeat) await env.JOURNAL_KV.delete(repeatKey);
        for (const m of wroteDay) {
          await env.JOURNAL_KV.put(dayKey(DAY, m, today), String(per[m]), { expirationTtl: 172800 });
        }
      } catch (_) { /* refund is best-effort */ }
    };
  }

  // Transport + the cooldown refund rule live in _dispatch.js.
  const r = await dispatchWorkflow({
    token, repo, workflow: "close_position.yml", ref, inputs, refund: refundGuard,
    kv: env.JOURNAL_KV,   // notes the token's expiry off GitHub's answer (NEXT100 #12)
  });

  if (r.ok) {
    return json(202, {
      ok: true,
      message: nCloses > 1
        ? `${nCloses} closes queued as ONE run — the strip confirms each against the book.`
        : `${inputs.symbol} close queued — the book updates when that run lands (~2 minutes).`,
    });
  }

  if (r.status) {
    // Never echo the upstream body — it can carry token/repo details. But DO
    // say something actionable: this endpoint's input is a deliberate human
    // act on the track record, and it used to give the least useful error of
    // the three dispatch endpoints (flagged in the 2026-08-07 audit).
    const friendly = {
      401: "Dispatch token invalid or expired — regenerate GH_DISPATCH_TOKEN in Cloudflare.",
      403: "Dispatch token lacks permission (needs Actions: Read and write), or GitHub is rate-limiting.",
      404: "close_position.yml or the repo was not found — check GH_REPO.",
      422: "GitHub could not dispatch on this ref — check the branch and workflow inputs.",
      429: "GitHub is rate-limiting dispatches — wait a minute and retry.",
    }[r.status] || `GitHub rejected the request (${r.status}).`;

    return json(502, { ok: false, message: friendly });
  }

  return json(r.aborted ? 504 : 502, {
    ok: false,
    message: r.aborted
      ? "GitHub did not answer in time, so the close may still have gone. Look at the open trades before you try again."
      : "Network error reaching GitHub.",
  });
}
