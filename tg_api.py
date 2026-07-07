"""
Thin Telegram Bot API wrapper (requests only — no python-telegram-bot dep).

Covers exactly what this bot needs:
  • send_message / edit_message_text  (with inline keyboards)
  • answer_callback_query              (ack a button tap)
  • get_updates                        (long-poll for commands & button taps)
"""

import requests

import config

_API = lambda method: f"https://api.telegram.org/bot{config.TG_TOKEN}/{method}"


def send_message(chat_id, text, reply_markup=None):
    """Send an HTML message. Returns the message_id on success, else None."""
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    if reply_markup is not None:
        reply_markup = _json(reply_markup)
        payload["reply_markup"] = reply_markup
    try:
        r = requests.post(_API("sendMessage"), json=payload, timeout=20)
        if r.ok:
            return r.json().get("result", {}).get("message_id")
    except requests.RequestException as e:
        print(f"  ⚠️  Telegram send failed: {e}")
    return None


def edit_message_text(chat_id, message_id, text, reply_markup=None):
    """Edit an existing message in place (used to update menus)."""
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = _json(reply_markup)
    try:
        requests.post(_API("editMessageText"), json=payload, timeout=20)
    except requests.RequestException:
        pass


def answer_callback_query(callback_id, text=None):
    """Acknowledge a button tap so Telegram stops the loading spinner."""
    payload = {"callback_query_id": callback_id}
    if text:
        payload["text"] = text
    try:
        requests.post(_API("answerCallbackQuery"), json=payload, timeout=20)
    except requests.RequestException:
        pass


def get_updates(offset=None, timeout=30):
    """
    Long-poll for updates. Returns a list of update dicts (possibly empty).
    `offset` = last_update_id + 1 to acknowledge processed updates.
    """
    payload = {"timeout": timeout}
    if offset is not None:
        payload["offset"] = offset
    try:
        # HTTP timeout must exceed the long-poll timeout or we'd cut it off early.
        r = requests.post(_API("getUpdates"), json=payload, timeout=timeout + 15)
        if r.ok:
            return r.json().get("result", [])
    except requests.RequestException:
        pass
    return []


# ── inline keyboard builders ──────────────────────────────────

def button(text, data):
    """A single inline-keyboard button carrying `callback_data`."""
    return {"text": text, "callback_data": data}


def keyboard(rows):
    """Wrap rows (list of button lists) into an inline_keyboard markup."""
    return {"inline_keyboard": rows}


def _json(obj):
    """Telegram wants reply_markup as-is inside JSON body — requests handles it."""
    return obj
