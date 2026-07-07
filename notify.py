"""
Notifications — push watch events to the owner's Telegram chat.

This is the outbound side (bot -> you). The inbound side (you -> bot commands)
lives in telegram_control.py. Both share the same bot token; here we just fire
one-way sendMessage calls, mirroring the old alerts.py.
"""

import config
import tg_api
import keys as keymod


def _send(text):
    """Send to the owner chat if Telegram is configured."""
    if not (config.TG_TOKEN and config.TG_CHAT):
        return False
    return tg_api.send_message(config.TG_CHAT, text)


def watch_started(state):
    snap = state.snapshot()
    pkgs = "\n".join(f"  • {config.LABELS.get(s, s)}" for s in snap["watch"])
    mode = "AUTO-BUY (buat order asli)" if snap["auto_buy"] else "ALERT-ONLY (tanpa order)"
    target = snap["target_key"]
    if target:
        tline = f"\n🔑 Top up: {keymod.mask_key(target.get('key'))} ({target.get('productName')})"
    else:
        tline = "\n🔑 Top up: (beli key BARU)"
    _send(
        f"▶️ <b>Watcher jalan</b>\n"
        f"Mode: {mode}\n"
        f"Poll tiap {snap['poll_interval']}s. Memantau:\n{pkgs}\n"
        f"Order/paket: {snap['buy_qty']} (batas total {snap['max_buys']})"
        f"{tline}"
    )


def watch_stopped(state):
    snap = state.snapshot()
    _send(f"⏹️ <b>Watcher berhenti.</b>\nTotal order dibuat sesi ini: {snap['buys_done']}")


def watch_error(msg):
    _send(f"⚠️ {msg}")


def restock(slug):
    label = config.LABELS.get(slug, slug)
    _send(f"🟢 <b>RESTOCK:</b> {label}\nMencoba checkout otomatis...")


def bought(slug, payment_url, n, qty, target=None):
    label = config.LABELS.get(slug, slug)
    topup = ""
    if target:
        masked = keymod.mask_key(target.get("key"))
        name = target.get("productName") or "key"
        remain = keymod.format_remaining(target.get("expiresAt"))
        topup = (
            f"\n\n🔑 <b>Top up key ini</b> di halaman pembayaran:\n"
            f"{name} — <code>{masked}</code>\n"
            f"Pilih 'Top up key yang ada', tempel key penuhnya, sisa waktu: {remain}."
        )
    _send(
        f"✅ <b>Order {n}/{qty} dibuat!</b>\n{label}\n\n"
        f"💳 <b>Link pembayaran (QRIS):</b>\n{payment_url}"
        f"{topup}\n\n"
        f"⏰ Segera bayar sebelum order kedaluwarsa."
    )


def buy_failed(slug, err):
    label = config.LABELS.get(slug, slug)
    _send(f"⚠️ Checkout {label} gagal: {err.get('code')} — {err.get('message')}")
