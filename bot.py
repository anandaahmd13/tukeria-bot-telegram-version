#!/usr/bin/env python3
"""
Tukeria Auto-Buy — Telegram edition
===================================
Same core as the original (watches tukeria.com for Kiro token restocks and
calls the real checkout API using your logged-in session), but you drive it
entirely from Telegram instead of a terminal wizard.

WHAT'S DIFFERENT
----------------
• No TTY wizard. Pick packages / quantity / mode / top-up key from chat.
• Two threads:
    - control thread  : long-polls Telegram for your commands & button taps.
    - watcher thread  : the stock-polling + checkout loop (start/stop on demand).
• Secrets (TG_TOKEN, TG_CHAT) come from .env, not hard-coded in config.py.

READ THIS FIRST
---------------
• This uses YOUR account cookies to place a real order for money. It does not
  pay automatically — it creates the order and sends you the QRIS payment link.
• Auto-buying on restock may violate tukeria's terms of service. That's your
  call; the tool just does what you tell it from Telegram.

SETUP
-----
1. pip install -r requirements.txt
2. cp .env.example .env   and fill in TG_TOKEN + TG_CHAT
3. Put your cookies.json next to this file (same format as the original).
4. python bot.py
5. Open Telegram, message your bot, tap /start.
"""

import sys
import threading

# Windows consoles default to cp1252 and choke on emoji — force UTF-8.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import config
import tukeria_client as tk
from state import State
from telegram_control import Controller


def main():
    if not (config.TG_TOKEN and config.TG_CHAT):
        print("❌ TG_TOKEN/TG_CHAT belum di-set. Salin .env.example ke .env dan isi dulu.")
        sys.exit(1)

    session = tk.build_session()
    logged_in = tk.check_logged_in(session)

    state = State()
    with state:
        state.logged_in = logged_in

    print("=" * 55)
    print("  Tukeria Auto-Buy — Telegram edition")
    print(f"  Session: {'✅ logged in' if logged_in else '❌ NOT logged in — refresh cookies.json'}")
    print("  Kendalikan lewat Telegram. Ketik /start ke bot-mu.")
    print("  Ctrl+C untuk berhenti.")
    print("=" * 55)

    if not logged_in:
        print("⚠️  Cookie sesi tampak invalid/expired. Perbarui cookies.json.")

    controller = Controller(session, state)
    # Control loop runs on the main thread; watcher spins up on demand from there.
    controller.run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n👋 Stopped.")
