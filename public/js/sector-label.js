/* js/sector-label.js?v=1 */
/* VivekSector: the one word beside a ticker, GOLD, COPPER, FINANCIALS (owner,
 * 2027-01-01: "We need each ticker to state which SECTOR it belongs to").
 *
 * The site's ONE reader of data/sector_labels.json (scanner/sector_labels.py
 * writes it), so every page says the same word for a name. A miner or an energy
 * name says what it digs or pumps, its main one only; the others are in the
 * tooltip ("Zinc, also silver and lead"). Everybody else gets one broad word.
 * Coins carry none (his choice).
 *
 *   pill(market, symbol)   the small grey pill, as HTML; "" for a coin, and for a
 *                          name the file does not hold: a word is never guessed
 *   of(market, symbol)     { word, title } or null, for a page with its own markup
 *   word, more, home       the word; "Zinc, also silver and lead" or ""; the
 *                          exchange sector it belongs under ("materials") or ""
 *   known(word)            does any name carry this word
 *   any()                  are there words in hand already
 *   load()                 one good read a page, started as the script loads (on a page
 *                          whose script tag says data-lazy, when the search palette
 *                          opens: that page prints no ticker of its own); never
 *                          rejects; true when the words on the page have changed. With
 *                          no answer and no copy kept it asks twice more: while a
 *                          deploy lands a new file is a 404 for up to half a minute,
 *                          and nothing else on the page would ever ask again
 *
 * A row drawn before the file is in carries the same pill, empty and hidden, and
 * it is filled when the file lands. The last good copy is kept on this device and
 * read at once, so from a second visit on the words are in the first paint.
 *
 * DISPLAY ONLY. The word decides nothing. The bot's limit of 6 in a sector counts
 * its own wide groups off another file, and a gold miner and a copper miner are
 * both "materials" to it. One quiet grey for every word, never ranked or coloured
 * as if one were better.
 */
window.VivekSector = (() => {
  "use strict";

  const FILE = "data/sector_labels.json", KEPT = "gbs:sector-labels";
  const TIMEOUT_MS = 8000, AGAIN_MS = [5000, 30000];
  const MARKETS = ["asx", "nasdaq"];

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let words = new Map(), others = new Map();   // "asx:BHM" -> "ZINC"; -> "silver, lead"
  let homes = {}, used = new Set();
  let held = "";                               // the copy the words above came from, as text
  let settled = false;                         // the file has answered, or never will

  // 48 codes are listed on both exchanges, so the market is half of the name.
  const keyOf = (market, symbol) => {
    const m = String(market == null ? "" : market).trim().toLowerCase();
    const s = String(symbol == null ? "" : symbol).trim().toUpperCase();
    return MARKETS.includes(m) && s ? `${m}:${s}` : "";
  };

  // The published file, unfolded. False, and nothing touched, for anything else.
  function take(doc) {
    const w = new Map(), o = new Map();
    for (const m of MARKETS) {
      const by = (doc && doc.labels && doc.labels[m]) || {}, more = (doc && doc.also && doc.also[m]) || {};
      for (const word of Object.keys(by)) {
        for (const s of String(by[word]).split(" ")) if (s) w.set(`${m}:${s}`, word);
      }
      for (const s of Object.keys(more)) o.set(`${m}:${s}`, String(more[s]));
    }
    if (!w.size) return false;
    words = w; others = o; homes = (doc && doc.homes) || {}; used = new Set(w.values());
    return true;
  }

  const word = (market, symbol) => words.get(keyOf(market, symbol)) || "";
  const known = (w) => used.has(w);
  const any = () => words.size > 0;
  const home = (market, symbol) => {
    const w = word(market, symbol);
    return w && Object.prototype.hasOwnProperty.call(homes, w) ? String(homes[w]) : "";
  };
  const more = (market, symbol) => titleOf(keyOf(market, symbol));
  // "Zinc, also silver and lead"; "" for a name with one thing to say. MINING is the word
  // for something too rare to have its own, so it is named: "Mining: salt and potash".
  function titleOf(key) {
    const w = words.get(key), list = String(others.get(key) || "").split(", ").filter(Boolean);
    if (!w || !list.length) return "";
    const last = list.pop();
    return `${w.charAt(0)}${w.slice(1).toLowerCase()}${w === "MINING" ? ":" : ", also"} ${list.length ? `${list.join(", ")} and ` : ""}${last}`;
  }
  const of = (market, symbol) => {
    const w = word(market, symbol);
    return w ? { word: w, title: more(market, symbol) } : null;
  };

  // No title when there is nothing more to say: on some rows the row's own shows through.
  function pill(market, symbol) {
    const key = keyOf(market, symbol), w = words.get(key);
    if (!key || (!w && settled)) return "";
    if (!w) return `<span class="badge sector" data-sec="${esc(key)}" hidden></span>`;
    const t = titleOf(key);
    return `<span class="badge sector" data-sec="${esc(key)}"${t ? ` title="${esc(t)}"` : ""}>${esc(w)}</span>`;
  }

  // Every pill on the page, filled or put right; one with no word leaves the page.
  function fill() {
    if (typeof document === "undefined") return;
    document.querySelectorAll(".badge.sector[data-sec]").forEach((el) => {
      const key = el.getAttribute("data-sec"), w = words.get(key), t = titleOf(key);
      if (!w) { el.remove(); return; }
      el.textContent = w;
      if (t) el.title = t; else el.removeAttribute("title");
      el.hidden = false;
    });
  }

  // True when the words changed. Junk where a list of tickers belongs is no file at all.
  function put(doc) {
    const text = doc ? JSON.stringify(doc) : "";
    try { if (!text || text === held || !take(doc)) return false; } catch (_) { return false; }
    held = text;
    try { localStorage.setItem(KEPT, text); } catch (_) { /* full or refused: asked for again next time */ }
    return true;
  }
  const ask = () => fetch(FILE, VivekUtil.timedInit({ cache: "no-cache" }, TIMEOUT_MS)).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  let asked = null;
  function load() {
    if (asked) return asked;
    asked = (async () => {
      let moved = put(await ask());
      for (const ms of AGAIN_MS) {
        if (any()) break;
        await new Promise((r) => setTimeout(r, ms));
        moved = put(await ask());
      }
      settled = true;
      if (any()) fill();   // nothing came: the places stay held, or a phone's list would close up under whoever is reading it
      return moved;
    })();
    return asked;
  }

  try {
    const text = localStorage.getItem(KEPT);
    if (text && take(JSON.parse(text))) held = text;
  } catch (_) { /* refused, or not a copy of ours */ }
  const tag = typeof document !== "undefined" ? document.currentScript : null;
  if (!tag || !tag.hasAttribute("data-lazy")) load();

  return { pill, of, word, more, home, known, any, load };
})();
