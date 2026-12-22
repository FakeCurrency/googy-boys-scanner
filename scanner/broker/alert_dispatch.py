"""Unified event-alert dispatcher: email, Telegram.

The events that warrant human attention -- the event types in
config.ALERT_SEVERITY: a kill-switch trigger, the paper book's loss guard
(vivek_guard), a scan error or a run of empty scans, an anomaly, and the
NOTICE-tier trade_review / stale_position prompts -- flow through here (via
alert_router.smart_send). The scalp-era daily_loss / order_failed types went
2026-10-14 (REFINE200 #90).

The Discord sender was REMOVED 2026-08-27 (owner ruling: "get rid of the
discord aspect, I will work on implementing something new in the future").
This module is where the replacement channel plugs in: add a `_<channel>`
sender beside `_telegram`/`_email`, wire it into `deliver()` below and into
`watchdog._dispatch`, and add the channel name to config.ALERT_CHANNELS' tiers.

Environment vars (all optional; unused channels are silently skipped):
  TELEGRAM_BOT_TOKEN     Bot API token from @BotFather
  TELEGRAM_CHAT_ID       Target chat/channel ID (negative for group chats)

Email reads GBS_SMTP_HOST / _USER / _PASS / _PORT, GBS_ALERT_TO and the
optional GBS_ALERT_FROM (see _email below).
"""

import json as _json
import logging
import os
import smtplib
import urllib.request
from email.mime.text import MIMEText

log = logging.getLogger(__name__)


# Webhook edges (Discord's did, and anything behind Cloudflare may) 403 a
# default Python UA as a bot. A named agent is both politer and deliverable.
_UA = "vivek5-alerts/1.0 (+github-actions)"


def _cred(name: str) -> str:
    """Read a pasted credential tolerantly — see config.clean_secret for the
    live incident (a BOM inside the then-live DISCORD_WEBHOOK_URL silenced
    that whole channel because every sender here swallows its exceptions)."""
    try:
        from scanner.config import clean_secret
        return clean_secret(os.environ.get(name, ""))
    except Exception:                                     # noqa: BLE001
        return os.environ.get(name, "").strip()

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
    return sent


def send(event_type: str, title: str, details: str = "") -> None:
    """Fire all configured alert channels for an event.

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
