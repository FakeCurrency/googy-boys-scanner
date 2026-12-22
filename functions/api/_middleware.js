/* Cloudflare Pages middleware for every /api/* Function (audit A13, 2026-12-02).
 *
 * public/_headers only reaches STATIC assets: a Pages Function sets its own
 * headers and those rules never apply to it, so every /api/* answer went out
 * with Content-Type and Cache-Control alone. This middleware runs around each
 * Function in this folder and adds the transport-security headers the static
 * site already carries:
 *
 *   X-Content-Type-Options: nosniff   -- a JSON answer is never sniffed into
 *                                        something a browser would execute
 *   Referrer-Policy                   -- the same policy as the static pages
 *   Strict-Transport-Security         -- HTTPS only, for a year
 *
 * Deliberately NOT here: a Content-Security-Policy. The answers are JSON and a
 * script-src policy on them buys nothing while risking the site's own pages
 * (owner brief: nothing that could break the site). The one HTML answer, a GET
 * of /api/scan or /api/close, sets its own (_login_page.js). A header a
 * Function already set is left exactly as it is.
 *
 * The response is re-wrapped before its headers are touched: a Response that
 * came back from caches.default or fetch() has IMMUTABLE headers, and setting
 * one would throw. A Function that throws is not caught here -- the runtime's
 * own error answer is unchanged.
 *
 * Workers runtime: no imports, no Node builtins.
 */

const API_SECURITY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
};

function withSecurityHeaders(response) {
  if (!response) return response;
  let out;
  try {
    out = new Response(response.body, response);
  } catch (_) {
    return response;                       // e.g. a 101 upgrade: leave it alone
  }
  for (const [k, v] of Object.entries(API_SECURITY_HEADERS)) {
    if (!out.headers.has(k)) out.headers.set(k, v);
  }
  return out;
}

export const onRequest = async (context) => withSecurityHeaders(await context.next());
