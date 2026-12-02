/* Cloudflare Pages Function — GET|POST /api/morning_plays?slot=asx|us
 *
 * THE EXTERNAL TRIGGER for the Discord plays digest (2026-09-10). GitHub's
 * free-tier cron is unreliable for hitting a minute: it ran the ASX slot 2-5
 * HOURS late on 2026-09-09 and had not fired at all by 19:19 Melbourne on
 * 2026-09-10 (the owner's "where the fuck did my ASX post-market scan go").
 * The in-repo fix (morning_plays.yml + slot_due) makes a late cron still
 * deliver, but nothing in-repo can make GitHub fire on time. This endpoint
 * lets an EXTERNAL scheduler that keeps real time (cron-job.org, UptimeRobot,
 * a Cloudflare cron Worker) kick the workflow at the exact Melbourne minute.
 *
 * It dispatches morning_plays.yml with the `slot` input, which runs the real
 * --slot path: at/past-target check + the per-day marker + 7-day ticker
 * dedup, and it WRITES state. So calling this early is a harmless no-op,
 * calling it twice is a harmless no-op, and GitHub's own late cron becomes a
 * no-op once this has delivered — no duplicate for the reader. The script
 * also waits (marking nothing) until the market's committed scan is a
 * POST-CLOSE one and the session that slot owes is no longer running
 * (config.MORNING_PLAYS_SLOT_GATE), so schedule the pinger as a LADDER of
 * attempts after the close scans, not one wall-clock ping: the first attempt
 * that finds post-close data sends, the per-day marker silences the rest. (A
 * single 16:35 / 06:35 Melbourne ping, the 2026-09-10 design, lasted one
 * morning: 06:35 AEDT is 14:35-15:35 in New York, mid-session.)
 *
 * The GitHub token is the EXISTING GH_DISPATCH_TOKEN (it already dispatches
 * scan.yml from /api/scan) — it never leaves Cloudflare and never has to be
 * pasted into a third-party pinger. What the pinger carries instead is
 * MORNING_PLAYS_TRIGGER_SECRET, a value the owner invents and sets in BOTH
 * halves (Cloudflare Pages env var + the pinger's request), the tick.js
 * "set both halves in one sitting" pattern.
 *
 * FAIL CLOSED, tick.js-style: no MORNING_PLAYS_TRIGGER_SECRET → 503 (a setup
 * gap, never an open trigger); wrong/missing key → 401. Accepts the key as
 * `?key=` or `Authorization: Bearer` so any pinger can send it. A KV cooldown
 * (one dispatch per slot per 5 min, refunded on a definite failure, kept on a
 * timeout — scan.js's rule) bounds Actions-run spam if the secret ever leaks,
 * and a KV error FAILS CLOSED (503, nothing dispatched; audit A11).
 *
 * Owner setup:
 *   1. Cloudflare Pages → googy-boys-scanner → Settings → Environment variables
 *        MORNING_PLAYS_TRIGGER_SECRET = <any long random string you make up>
 *      (GH_DISPATCH_TOKEN is already there.)
 *   2. In a free pinger (cron-job.org), two jobs with the job TIMEZONE SET TO
 *      UTC (the close scans are fixed in each market's own zone, so a UTC
 *      ladder long enough to cover both DST regimes is simpler than any
 *      Melbourne-time one), Mon-Fri, every 30 minutes:
 *        ASX  06:15..10:45 UTC → https://googy-boys-scanner.pages.dev/api/morning_plays?slot=asx&key=<that string>
 *        US   20:15..23:45 UTC → https://googy-boys-scanner.pages.dev/api/morning_plays?slot=us&key=<that string>
 *      In local time: ASX 16:15..20:45 AEST / 17:15..21:45 AEDT (after the
 *      16:40 Sydney closing scan -- cron-job.org's 'scan ASX close' job
 *      pings /api/heartbeat?market=asx then, Australia/Sydney time; the ASX
 *      close counts from 16:40, when Yahoo shows the auction); US
 *      06:15..09:45 AEST / 07:15..10:45 AEDT Melbourne = 16:15..19:45 EDT /
 *      15:15..18:45 EST New York (after the 16:07 New York post-close scan =
 *      20:07 UTC EDT / 21:07 UTC EST). Rungs before the 16:30 / 06:30
 *      Melbourne floor, before the closing scan lands, or while New York is
 *      still trading, are no-ops.
 */

import { dispatchWorkflow } from "./_dispatch.js";
import { cleanSecret, secretEquals } from "./_secrets.js";
import { MORNING_PLAYS_COOLDOWN_SEC, ghRepo, ghRef } from "./_limits.js";

const VALID_SLOTS = ["asx", "us"];

const json = (status, body) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });

// The stored secret is read through cleanSecret (REFINE200 #164): pasted with a
// trailing newline it used to fail the === below for every rung of the ladder.
//
// Audit A10 (2026-12-02):
//   - CONSTANT TIME. Every candidate is compared with secretEquals
//     (_secrets.js), which reads the whole of both strings whatever they hold,
//     so the answer's timing says nothing about how much of a guess was right.
//   - A "+" THAT ARRIVED AS A SPACE. URLSearchParams decodes "+" to " " (form
//     encoding), so a base64 secret pasted unencoded into a cron-job.org URL
//     never matched and every rung answered 401. The raw query value is also
//     read with percent-decoding only, which keeps a literal "+".
//   - NOTHING IS LOGGED: neither the stored secret nor what a caller sent.
function rawQueryParam(url, name) {
  for (const part of url.search.replace(/^\?/, "").split("&")) {
    const eq = part.indexOf("=");
    const k = eq < 0 ? part : part.slice(0, eq);
    if (k !== name) continue;
    try { return decodeURIComponent(eq < 0 ? "" : part.slice(eq + 1)); } catch (_) { return null; }
  }
  return null;
}

function authorised(request, secret) {
  const url = new URL(request.url);
  const candidates = [url.searchParams.get("key"), rawQueryParam(url, "key")];
  const header = request.headers.get("Authorization") || "";
  if (header.startsWith("Bearer ")) candidates.push(header.slice(7));
  let ok = false;
  // Every candidate is compared (no early exit), so the work done does not
  // depend on which one matched.
  for (const c of candidates) {
    if (c != null && secretEquals(c, secret)) ok = true;
  }
  return ok;
}

async function slotOf(request) {
  const url = new URL(request.url);
  let slot = String(url.searchParams.get("slot") || "").toLowerCase();
  if (!slot && request.method === "POST") {
    try {
      const body = await request.json();
      slot = String((body && body.slot) || "").toLowerCase();
    } catch (_) { /* no/invalid body → fall through to the 400 */ }
  }
  return slot;
}

export const onRequest = async ({ request, env }) => {
  if (request.method !== "GET" && request.method !== "POST") {
    return json(405, { ok: false, message: "Use GET or POST." });
  }
  // Fail closed: an unset secret disables the trigger instead of opening it.
  const secret = cleanSecret(env.MORNING_PLAYS_TRIGGER_SECRET);
  if (!secret) {
    return json(503, {
      ok: false, configured: false,
      message: "MORNING_PLAYS_TRIGGER_SECRET not configured — trigger disabled. "
        + "Set it in Cloudflare Pages env vars (see functions/api/morning_plays.js).",
    });
  }
  if (!authorised(request, secret)) return json(401, { ok: false, message: "Unauthorized." });

  const slot = await slotOf(request);
  if (!VALID_SLOTS.includes(slot)) {
    return json(400, { ok: false, message: `slot must be one of ${VALID_SLOTS.join("|")}.` });
  }

  const token = cleanSecret(env.GH_DISPATCH_TOKEN);
  if (!token) {
    return json(503, {
      ok: false, configured: false,
      message: "GH_DISPATCH_TOKEN not configured in Cloudflare — cannot dispatch (see functions/api/scan.js).",
    });
  }
  const repo = ghRepo(env);
  const workflow = env.MORNING_PLAYS_WORKFLOW || "morning_plays.yml";
  const ref = ghRef(env);

  // Abuse guard (scan.js pattern): one dispatch per slot per 5 minutes. The
  // workflow's own per-day marker already makes a repeat a no-op; this just
  // bounds burned Actions runs. Written BEFORE the dispatch (closes the
  // double-fire race), refunded on a definite failure, kept on a timeout.
  //
  // The key is per SLOT (asx|us), so the two slots never share a mutable key
  // (audit A2).
  //
  // FAILS CLOSED on a KV error (audit A11, owner ruling 2026-12-02). It used to
  // let the request through, so with KV writes refused (the free daily quota
  // spent) there was no throttle at all on a trigger that dispatches a
  // workflow: a leaked secret could burn Actions minutes unbounded. A limiter
  // that cannot record cannot limit, so this answers 503 with a reason and
  // dispatches nothing -- scan.js / close.js's rule (REFINE200 #158). The
  // cron-job.org ladder simply retries on its next 30-minute rung, and the
  // GitHub backstop crons (morning_plays.yml) never read KV, so a KV outage
  // delays the digest at worst; it never loses it. Only what THIS request took
  // is undone. An ABSENT binding still means no limiting (a config choice,
  // not something a caller can cause), as in scan.js. /api/heartbeat keeps
  // failing open on purpose (its own staleness test bounds it).
  let refundGuard = null;
  if (env.JOURNAL_KV) {
    const cdKey = `ratelimit:morning_plays:${slot}`;
    let wrote = false;
    try {
      if (await env.JOURNAL_KV.get(cdKey)) {
        return json(429, { ok: false, configured: true, slot,
          message: "This slot was triggered in the last 5 minutes — it's already running." });
      }
      await env.JOURNAL_KV.put(cdKey, "1", { expirationTtl: MORNING_PLAYS_COOLDOWN_SEC });
      wrote = true;
    } catch (_) {
      if (wrote) {
        try { await env.JOURNAL_KV.delete(cdKey); } catch (_) { /* best-effort */ }
      }
      return json(503, { ok: false, configured: true, slot, kv_ok: false,
        message: "The digest trigger's rate limiter is unavailable (Cloudflare KV refused a read or write), " +
          "so nothing was dispatched. The next ladder rung retries; the GitHub backstop crons do not need KV." });
    }
    refundGuard = async () => {
      try { await env.JOURNAL_KV.delete(cdKey); } catch (_) { /* best-effort */ }
    };
  }

  // Transport + the cooldown refund rule live in _dispatch.js.
  // `kv` notes the token's expiry off GitHub's answer (NEXT100 #12).
  const r = await dispatchWorkflow({ token, repo, workflow, ref, inputs: { slot }, refund: refundGuard,
                                     kv: env.JOURNAL_KV });

  if (r.ok) {
    return json(202, { ok: true, configured: true, slot,
      message: `${slot.toUpperCase()} slot dispatched — it posts if the slot is due and has not gone out today.` });
  }

  if (r.status) {
    // Never echo the upstream body — it can carry token/repo details.
    const friendly = {
      401: "GH_DISPATCH_TOKEN is invalid or expired — regenerate it in Cloudflare.",
      403: "GH_DISPATCH_TOKEN lacks permission (needs Actions: Read and write) or GitHub is rate-limiting.",
      404: `Workflow "${workflow}" or repo not found.`,
      422: `GitHub couldn't dispatch on ref "${ref}" — check the workflow has workflow_dispatch with a slot input.`,
      429: "GitHub is rate-limiting — try again in a minute.",
    }[r.status] || `GitHub rejected the request (${r.status}).`;
    return json(502, { ok: false, configured: true, slot, status: r.status, message: friendly });
  }

  return json(r.aborted ? 504 : 502, { ok: false, configured: true, slot,
    message: r.aborted ? "GitHub took too long — the dispatch may still start." : "Network error reaching GitHub." });
};
