/* What a browser gets when it OPENS /api/scan or /api/close (2026-12-22).
 *
 * Both addresses exist for the site's own buttons, which POST to them. Opened
 * in a browser they used to show the site's "not found" page. That stopped
 * being good enough with the owner's login (Cloudflare Access, OPERATIONS.md
 * "Owner steps", step 2): the login is only ever shown to a browser that opens
 * one of these addresses, and once he is in, the browser lands on it. So each
 * says what it is and gives the way back to the page its button is on.
 *
 * THE ANSWER IS A CONSTANT. The two handlers that return it (scan.js, close.js)
 * take no argument at all, so an opened address cannot read its own query
 * string, a header, KV or a secret, and it cannot dispatch, close or write
 * anything, the access log included: there is nothing here to read or to abuse.
 * SCAN is on the dashboard and nowhere else, the emergency close is in the
 * journal and nowhere else, so the address alone decides the link: it is never
 * taken from the request, and no word of the request is ever on the page.
 *
 * Only GET. HEAD and every other method fall through as they always have.
 *
 * Headers: _middleware.js adds nosniff, the Referrer-Policy and HSTS to every
 * /api/* answer. This is the one HTML answer, so it also carries what
 * public/_headers gives the site's pages (nobody else may frame it), and a
 * policy under which no script could run even if one ever got in.
 *
 * Pinned by test/login_link.test.js.
 */

const PAGES = {
  "/api/scan": {
    title: "SCAN",
    what: "This is the address behind the <b>SCAN</b> button. Opening it does not start a scan.",
    then: "If you were just asked to log in, that worked. Go back and tap <b>SCAN</b> again.",
    href: "/",
    back: "Back to the dashboard",
  },
  "/api/close": {
    title: "Emergency close",
    what: "This is the address behind the journal's <b>Emergency close</b>. Opening it does not close anything.",
    then: "If you were just asked to log in, that worked. Nothing was closed: go back and do it again.",
    href: "/journal.html",
    back: "Back to the journal",
  },
};

const HEADERS = {
  "Content-Type": "text/html; charset=utf-8",
  "Cache-Control": "no-store",
  "X-Robots-Tag": "noindex",
  "X-Frame-Options": "SAMEORIGIN",
  "Content-Security-Policy":
    "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
};

const html = (p) => `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<meta name="color-scheme" content="dark">
<title>${p.title} | Vivek 5.0</title>
<style>
body { margin: 0; background: #10141b; color: #f2f4f8; font: 500 16px/1.5 -apple-system, "Segoe UI", system-ui, sans-serif; }
main { max-width: 460px; margin: 0 auto; padding: 18vh 24px 40px; }
h1 { margin: 0 0 16px; font-size: 20px; }
p { margin: 0 0 14px; }
a { display: block; margin-top: 24px; padding: 14px 18px; border: 1px solid #0a84ff; border-radius: 12px; color: #f2f4f8; font-weight: 700; text-align: center; text-decoration: none; }
</style>
</head>
<body>
<main>
<h1>Vivek 5.0</h1>
<p>${p.what}</p>
<p>${p.then}</p>
<a href="${p.href}">${p.back}</a>
</main>
</body>
</html>
`;

export const loginPage = (address) => new Response(html(PAGES[address]), { status: 200, headers: HEADERS });
