"""Unified event-alert dispatcher: email, Telegram, ntfy (phone push).

The events that warrant human attention -- the event types in
config.ALERT_SEVERITY: a kill-switch trigger, the paper book's loss guard
(vivek_guard), a scan error or a run of empty scans, an anomaly, and the
NOTICE-tier trade_review / stale_position prompts -- flow through here (via
alert_router.smart_send). The scalp-era daily_loss / order_failed types went
2026-10-14 (REFINE200 #90).

The Discord sender was REMOVED 2026-08-27 (owner ruling: "get rid of the
discord aspect, I will work on implementing something new in the future").
This module is where a channel plugs in: add a `_<channel>` sender beside
`_telegram`/`_email`/`_ntfy`, wire it into `deliver()` below and into
`watchdog._dispatch`, and add the channel name to config.ALERT_CHANNELS' tiers.

THE PHONE PUSH (2026-12-22, game plan phase 2): `_ntfy` publishes to an ntfy
topic. It is INERT until the owner sets the NTFY_TOPIC secret: with none set no
request is ever made and every caller behaves as it did before the sender
existed. It rides the two TIERED paths only -- `deliver()` as
alert_router.smart_send calls it, and `watchdog._dispatch` -- and NOT the
low-level `send()` below, which has no tier, no rate limit and no memory
between runs: on that path a kill-switch breach that lasts a session would
push on every check. The phone hears those events from the watchdog step of
the same job, which remembers what it has said.

Environment vars (all optional; unused channels are silently skipped):
  TELEGRAM_BOT_TOKEN     Bot API token from @BotFather
  TELEGRAM_CHAT_ID       Target chat/channel ID (negative for group chats)
  NTFY_TOPIC             the ntfy topic to publish to; unset = the push is off
  NTFY_SERVER            the ntfy server (default config.NTFY_DEFAULT_SERVER)

Email reads GBS_SMTP_HOST / _USER / _PASS / _PORT, GBS_ALERT_TO and the
optional GBS_ALERT_FROM (see _email below).
"""

import json as _json
import logging
import os
import re
import smtplib
import urllib.error
import urllib.parse
import urllib.request
from email.mime.text import MIMEText

log = logging.getLogger(__name__)


# Webhook edges (Discord's did, and anything behind Cloudflare may) 403 a
# default Python UA as a bot. A named agent is both politer and deliverable.
_UA = "vivek5-alerts/1.0 (+github-actions)"


def _cred(name: str, env=None) -> str:
    """Read a pasted credential tolerantly — see config.clean_secret for the
    live incident (a BOM inside the then-live DISCORD_WEBHOOK_URL silenced
    that whole channel because every sender here swallows its exceptions).
    `env` is the mapping to read (the process environment by default)."""
    src = os.environ if env is None else env
    try:
        from scanner.config import clean_secret
        return clean_secret(src.get(name, ""))
    except Exception:                                     # noqa: BLE001
        return str(src.get(name, "") or "").strip()

# Only event types something emits (REFINE200 #90); anything else gets "ℹ️".
_EMOJI = {
    "kill_switch":    "🛑",
    "order_placed":   "✅",
    "scan_error":     "🔴",
    "anomaly":        "⚠️",
    # "your call" — the bot took it; do you want it, or does it?
    "trade_review":   "🖐",
    # The book's own loss guard tripped — new entries halted for the session.
    "vivek_guard":    "⛔",
}


def _telegram(text: str) -> bool:
    try:
        from scanner import config as _cfg
        if not _cfg.TELEGRAM_ENABLED:
            return False
    except Exception:
        pass
    token = _cred("TELEGRAM_BOT_TOKEN")
    chat  = _cred("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    url  = f"https://api.telegram.org/bot{token}/sendMessage"
    data = _json.dumps({"chat_id": chat, "text": text}).encode()
    try:
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json",
                                     "User-Agent": _UA})
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        log.warning("telegram alert failed: %s", e)
        return False


def _email(subject: str, body: str) -> bool:
    host = _cred("GBS_SMTP_HOST")
    user = _cred("GBS_SMTP_USER")
    pwd  = _cred("GBS_SMTP_PASS")
    to   = _cred("GBS_ALERT_TO")
    if not (host and user and pwd and to):
        return False
    msg  = MIMEText(body, "plain")
    msg["Subject"] = subject
    # `or`: a workflow exports a secret nobody has set as "", never as missing.
    msg["From"]    = _cred("GBS_ALERT_FROM") or user
    msg["To"]      = to
    try:
        port = int(_cred("GBS_SMTP_PORT") or 587)
        with smtplib.SMTP(host, port, timeout=10) as s:
            s.starttls()
            s.login(user, pwd)
            s.sendmail(msg["From"], [to], msg.as_string())
        return True
    except Exception as e:
        log.warning("email alert failed: %s", e)
        return False


# ── ntfy: the phone push (2026-12-22, game plan phase 2) ──────────────────────
#
# One HTTPS POST of a small JSON document to the server's root. JSON, and not
# the "POST /<topic>" form, for two reasons: the topic then travels in the BODY
# and is in no URL, so no error text, proxy log or traceback can carry it; and
# the title may hold any character, which a header may not.

# What ntfy accepts as a topic name, and as much as is read of its answer (one
# small JSON object).
_NTFY_TOPIC = re.compile(r"[-_A-Za-z0-9]{1,64}")
_NTFY_HOST = re.compile(r"[A-Za-z0-9.:-]+")
_NTFY_REPLY_MAX = 65536
_NTFY_CUT = "\n... (cut here - the run page has the rest)"
# ntfy's own priority scale and its default. Facts of the protocol, not
# thresholds of ours: which tier gets which priority is config.NTFY_PRIORITY.
_NTFY_PRIORITIES = range(1, 6)
_NTFY_NORMAL = 3


def ntfy_target(env=None) -> tuple[str, str, str]:
    """(publish URL, topic, problem) from the NTFY_TOPIC / NTFY_SERVER secrets.

      ("", "", "")       the channel is OFF: NTFY_TOPIC is not set. Nothing is
                         sent and nothing is logged, exactly as before the
                         channel existed.
      (url, topic, "")   ready to publish.
      ("", "", problem)  a secret is set but cannot be used. `problem` names
                         which one and why and NEVER quotes its value, so it
                         is safe in any log.

    The ntfy app shows a topic as a link (https://ntfy.sh/<topic>,
    ntfy://ntfy.sh/<topic>) and that is what tends to get pasted, so a link is
    taken apart: the topic is its last path segment and its host is the
    server, unless NTFY_SERVER names one. Only https is ever spoken, so the
    topic never crosses the network in the clear.
    """
    raw = _cred("NTFY_TOPIC", env)
    if not raw:
        return "", "", ""
    raw = raw.strip("/")
    host, topic = "", raw
    if "/" in raw:
        host, _, path = raw.split("://", 1)[-1].partition("/")
        topic = path.rpartition("/")[2]
    if not _NTFY_TOPIC.fullmatch(topic):
        return "", "", ("NTFY_TOPIC is not a usable topic name (letters, digits, "
                        "'-' and '_' only, 64 at most)")
    server = _cred("NTFY_SERVER", env) or host
    if not server:
        from scanner import config as _cfg
        server = _cfg.NTFY_DEFAULT_SERVER
    if "://" not in server:
        server = "https://" + server
    try:
        parts = urllib.parse.urlsplit(server)
        scheme, name, port = parts.scheme.lower(), parts.hostname or "", parts.port
    except ValueError:
        scheme, name, port = "", "", None
    if scheme != "https" or not _NTFY_HOST.fullmatch(name):
        return "", "", ("the ntfy server is not an https:// address (NTFY_SERVER, "
                        "or the link pasted as NTFY_TOPIC)")
    if ":" in name:                                       # an IPv6 literal
        name = f"[{name}]"
    return f"https://{name}{f':{port}' if port else ''}/", topic, ""


def ntfy_off(env=None) -> bool:
    """True while the phone push is not switched on: NTFY_TOPIC is not set.

    The lines that list the channels an alert wanted (alert_router's "NOBODY
    WAS TOLD", the watchdog's "NOT delivered" note) leave the phone out while
    it is off, so with no secret set they read as they did before the channel
    existed. A topic that is set but unusable is NOT off: somebody meant to
    switch it on, so the line has to name it and say what is wrong."""
    return ntfy_target(env) == ("", "", "")


def ntfy_priority(tier: str) -> int:
    """ntfy's 1..5 for a routing tier ("CRITICAL", "CRITICAL_REMINDER",
    "CRITICAL_RECOVERY", ...): config.NTFY_PRIORITY[tier]. A tier with no
    entry, or a value that is not a whole number 1..5, goes at ntfy's own
    default: an ordinary notification, never an error."""
    try:
        from scanner import config as _cfg
        p = int(_cfg.NTFY_PRIORITY.get(tier, _NTFY_NORMAL))
    except Exception:                                     # noqa: BLE001
        return _NTFY_NORMAL
    return p if p in _NTFY_PRIORITIES else _NTFY_NORMAL


def _run_url() -> str:
    """This GitHub Actions run's page, opened when the notification is tapped
    ("" anywhere else). Runner-provided values, not secrets."""
    server, repo, run = (os.environ.get(k, "") for k in
                         ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    if server.startswith("https://") and repo and run.isdigit():
        return f"{server.rstrip('/')}/{repo}/actions/runs/{run}"
    return ""


def _cut_utf8(text: str, limit: int) -> str:
    """`text` in at most `limit` UTF-8 bytes, cut on a character boundary with
    a note saying it was cut."""
    raw = text.encode("utf-8", "replace")
    if len(raw) <= limit:
        return raw.decode("utf-8")
    keep = max(0, limit - len(_NTFY_CUT.encode("utf-8")))
    return raw[:keep].decode("utf-8", "ignore").rstrip() + _NTFY_CUT


def _ntfy(text: str, priority: int | None = None) -> bool:
    """Push `text` to the owner's phone through ntfy: its first line is the
    notification's title, the rest its body. `priority` is ntfy's 1..5.

    False, with no request made and nothing logged, while NTFY_TOPIC is not
    set. True ONLY when the server answered with the message it stored (a
    JSON object carrying an id): a login page, a redirect or an empty 200 is
    not a delivery, and a caller that believes one would stop the red-run
    fallback for an alert nobody received.

    Never raises. Never logs the topic, the server or any text an exception
    carries (that text can hold an address): a failure is logged as an HTTP
    status or an exception class, which is enough to tell a refusal from a
    timeout.
    """
    try:
        url, topic, problem = ntfy_target()
        if problem:
            log.warning("ntfy alert not sent: %s", problem)
            return False
        if not topic:
            return False
        from scanner import config as _cfg
        max_title = _cfg.NTFY_MAX_TITLE_CHARS
        title, _, body = str(text).strip().partition("\n")
        title, body = title.strip(), body.strip()
        if not body:
            # A one-line message: the brand is the title, the line is the body
            # (an empty body would be shown as ntfy's own "triggered").
            title, body = "Vivek 5.0", title
        elif len(title) > max_title:
            # A title too long for one line is cut, so it leads the body whole.
            body = f"{title}\n{body}"
        try:
            prio = int(priority)
        except (TypeError, ValueError, OverflowError):    # None, or not a number
            prio = _NTFY_NORMAL
        payload = {"topic": topic,
                   "title": title[:max_title],
                   "message": _cut_utf8(body, _cfg.NTFY_MAX_MESSAGE_BYTES),
                   "priority": prio if prio in _NTFY_PRIORITIES else _NTFY_NORMAL}
        click = _run_url()
        if click:
            payload["click"] = click
        req = urllib.request.Request(
            url, data=_json.dumps(payload, ensure_ascii=False).encode("utf-8", "replace"),
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=_cfg.NTFY_TIMEOUT_S) as resp:
            reply = resp.read(_NTFY_REPLY_MAX)
        doc = _json.loads(reply.decode("utf-8", "replace"))
        if isinstance(doc, dict) and doc.get("id"):
            return True
        log.warning("ntfy alert failed: the server answered without a message id")
        return False
    except urllib.error.HTTPError as e:
        log.warning("ntfy alert failed: HTTP %s", e.code)
        return False
    except Exception as e:                                # noqa: BLE001
        why = type(getattr(e, "reason", None)).__name__ if isinstance(e, urllib.error.URLError) else ""
        log.warning("ntfy alert failed: %s%s", type(e).__name__, f" ({why})" if why else "")
        return False


def deliver(event_type: str, title: str, details: str = "",
            channels=("telegram", "email")) -> list[str]:
    """Compose the message and send it down `channels`. Returns the ones that
    accepted it, so an empty list means nobody was told."""
    emoji   = _EMOJI.get(event_type, "ℹ️")
    message = f"{emoji} [Vivek 5.0] {title}"
    if details:
        message += f"\n{details}"

    sent: list[str] = []
    if "telegram" in channels and _telegram(message):
        sent.append("telegram")
    if "email" in channels and _email(f"Vivek 5.0 — {title}", message):
        sent.append("email")
    if "ntfy" in channels and _ntfy_event(event_type, message):
        sent.append("ntfy")
    return sent


def _ntfy_event(event_type: str, message: str) -> bool:
    """The phone leg of deliver(): the event's severity, as the router reads
    it, sets the priority (a CRITICAL is loud). Never raises."""
    try:
        from .alert_router import get_severity
        priority = ntfy_priority(get_severity(event_type))
    except Exception:                                     # noqa: BLE001
        priority = None                                   # ntfy's own default
    return _ntfy(message, priority)


def send(event_type: str, title: str, details: str = "") -> None:
    """Fire the two original channels (Telegram, email) for an event, whatever
    its tier. The phone push is NOT on this path -- see the module docstring:
    with no tier, no rate limit and no memory here, a breach that lasts would
    push on every check.

    event_type: one of the _EMOJI keys, or any string
    title:      short one-line description
    details:    optional extra context (multi-line OK)
    """
    channels = deliver(event_type, title, details)
    if channels:
        log.info("alert sent via %s  event=%s", ",".join(channels), event_type)
    else:
        # WARNING, not DEBUG (2026-07-28). `send` is the LOW-level path with no
        # severity tier, so unlike the router there is no legitimate "meant to
        # be silent" case here — every caller of `send` believes it is telling
        # somebody something. Reaching this branch means no channel is
        # configured at all, which in CI means a workflow step is missing its
        # secrets. kill_switch.yml shipped that way and a fired kill switch was
        # silent; it was invisible precisely because this line was DEBUG.
        log.warning(
            "alert NOT DELIVERED (no channel configured)  event=%s  title=%s  "
            "- check this workflow step's env block",
            event_type, title,
        )
